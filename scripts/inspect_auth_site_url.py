"""Look up the configured Auth Site URL. Prints no secrets."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import psycopg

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
    secret = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    mgmt = httpx.get(
        "https://api.supabase.com/v1/projects/cclevjxbvdjdazdwlezm/config/auth",
        headers={"Authorization": f"Bearer {secret}"},
        timeout=20.0,
    )
    print("management_with_project_secret", mgmt.status_code)
    with psycopg.connect(os.environ["INTERACTIQ_DATABASE_URL"]) as conn:
        schemas = conn.execute(
            "select schema_name from information_schema.schemata order by schema_name"
        ).fetchall()
        print("schemas", [row[0] for row in schemas])
        tables = conn.execute(
            """
            select table_schema, table_name
            from information_schema.tables
            where table_schema in ('auth', 'supabase_auth')
            order by table_schema, table_name
            """
        ).fetchall()
        print("auth_tables", [f"{row[0]}.{row[1]}" for row in tables])
        for schema, table in tables:
            cols = conn.execute(
                """
                select column_name
                from information_schema.columns
                where table_schema = %s and table_name = %s
                order by ordinal_position
                """,
                (schema, table),
            ).fetchall()
            names = [row[0] for row in cols]
            if any("url" in name.lower() or "redirect" in name.lower() or "site" in name.lower() for name in names):
                print("candidate", f"{schema}.{table}", names)


if __name__ == "__main__":
    main()
