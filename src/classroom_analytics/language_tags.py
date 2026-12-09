"""Unsupported-language tagging for ASR output (no cloud LID)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from classroom_analytics.constants import (
    SUPPORTED_ASR_LANGUAGES,
    UNSUPPORTED_LANGUAGE,
)

# Scripts that clearly indicate languages outside Cohere Transcribe 2's 14.
_UNSUPPORTED_SCRIPT_NAMES = frozenset(
    {
        "DEVANAGARI",  # Hindi, Marathi, …
        "TELUGU",
        "TAMIL",
        "KANNADA",
        "MALAYALAM",
        "GUJARATI",
        "GURMUKHI",
        "BENGALI",
        "ORIYA",
        "SINHALA",
        "THAI",
        "LAO",
        "MYANMAR",
        "KHMER",
        "TIBETAN",
        "GEORGIAN",
        "ARMENIAN",
        "ETHIOPIC",
        "CYRILLIC",  # not in supported set (no Russian, …)
        "HEBREW",
    }
)

_LATIN_RE = re.compile(r"[A-Za-z]")


def script_name(ch: str) -> str | None:
    if not ch or ch.isspace() or unicodedata.category(ch).startswith("P"):
        return None
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return None
    # e.g. "DEVANAGARI LETTER A" → DEVANAGARI
    for part in name.split():
        if part.isupper() and len(part) > 2 and part.isalpha():
            # Prefer known script tokens
            if part in _UNSUPPORTED_SCRIPT_NAMES or part in {
                "LATIN",
                "CJK",
                "HIRAGANA",
                "KATAKANA",
                "HANGUL",
                "ARABIC",
                "GREEK",
            }:
                return part
    # Fallback: first token
    return name.split()[0] if name else None


def dominant_unsupported_script(text: str) -> str | None:
    """Return unsupported script name if it dominates letters in text."""
    counts: Counter[str] = Counter()
    for ch in text:
        s = script_name(ch)
        if s:
            counts[s] += 1
    if not counts:
        return None
    top, n = counts.most_common(1)[0]
    letter_total = sum(counts.values())
    if top in _UNSUPPORTED_SCRIPT_NAMES and n / max(letter_total, 1) >= 0.25:
        return top
    return None


def tag_language_for_text(text: str, declared_language: str | None) -> str:
    """
    Decide language label for a transcript stretch.

    Cohere Transcribe 2 does not return the language it auto-detected, so we:
    - treat clear unsupported Unicode scripts as ``unsupported``;
    - otherwise use ``declared_language`` if it is in the supported set;
    - if declared is None, default to ``en`` for Latin-heavy text, else
      ``unsupported`` when non-supported scripts dominate.
    """
    bad = dominant_unsupported_script(text)
    if bad:
        return UNSUPPORTED_LANGUAGE

    if declared_language in SUPPORTED_ASR_LANGUAGES:
        return declared_language  # type: ignore[return-value]

    # Auto / unknown: Latin → assume English-medium class default; else unsupported.
    latin = len(_LATIN_RE.findall(text))
    if latin >= 3:
        return "en"
    if text.strip():
        # Non-empty but not clearly Latin or supported script → do not invent fluent text lang
        return UNSUPPORTED_LANGUAGE
    return declared_language or "en"
