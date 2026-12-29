"""List storage policies without printing secrets."""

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
    with psycopg.connect(os.environ["INTERACTIQ_DATABASE_URL"]) as conn:
        rows = conn.execute(
            """
            select policyname, cmd, roles::text, qual, with_check
            from pg_policies
            where schemaname = 'storage'
            order by policyname
            """
        ).fetchall()
        print("storage_policy_count", len(rows))
        for row in rows:
            print(row[0], row[1], row[2])
        objects = conn.execute("select bucket_id, count(*) from storage.objects group by bucket_id order by bucket_id").fetchall()
        print("object_counts", {row[0]: int(row[1]) for row in objects})


if __name__ == "__main__":
    main()
