"""Apply auth/RLS migration using INTERACTIQ_DATABASE_URL. Prints no secrets."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg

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
    url = os.environ.get("INTERACTIQ_DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("INTERACTIQ_DATABASE_URL is not set.")
    sql = (ROOT / "db" / "migrations" / "002_auth_rls.sql").read_text(encoding="utf-8")
    with psycopg.connect(url) as conn:
        conn.execute(sql)
        conn.commit()
        tables = conn.execute(
            """
            select table_name
            from information_schema.tables
            where table_schema = 'public'
              and table_name in ('profiles', 'classroom_members', 'classrooms', 'classroom_sessions')
            order by table_name
            """
        ).fetchall()
        policies = conn.execute(
            """
            select tablename, count(*)
            from pg_policies
            where schemaname = 'public'
            group by tablename
            order by tablename
            """
        ).fetchall()
        rls = conn.execute(
            """
            select relname, relrowsecurity
            from pg_class
            join pg_namespace on pg_namespace.oid = pg_class.relnamespace
            where nspname = 'public' and relkind = 'r'
            order by relname
            """
        ).fetchall()
        counts = conn.execute(
            """
            select
              (select count(*) from classrooms) as classrooms,
              (select count(*) from classroom_sessions) as sessions,
              (select count(*) from profiles) as profiles
            """
        ).fetchone()
    print("tables", [row[0] for row in tables])
    print("policy_counts", {row[0]: int(row[1]) for row in policies})
    print("rls", {row[0]: bool(row[1]) for row in rls})
    print("row_counts", {"classrooms": counts[0], "sessions": counts[1], "profiles": counts[2]})


if __name__ == "__main__":
    main()
