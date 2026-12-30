"""Compare what was said with the lesson plan by meaning, with the local embedding model.

"How do you hash a person?" belongs to a lesson on cryptographic identity although it names
neither. Passages of the class and the lines of the plan become vectors on this server, and
close ones are linked. It runs after the audio analysis, because both do not fit in memory
together. Without the model the report uses words only.

Passages are cut from the words by time, not by speaker, so a voice correction does not
make them stale. The vectors are stored next to the report, never sent anywhere.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from classroom_analytics.api import llm, sessions
from classroom_analytics.files import swap_in
from classroom_analytics.pipeline.word_assign import SENTENCE_END

log = logging.getLogger("interactiq.api")

FILE = "lesson_meaning.json"
VECTORS = "lesson_vectors.npz"
PASSAGE_WORDS = 60
PASSAGE_MAX_WORDS = 110
LONG_PAUSE_S = 6.0
# Measured for qwen3-embedding:0.6b on 289 passages of six public classes. At 0.46, 31% of the
# passages came close to the plan of their own class and 1.5% to that of another one; at
# 0.40, 49% and 4%. Nobody has labelled the passages, so this shows separation, not accuracy.
ON_TOPIC = 0.46
RELATED = 0.40
KEPT_PASSAGES = 3
_LOCK = threading.Lock()
_RUNNING: set[str] = set()


def passages_of(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pieces of about 60 to 110 words that end with a sentence where possible."""
    out: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def close() -> None:
        if current:
            text = " ".join(str(w.get("text") or "").strip() for w in current).strip()
            out.append({"start_s": float(current[0].get("start_s") or 0), "end_s": float(current[-1].get("end_s") or 0), "text": text})
            current.clear()

    for word in words:
        if current and float(word.get("start_s") or 0) - float(current[-1].get("end_s") or 0) > LONG_PAUSE_S:
            close()
        current.append(word)
        ends = SENTENCE_END.search(str(word.get("text") or "").strip())
        if len(current) >= PASSAGE_MAX_WORDS or (ends and len(current) >= PASSAGE_WORDS):
            close()
    close()
    return out


def plan_lines(plan: dict[str, Any]) -> list[tuple[str, str]]:
    """The lines of the plan that carry meaning, as (kind, text)."""
    lines = [("topic", str(plan.get(key) or "").strip()) for key in ("topic", "lesson_title")]
    lines += [("objective", str(item).strip()) for item in plan.get("learning_objectives") or []]
    lines += [("concept", str(item).strip()) for item in plan.get("key_concepts") or []]
    seen: set[str] = set()
    return [(kind, text) for kind, text in lines if text and not (text.lower() in seen or seen.add(text.lower()))]


def _key(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def plan_key(plan: dict[str, Any]) -> str:
    return _key([plan_lines(plan), llm.embed_model_name(), ON_TOPIC, RELATED])


def stored_meaning(session_id: str, plan: dict[str, Any]) -> dict[str, Any] | None:
    """What was found for exactly this plan, or None."""
    path = sessions.analysis_dir(session_id) / FILE
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        return found if found.get("plan") == plan_key(plan) else None
    except (OSError, ValueError, llm.LlmError):
        return None


def compare(passages: list[dict[str, Any]], vectors: np.ndarray, lines: list[tuple[str, str]], wanted: np.ndarray) -> dict[str, Any]:
    """Link every passage with the lines of the plan it comes close to."""
    close = vectors @ wanted.T
    rows = []
    for passage, scores in zip(passages, close):
        best = int(np.argmax(scores))
        top = float(scores[best])
        rows.append(
            {
                "start_s": passage["start_s"],
                "end_s": passage["end_s"],
                "level": "on_topic" if top >= ON_TOPIC else "related" if top >= RELATED else "apart",
                "score": round(top, 3),
                "closest": lines[best][1],
                "concepts": [text.lower() for (kind, text), score in zip(lines, scores) if kind == "concept" and score >= ON_TOPIC],
            }
        )
    objectives = {}
    for column, (kind, text) in enumerate(lines):
        if kind != "objective":
            continue
        ranked = [int(i) for i in np.argsort(-close[:, column])[:KEPT_PASSAGES] if close[i, column] >= ON_TOPIC]
        objectives[text.lower()] = {
            "passages": [
                {"start_s": passages[i]["start_s"], "text": " ".join(passages[i]["text"].split()[:30]), "score": round(float(close[i, column]), 3)} for i in ranked
            ]
        }
    return {"passages": rows, "objectives": objectives}


def work_out(session_id: str, plan: dict[str, Any], words: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute and store the comparison. The vectors of the class are kept for the next change of the plan."""
    folder = sessions.analysis_dir(session_id)
    passages, lines = passages_of(words), plan_lines(plan)
    if not passages or not lines:
        return {}
    said = _key([llm.embed_model_name(), [p["text"] for p in passages]])
    vectors = _load_vectors(folder / VECTORS, said)
    if vectors is None:
        vectors = llm.embed([p["text"] for p in passages])
        _save(folder / VECTORS, lambda path: np.savez_compressed(path, key=np.asarray(said), vectors=vectors))
    wanted = llm.embed([text for _, text in lines], query=True, task="Find the parts of a class that are about this topic")
    found = {"plan": plan_key(plan), "model": llm.embed_model_name(), **compare(passages, vectors, lines, wanted)}
    _save(folder / FILE, lambda path: path.write_text(json.dumps(found), encoding="utf-8"))
    return found


def _load_vectors(path: Path, key: str) -> np.ndarray | None:
    try:
        with np.load(path) as stored:
            return stored["vectors"] if str(stored["key"]) == key else None
    except (OSError, ValueError, KeyError):
        return None


def _save(path: Path, write: Any) -> None:
    unfinished = path.with_name(f"{path.stem}.{uuid.uuid4().hex}{path.suffix}")
    try:
        write(unfinished)
        swap_in(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)


def is_running(session_id: str) -> bool:
    with _LOCK:
        return session_id in _RUNNING


def start(session_id: str) -> bool:
    """Compare by meaning in the background, if there is a plan and a local embedding model."""
    from classroom_analytics.api.worker import lesson_plan
    from classroom_analytics.pipeline.lesson_analytics import is_configured

    try:
        if not llm.embed_model_name() or not is_configured(lesson_plan(sessions.read_session(session_id))):
            return False
    except llm.LlmError:
        return False
    with _LOCK:
        if session_id in _RUNNING:
            return True
        _RUNNING.add(session_id)
    threading.Thread(target=_run, args=(session_id,), daemon=True, name=f"interactiq-meaning-{session_id[:8]}").start()
    return True


def _run(session_id: str) -> None:
    from classroom_analytics.api import review_store
    from classroom_analytics.api.insights import ai_slot
    from classroom_analytics.api.worker import lesson_plan, rebuild_report

    try:
        for _ in range(3):  # the plan can be changed while an older version is compared
            with ai_slot():
                plan = lesson_plan(sessions.read_session(session_id))
                if stored_meaning(session_id, plan) is None:
                    work_out(session_id, plan, list(review_store.load_automated(session_id).get("words") or []))
            if plan_key(plan) == plan_key(lesson_plan(sessions.read_session(session_id))):
                break
        rebuild_report(session_id)
    except llm.LlmError as exc:
        log.info("session %s keeps the comparison by words: %s", session_id, exc)
    except FileNotFoundError:
        log.info("session %s was deleted before its comparison", session_id)
    except Exception:  # noqa: BLE001 - the report by words is already there
        log.exception("comparison by meaning failed for session %s", session_id)
    finally:
        with _LOCK:
            _RUNNING.discard(session_id)
