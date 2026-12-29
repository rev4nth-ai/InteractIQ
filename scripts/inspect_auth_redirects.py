"""Inspect Supabase Auth URL settings. Prints no secrets or tokens."""

from __future__ import annotations

import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    for candidate in (ROOT / ".env", Path("/home/ubuntu/interactiq/api.env")):
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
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
    settings = httpx.get(
        f"{base}/auth/v1/settings",
        headers={"apikey": anon, "Authorization": f"Bearer {anon}"},
        timeout=20.0,
    )
    print("settings_status", settings.status_code)
    if settings.status_code < 300:
        payload = settings.json()
        interesting = {
            key: payload.get(key)
            for key in (
                "external",
                "disable_signup",
                "mailer_autoconfirm",
                "phone_autoconfirm",
                "sms_provider",
            )
            if key in payload
        }
        print("public_settings", interesting)
        print("settings_keys", sorted(payload.keys()))
    # Admin config is not always exposed; try a couple of known endpoints.
    for path in ("/auth/v1/admin/config", "/auth/v1/config"):
        response = httpx.get(
            f"{base}{path}",
            headers={"apikey": secret, "Authorization": f"Bearer {secret}"},
            timeout=20.0,
        )
        print(path, response.status_code)
        if response.status_code < 300:
            payload = response.json()
            for key in ("SITE_URL", "site_url", "URI_ALLOW_LIST", "uri_allow_list", "REDIRECT_URLS"):
                if key in payload:
                    print(key, payload.get(key))
            print("config_keys", sorted(payload.keys())[:40])


if __name__ == "__main__":
    main()
