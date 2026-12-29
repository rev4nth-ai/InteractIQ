"""API settings. Paths stay on the local machine."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load_local_env() -> None:
    """Load a private .env file if present. Existing process env wins."""
    if os.environ.get("INTERACTIQ_LOAD_DOTENV", "1").strip() in {"0", "false", "no"}:
        return
    if "pytest" in __import__("sys").modules:
        return
    for candidate in (ROOT / ".env", Path("/home/ubuntu/interactiq/api.env")):
        if not candidate.is_file():
            continue
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip('"').strip("'")


load_local_env()


def data_dir() -> Path:
    raw = os.environ.get("INTERACTIQ_DATA_DIR")
    path = Path(raw) if raw else ROOT / "data" / "sessions"
    path.mkdir(parents=True, exist_ok=True)
    return path


def asr_model() -> str:
    value = os.environ.get("INTERACTIQ_ASR_MODEL", "nano").strip().lower()
    if value not in {"nano", "full"}:
        return "nano"
    return value


def max_upload_bytes() -> int:
    mb = float(os.environ.get("INTERACTIQ_MAX_UPLOAD_MB", "250"))
    return int(max(1.0, mb) * 1024 * 1024)


def min_duration_s() -> float:
    return float(os.environ.get("INTERACTIQ_MIN_DURATION_S", "0.8"))


def max_duration_s() -> float:
    return float(os.environ.get("INTERACTIQ_MAX_DURATION_S", "5400"))


def public_base_url() -> str | None:
    raw = os.environ.get("INTERACTIQ_PUBLIC_BASE_URL", "").strip().rstrip("/")
    return raw or None


def google_client_id() -> str | None:
    raw = os.environ.get("INTERACTIQ_GOOGLE_CLIENT_ID", "").strip()
    return raw or None


def discard_source_video() -> bool:
    return os.environ.get("INTERACTIQ_DISCARD_SOURCE_VIDEO", "1").strip() not in {"0", "false", "no"}


def max_concurrent_jobs() -> int:
    """Each analysis peaks near 2.2 GB of RAM, so jobs run one at a time by default."""
    try:
        return max(1, int(os.environ.get("INTERACTIQ_MAX_CONCURRENT_JOBS", "1") or 1))
    except ValueError:
        return 1


def video_analysis_enabled() -> bool:
    return os.environ.get("INTERACTIQ_ENABLE_VIDEO", "0").strip() in {"1", "true", "yes"}


def host() -> str:
    return os.environ.get("INTERACTIQ_API_HOST", "127.0.0.1")


def port() -> int:
    return int(os.environ.get("INTERACTIQ_API_PORT", "8000"))


def cors_origins() -> list[str]:
    raw = os.environ.get("INTERACTIQ_CORS_ORIGINS", "").strip()
    defaults = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ]
    extra = [item.strip() for item in raw.split(",") if item.strip()]
    public = public_base_url()
    if public:
        extra.append(public)
    return defaults + extra


def frontend_dist() -> Path:
    raw = os.environ.get("INTERACTIQ_FRONTEND_DIST")
    return Path(raw) if raw else ROOT / "frontend" / "dist"


ALLOWED_SUFFIXES = {
    ".wav",
    ".webm",
    ".ogg",
    ".oga",
    ".mp3",
    ".m4a",
    ".mp4",
    ".m4v",
    ".mov",
    ".mkv",
    ".flac",
}

VIDEO_SUFFIXES = {".webm", ".mp4", ".m4v", ".mov", ".mkv"}

ALLOWED_CONTENT_TYPES = {
    "audio/wav",
    "audio/wave",
    "audio/x-wav",
    "audio/webm",
    "audio/ogg",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/x-m4a",
    "audio/flac",
    "video/webm",
    "video/mp4",
    "video/x-m4v",
    "video/quicktime",
    "video/x-matroska",
    "application/octet-stream",
}
