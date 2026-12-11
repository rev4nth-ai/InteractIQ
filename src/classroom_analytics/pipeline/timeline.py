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


def speaker_id_for_label(label: int) -> str:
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

    frame_labels = np.full(n_frames, -1, dtype=np.int64)
    covered = votes.sum(axis=1) > 0
    frame_labels[covered] = np.argmax(votes[covered], axis=1)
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
        if lab < 0:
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
