"""Probe anonymous and authenticated REST/storage access. Prints no secrets or tokens."""

from __future__ import annotations

import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    path = ROOT / ".env"
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    load_env()
    base = os.environ["SUPABASE_URL"].rstrip("/")
    anon = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
    secret = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    tables = [
        "profiles",
        "classrooms",
        "classroom_sessions",
        "recording_metadata",
        "speaker_profiles",
        "transcript_segments",
        "generated_reports",
        "speaker_corrections",
    ]
    headers = {"apikey": anon, "Authorization": f"Bearer {anon}"}
    print("anon_rest")
    for table in tables:
        response = httpx.get(f"{base}/rest/v1/{table}?select=*&limit=1", headers=headers, timeout=20.0)
        print(table, response.status_code, "rows", len(response.json()) if response.headers.get("content-type", "").startswith("application/json") and response.status_code < 300 else "n/a")
    print("anon_storage")
    for bucket in ("interactiq-audio", "interactiq-video", "interactiq-reports"):
        listed = httpx.post(
            f"{base}/storage/v1/object/list/{bucket}",
            headers={**headers, "Content-Type": "application/json"},
            json={"prefix": "", "limit": 100},
            timeout=20.0,
        )
        count = len(listed.json()) if listed.status_code < 300 and isinstance(listed.json(), list) else "n/a"
        print(bucket, "list", listed.status_code, "objects", count)
        secret_headers = {"apikey": secret, "Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
        service_listed = httpx.post(
            f"{base}/storage/v1/object/list/{bucket}",
            headers=secret_headers,
            json={"prefix": "", "limit": 100},
            timeout=20.0,
        )
        service_count = len(service_listed.json()) if service_listed.status_code < 300 and isinstance(service_listed.json(), list) else "n/a"
        print(bucket, "service_list", service_listed.status_code, "objects", service_count)
    buckets = httpx.get(
        f"{base}/storage/v1/bucket",
        headers={"apikey": secret, "Authorization": f"Bearer {secret}"},
        timeout=20.0,
    )
    print("service_buckets_status", buckets.status_code)
    if buckets.status_code < 300:
        for item in buckets.json():
            if item.get("name") in {"interactiq-audio", "interactiq-video", "interactiq-reports"}:
                print(item.get("name"), "public", item.get("public"))


if __name__ == "__main__":
    main()
