"""YouTube access checks. InteractIQ does not download YouTube media."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from classroom_analytics.api.sources import SourceUrlError, parse_youtube_url


def inspect_youtube_url(url: str) -> dict[str, Any]:
    parsed = parse_youtube_url(url)
    oembed = (
        "https://www.youtube.com/oembed?format=json&url="
        + urllib.parse.quote(parsed["canonical_url"], safe="")
    )
    request = urllib.request.Request(
        oembed,
        headers={"User-Agent": "InteractIQ/0.1 (classroom analytics; no media download)"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            return _blocked(parsed, "This YouTube video is private, restricted, or not embeddable.")
        if exc.code == 404:
            return _blocked(parsed, "This YouTube video is unavailable.")
        return _blocked(parsed, f"YouTube access check failed with status {exc.code}.")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, SourceUrlError) as exc:
        return _blocked(parsed, f"YouTube access check could not complete: {exc}")

    return {
        **parsed,
        "accessible": True,
        "title": str(payload.get("title") or "YouTube video"),
        "author": str(payload.get("author_name") or ""),
        "download_permitted": False,
        "capture_required": True,
        "message": (
            "InteractIQ does not download YouTube media. If you have permission to analyze "
            "this video, share the YouTube browser tab with audio and capture it explicitly."
        ),
    }


def _blocked(parsed: dict[str, str], message: str) -> dict[str, Any]:
    return {
        **parsed,
        "accessible": False,
        "title": None,
        "author": None,
        "download_permitted": False,
        "capture_required": True,
        "message": message,
    }
