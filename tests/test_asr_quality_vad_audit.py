"""
Coverage / boundary regression tests for VAD-gated ASR helpers.

These do not claim WER. They lock in padding, merge, quiet/short speech
extraction, and empty-audio behavior used by the quality audit.
"""

from __future__ import annotations

import numpy as np
import pytest

from classroom_analytics.constants import (
    SAMPLE_RATE_HZ,
    UNSUPPORTED_LANGUAGE,
    UNSUPPORTED_TEXT,
)
from classroom_analytics.language_tags import tag_language_for_text
from classroom_analytics.pipeline.asr import (
    AsrResult,
    Word,
    dedupe_boundary_words,
    extract_segment_waveform,
    offset_words_to_timeline,
    pad_speech_intervals,
    transcribe_segments,
)
from classroom_analytics.pipeline.vad import VadSegment, merge_segments


def _tone(dur_s: float, freq: float = 220.0, amp: float = 0.2) -> np.ndarray:
    n = int(dur_s * SAMPLE_RATE_HZ)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE_HZ
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_short_legitimate_speech_kept_with_padding() -> None:
    # 0.30s speech island — below raw min without pad, kept after pad to >= 0.35
    intervals = pad_speech_intervals(
        [(1.0, 1.30)],
        pad_s=0.15,
        duration_s=5.0,
        min_segment_s=0.35,
    )
    assert len(intervals) == 1
    assert intervals[0][1] - intervals[0][0] >= 0.35


def test_quiet_speech_waveform_still_extracted() -> None:
    # Very low amplitude but non-zero — extraction must not drop samples
    wav = _tone(2.0, amp=1e-3)
    slice_wav, start = extract_segment_waveform(wav, SAMPLE_RATE_HZ, 0.5, 1.5)
    assert start == pytest.approx(0.5)
    assert slice_wav.shape[0] == SAMPLE_RATE_HZ
    assert float(np.max(np.abs(slice_wav))) > 0


def test_speech_immediately_after_silence() -> None:
    intervals = pad_speech_intervals(
        [(5.0, 6.0)],
        pad_s=0.15,
        duration_s=10.0,
        min_segment_s=0.35,
    )
    assert len(intervals) == 1
    assert intervals[0][0] == pytest.approx(4.85)
    assert intervals[0][1] == pytest.approx(6.15)
    # Leading silence 0–4.85 is not retained
    assert intervals[0][0] > 4.0


def test_speech_interrupted_by_pause_stays_two_islands() -> None:
    intervals = pad_speech_intervals(
        [(1.0, 2.0), (3.5, 4.5)],
        pad_s=0.1,
        duration_s=8.0,
        min_segment_s=0.35,
    )
    assert len(intervals) == 2
    assert intervals[0][1] < intervals[1][0]


def test_multiple_short_vad_islands_merge_when_pad_overlaps() -> None:
    raw = [(1.0, 1.2), (1.35, 1.55), (1.7, 1.9)]
    intervals = pad_speech_intervals(
        raw, pad_s=0.2, duration_s=5.0, min_segment_s=0.2
    )
    assert len(intervals) == 1
    assert intervals[0][0] == pytest.approx(0.8)
    assert intervals[0][1] == pytest.approx(2.1)


def test_vad_merge_helper_pause_vs_close_gap() -> None:
    close = merge_segments(
        [VadSegment(0.0, 1.0), VadSegment(1.1, 2.0)], merge_gap_s=0.2
    )
    assert len(close) == 1
    paused = merge_segments(
        [VadSegment(0.0, 1.0), VadSegment(1.5, 2.0)], merge_gap_s=0.2
    )
    assert len(paused) == 2


def test_boundary_word_loss_offset_preserves_local_edges() -> None:
    local = [Word("start", 0.0, 0.1, "en"), Word("end", 0.9, 1.0, "en")]
    restored = offset_words_to_timeline(local, offset_s=4.5)
    assert restored[0].start_s == pytest.approx(4.5)
    assert restored[-1].end_s == pytest.approx(5.5)


def test_repeated_words_after_merging_are_deduped() -> None:
    # Simulate two slices that both emit the same edge word after pad merge failure
    words = [
        Word("and", 2.00, 2.10, "en"),
        Word("and", 2.05, 2.18, "en"),
        Word("then", 2.20, 2.40, "en"),
    ]
    out = dedupe_boundary_words(words, time_tol_s=0.15)
    assert [w.text for w in out] == ["and", "then"]


def test_empty_and_near_empty_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def fake_asr(waveform, **kwargs):
        calls["n"] += 1
        return AsrResult(words=[], full_text="", model_id="fake", language_request="en")

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    empty = np.zeros(0, dtype=np.float32)
    out = transcribe_segments(empty, SAMPLE_RATE_HZ, [(0.0, 1.0)], pad_s=0.15)
    assert out.words == []
    assert calls["n"] == 0  # duration_s=0 → no intervals

    near = np.zeros(int(0.05 * SAMPLE_RATE_HZ), dtype=np.float32)
    out2 = transcribe_segments(
        near, SAMPLE_RATE_HZ, [(0.0, 0.05)], pad_s=0.0, min_segment_s=0.35
    )
    assert out2.words == []
    assert calls["n"] == 0


def test_mandarin_forced_en_is_language_mismatch() -> None:
    """CJK + declared en → language_mismatch (not confident en, not unsupported)."""
    from classroom_analytics.constants import LANGUAGE_MISMATCH

    text = "嗯我今天拿手机录一段"
    assert tag_language_for_text(text, "en") == LANGUAGE_MISMATCH
    assert tag_language_for_text(text, "zh") == "zh"


def test_true_unsupported_script_still_redacted() -> None:
    text = "नमस्ते कक्षा"
    assert tag_language_for_text(text, "en") == UNSUPPORTED_LANGUAGE


def test_boundary_clip_risk_when_word_at_slice_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Word at t=0 of a slice must restore to interval start (not dropped)."""

    def fake_asr(waveform, **kwargs):
        return AsrResult(
            words=[Word("Lead", 0.0, 0.12, "en"), Word("in", 0.12, 0.25, "en")],
            full_text="Lead in",
            model_id="fake",
            language_request="en",
        )

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    wav = _tone(3.0)
    out = transcribe_segments(
        wav, SAMPLE_RATE_HZ, [(1.0, 2.0)], pad_s=0.0, min_segment_s=0.35
    )
    assert out.words[0].text == "Lead"
    assert out.words[0].start_s == pytest.approx(1.0)
