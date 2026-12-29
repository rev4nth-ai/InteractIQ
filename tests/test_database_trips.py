"""The database can be on another continent, so every trip to it counts."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import event, text

from classroom_analytics.api import db

API = Path(db.__file__).parent
WRITING = {"add", "add_all", "commit", "delete", "flush", "merge", "rollback"}


def _blocks(name: str) -> list[tuple[str, int, set[str], str]]:
    """Every ``with name() as x`` block: file, line, methods called on x, and its text."""
    found = []
    for path in API.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.With):
                continue
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", "")) == name:
                    used = {
                        c.func.attr for c in ast.walk(node)
                        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name)
                        and isinstance(item.optional_vars, ast.Name) and c.func.value.id == item.optional_vars.id
                    }
                    found.append((path.name, node.lineno, used, ast.get_source_segment(source, node) or ""))
    return found


def test_reading_sessions_never_write() -> None:
    blocks = _blocks("read_session")
    assert len(blocks) >= 27
    for file, line, used, source in blocks:
        assert not used & WRITING, f"{file}:{line} writes in a session that cannot be undone"
        assert "delete(" not in source and "insert(" not in source and "update(" not in source, f"{file}:{line}"


def test_a_block_that_only_reads_uses_the_short_way() -> None:
    slow = [(file, line) for name in ("open_session", "_SESSION") for file, line, used, source in _blocks(name) if not used & WRITING and "delete(" not in source]
    assert slow == []


@pytest.fixture()
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_DATABASE_URL", raising=False)
    db.init_db()
    return db._ENGINE


def test_reading_starts_no_transaction(engine) -> None:
    ended = []
    event.listen(engine, "commit", lambda _c: ended.append("commit"))
    event.listen(engine, "begin", lambda c: ended.append(c.get_isolation_level()) if c.get_execution_options().get("isolation_level") == "AUTOCOMMIT" else None)
    with db.read_session() as session:
        assert session.execute(text("select 1")).scalar() == 1
        assert session.connection().get_execution_options()["isolation_level"] == "AUTOCOMMIT"
    assert "commit" not in ended


def test_a_connection_is_checked_only_after_a_pause(engine, monkeypatch: pytest.MonkeyPatch) -> None:
    clock, pings = [1000.0], []
    monkeypatch.setattr(db.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(engine.dialect, "do_ping", lambda _connection: pings.append(clock[0]) or True)

    def ask() -> None:
        with db.read_session() as session:
            session.execute(text("select 1"))

    ask()
    clock[0] += 5
    ask()
    assert pings == []
    clock[0] += 60
    ask()
    assert pings == [1065.0]


def test_classrooms_and_members_take_one_trip(engine) -> None:
    from classroom_analytics.api import classrooms

    users = [f"{n}{n}{n}{n}{n}{n}{n}{n}-1111-1111-1111-111111111111" for n in (1, 2)]
    for user in users:
        db.upsert_profile({"user_id": user, "email": f"{user[0]}@example.com", "display_name": "T", "role": "teacher"})
    full = classrooms.create_classroom("With two teachers", owner_user_id=users[0])["classroom_id"]
    classrooms.set_member(full, users[1], "reviewer")
    empty = classrooms.create_classroom("Nobody yet")["classroom_id"]
    trips: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda _c, _cur, statement, *_: trips.append(statement))

    docs = {doc["classroom_id"]: doc for doc in db.list_classroom_docs()}
    assert len(trips) == 1
    assert sorted((m["user_id"][0], m["role"]) for m in docs[full]["members"]) == [("1", "teacher"), ("2", "reviewer")]
    assert docs[empty]["members"] == []

    trips.clear()
    assert classrooms.get_classroom(full)["name"] == "With two teachers"
    assert trips == []  # it is in the server's own file
    with pytest.raises(FileNotFoundError):
        classrooms.get_classroom("missing")


def test_a_dead_connection_is_replaced(engine, monkeypatch: pytest.MonkeyPatch) -> None:
    clock, state = [1000.0], {"dead": True}
    monkeypatch.setattr(db.time, "monotonic", lambda: clock[0])

    def ping(_connection) -> bool:
        if state.pop("dead", False):
            raise engine.dialect.loaded_dbapi.OperationalError("server closed the connection")
        return True

    with db.read_session() as session:
        session.execute(text("select 1"))
    monkeypatch.setattr(engine.dialect, "do_ping", ping)
    clock[0] += 600
    with db.read_session() as session:
        assert session.execute(text("select 1")).scalar() == 1
    assert "dead" not in state
