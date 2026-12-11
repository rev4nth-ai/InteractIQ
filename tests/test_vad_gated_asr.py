"""Unit tests for experimental VAD-gated ASR helpers (no model download)."""

from __future__ import annotations

import numpy as np
import pytest

from classroom_analytics.constants import SAMPLE_RATE_HZ, UNSUPPORTED_LANGUAGE, UNSUPPORTED_TEXT
from classroom_analytics.pipeline.asr import (
    AsrResult,
    Word,
    dedupe_boundary_words,
    extract_segment_waveform,
    offset_words_to_timeline,
    pad_speech_intervals,
    transcribe_segments,
)


def test_pad_merges_close_segments_and_clamps() -> None:
    intervals = pad_speech_intervals(
        [(0.5, 1.0), (1.2, 1.8), (5.0, 5.5)],
        pad_s=0.2,
        duration_s=6.0,
        min_segment_s=0.2,
    )
    # 0.5-1.0 and 1.2-1.8 merge after ±0.2 pad
    assert len(intervals) == 2
    assert intervals[0] == pytest.approx((0.3, 2.0))
    assert intervals[1] == pytest.approx((4.8, 5.7))


def test_pad_drops_empty_and_too_short() -> None:
    intervals = pad_speech_intervals(
        [(1.0, 1.0), (2.0, 2.05)],
        pad_s=0.0,
        duration_s=10.0,
        min_segment_s=0.35,
    )
    assert intervals == []


def test_pad_speech_separated_by_long_silence() -> None:
    intervals = pad_speech_intervals(
        [(1.0, 2.0), (10.0, 11.0)],
        pad_s=0.15,
        duration_s=20.0,
        min_segment_s=0.35,
    )
    assert len(intervals) == 2
    assert intervals[0][1] < intervals[1][0]


def test_extract_and_offset_restore_timeline() -> None:
    sr = SAMPLE_RATE_HZ
    wav = np.arange(sr * 5, dtype=np.float32) / float(sr)  # 5s ramp
    slice_wav, actual_start = extract_segment_waveform(wav, sr, 1.5, 2.5)
    assert actual_start == pytest.approx(1.5)
    assert slice_wav.shape[0] == sr  # 1s
    local = [Word("hi", 0.1, 0.3, "en"), Word("there", 0.4, 0.7, "en")]
    restored = offset_words_to_timeline(local, actual_start)
    assert restored[0].start_s == pytest.approx(1.6)
    assert restored[0].end_s == pytest.approx(1.8)
    assert restored[1].start_s == pytest.approx(1.9)


def test_dedupe_boundary_words() -> None:
    words = [
        Word("Hello", 1.00, 1.20, "en"),
        Word("hello", 1.08, 1.40, "en"),  # boundary dup, longer span
        Word("world", 1.50, 1.70, "en"),
        Word("world", 5.00, 5.20, "en"),  # far apart — keep
    ]
    out = dedupe_boundary_words(words, time_tol_s=0.15)
    assert [w.text.lower() for w in out] == ["hello", "world", "world"]
    assert out[0].end_s == pytest.approx(1.40)  # kept longer span


def test_transcribe_segments_empty_vad(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"n": 0}

    def _boom(*_a, **_k):  # pragma: no cover
        called["n"] += 1
        raise AssertionError("ASR must not run on empty VAD")

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", _boom
    )
    wav = np.zeros(SAMPLE_RATE_HZ, dtype=np.float32)
    out = transcribe_segments(wav, SAMPLE_RATE_HZ, [], pad_s=0.15)
    assert out.words == []
    assert out.full_text == ""
    assert called["n"] == 0


def test_transcribe_segments_multiple_and_short_skip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[float, int]] = []

    def fake_asr(waveform, **kwargs):
        calls.append((float(kwargs.get("language") == "en"), int(waveform.shape[0])))
        # one word local to the slice
        return AsrResult(
            words=[Word("seg", 0.05, 0.20, "en")],
            full_text="seg",
            model_id="fake",
            language_request="en",
        )

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    sr = SAMPLE_RATE_HZ
    wav = np.zeros(sr * 12, dtype=np.float32)
    # short segment (0.1s) should be dropped; two longer ones kept
    out = transcribe_segments(
        wav,
        sr,
        [(1.0, 1.1), (2.0, 3.0), (8.0, 9.0)],
        pad_s=0.0,
        min_segment_s=0.35,
    )
    assert len(calls) == 2
    assert len(out.words) == 2
    assert out.words[0].start_s == pytest.approx(2.05)
    assert out.words[1].start_s == pytest.approx(8.05)
    assert out.words[0].start_s < out.words[1].start_s


def test_transcribe_segments_boundary_dedupe(monkeypatch: pytest.MonkeyPatch) -> None:
    """When padding merges adjacent speech, ASR runs once (no duplicate audio)."""

    calls = {"n": 0}

    def fake_asr(waveform, **kwargs):
        calls["n"] += 1
        return AsrResult(
            words=[Word("edge", 0.0, 0.2, "en")],
            full_text="edge",
            model_id="fake",
            language_request="en",
        )

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    sr = SAMPLE_RATE_HZ
    wav = np.zeros(sr * 5, dtype=np.float32)
    out = transcribe_segments(
        wav,
        sr,
        [(1.0, 1.4), (1.5, 1.9)],
        pad_s=0.2,
        min_segment_s=0.2,
    )
    assert calls["n"] == 1
    assert len(out.words) == 1

    # Non-overlapping far segments → two words; helper dedupe keeps both
    calls["n"] = 0
    out2 = transcribe_segments(
        wav,
        sr,
        [(0.5, 1.0), (3.0, 3.5)],
        pad_s=0.0,
        min_segment_s=0.2,
    )
    assert calls["n"] == 2
    assert len(out2.words) == 2


def test_dedupe_after_manual_concat() -> None:
    """Explicit duplicate-prevention unit for boundary words from two slices."""
    words = offset_words_to_timeline(
        [Word("and", 0.9, 1.0, "en")], offset_s=0.0
    ) + offset_words_to_timeline([Word("and", 0.05, 0.15, "en")], offset_s=0.95)
    out = dedupe_boundary_words(words, time_tol_s=0.15)
    assert len(out) == 1


def test_transcribe_segments_unsupported_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_asr(waveform, **kwargs):
        return AsrResult(
            words=[Word(UNSUPPORTED_TEXT, 0.1, 0.4, UNSUPPORTED_LANGUAGE)],
            full_text=UNSUPPORTED_TEXT,
            model_id="fake",
            language_request="en",
        )

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    sr = SAMPLE_RATE_HZ
    wav = np.zeros(sr * 3, dtype=np.float32)
    out = transcribe_segments(wav, sr, [(0.5, 2.0)], pad_s=0.1)
    assert len(out.words) == 1
    assert out.words[0].language == UNSUPPORTED_LANGUAGE
    assert out.words[0].text == UNSUPPORTED_TEXT
    # padded start 0.4 + local 0.1
    assert out.words[0].start_s == pytest.approx(0.5)


def test_chronological_order_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    seq = {"i": 0}

    def fake_asr(waveform, **kwargs):
        i = seq["i"]
        seq["i"] += 1
        return AsrResult(
            words=[Word(f"w{i}", 0.0, 0.1, "en")],
            full_text=f"w{i}",
            model_id="fake",
            language_request="en",
        )

    monkeypatch.setattr(
        "classroom_analytics.pipeline.asr.transcribe_waveform", fake_asr
    )
    sr = SAMPLE_RATE_HZ
    wav = np.zeros(sr * 20, dtype=np.float32)
    # Input order scrambled; intervals are sorted before ASR
    out = transcribe_segments(
        wav,
        sr,
        [(15.0, 16.0), (1.0, 2.0), (8.0, 9.0)],
        pad_s=0.0,
    )
    starts = [w.start_s for w in out.words]
    assert starts == sorted(starts)
    assert [w.text for w in out.words] == ["w0", "w1", "w2"]
    assert starts[0] == pytest.approx(1.0)
    assert starts[1] == pytest.approx(8.0)
    assert starts[2] == pytest.approx(15.0)
