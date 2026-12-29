"""Words the transcriber skipped, and joining long pieces. The model is replaced by a fake."""

from __future__ import annotations

import numpy as np
import pytest

from classroom_analytics.pipeline import asr
from classroom_analytics.pipeline.asr import Word

SR = 16000


def _words(text: str, start: float, each: float = 0.3) -> list[Word]:
    return [Word(w, start + i * each, start + (i + 1) * each - 0.05, "en") for i, w in enumerate(text.split())]


def test_only_long_silent_stretches_of_speech_are_looked_at_again() -> None:
    words = [*_words("one two three", 0.0), *_words("four five", 5.0)]
    speech = [(0.0, 6.0), (8.0, 11.0), (20.0, 21.0)]
    assert [(round(a, 2), round(b, 2)) for a, b in asr.skipped_speech(speech, words)] == [(1.0, 4.85), (8.0, 11.0)]
    filled = asr.skipped_speech(speech, [*words, *_words("a b c d e f g h", 8.0, 0.4)])
    assert [(round(a, 2), round(b, 2)) for a, b in filled] == [(1.0, 4.85)]


@pytest.mark.parametrize(
    ("first", "second", "kept"),
    [
        ("it is a measure of how much a person earns", "It is a measure of how much a person earns.", True),
        ("it is a measure of how much a person earns", "it is a measure of how much a parson earns", True),
        ("I think I am going to substitute", "What about my other", False),  # invented from noise
        ("yeah yeah yeah yeah yeah", "yeah yeah yeah yeah yeah", False),  # agreement on nothing
        ("", "", False),
    ],
)
def test_two_passes_must_agree(monkeypatch: pytest.MonkeyPatch, first: str, second: str, kept: bool) -> None:
    levels: list[float] = []

    def fake(_processor, _model, clips, **_kwargs):
        levels.append(float(np.sqrt(np.mean(clips[0] ** 2))))
        return [first if len(levels) == 1 else second]

    monkeypatch.setattr(asr, "load_asr", lambda _size: (None, None, "fake"))
    monkeypatch.setattr(asr, "_generate_aligned", fake)
    monkeypatch.setattr(asr, "_words_from_aligned", lambda items, time_offset_s, **_k: (_words(items[0], time_offset_s + 0.5), []))
    quiet = np.full(20 * SR, 0.002, dtype=np.float32)
    found = asr.recover_skipped_speech(quiet, [(5.0, 9.0)], [])
    assert bool(found) is kept
    assert levels[1] == pytest.approx(0.05, rel=0.05)  # the second pass is louder
    if kept:
        assert (found[0].text, round(found[0].start_s, 2)) == ("it", 5.1)


def test_nothing_is_loaded_when_nothing_was_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asr, "load_asr", lambda _size: pytest.fail("the model was loaded"))
    assert asr.recover_skipped_speech(np.zeros(SR), [(0.0, 1.0)], []) == []


def test_pieces_are_joined_in_the_middle_without_losing_or_repeating_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every piece reports one word for each second it hears. Near its edges the text is wrong."""
    clips_seen: list[float] = []

    def fake(_processor, _model, clips, **_kwargs):
        clips_seen.extend(clip.size / SR for clip in clips)
        return [clip.size / SR for clip in clips]

    def words(items, time_offset_s, **_kwargs):
        seconds = int(items[0])
        spoken = [int(time_offset_s) + i for i in range(seconds)]
        edge = {spoken[0], spoken[-1]} - {0, 99}
        return [Word("wrong" if s in edge else f"w{s}", s + 0.2, s + 0.8, "en") for s in spoken], ["text"]

    monkeypatch.setattr(asr, "load_asr", lambda _size: (None, None, "fake"))
    monkeypatch.setattr(asr, "_generate_aligned", fake)
    monkeypatch.setattr(asr, "_words_from_aligned", words)
    result = asr.transcribe_waveform(np.zeros(100 * SR, dtype=np.float32))
    assert max(clips_seen) == 28.0
    assert [w.text for w in result.words] == [f"w{s}" for s in range(100)]
    assert result.full_text.split()[:3] == ["w0", "w1", "w2"]


def test_the_fast_number_format_is_used_only_where_it_is_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics import runtime

    for setting, expected in (("1", True), ("0", False)):
        runtime.has_fast_bfloat16.cache_clear()
        monkeypatch.setenv("INTERACTIQ_BFLOAT16", setting)
        assert runtime.has_fast_bfloat16() is expected
    runtime.has_fast_bfloat16.cache_clear()
