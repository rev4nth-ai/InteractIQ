"""Language tagging tests (script heuristics — not claimed LID accuracy)."""

from classroom_analytics.constants import LANGUAGE_MISMATCH, UNSUPPORTED_LANGUAGE
from classroom_analytics.language_tags import (
    infer_supported_language_from_script,
    tag_language_for_text,
)


def test_english_latin() -> None:
    assert tag_language_for_text("What is the derivative?", "en") == "en"


def test_english_declared_cjk_transcript_is_mismatch() -> None:
    text = "嗯我今天拿手机录一段"
    assert tag_language_for_text(text, "en") == LANGUAGE_MISMATCH


def test_mandarin_declared_cjk_transcript() -> None:
    text = "嗯我今天拿手机录一段"
    assert tag_language_for_text(text, "zh") == "zh"
    assert infer_supported_language_from_script(text) == "zh"


def test_mixed_english_and_cjk_mismatch() -> None:
    text = "Okay class 我们今天学习 photosynthesis and 细胞"
    assert tag_language_for_text(text, "en") == LANGUAGE_MISMATCH


def test_hindi_unsupported() -> None:
    text = "नमस्ते आप कैसे हैं"
    assert tag_language_for_text(text, "en") == UNSUPPORTED_LANGUAGE
    assert tag_language_for_text(text, None) == UNSUPPORTED_LANGUAGE


def test_telugu_unsupported() -> None:
    text = "నమస్కారం ఎలా ఉన్నారు"
    assert tag_language_for_text(text, "en") == UNSUPPORTED_LANGUAGE
    assert tag_language_for_text(text, None) == UNSUPPORTED_LANGUAGE


def test_empty_transcript() -> None:
    assert tag_language_for_text("", "en") == "en"
    assert tag_language_for_text("   ", "zh") == "zh"
    assert tag_language_for_text("", None) == "en"


def test_incorrect_language_declaration_ja_vs_en() -> None:
    text = "こんにちは皆さん"
    assert tag_language_for_text(text, "en") == LANGUAGE_MISMATCH
    assert tag_language_for_text(text, "ja") == "ja"


def test_auto_latin_defaults_en() -> None:
    assert tag_language_for_text("Hello class please open your books", None) == "en"


def test_auto_cjk_maps_zh() -> None:
    text = "我们今天学习数学"
    assert tag_language_for_text(text, None) == "zh"


def test_language_metadata_preserved_for_mismatch_not_redacted() -> None:
    """Mismatch keeps identity as language_mismatch (ASR layer redacts only unsupported)."""
    assert tag_language_for_text("录一段音频", "en") == LANGUAGE_MISMATCH
    assert tag_language_for_text("录一段音频", "en") != UNSUPPORTED_LANGUAGE
