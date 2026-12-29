"""Generate a recovery link and report only the redirect host. Prints no tokens."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def summarize(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    redirect = (query.get("redirect_to") or [""])[0]
    redirect_parsed = urlparse(redirect) if redirect else None
    return {
        "host": parsed.netloc,
        "path": parsed.path,
        "redirect_host": redirect_parsed.netloc if redirect_parsed else "",
        "redirect_path": redirect_parsed.path if redirect_parsed else "",
        "type": (query.get("type") or [""])[0],
    }


def main() -> None:
    load_env()
    base = os.environ["SUPABASE_URL"].rstrip("/")
    secret = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    headers = {"apikey": secret, "Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
    public = os.environ.get("INTERACTIQ_PUBLIC_BASE_URL", "https://caribbean-specifies-vast-sentence.trycloudflare.com").rstrip("/")
    for label, redirect in (
        ("default", None),
        ("public", public + "/auth/callback"),
        ("localhost3000", "http://localhost:3000"),
    ):
        body = {"type": "recovery", "email": "interactiq.admin@example.com"}
        if redirect:
            body["redirect_to"] = redirect
        response = httpx.post(f"{base}/auth/v1/admin/generate_link", headers=headers, json=body, timeout=20.0)
        print(label, "status", response.status_code)
        if response.status_code >= 300:
            print(label, "error", response.text[:160])
            continue
        payload = response.json()
        action = payload.get("action_link") or ""
        print(label, "action", summarize(action) if action else "missing")
        props = payload.get("properties") or {}
        if props.get("action_link"):
            print(label, "properties", summarize(props["action_link"]))
        print(label, "redirect_to_field", props.get("redirect_to") or payload.get("redirect_to"))


if __name__ == "__main__":
    main()
