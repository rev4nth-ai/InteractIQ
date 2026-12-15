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
_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ']+")

# Lightweight offline Latin LID via function-word hits (CPU, no model download).
# Detects non-English Latin speech when declared language is English / auto.
_EN_FUNCTION = frozenset(
    {
        "the",
        "and",
        "is",
        "are",
        "to",
        "of",
        "a",
        "in",
        "that",
        "it",
        "for",
        "on",
        "with",
        "as",
        "was",
        "be",
        "this",
        "have",
        "from",
        "or",
        "one",
        "had",
        "by",
        "but",
        "not",
        "what",
        "all",
        "were",
        "we",
        "when",
        "your",
        "can",
        "said",
        "there",
        "use",
        "an",
        "each",
        "which",
        "she",
        "do",
        "how",
        "their",
        "if",
        "will",
        "up",
        "other",
        "about",
        "out",
        "many",
        "then",
        "them",
        "these",
        "so",
        "some",
        "her",
        "would",
        "make",
        "like",
        "him",
        "into",
        "time",
        "has",
        "look",
        "two",
        "more",
        "write",
        "go",
        "see",
        "number",
        "no",
        "way",
        "could",
        "people",
        "my",
        "than",
        "first",
        "water",
        "been",
        "call",
        "who",
        "oil",
        "its",
        "now",
        "find",
        "long",
        "down",
        "day",
        "did",
        "get",
        "come",
        "made",
        "may",
        "part",
        "please",
        "class",
        "open",
        "your",
        "books",
    }
)
_NON_EN_LATIN_FUNCTION: dict[str, frozenset[str]] = {
    "es": frozenset(
        {
            "el",
            "la",
            "los",
            "las",
            "de",
            "que",
            "y",
            "en",
            "un",
            "una",
            "es",
            "por",
            "para",
            "con",
            "no",
            "se",
            "del",
            "al",
            "como",
            "más",
            "pero",
            "sus",
            "le",
            "ya",
            "o",
            "fue",
            "este",
            "esta",
            "están",
            "hay",
            "también",
            "cuando",
            "muy",
            "sin",
            "sobre",
            "ser",
            "tiene",
            "desde",
            "está",
            "porque",
            "qué",
            "todos",
            "nos",
            "mi",
            "si",
            "yo",
            "él",
            "ella",
            "nosotros",
            "ustedes",
            "hola",
            "gracias",
            "buenos",
            "días",
        }
    ),
    "fr": frozenset(
        {
            "le",
            "la",
            "les",
            "de",
            "des",
            "un",
            "une",
            "et",
            "est",
            "en",
            "que",
            "dans",
            "du",
            "qui",
            "pour",
            "pas",
            "sur",
            "ce",
            "il",
            "ne",
            "avec",
            "sont",
            "ou",
            "mais",
            "nous",
            "vous",
            "elle",
            "ils",
            "être",
            "avoir",
            "fait",
            "plus",
            "par",
            "au",
            "aux",
            "cette",
            "comme",
            "tout",
            "aussi",
            "merci",
            "bonjour",
            "aujourd",
            "très",
            "oui",
            "non",
        }
    ),
    "de": frozenset(
        {
            "der",
            "die",
            "das",
            "und",
            "ist",
            "in",
            "den",
            "von",
            "zu",
            "mit",
            "sich",
            "auf",
            "für",
            "nicht",
            "ein",
            "eine",
            "als",
            "auch",
            "es",
            "an",
            "werden",
            "aus",
            "er",
            "hat",
            "dass",
            "sie",
            "nach",
            "wird",
            "bei",
            "einer",
            "um",
            "am",
            "im",
            "wie",
            "noch",
            "oder",
            "aber",
            "vor",
            "zur",
            "bis",
            "mehr",
            "durch",
            "man",
            "sein",
            "wir",
            "ich",
            "bitte",
            "danke",
            "hallo",
            "guten",
            "tag",
        }
    ),
    "pt": frozenset(
        {
            "o",
            "a",
            "os",
            "as",
            "de",
            "que",
            "e",
            "do",
            "da",
            "em",
            "um",
            "para",
            "é",
            "com",
            "não",
            "uma",
            "os",
            "no",
            "na",
            "por",
            "mais",
            "as",
            "dos",
            "como",
            "mas",
            "foi",
            "ao",
            "ele",
            "das",
            "tem",
            "à",
            "seu",
            "sua",
            "ou",
            "ser",
            "quando",
            "muito",
            "há",
            "nos",
            "já",
            "está",
            "eu",
            "também",
            "só",
            "pelo",
            "pela",
            "até",
            "isso",
            "ela",
            "entre",
            "era",
            "depois",
            "sem",
            "mesmo",
            "aos",
            "ter",
            "seus",
            "suas",
            "olá",
            "obrigado",
            "obrigada",
            "bom",
            "dia",
        }
    ),
    "it": frozenset(
        {
            "il",
            "lo",
            "la",
            "i",
            "gli",
            "le",
            "di",
            "e",
            "che",
            "un",
            "una",
            "per",
            "in",
            "è",
            "con",
            "sono",
            "non",
            "del",
            "della",
            "dei",
            "delle",
            "come",
            "ma",
            "più",
            "questo",
            "questa",
            "anche",
            "dai",
            "dal",
            "alla",
            "alle",
            "nel",
            "nella",
            "si",
            "ha",
            "ho",
            "ci",
            "mi",
            "ti",
            "noi",
            "voi",
            "loro",
            "ciao",
            "grazie",
            "buongiorno",
            "perché",
            "quando",
            "dove",
            "cosa",
        }
    ),
}


def latin_tokens(text: str) -> list[str]:
    return [m.group(0).lower() for m in _WORD_RE.finditer(text or "")]


def detect_latin_non_english(text: str) -> str | None:
    """
    Return a Latin non-English language code, or ``unsupported`` when evidence
    is strong but language is outside Cohere's 14, else None.

    Only Spanish/French/German/Portuguese/Italian are mapped among Cohere
    Latin languages we care about for classroom mismatch; others → unsupported.
    """
    toks = latin_tokens(text)
    if len(toks) < 4:
        return None
    en_hits = sum(1 for t in toks if t in _EN_FUNCTION)
    scores: dict[str, int] = {}
    for lang, vocab in _NON_EN_LATIN_FUNCTION.items():
        scores[lang] = sum(1 for t in toks if t in vocab)
    best_lang = max(scores, key=scores.get)
    best = scores[best_lang]
    if best < 3:
        return None
    # Require non-English function words to dominate English ones.
    if best >= en_hits + 2 and best / max(len(toks), 1) >= 0.18:
        # es/fr/de/pt/it are in Cohere supported set for ASR; still mark
        # language_mismatch when pipeline declared English.
        return best_lang
    if best >= 5 and en_hits <= 1:
        return best_lang
    return None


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
    """Return unsupported script name if it clearly appears in text.

    Uses share >= 25% **or** absolute count >= 3 unsupported letters so
    short code-switches (e.g. Latin + Hindi) are still marked unsupported.
    """
    counts = script_counts(text)
    if not counts:
        return None
    letter_total = sum(counts.values())
    unsupported_hits = [
        (script, n)
        for script, n in counts.items()
        if script in _UNSUPPORTED_SCRIPT_NAMES
    ]
    if not unsupported_hits:
        return None
    top, n = max(unsupported_hits, key=lambda t: t[1])
    if n >= 3 or n / max(letter_total, 1) >= 0.25:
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


def _is_short_latin_utterance(text: str, *, max_letters: int = 12) -> bool:
    """Very short Latin tokens — avoid false unsupported under weak evidence."""
    letters = _LATIN_RE.findall(text or "")
    return 1 <= len(letters) <= max_letters and not dominant_unsupported_script(text or "")


def tag_language_for_text(text: str, declared_language: str | None) -> str:
    """
    Decide language label for a transcript stretch.

    Cohere Transcribe 2 does not return the language it auto-detected, so we use
    script heuristics only (not claimed LID accuracy). Offline / CPU-only.
    """
    if not (text or "").strip():
        return declared_language if declared_language in SUPPORTED_ASR_LANGUAGES else "en"

    # Short Latin utterances stay declared/en — do not mark unsupported.
    if _is_short_latin_utterance(text) and not dominant_unsupported_script(text):
        if declared_language in SUPPORTED_ASR_LANGUAGES:
            return declared_language
        return "en"

    # 1) True unsupported scripts (Hindi, Telugu, …) — preserve redaction path.
    if dominant_unsupported_script(text):
        return UNSUPPORTED_LANGUAGE

    inferred = infer_supported_language_from_script(text)
    latin_lid = detect_latin_non_english(text)

    # 2) Declared supported language
    if declared_language in SUPPORTED_ASR_LANGUAGES:
        if latin_lid and latin_lid != declared_language:
            # Latin non-English while pipeline asked for another code (usually en).
            if latin_lid in SUPPORTED_ASR_LANGUAGES:
                return LANGUAGE_MISMATCH
            return UNSUPPORTED_LANGUAGE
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
    # Latin-script inference maps to "en" by default — prefer function-word LID.
    if latin_lid:
        return latin_lid if latin_lid in SUPPORTED_ASR_LANGUAGES else UNSUPPORTED_LANGUAGE
    if inferred and inferred != "en":
        return inferred
    if inferred == "en" and not latin_lid:
        return "en"
    if inferred:
        return inferred
    latin = len(_LATIN_RE.findall(text))
    if latin >= 3:
        return "en"
    if text.strip():
        return UNSUPPORTED_LANGUAGE
    return "en"


def tag_language_stretches(
    words: list[dict],
    *,
    declared_language: str | None = "en",
    gap_s: float = 0.45,
) -> list[dict]:
    """
    Group consecutive same-language words into stretches; preserve timestamps.

    Each input word dict needs ``text``, ``start_s``, ``end_s``; optional ``language``.
    Unsupported stretches keep start/end so callers can redact without shifting time.
    """
    if not words:
        return []
    tagged: list[dict] = []
    for w in words:
        text = str(w.get("text") or "")
        lang = tag_language_for_text(text, declared_language)
        tagged.append(
            {
                "text": text,
                "start_s": float(w["start_s"]),
                "end_s": float(w["end_s"]),
                "language": lang,
            }
        )

    stretches: list[dict] = []
    cur = dict(tagged[0])
    cur["words"] = 1
    for w in tagged[1:]:
        gap = float(w["start_s"]) - float(cur["end_s"])
        if w["language"] == cur["language"] and gap <= gap_s:
            cur["text"] = f"{cur['text']} {w['text']}".strip()
            cur["end_s"] = float(w["end_s"])
            cur["words"] += 1
        else:
            stretches.append(cur)
            cur = dict(w)
            cur["words"] = 1
    stretches.append(cur)
    return stretches
