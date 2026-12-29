"""Apply private-bucket storage policies. Prints no secrets."""

from __future__ import annotations

import os
from pathlib import Path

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
    sql = (ROOT / "db" / "migrations" / "003_storage_policies.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["INTERACTIQ_DATABASE_URL"]) as conn:
        conn.execute(sql)
        conn.commit()
        rows = conn.execute(
            "select policyname, permissive, cmd from pg_policies where schemaname = 'storage' order by policyname"
        ).fetchall()
    print("storage_policies", [(row[0], row[1], row[2]) for row in rows])


if __name__ == "__main__":
    main()
