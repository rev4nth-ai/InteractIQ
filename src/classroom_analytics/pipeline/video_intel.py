"""Optional video measurements: people in view, movement, and possible hand raises.

Off unless an administrator switches it on and the teacher chooses it for a class. People
are counted, never recognised. Nothing here says anything about attention, feelings, or
learning. The module runs as a child process, so a broken file cannot stop the website.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from classroom_analytics.pipeline import hand_raise, video_frames
from classroom_analytics.pipeline.turns import is_counted_question

QUESTION_WINDOW_S = 10.0
MIN_TRACK_S = 10.0
DISCLAIMER = (
    "People are counted, not recognised. Being in view does not show who is speaking, and nothing here "
    "measures attention, feelings, or learning."
)


def analyze_video(
    path: Path | None,
    *,
    enabled: bool,
    audio_duration_s: float | None = None,
    questions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not enabled:
        return {"enabled": False, "status": "skipped", "reason": "Video analysis is switched off or was not chosen for this class."}

    def stopped(status: str, reason: str) -> dict[str, Any]:
        return {"enabled": True, "status": status, "reason": reason}

    if path is None or not Path(path).is_file():
        return stopped("missing_video", "This recording has no video.")
    if not video_frames.available():
        return stopped("unavailable", "FFmpeg is not installed on the server. The audio report is not affected.")
    try:
        info = video_frames.probe(path)
    except video_frames.VideoError as exc:
        return stopped(exc.status, str(exc))

    import cv2
    import numpy as np

    started = time.perf_counter()
    per_second = min(5.0, max(0.2, float(os.environ.get("INTERACTIQ_VIDEO_SAMPLE_FPS", "1") or 1)))
    pose = hand_raise.PoseModel() if hand_raise.model_path().is_file() else None
    faces = None if pose else _face_detector()
    counter = hand_raise.HandRaiseCounter(step_s=1 / per_second)
    # The transcript clock starts with the sound, which can begin after the picture.
    delay = info["audio_delay_s"]
    people: list[int] = []
    movement: list[tuple[float, float]] = []
    dark = 0
    last_s = 0.0
    previous = None
    for time_s, frame in video_frames.sample(path, per_second=per_second):
        last_s, at = time_s, time_s - delay
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
        dark += bool(small.mean() < 18 or small.std() < 8)
        if previous is not None:
            movement.append((at, float(np.abs(small - previous).mean()) / 255.0))
        previous = small
        if pose is not None:
            found = pose(frame)
            counter.add(at, found)
            people.append(len(found))
        elif faces is not None:
            people.append(len(faces(frame)))
    samples = len(movement) + (previous is not None)
    if samples == 0:
        return stopped("unreadable", "No picture could be read from the video.")

    raises: dict[str, Any] = {"status": "unavailable", "reason": "The body-point model is not installed on the server."}
    tracks: list[dict[str, Any]] = []
    if pose is not None:
        raises = counter.finish()
        _link_questions(raises, questions or [])
        tracks = counter.long_tracks(MIN_TRACK_S)
    video_s = info["duration_s"] or last_s
    return {
        "enabled": True,
        "status": "completed",
        "method": "body_points" if pose else "faces" if faces else "movement_only",
        "duration_s": round(video_s, 2),
        "size": [info["width"], info["height"]],
        "sampled_frames": samples,
        "sample_fps": per_second,
        "processing_s": round(time.perf_counter() - started, 2),
        "low_quality_frames": dark,
        "visible_people": _visible_people(people, "body_points" if pose else "faces"),
        "hand_raises": raises,
        "tracks": tracks,
        "movement": _movement(movement),
        "synchronization": _sync(video_s, audio_duration_s, delay),
        "speaking_proven": False,
        "disclaimer": DISCLAIMER,
    }


def _link_questions(raises: dict[str, Any], questions: list[dict[str, Any]]) -> None:
    """Note which possible hand raises came during or just after a teacher question."""
    asked = [q for q in questions if q.get("asker_role") == "teacher" and is_counted_question(q.get("question_type"))]
    linked = 0
    for event in raises["events"]:
        near = [
            q for q in asked
            if float(q.get("start_s") or 0) <= event["start_s"] <= float(q.get("end_s") or q.get("start_s") or 0) + QUESTION_WINDOW_S
        ]
        event["question_id"] = near[-1].get("id") if near else None
        linked += bool(near)
    raises["near_a_question"] = linked


def _visible_people(counts: list[int], method: str) -> dict[str, Any] | None:
    if not counts:
        return None
    ordered = sorted(counts)
    seen = "People" if method == "body_points" else "Faces"
    return {
        "typical": ordered[len(ordered) // 2],
        "most": ordered[-1],
        "method": method,
        "note": f"{seen} the camera could see at one moment. Hidden people and people outside the picture are missed, so this is not attendance.",
    }


def _movement(samples: list[tuple[float, float]], *, block_s: float = 60.0) -> dict[str, Any]:
    """Whole-frame change per minute. It cannot tell who moved or why."""
    blocks: dict[int, list[float]] = {}
    for timestamp, change in samples:
        blocks.setdefault(int(max(0.0, timestamp) // block_s), []).append(change)
    return {
        "minutes": [
            {"start_s": round(index * block_s, 1), "change_pct": round(100.0 * sum(values) / len(values), 2)}
            for index, values in sorted(blocks.items())
        ],
        "note": "Average picture change between samples for the whole frame. It is not a measure of attention or behaviour.",
    }


def _sync(video_duration_s: float, audio_duration_s: float | None, delay_s: float) -> dict[str, Any]:
    """Both clocks come from one file. The start difference is corrected; a length difference is only reported."""
    if audio_duration_s is None:
        return {"aligned": False, "reason": "The length of the sound was not known.", "audio_delay_s": delay_s}
    delta = abs(video_duration_s - delay_s - float(audio_duration_s))
    return {
        "aligned": delta <= max(1.5, 0.002 * float(audio_duration_s)),
        "video_duration_s": round(video_duration_s, 3),
        "audio_duration_s": round(float(audio_duration_s), 3),
        "duration_delta_s": round(delta, 3),
        "audio_delay_s": delay_s,
        "method": "time stamps in the recording",
    }


def _face_detector():
    """Without the body-point model, count faces with OpenCV's YuNet model."""
    import cv2

    model = Path(__file__).resolve().parent / "models" / "face_detection_yunet_2023mar.onnx"
    if not hasattr(cv2, "FaceDetectorYN") or not model.is_file():
        return None
    try:
        detector = cv2.FaceDetectorYN.create(str(model), "", (320, 320), 0.7, 0.3, 5000)
    except cv2.error:
        return None

    def detect(frame):
        height, width = frame.shape[:2]
        detector.setInputSize((width, height))
        found = detector.detect(frame)[1]
        return [] if found is None else list(found)

    return detect


def main() -> None:
    """Child process: read the request from standard input and write the answer to standard output."""
    request = json.loads(sys.stdin.read())
    answer = analyze_video(
        Path(request["path"]), enabled=True, audio_duration_s=request.get("audio_duration_s"), questions=request.get("questions")
    )
    sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
