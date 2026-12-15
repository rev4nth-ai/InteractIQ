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


def test_mixed_english_and_hindi_unsupported() -> None:
    text = "Hello नमस्ते class"
    assert tag_language_for_text(text, "en") == UNSUPPORTED_LANGUAGE


def test_latin_spanish_mismatch_when_declared_en() -> None:
    text = "Hola clase, ¿cómo están ustedes hoy? Gracias por estar aquí."
    assert tag_language_for_text(text, "en") == LANGUAGE_MISMATCH


def test_latin_french_auto_detect() -> None:
    from classroom_analytics.language_tags import detect_latin_non_english

    text = "Bonjour tout le monde, merci beaucoup pour votre attention aujourd'hui."
    assert detect_latin_non_english(text) == "fr"
    assert tag_language_for_text(text, None) == "fr"


def test_english_not_flagged_as_latin_non_en() -> None:
    from classroom_analytics.language_tags import detect_latin_non_english

    text = "Please open your books to chapter three and read the first paragraph."
    assert detect_latin_non_english(text) is None
    assert tag_language_for_text(text, "en") == "en"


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


def test_short_utterance_stays_english() -> None:
    assert tag_language_for_text("Hi", "en") == "en"
    assert tag_language_for_text("Ok", None) == "en"
    assert tag_language_for_text("Yes", "en") == "en"


def test_mixed_language_stretch_tags_preserve_timestamps() -> None:
    from classroom_analytics.language_tags import tag_language_stretches

    words = [
        {"text": "Hello", "start_s": 0.0, "end_s": 0.4},
        {"text": "everyone", "start_s": 0.4, "end_s": 0.9},
        {"text": "नमस्ते", "start_s": 1.2, "end_s": 1.6},
        {"text": "आप", "start_s": 1.6, "end_s": 1.9},
        {"text": "Ready", "start_s": 3.0, "end_s": 3.3},
    ]
    stretches = tag_language_stretches(words, declared_language="en")
    assert stretches[0]["language"] == "en"
    assert stretches[0]["start_s"] == 0.0
    unsupported = [s for s in stretches if s["language"] == UNSUPPORTED_LANGUAGE]
    assert unsupported, stretches
    assert unsupported[0]["start_s"] == 1.2
    assert unsupported[0]["end_s"] == 1.9
    assert any(s["language"] == "en" and s["start_s"] == 3.0 for s in stretches)


def test_teacher_first_union_duration_handles_overlap() -> None:
    from classroom_analytics.pipeline.teacher_first import union_interval_duration

    # 1.5s windows with 0.75 hop → heavy overlap; union must not double-count.
    intervals = [(0.0, 1.5), (0.75, 2.25), (1.5, 3.0)]
    assert union_interval_duration(intervals) == 3.0
