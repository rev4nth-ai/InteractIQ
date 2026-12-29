"""Raised hands from body points. Counts gestures, never identities.

A pose model finds shoulders, elbows, wrists, and heads. A hand counts as raised when
the wrist is above the eyes and the forearm points up, for about a second or with the arm
stretched far above the head.
That leaves out a chin resting on a hand. It cannot leave out an adult writing high on
a board or someone stretching, so results are possible hand raises, not confirmed ones.

Model: RTMO-s (OpenMMLab, Apache 2.0), run by ONNX Runtime on the CPU. OpenCV can load
it too, but its engine crashes the process when the number of people changes between
frames. Install the model with ``python -m classroom_analytics.pipeline.hand_raise``.
"""

from __future__ import annotations

import hashlib
import io
import os
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

MODEL_URL = (
    "https://download.openmmlab.com/mmpose/v1/projects/rtmo/onnx_sdk/"
    "rtmo-s_8xb32-600e_body7-640x640-dac2bf74_20231211.zip"
)
MODEL_SHA256 = "d0703d40d19f3921da51ae725402d5fdae4d2478c7442072d3101bd396f370d8"
INPUT = 640
MIN_PERSON = 0.35
MIN_POINT = 0.35
NOSE, EYES, SHOULDERS, ELBOWS, WRISTS = 0, (1, 2), (5, 6), (7, 8), (9, 10)


def model_path() -> Path:
    raw = os.environ.get("INTERACTIQ_POSE_MODEL", "").strip()
    return Path(raw) if raw else Path.home() / ".cache" / "interactiq" / "rtmo-s.onnx"


def install_model() -> Path:
    """Download the model once and check it. Nothing is downloaded during analysis."""
    path = model_path()
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256:
        return path
    with urllib.request.urlopen(MODEL_URL, timeout=120) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    data = archive.read(next(name for name in archive.namelist() if name.endswith("end2end.onnx")))
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise RuntimeError("The downloaded pose model does not match the expected file.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class PoseModel:
    """Finds people and 17 body points in one image."""

    def __init__(self, path: Path | None = None, *, threads: int = 2) -> None:
        import cv2
        import onnxruntime

        self._cv2 = cv2
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(
            str(path or model_path()), options, providers=["CPUExecutionProvider"]
        )
        self._input = self._session.get_inputs()[0].name

    def __call__(self, frame: np.ndarray) -> list[dict[str, Any]]:
        height, width = frame.shape[:2]
        scale = min(INPUT / width, INPUT / height)
        small = self._cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
        canvas = np.full((INPUT, INPUT, 3), 114, dtype=np.uint8)
        canvas[: small.shape[0], : small.shape[1]] = small
        blob = canvas.astype(np.float32).transpose(2, 0, 1)[None]
        boxes, points = self._session.run(["dets", "keypoints"], {self._input: blob})
        people = []
        for box, person in zip(boxes.reshape(-1, 5), points.reshape(-1, 17, 3)):
            if box[4] < MIN_PERSON:
                continue
            located = person.copy()
            located[:, :2] /= scale
            people.append({"box": (box[:4] / scale).tolist(), "score": float(box[4]), "points": located})
        return people


@dataclass
class RaisedHand:
    side: str
    x: float
    y: float
    unit: float  # length of the upper arm in pixels, the scale for every distance
    lift: float  # how far the wrist is above the eyes, in arm lengths


def raised_hand(points: np.ndarray, *, min_point: float = MIN_POINT) -> RaisedHand | None:
    """The raised hand of one person, from 17 (x, y, confidence) body points."""
    seen = points[:, 2] >= min_point
    heads = [points[i, 1] for i in (*EYES, NOSE) if seen[i]]
    widths = abs(points[SHOULDERS[0], 0] - points[SHOULDERS[1], 0]) if seen[list(SHOULDERS)].all() else 0.0
    for side, shoulder, elbow, wrist in zip(("left", "right"), SHOULDERS, ELBOWS, WRISTS):
        if not (seen[shoulder] and seen[elbow] and seen[wrist]):
            continue
        arm = float(np.hypot(*(points[shoulder, :2] - points[elbow, :2])))
        unit = max(arm, 0.6 * widths, 1e-6)
        # Without a visible face, the wrist must be well above the shoulder instead.
        limit = min(heads) if heads else points[shoulder, 1] - 0.9 * unit
        forearm_up = points[elbow, 1] - points[wrist, 1] >= 0.35 * unit
        if points[wrist, 1] < limit and forearm_up:
            return RaisedHand(side, float(points[wrist, 0]), float(points[wrist, 1]), float(unit), float(limit - points[wrist, 1]) / unit)
    return None


def raised_side(points: np.ndarray) -> str | None:
    hand = raised_hand(points)
    return hand.side if hand else None


@dataclass
class _Track:
    number: int
    box: np.ndarray
    last_s: float
    first_s: float = 0.0
    samples: int = 0


@dataclass
class _Raise:
    hand: RaisedHand
    start_s: float
    last_s: float
    samples: int = 1
    clear: bool = False


def _overlap(a: np.ndarray, b: np.ndarray) -> float:
    x0, y0, x1, y1 = np.maximum(a[0], b[0]), np.maximum(a[1], b[1]), np.minimum(a[2], b[2]), np.minimum(a[3], b[3])
    both = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both
    return float(both / area) if area > 0 else 0.0


CLEAR_LIFT = 0.8
# In arm lengths. Neighbours sit at least two apart.
SAME_FRAME = 1.0
SAME_HAND = 1.5


class HandRaiseCounter:
    """
    Turns body points into timed events. Feed frames in time order.

    A raise is followed by the position of the hand, not of the person: when people overlap,
    the model sometimes reports one arm two or three times inside different boxes. It counts
    when it lasts for two samples, or once if the arm is stretched far above the head.
    """

    def __init__(self, *, step_s: float, min_hold_s: float = 1.0, max_gap_s: float = 1.5) -> None:
        self.need = max(2, int(round(min_hold_s / step_s)))
        self.max_gap_s = max(max_gap_s, 2.5 * step_s)  # one missed sample does not end a raise
        self.step_s = step_s
        self.tracks: list[_Track] = []
        self.ended: list[_Track] = []
        self.open: list[_Raise] = []
        self.events: list[dict[str, Any]] = []
        self._next = 1

    def add(self, time_s: float, people: list[dict[str, Any]]) -> None:
        self._follow_people(time_s, people)
        hands: list[RaisedHand] = []
        for person in sorted(people, key=lambda p: -p["score"]):
            hand = raised_hand(person["points"])
            if hand and not any(_distance(hand, other) < SAME_FRAME for other in hands):
                hands.append(hand)
        for raise_ in list(self.open):
            if time_s - raise_.last_s > self.max_gap_s:
                self._close(raise_)
        free = list(self.open)
        for hand in hands:
            same = min(free, key=lambda r: _distance(hand, r.hand), default=None)
            if same is not None and _distance(hand, same.hand) < SAME_HAND:
                free.remove(same)
                same.hand, same.last_s, same.samples = hand, time_s, same.samples + 1
                same.clear = same.clear or hand.lift >= CLEAR_LIFT
            else:
                self.open.append(_Raise(hand, time_s, time_s, clear=hand.lift >= CLEAR_LIFT))

    def _follow_people(self, time_s: float, people: list[dict[str, Any]]) -> None:
        for track in list(self.tracks):
            if time_s - track.last_s > self.max_gap_s:
                self.tracks.remove(track)
                self.ended.append(track)
        pairs = sorted(
            ((_overlap(np.asarray(p["box"]), t.box), i, t) for i, p in enumerate(people) for t in self.tracks),
            key=lambda row: -row[0],
        )
        matched: dict[int, _Track] = {}
        used: set[int] = set()
        for score, index, track in pairs:
            if score >= 0.3 and index not in matched and track.number not in used:
                matched[index] = track
                used.add(track.number)
        for index, person in enumerate(people):
            track = matched.get(index)
            if track is None:
                track = _Track(self._next, np.asarray(person["box"]), time_s, time_s)
                self._next += 1
                self.tracks.append(track)
            track.box, track.last_s = np.asarray(person["box"]), time_s
            track.samples += 1

    def _close(self, raise_: _Raise) -> None:
        self.open.remove(raise_)
        if raise_.samples >= self.need or raise_.clear:
            self.events.append({"start_s": round(max(0.0, raise_.start_s), 2), "end_s": round(raise_.last_s + self.step_s, 2)})

    def long_tracks(self, at_least_s: float) -> list[dict[str, Any]]:
        """People followed for a while. Someone who is hidden for a moment gets a new number."""
        kept = [t for t in (*self.ended, *self.tracks) if t.last_s - t.first_s >= at_least_s]
        kept.sort(key=lambda t: (t.first_s, t.number))
        return [
            {"track_id": f"P{i}", "first_s": round(t.first_s, 1), "last_s": round(t.last_s, 1), "samples": t.samples}
            for i, t in enumerate(kept[:200], start=1)
        ]

    def finish(self) -> dict[str, Any]:
        for raise_ in list(self.open):
            self._close(raise_)
        self.events.sort(key=lambda e: (e["start_s"], e["end_s"]))
        return {
            "status": "completed",
            "events": self.events[:500],
            "event_count": len(self.events),
            "most_at_once": _most_at_once(self.events),
            "note": (
                "Possible hand raises: a hand held above the eyes. Reaching for a board or stretching can look the same, "
                "and hidden or distant students are missed. People are not identified."
            ),
        }


def _distance(a: RaisedHand, b: RaisedHand) -> float:
    return float(np.hypot(a.x - b.x, a.y - b.y)) / max(a.unit, b.unit)


def _most_at_once(events: list[dict[str, Any]]) -> int:
    changes = sorted([(e["start_s"], 1) for e in events] + [(e["end_s"], -1) for e in events], key=lambda c: (c[0], c[1]))
    best = now = 0
    for _, change in changes:
        now += change
        best = max(best, now)
    return best


if __name__ == "__main__":
    print(install_model())
