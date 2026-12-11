"""ASR / JSONL language metadata: mismatch kept, unsupported redacted."""

from classroom_analytics.constants import LANGUAGE_MISMATCH, UNSUPPORTED_LANGUAGE, UNSUPPORTED_TEXT
from classroom_analytics.language_tags import tag_language_for_text
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.p1 import _word_row


def test_mismatch_metadata_preserved_not_redacted() -> None:
    text = "录一段"
    lang = tag_language_for_text(text, "en")
    assert lang == LANGUAGE_MISMATCH
    w = Word(text=text, start_s=0.0, end_s=0.2, language=lang)
    assert w.text == text
    assert w.language == LANGUAGE_MISMATCH


def test_unsupported_still_redacted_in_word_record() -> None:
    text = "नमस्ते"
    lang = tag_language_for_text(text, "en")
    assert lang == UNSUPPORTED_LANGUAGE
    display = UNSUPPORTED_TEXT if lang == UNSUPPORTED_LANGUAGE else text
    w = Word(text=display, start_s=0.0, end_s=0.2, language=lang)
    assert w.text == UNSUPPORTED_TEXT
    assert w.language == UNSUPPORTED_LANGUAGE


def test_jsonl_row_preserves_mismatch_language() -> None:
    w = Word(text="学习", start_s=1.0, end_s=1.2, language=LANGUAGE_MISMATCH)
    row = _word_row(0, w)
    assert row["language"] == LANGUAGE_MISMATCH
    assert row["text"] == "学习"
