"""ASR-guided timeline refinements (classroom hybrid diarization practice).

Research (JEDM 2025 classroom diarization; multi-stage noisy classroom studies)
shows missed short student answers dominate error. We do **not** call Whisper /
pyannote / NeMo — only reuse our Cohere word timestamps + ECAPA timeline.
"""

from __future__ import annotations

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.timeline import SpeakerSegment, speaker_totals


def _speaker_covering(t: float, segments: list[SpeakerSegment]) -> str | None:
    for seg in segments:
        if seg.start_s <= t < seg.end_s:
            return seg.speaker_id
        if abs(t - seg.end_s) < 1e-9 and seg.start_s <= t:
            return seg.speaker_id
    return None


def _nearest_speaker(
    t: float,
    segments: list[SpeakerSegment],
    *,
    max_gap_s: float,
) -> str | None:
    best: str | None = None
    best_d = float("inf")
    for seg in segments:
        if seg.start_s <= t <= seg.end_s:
            return seg.speaker_id
        if t < seg.start_s:
            d = seg.start_s - t
        else:
            d = t - seg.end_s
        if d < best_d:
            best_d = d
            best = seg.speaker_id
    if best is not None and best_d <= max_gap_s:
        return best
    return None


def cover_asr_words_on_timeline(
    segments: list[SpeakerSegment],
    words: list[Word],
    *,
    max_gap_s: float = 0.45,
    pad_s: float = 0.06,
    duration_s: float | None = None,
) -> list[SpeakerSegment]:
    """
    Insert short speaker spans for ASR words that currently fall in silence.

    Reduces missed speech in talk-time / DER when VAD+clustering left a hole
    but ASR still produced a word (hybrid VAD idea without a second VAD model).
    """
    if not words:
        return list(segments)
    ordered = sorted(segments, key=lambda s: s.start_s)
    extras: list[SpeakerSegment] = []
    for w in words:
        mid = 0.5 * (w.start_s + w.end_s)
        if _speaker_covering(mid, ordered) is not None:
            continue
        spk = _nearest_speaker(mid, ordered, max_gap_s=max_gap_s)
        if spk is None:
            continue
        a = max(0.0, w.start_s - pad_s)
        b = w.end_s + pad_s
        if duration_s is not None:
            b = min(b, float(duration_s))
        if b - a < 0.08:
            continue
        extras.append(SpeakerSegment(speaker_id=spk, start_s=a, end_s=b))

    if not extras:
        return ordered
    return _merge_speaker_segments(ordered + extras, merge_gap_s=0.2)


def _merge_speaker_segments(
    segments: list[SpeakerSegment],
    *,
    merge_gap_s: float,
) -> list[SpeakerSegment]:
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: (s.start_s, s.end_s, s.speaker_id))
    out: list[SpeakerSegment] = [ordered[0]]
    for seg in ordered[1:]:
        prev = out[-1]
        if (
            seg.speaker_id == prev.speaker_id
            and seg.start_s <= prev.end_s + merge_gap_s
        ):
            out[-1] = SpeakerSegment(
                speaker_id=prev.speaker_id,
                start_s=prev.start_s,
                end_s=max(prev.end_s, seg.end_s),
            )
        else:
            # Overlap with a different speaker: keep both; later majority vote
            # is not applied here — clip the new segment to start at prev.end
            # only when it fully nests; otherwise append.
            if seg.start_s < prev.end_s and seg.speaker_id != prev.speaker_id:
                if seg.end_s <= prev.end_s:
                    continue
                seg = SpeakerSegment(
                    speaker_id=seg.speaker_id,
                    start_s=prev.end_s,
                    end_s=seg.end_s,
                )
                if seg.end_s - seg.start_s < 0.05:
                    continue
            out.append(seg)
    return out


def fill_same_speaker_gaps(
    segments: list[SpeakerSegment],
    *,
    max_gap_s: float = 0.35,
) -> list[SpeakerSegment]:
    """Bridge brief silences between consecutive turns of the same speaker."""
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: s.start_s)
    out: list[SpeakerSegment] = [ordered[0]]
    for seg in ordered[1:]:
        prev = out[-1]
        gap = seg.start_s - prev.end_s
        if seg.speaker_id == prev.speaker_id and 0.0 < gap <= max_gap_s:
            out[-1] = SpeakerSegment(
                speaker_id=prev.speaker_id,
                start_s=prev.start_s,
                end_s=seg.end_s,
            )
        else:
            out.append(seg)
    return out


def absorb_sandwiched_islands(
    segments: list[SpeakerSegment],
    *,
    max_island_s: float = 0.80,
    max_gap_s: float = 0.05,
    words: list[Word] | None = None,
) -> list[SpeakerSegment]:
    """
    Rejoin a short speaker island only when the same speaker is on both sides.

    Overlapping embedding windows can flip about one hop of frames and split a
    single utterance into teacher/student/teacher fragments. A genuine speaker
    change is left alone when the neighboring speakers differ, or when the
    island is longer than one hop.
    """
    if len(segments) < 3:
        return list(segments)
    ordered = sorted(segments, key=lambda s: s.start_s)
    changed = True
    while changed:
        changed = False
        out: list[SpeakerSegment] = [ordered[0]]
        i = 1
        while i < len(ordered):
            island = ordered[i]
            prev = out[-1]
            nxt = ordered[i + 1] if i + 1 < len(ordered) else None
            island_s = island.end_s - island.start_s
            island_has_words = bool(words) and any(
                island.start_s <= 0.5 * (word.start_s + word.end_s) < island.end_s
                for word in words or []
            )
            if (
                nxt is not None
                and island_s <= max_island_s
                and not island_has_words
                and prev.speaker_id == nxt.speaker_id
                and island.speaker_id != prev.speaker_id
                and "OVERLAP" not in {prev.speaker_id, island.speaker_id, nxt.speaker_id}
                and island.start_s - prev.end_s <= max_gap_s
                and nxt.start_s - island.end_s <= max_gap_s
            ):
                out[-1] = SpeakerSegment(
                    speaker_id=prev.speaker_id,
                    start_s=prev.start_s,
                    end_s=nxt.end_s,
                )
                i += 2
                changed = True
                continue
            out.append(island)
            i += 1
        ordered = out
    return ordered


def refine_timeline_with_asr(
    segments: list[SpeakerSegment],
    words: list[Word] | None,
    *,
    duration_s: float | None = None,
) -> list[SpeakerSegment]:
    """Apply classroom-oriented ASR hybrid refinements to an embedding timeline."""
    out = fill_same_speaker_gaps(segments, max_gap_s=0.35)
    out = absorb_sandwiched_islands(out, words=words)
    if words:
        out = cover_asr_words_on_timeline(
            out, words, max_gap_s=0.45, pad_s=0.06, duration_s=duration_s
        )
        out = fill_same_speaker_gaps(out, max_gap_s=0.3)
        out = absorb_sandwiched_islands(out, words=words)
    # Keep totals positive / sane
    _ = speaker_totals(out)
    return out
