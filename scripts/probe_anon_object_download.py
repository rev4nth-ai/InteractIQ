"""Confirm anonymous clients cannot download private InteractIQ objects."""

from __future__ import annotations

import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    load_env()
    base = os.environ["SUPABASE_URL"].rstrip("/")
    anon = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ["SUPABASE_ANON_KEY"]
    headers = {"apikey": anon, "Authorization": f"Bearer {anon}"}
    keys = [
        ("interactiq-reports", "dce6f7bbd34947108330fc13ca450613/report.pdf"),
        ("interactiq-audio", "dce6f7bbd34947108330fc13ca450613"),
    ]
    for bucket, key in keys:
        response = httpx.get(f"{base}/storage/v1/object/{bucket}/{key}", headers=headers, timeout=20.0)
        print(bucket, "download", response.status_code, "bytes", len(response.content))
        listed = httpx.post(
            f"{base}/storage/v1/object/list/{bucket}",
            headers={**headers, "Content-Type": "application/json"},
            json={"prefix": "", "limit": 100},
            timeout=20.0,
        )
        count = len(listed.json()) if listed.status_code < 300 and isinstance(listed.json(), list) else "n/a"
        print(bucket, "list", listed.status_code, "objects", count)


if __name__ == "__main__":
    main()
