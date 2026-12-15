"""Complementary speech recovery after Silero VAD (Phase 11).

Quiet far-field / audience turns are often missed by neural VAD.
We recover candidates from:
1. ASR word timestamps that fall outside VAD (ASR heard speech).
2. Conservative energy islands inside silence gaps (relative to speech RMS).

Designed to help interactive classrooms (recording B) without inventing
bumper speakers on clean mono lectures (recording A had 0 ASR-outside words).
"""

from __future__ import annotations

import numpy as np

from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.vad import VadSegment, merge_segments


def _in_any_segment(t: float, segments: list[VadSegment], *, slack_s: float = 0.05) -> bool:
    for s in segments:
        if s.start_s - slack_s <= t < s.end_s + slack_s:
            return True
    return False


def augment_vad_with_asr_words(
    segments: list[VadSegment],
    words: list[Word],
    *,
    pad_s: float = 0.28,
    gap_merge_s: float = 0.45,
    duration_s: float | None = None,
) -> list[VadSegment]:
    """Add short speech intervals covering ASR words that fell in VAD silence.

    Slightly wider pads help catch brief student answers (classroom DER papers
    show short utterances dominate miss/confusion).
    """
    if not words:
        return list(segments)

    extras: list[VadSegment] = []
    for w in words:
        mid = 0.5 * (w.start_s + w.end_s)
        if _in_any_segment(mid, segments, slack_s=0.08):
            continue
        a = max(0.0, w.start_s - pad_s)
        b = w.end_s + pad_s
        if duration_s is not None:
            b = min(b, float(duration_s))
        if b - a >= 0.12:
            extras.append(VadSegment(start_s=a, end_s=b))

    if not extras:
        return list(segments)
    return merge_segments(list(segments) + extras, merge_gap_s=gap_merge_s)


def _speech_rms_ref(waveform: np.ndarray, sample_rate: int, segments: list[VadSegment]) -> float:
    if not segments:
        return float(np.sqrt(np.mean(np.square(waveform.astype(np.float64)))) + 1e-9)
    chunks: list[np.ndarray] = []
    n = waveform.shape[0]
    for s in segments:
        i0 = max(0, int(s.start_s * sample_rate))
        i1 = min(n, int(s.end_s * sample_rate))
        if i1 > i0:
            chunks.append(waveform[i0:i1])
    if not chunks:
        return 1e-3
    cat = np.concatenate(chunks)
    return float(np.sqrt(np.mean(np.square(cat.astype(np.float64)))) + 1e-9)


def recover_quiet_gaps(
    waveform: np.ndarray,
    sample_rate: int,
    segments: list[VadSegment],
    *,
    frame_ms: int = 25,
    min_gap_s: float = 0.35,
    max_gap_s: float = 8.0,
    min_island_s: float = 0.28,
    max_island_s: float = 5.0,
    rms_ratio: float = 0.10,
    abs_rms_floor: float = 0.0020,
    merge_gap_s: float = 0.30,
) -> list[VadSegment]:
    """
    Scan silence gaps for short energy islands relative to existing speech RMS.

    Tuned for classroom short answers (JEDM / noisy-classroom studies: short
    student turns drive miss rate). Still requires absolute + relative RMS floors.
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"expected {SAMPLE_RATE_HZ} Hz")
    if waveform.size == 0:
        return list(segments)

    duration_s = float(waveform.shape[0]) / float(sample_rate)
    ordered = merge_segments(segments, merge_gap_s=0.05)
    ref = _speech_rms_ref(waveform, sample_rate, ordered)
    thr = max(abs_rms_floor, rms_ratio * ref)

    # Build silence gaps
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for s in ordered:
        if s.start_s - cursor >= min_gap_s:
            gaps.append((cursor, s.start_s))
        cursor = max(cursor, s.end_s)
    if duration_s - cursor >= min_gap_s:
        gaps.append((cursor, duration_s))

    frame = max(1, int(sample_rate * frame_ms / 1000.0))
    extras: list[VadSegment] = []

    for g0, g1 in gaps:
        if g1 - g0 > max_gap_s:
            # Only search the first max_gap_s of huge gaps (avoid music beds).
            g1 = g0 + max_gap_s
        i0 = int(g0 * sample_rate)
        i1 = int(g1 * sample_rate)
        if i1 - i0 < frame:
            continue
        x = waveform[i0:i1].astype(np.float64)
        # Frame RMS
        n_frames = (x.size - frame) // frame + 1
        if n_frames <= 0:
            continue
        active = np.zeros(n_frames, dtype=bool)
        for fi in range(n_frames):
            sl = x[fi * frame : fi * frame + frame]
            rms = float(np.sqrt(np.mean(np.square(sl))))
            active[fi] = rms >= thr

        # Collect runs
        fi = 0
        while fi < n_frames:
            if not active[fi]:
                fi += 1
                continue
            fj = fi + 1
            while fj < n_frames and active[fj]:
                fj += 1
            a = g0 + (fi * frame) / sample_rate
            b = g0 + (fj * frame) / sample_rate
            dur = b - a
            if min_island_s <= dur <= max_island_s:
                extras.append(VadSegment(start_s=a, end_s=min(b, duration_s)))
            fi = fj

    if not extras:
        return list(segments)
    return merge_segments(list(segments) + extras, merge_gap_s=merge_gap_s)


def recover_speech_segments(
    waveform: np.ndarray,
    sample_rate: int,
    segments: list[VadSegment],
    words: list[Word] | None = None,
    *,
    duration_s: float | None = None,
) -> tuple[list[VadSegment], dict[str, int]]:
    """Run ASR-word then energy gap recovery. Returns (segments, stats)."""
    dur = duration_s
    if dur is None and waveform.size and sample_rate:
        dur = float(waveform.shape[0]) / float(sample_rate)

    before = len(segments)
    out = list(segments)
    if words:
        out = augment_vad_with_asr_words(out, words, duration_s=dur)
    after_words = len(out)
    out = recover_quiet_gaps(waveform, sample_rate, out)
    stats = {
        "vad_before": before,
        "vad_after_asr_words": after_words,
        "vad_after_energy": len(out),
        "speech_s_before": int(round(1000 * sum(s.duration_s for s in segments))),
        "speech_s_after": int(round(1000 * sum(s.duration_s for s in out))),
    }
    return out, stats
