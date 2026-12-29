"""Apply one SQL migration in a single transaction. Never prints connection details.

Usage: apply_migration.py <file.sql> <env file>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import psycopg

FORBIDDEN = re.compile(r"\b(drop\s+table|truncate|delete\s+from|drop\s+column|drop\s+schema)\b", re.I)


def main() -> None:
    sql = Path(sys.argv[1]).read_text(encoding="utf-8")
    code = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    if FORBIDDEN.search(code):
        raise SystemExit("Refused: this migration removes data.")
    url = next(
        (line.split("=", 1)[1].strip().strip("\"'") for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
         if line.startswith("INTERACTIQ_DATABASE_URL=")),
        "",
    )
    if not url:
        raise SystemExit("INTERACTIQ_DATABASE_URL is not set in the environment file.")
    tables = re.findall(r"create table if not exists (\w+)", code, re.I)
    try:
        with psycopg.connect(url, connect_timeout=15) as conn:
            before = conn.execute("select count(*) from classroom_sessions").fetchone()[0]
            conn.execute("set local lock_timeout = '10s'")
            conn.execute(sql)
            rows = conn.execute(
                "select relname, relrowsecurity from pg_class join pg_namespace n on n.oid = relnamespace"
                " where nspname = 'public' and relname = any(%s)",
                (tables,),
            ).fetchall()
            unprotected = sorted(set(tables) - {name for name, protected in rows if protected})
            if unprotected:
                raise SystemExit(f"Rolled back: no row level security on {', '.join(unprotected)}.")
            after = conn.execute("select count(*) from classroom_sessions").fetchone()[0]
    except psycopg.Error as exc:
        raise SystemExit(f"Migration failed and was rolled back ({type(exc).__name__}).") from None
    print(f"applied: {len(tables)} tables present, row level security on all; session rows {before} -> {after}")


if __name__ == "__main__":
    main()
