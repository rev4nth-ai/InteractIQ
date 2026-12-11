"""Language tagging for ASR output (no cloud LID).

Rules (CPU-only, script heuristics — not claimed language ID accuracy):
  - Clear unsupported scripts (Hindi/Telugu/…) → ``unsupported`` (redacted upstream).
  - Declared language matches dominant supported script → declared code.
  - Declared language conflicts with dominant supported script → ``language_mismatch``.
  - ``language=None`` (auto): map dominant supported script → code; Latin-heavy → ``en``.
  - Do not mark every non-Latin token unsupported; CJK/JA/KO/AR/EL are supported.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from classroom_analytics.constants import (
    LANGUAGE_MISMATCH,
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

# Dominant script → Cohere-supported language code (reliable script→code map only).
_SCRIPT_TO_SUPPORTED_LANG: dict[str, str] = {
    "LATIN": "en",
    "CJK": "zh",
    "HIRAGANA": "ja",
    "KATAKANA": "ja",
    "HANGUL": "ko",
    "ARABIC": "ar",
    "GREEK": "el",
}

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


def script_counts(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for ch in text:
        s = script_name(ch)
        if s:
            counts[s] += 1
    return counts


def dominant_unsupported_script(text: str) -> str | None:
    """Return unsupported script name if it dominates letters in text."""
    counts = script_counts(text)
    if not counts:
        return None
    top, n = counts.most_common(1)[0]
    letter_total = sum(counts.values())
    if top in _UNSUPPORTED_SCRIPT_NAMES and n / max(letter_total, 1) >= 0.25:
        return top
    return None


def infer_supported_language_from_script(text: str) -> str | None:
    """
    If a supported script clearly dominates, return its language code.

    Returns None when evidence is weak or mixed across different language scripts.
    """
    counts = script_counts(text)
    if not counts:
        return None
    letter_total = sum(counts.values())
    if letter_total <= 0:
        return None

    # Collapse JA kana
    collapsed: Counter[str] = Counter()
    for script, n in counts.items():
        lang = _SCRIPT_TO_SUPPORTED_LANG.get(script)
        if lang:
            collapsed[lang] += n
        elif script in _UNSUPPORTED_SCRIPT_NAMES:
            collapsed[f"unsupported:{script}"] += n
        else:
            collapsed[f"other:{script}"] += n

    # Significant shares among supported langs
    supported_shares = {
        lang: n / letter_total
        for lang, n in collapsed.items()
        if lang in SUPPORTED_ASR_LANGUAGES
    }
    if not supported_shares:
        return None

    # Mixed supported languages both >= 20% → not a reliable single decision
    significant = [lang for lang, share in supported_shares.items() if share >= 0.20]
    if len(significant) >= 2:
        return None

    top_lang = max(supported_shares, key=supported_shares.get)
    if supported_shares[top_lang] >= 0.25:
        return top_lang
    return None


def tag_language_for_text(text: str, declared_language: str | None) -> str:
    """
    Decide language label for a transcript stretch.

    Cohere Transcribe 2 does not return the language it auto-detected, so we use
    script heuristics only (not claimed LID accuracy).
    """
    if not (text or "").strip():
        return declared_language if declared_language in SUPPORTED_ASR_LANGUAGES else "en"

    # 1) True unsupported scripts (Hindi, Telugu, …) — preserve redaction path.
    if dominant_unsupported_script(text):
        return UNSUPPORTED_LANGUAGE

    inferred = infer_supported_language_from_script(text)

    # 2) Declared supported language
    if declared_language in SUPPORTED_ASR_LANGUAGES:
        if inferred is None:
            # Weak / punctuation-only / mixed → keep declaration when no conflict evidence
            # But strong multi-script mix of supported langs → mismatch
            counts = script_counts(text)
            letter_total = sum(counts.values()) or 1
            supported_langs_present = set()
            for script, n in counts.items():
                if n / letter_total < 0.20:
                    continue
                lang = _SCRIPT_TO_SUPPORTED_LANG.get(script)
                if lang:
                    supported_langs_present.add(lang)
            if len(supported_langs_present) >= 2 and declared_language in supported_langs_present:
                # e.g. en declaration with both Latin and CJK significant
                if any(lang != declared_language for lang in supported_langs_present):
                    return LANGUAGE_MISMATCH
            return declared_language
        if inferred == declared_language:
            return declared_language
        # Reliable conflicting script (e.g. declared en, text CJK-dominant)
        return LANGUAGE_MISMATCH

    # 3) Auto / unknown declaration
    if inferred:
        return inferred
    latin = len(_LATIN_RE.findall(text))
    if latin >= 3:
        return "en"
    if text.strip():
        return UNSUPPORTED_LANGUAGE
    return "en"
