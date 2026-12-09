"""Unsupported language tagging tests."""

from classroom_analytics.constants import UNSUPPORTED_LANGUAGE
from classroom_analytics.language_tags import tag_language_for_text


def test_english_latin() -> None:
    assert tag_language_for_text("What is the derivative?", "en") == "en"


def test_hindi_devanagari_unsupported() -> None:
    text = "नमस्ते आप कैसे हैं"
    assert tag_language_for_text(text, "en") == UNSUPPORTED_LANGUAGE
    assert tag_language_for_text(text, None) == UNSUPPORTED_LANGUAGE


def test_telugu_unsupported() -> None:
    text = "నమస్కారం ఎలా ఉన్నారు"
    assert tag_language_for_text(text, None) == UNSUPPORTED_LANGUAGE


def test_auto_latin_defaults_en() -> None:
    assert tag_language_for_text("Hello class please open your books", None) == "en"
