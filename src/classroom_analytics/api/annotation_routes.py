"""Human annotation of a recording, kept apart from the automated result.

A person listens to short pieces of the class, writes down who speaks and what is said,
and the automated result is then scored against that. Nothing here changes a report.
"""

from __future__ import annotations

import io
import json
import logging
import shutil
import time
from pathlib import Path

import soundfile as sf
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from classroom_analytics.api import accounts_db, sessions, worker
from classroom_analytics.api.access import current_user, session_or_404
from classroom_analytics.api.protection import limit_user
from classroom_analytics.api.report_loader import load_report_result
from classroom_analytics.ground_truth import (
    GroundTruthError,
    draft_from_prediction,
    empty_ground_truth,
    load_ground_truth,
    save_ground_truth,
)

log = logging.getLogger("interactiq.api")
router = APIRouter(prefix="/api/sessions/{session_id}")
MAX_CLIP_S = 60.0
_LISTENED: dict[tuple[str, str], float] = {}


class GroundTruthBody(BaseModel):
    annotation: dict


def _completed(session_id: str, *, edit: bool = False) -> dict:
    doc = session_or_404(session_id, edit=edit)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Wait for the analysis to finish.")
    return doc


def _recording(session_id: str) -> Path:
    path = sessions.session_dir(session_id) / "audio" / "class_16k_mono.wav"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The recording is no longer on this server.")
    return path


@router.get("/ground-truth")
def get_ground_truth(session_id: str, blank: bool = False) -> dict:
    """The saved annotation, or a new draft. ``blank`` starts without the automated turns."""
    doc = _completed(session_id)
    path = sessions.analysis_dir(session_id) / "ground_truth.json"
    if path.is_file() and not blank:
        return {"session_id": session_id, "ground_truth": load_ground_truth(path), "draft": False}
    result = json.loads((sessions.analysis_dir(session_id) / "result.json").read_text(encoding="utf-8"))
    duration = float((result.get("meta") or {}).get("duration_s") or doc.get("duration_s") or 1.0)
    draft = empty_ground_truth(session_id, duration) if blank else draft_from_prediction(result)
    return {"session_id": session_id, "ground_truth": draft, "draft": True}


@router.post("/ground-truth")
def save_session_ground_truth(session_id: str, body: GroundTruthBody) -> dict:
    doc = _completed(session_id)
    folder = sessions.analysis_dir(session_id)
    if not (folder / "result.json").is_file():
        raise HTTPException(status_code=409, detail="Original predictions are missing.")
    payload = dict(body.annotation)
    payload["recording_id"] = session_id
    payload["duration_s"] = payload.get("duration_s") or doc.get("duration_s")
    try:
        saved = save_ground_truth(folder / "ground_truth.json", payload)
    except GroundTruthError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="The annotation is not in the expected format.") from exc
    try:
        from classroom_analytics.api.db import store_ground_truth

        store_ground_truth(session_id, saved)
    except Exception as exc:  # noqa: BLE001
        log.warning("annotation copy was not saved for session %s: %s", session_id, type(exc).__name__)
    accounts_db.record(current_user(), f"annotation_{saved['review_status']}", "session", session_id, doc.get("classroom_id"))
    return {
        "session_id": session_id,
        "ground_truth": saved,
        "evaluation": load_report_result(session_id).get("evaluation"),
        "original_result_unchanged": True,
    }


@router.get("/audio")
def session_audio(session_id: str, start_s: float = Query(ge=0, le=86_400), end_s: float = Query(gt=0, le=86_400)) -> Response:
    """Up to one minute of the class as WAV. It needs a login and is never cached."""
    doc = session_or_404(session_id)
    user = current_user()
    limit_user(user, "listen", 3000)
    path = _recording(session_id)
    if not 0 < end_s - start_s <= MAX_CLIP_S + 0.01:
        raise HTTPException(status_code=422, detail=f"Ask for at most {MAX_CLIP_S:.0f} seconds.")
    with sf.SoundFile(str(path)) as source:
        rate = source.samplerate
        begin = min(int(start_s * rate), source.frames)
        source.seek(begin)
        samples = source.read(min(int(end_s * rate), source.frames) - begin, dtype="int16")
    out = io.BytesIO()
    sf.write(out, samples, rate, format="WAV", subtype="PCM_16")
    key = (str(user.get("user_id")), session_id)
    if time.monotonic() - _LISTENED.get(key, -3600.0) >= 3600:
        _LISTENED[key] = time.monotonic()
        accounts_db.record(user, "listen", "session", session_id, doc.get("classroom_id"))
    return Response(out.getvalue(), media_type="audio/wav")


@router.post("/reanalyse")
def reanalyse(session_id: str) -> dict:
    """Analyse the same recording again as a separate session. The first report stays as it is."""
    doc = _completed(session_id, edit=True)
    recording = _recording(session_id)
    user = current_user()
    limit_user(user, "analyse", 40)
    again = sessions.create_session(
        f"{str(doc.get('title') or 'Untitled class')[:140]} (analysed again)",
        source_type=doc.get("source_type") or "local_file",
        source_platform=doc.get("source_platform"),
        consent_recording=bool(doc.get("consent_recording")),
        classroom_id=doc.get("classroom_id"),
        subject=doc.get("subject"),
        lesson_title=doc.get("lesson_title"),
        topic=doc.get("topic"),
        learning_objectives=doc.get("learning_objectives"),
        key_concepts=doc.get("key_concepts"),
        syllabus_text=doc.get("syllabus_text"),
        owner_user_id=doc.get("owner_user_id") or user.get("user_id"),
    )
    new_id = again["session_id"]
    for source, target in ((recording, "audio/class_16k_mono.wav"), (recording.with_name("teacher_mic_16k_mono.wav"), "uploads/mic.wav")):
        if source.is_file():
            copy = sessions.session_dir(new_id) / target
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, copy)
    annotation = sessions.analysis_dir(session_id) / "ground_truth.json"
    if annotation.is_file():
        save_ground_truth(sessions.analysis_dir(new_id) / "ground_truth.json", {**load_ground_truth(annotation), "recording_id": new_id})
    sessions.update_session(new_id, reanalysis_of=session_id, audio_ready=True, status="uploaded", duration_s=doc.get("duration_s"))
    accounts_db.record(user, "reanalyse", "session", new_id, doc.get("classroom_id"))
    return worker.start_analysis(new_id)
