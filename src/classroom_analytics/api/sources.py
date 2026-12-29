"""URL parsing for YouTube and Google Drive. No download happens here."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
DRIVE_HOSTS = {
    "drive.google.com",
    "docs.google.com",
    "www.drive.google.com",
}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
DRIVE_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")


class SourceUrlError(ValueError):
    """Raised when a pasted URL is not a supported YouTube or Drive link."""


def parse_youtube_url(url: str) -> dict[str, str]:
    raw = (url or "").strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in YOUTUBE_HOSTS:
        raise SourceUrlError("Enter a valid YouTube video URL.")
    video_id = ""
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    elif parsed.path.startswith("/watch"):
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
    elif parsed.path.startswith("/embed/") or parsed.path.startswith("/shorts/") or parsed.path.startswith("/live/"):
        video_id = parsed.path.strip("/").split("/")[1] if "/" in parsed.path.strip("/") else ""
    if not YOUTUBE_ID.match(video_id):
        raise SourceUrlError("The YouTube URL does not contain a video id.")
    return {
        "provider": "youtube",
        "video_id": video_id,
        "canonical_url": f"https://www.youtube.com/watch?v={video_id}",
    }


def parse_drive_url(url: str) -> dict[str, str]:
    raw = (url or "").strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in DRIVE_HOSTS:
        raise SourceUrlError("Enter a valid Google Drive file URL.")
    file_id = ""
    query_id = (parse_qs(parsed.query).get("id") or [""])[0]
    parts = [part for part in parsed.path.split("/") if part]
    if query_id:
        file_id = query_id
    elif "d" in parts:
        index = parts.index("d")
        if index + 1 < len(parts):
            file_id = parts[index + 1]
    if not DRIVE_ID.match(file_id):
        raise SourceUrlError("The Google Drive URL does not contain a file id.")
    return {
        "provider": "google_drive",
        "file_id": file_id,
        "canonical_url": f"https://drive.google.com/file/d/{file_id}/view",
    }
