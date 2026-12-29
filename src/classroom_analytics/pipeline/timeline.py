"""Build speaker timeline from overlapping window labels."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from classroom_analytics.pipeline.windows import SpeechWindow


@dataclass(frozen=True)
class SpeakerSegment:
    speaker_id: str
    start_s: float
    end_s: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s

    def to_dict(self) -> dict[str, float | str]:
        return asdict(self)


OVERLAP_LABEL = -2
OVERLAP_SPEAKER_ID = "OVERLAP"


def speaker_id_for_label(label: int) -> str:
    if int(label) == OVERLAP_LABEL:
        return OVERLAP_SPEAKER_ID
    return f"SPK_{int(label):02d}"


def resolve_frame_labels(
    windows: list[SpeechWindow],
    labels: np.ndarray,
    *,
    duration_s: float,
    frame_hop_s: float = 0.01,
) -> tuple[np.ndarray, float]:
    """
    Majority vote on a fine time grid to resolve overlapping hop windows.

    Returns (frame_labels, frame_hop_s) where frame_labels[i] is speaker label
    or -1 for no speech coverage.
    """
    labels = np.asarray(labels, dtype=np.int64)
    n_frames = max(1, int(np.ceil(duration_s / frame_hop_s)))
    # Preallocate vote matrix (Phase 10 audit: avoid dynamic expand copies).
    k_guess = int(labels.max()) + 1 if labels.size else 1
    votes = np.zeros((n_frames, max(k_guess, 1)), dtype=np.int32)

    for w, lab in zip(windows, labels, strict=True):
        i0 = int(w.start_s / frame_hop_s)
        i1 = int(np.ceil(w.end_s / frame_hop_s))
        i0 = max(0, i0)
        i1 = min(n_frames, max(i0 + 1, i1))
        if lab < 0:
            continue
        if lab >= votes.shape[1]:
            new_votes = np.zeros((n_frames, lab + 1), dtype=np.int32)
            new_votes[:, : votes.shape[1]] = votes
            votes = new_votes
        votes[i0:i1, lab] += 1

    # Window centers are used to resolve ordinary hop transitions.
    centers = np.asarray([(w.start_s + w.end_s) * 0.5 for w in windows], dtype=np.float64)
    owners = np.asarray(labels, dtype=np.int64)

    frame_labels = np.full(n_frames, -1, dtype=np.int64)
    totals = votes.sum(axis=1)
    covered = totals > 0
    if np.any(covered):
        ordered = np.sort(votes[covered], axis=1)
        top = ordered[:, -1]
        runner = ordered[:, -2] if ordered.shape[1] > 1 else np.zeros_like(top)
        winners = np.argmax(votes[covered], axis=1)
        chosen = winners.copy()
        covered_idx = np.flatnonzero(covered)
        # Only windows starting within one window length before a frame can cover
        # it. Scanning every window made this step quadratic in class length.
        starts = np.asarray([w.start_s for w in windows], dtype=np.float64)
        by_start = np.argsort(starts, kind="stable")
        sorted_starts = starts[by_start]
        longest_s = max(w.end_s - w.start_s for w in windows)
        for local_i, frame_i in enumerate(covered_idx.tolist()):
            if runner[local_i] <= 0 or runner[local_i] * 2 < top[local_i]:
                continue
            t = frame_i * frame_hop_s
            lo = int(np.searchsorted(sorted_starts, t - longest_s - 1e-6, side="left"))
            hi = int(np.searchsorted(sorted_starts, t, side="right"))
            covering = [
                (abs(float(centers[j]) - t), int(owners[j]), float(centers[j]))
                for j in by_start[lo:hi].tolist()
                if owners[j] >= 0 and windows[j].start_s <= t < windows[j].end_s
            ]
            speakers = {lab for _, lab, _ in covering}
            covering.sort()
            # Two windows meet at every speaker change. That is a transition, not simultaneous
            # speech. With 1.5 s windows every 0.75 s only two can meet, so the default
            # settings never report overlap: one microphone cannot show it this way.
            # Two windows in the same place that disagree do leave the speaker unknown.
            same_place = len(speakers) == 2 and len(covering) == 2 and abs(covering[0][2] - covering[1][2]) <= 0.04
            if same_place or (len(covering) >= 3 and len(speakers) >= 2):
                chosen[local_i] = OVERLAP_LABEL
            elif covering:
                chosen[local_i] = covering[0][1]
        frame_labels[covered] = chosen
    return frame_labels, frame_hop_s


def frames_to_segments(
    frame_labels: np.ndarray,
    frame_hop_s: float,
    *,
    merge_gap_s: float = 0.3,
) -> list[SpeakerSegment]:
    """Collapse frame labels into contiguous speaker segments; merge small gaps."""
    raw: list[SpeakerSegment] = []
    n = frame_labels.shape[0]
    i = 0
    while i < n:
        lab = int(frame_labels[i])
        if lab == -1:
            i += 1
            continue
        j = i + 1
        while j < n and int(frame_labels[j]) == lab:
            j += 1
        raw.append(
            SpeakerSegment(
                speaker_id=speaker_id_for_label(lab),
                start_s=i * frame_hop_s,
                end_s=j * frame_hop_s,
            )
        )
        i = j

    if not raw:
        return []

    merged: list[SpeakerSegment] = [raw[0]]
    for seg in raw[1:]:
        prev = merged[-1]
        if (
            seg.speaker_id == prev.speaker_id
            and seg.start_s - prev.end_s <= merge_gap_s
        ):
            merged[-1] = SpeakerSegment(
                speaker_id=prev.speaker_id,
                start_s=prev.start_s,
                end_s=max(prev.end_s, seg.end_s),
            )
        else:
            merged.append(seg)
    return merged


def build_timeline(
    windows: list[SpeechWindow],
    labels: np.ndarray,
    *,
    duration_s: float,
    frame_hop_s: float = 0.01,
    merge_gap_s: float = 0.3,
) -> list[SpeakerSegment]:
    frames, hop = resolve_frame_labels(
        windows, labels, duration_s=duration_s, frame_hop_s=frame_hop_s
    )
    return frames_to_segments(frames, hop, merge_gap_s=merge_gap_s)


def speaker_totals(segments: list[SpeakerSegment]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for s in segments:
        totals[s.speaker_id] = totals.get(s.speaker_id, 0.0) + s.duration_s
    return totals
