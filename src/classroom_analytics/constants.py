"""Shared constants for BEA-473 pipeline."""

from __future__ import annotations

SAMPLE_RATE_HZ = 16_000

# Cohere Transcribe 2 supported language codes (assignment / model card).
SUPPORTED_ASR_LANGUAGES: frozenset[str] = frozenset(
    {
        "ar",
        "de",
        "el",
        "en",
        "es",
        "fr",
        "it",
        "ja",
        "ko",
        "nl",
        "pl",
        "pt",
        "vi",
        "zh",
    }
)

ASR_MODEL_IDS: dict[str, str] = {
    "nano": "CohereLabs/cohere-transcribe-2.0-nano",
    "full": "CohereLabs/cohere-transcribe-2.0",
}

UNSUPPORTED_LANGUAGE = "unsupported"
UNSUPPORTED_TEXT = "<unsupported>"
