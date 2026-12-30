"""Background analysis using the existing CLI pipeline. CPU only."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from classroom_analytics.api import llm, review_store, sessions
from classroom_analytics.api.convert import AudioPrepareError, convert_to_pipeline_wav, validate_pipeline_wav
from classroom_analytics.api.settings import (
    VIDEO_SUFFIXES,
    asr_model,
    discard_source_video,
    max_concurrent_jobs,
    video_analysis_enabled,
)

log = logging.getLogger("interactiq.api")

_JOB_LOCK = threading.Lock()
_ACTIVE: set[str] = set()
JOB_SLOTS = threading.BoundedSemaphore(max_concurrent_jobs())


def audio_active() -> bool:
    """True while any recording is being analysed or waiting to be."""
    with _JOB_LOCK:
        return bool(_ACTIVE)


def reconcile_session(session_id: str) -> dict:
    """Recover sessions left in processing after an API restart."""
    doc = sessions.read_session(session_id)
    if doc.get("status") != "processing" or session_id in _ACTIVE:
        return doc
    result_path = sessions.analysis_dir(session_id) / "result.json"
    report_path = sessions.analysis_dir(session_id) / "report.md"
    if result_path.is_file() and report_path.is_file():
        stage, completed = sessions.infer_progress(session_id)
        return sessions.update_session(
            session_id,
            status="completed",
            stage="report_ready",
            completed_stages=completed,
            processing_finished_at=doc.get("processing_finished_at") or sessions.utc_now(),
            error=None,
        )
    return sessions.update_session(
        session_id,
        status="failed",
        stage="failed",
        error="Analysis was interrupted. Retry analysis to continue.",
        processing_finished_at=sessions.utc_now(),
    )


def start_analysis(session_id: str) -> dict:
    doc = sessions.read_session(session_id)
    if doc.get("status") == "processing":
        doc = reconcile_session(session_id)
    if doc.get("status") == "completed":
        return sessions.public_session(doc)
    if not doc.get("audio_ready") and not _original_upload(session_id):
        raise FileNotFoundError("recording")

    with _JOB_LOCK:
        if session_id in _ACTIVE:
            return sessions.public_session(sessions.read_session(session_id))
        _ACTIVE.add(session_id)
    try:
        return _queue_job(session_id, doc)
    except Exception:
        with _JOB_LOCK:
            _ACTIVE.discard(session_id)  # otherwise AI requests would wait for it for ever
        raise


def _queue_job(session_id: str, doc: dict) -> dict:
    sessions.update_session(
        session_id,
        analysis_started=True,
        status="processing",
        stage="preparing_audio",
        error=None,
        processing_started_at=(
            sessions.utc_now()
            if doc.get("status") == "failed"
            else (doc.get("processing_started_at") or sessions.utc_now())
        ),
        asr_model=asr_model(),
        device="cpu",
    )
    thread = threading.Thread(
        target=_run_job,
        args=(session_id,),
        name=f"interactiq-analyze-{session_id[:8]}",
        daemon=True,
    )
    thread.start()
    return sessions.public_session(sessions.read_session(session_id))


def _original_upload(session_id: str) -> Path | None:
    folder = sessions.session_dir(session_id) / "uploads"
    if not folder.is_dir():
        return None
    files = [
        p
        for p in folder.iterdir()
        if p.is_file() and p.name.startswith("recording")
    ]
    return files[0] if files else None


def _mic_upload(session_id: str) -> Path | None:
    folder = sessions.session_dir(session_id) / "uploads"
    if not folder.is_dir():
        return None
    files = [p for p in folder.iterdir() if p.is_file() and p.name.startswith("mic")]
    return files[0] if files else None


def _run_job(session_id: str) -> None:
    try:
        # Extra sessions wait here instead of loading several model sets at once.
        with JOB_SLOTS:
            sessions.update_session(session_id, processing_started_at=sessions.utc_now())
            llm.unload()  # the language model and audio models do not fit in 8 GB together
            _prepare_and_analyze(session_id)
    except Exception as exc:  # noqa: BLE001
        log.exception("analysis failed for session %s", session_id)
        message = str(exc).strip() or "Analysis failed."
        sessions.update_session(
            session_id,
            status="failed",
            stage="failed",
            error=message[:500],
            processing_finished_at=sessions.utc_now(),
        )
    finally:
        with _JOB_LOCK:
            _ACTIVE.discard(session_id)


def _prepare_and_analyze(session_id: str) -> None:
    sessions.mark_stage(session_id, "preparing_audio", completed=["uploading"])
    upload = _original_upload(session_id)
    wav_path = sessions.session_dir(session_id) / "audio" / "class_16k_mono.wav"
    source_video = None
    if upload is None:
        if not wav_path.is_file():
            raise AudioPrepareError("No recording was uploaded for this session.")
        info = validate_pipeline_wav(wav_path)
    else:
        if upload.suffix.lower() in VIDEO_SUFFIXES:
            source_video = upload
        info = convert_to_pipeline_wav(upload, wav_path)
        if (
            discard_source_video()
            and not (video_analysis_enabled() and sessions.read_session(session_id).get("analyse_video"))
            and upload.suffix.lower() in VIDEO_SUFFIXES
        ):
            upload.unlink(missing_ok=True)
            source_video = None
    mic_upload = _mic_upload(session_id)
    mic_wav = None
    mic_problem = None
    if mic_upload is not None:
        mic_wav = sessions.session_dir(session_id) / "audio" / "teacher_mic_16k_mono.wav"
        try:
            convert_to_pipeline_wav(mic_upload, mic_wav)
        except AudioPrepareError as exc:
            mic_wav, mic_problem = None, str(exc)
            log.warning("teacher microphone of session %s was not usable: %s", session_id, exc)
    sessions.update_session(
        session_id,
        audio_ready=True,
        duration_s=info["duration_s"],
        audio_diagnostics=info,
        audio_format=info.get("format"),
        sample_rate_hz=info.get("sample_rate_hz"),
        channels=info.get("channels"),
        stage="detecting_speech",
        completed_stages=["uploading", "preparing_audio"],
    )

    out_dir = sessions.session_dir(session_id) / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "classroom_analytics.cli",
        "analyze",
        str(wav_path),
        "--out-dir",
        str(out_dir),
        "--device",
        "cpu",
        "--asr-model",
        asr_model(),
        "--recording-id",
        session_id,
        "--force-resample",
    ]
    if mic_wav is not None and Path(mic_wav).is_file():
        cmd.extend(["--teacher-mic", str(mic_wav)])
    log.info("starting offline analyze for session %s model=%s", session_id, asr_model())
    # CLI progress uses stderr. A pipe can fill and stall the child, so write
    # pipeline logs to a private file and never echo them to the API console.
    err_path = sessions.session_dir(session_id) / "analyze.log"
    with err_path.open("w", encoding="utf-8") as err_file:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=err_file,
            text=True,
        )
        timeout_s = float(os.environ.get("INTERACTIQ_PROCESS_TIMEOUT_S", "7200") or 7200)
        started = time.monotonic()
        while proc.poll() is None:
            if time.monotonic() - started > timeout_s:
                proc.kill()
                raise RuntimeError("Analysis timed out.")
            stage, completed = sessions.infer_progress(session_id)
            if stage != "report_ready":
                sessions.update_session(
                    session_id,
                    status="processing",
                    stage=stage,
                    completed_stages=completed,
                )
            time.sleep(0.8)

    stderr = ""
    if err_path.is_file():
        stderr = err_path.read_text(encoding="utf-8", errors="replace")[-1500:]
    if proc.returncode != 0:
        raise RuntimeError(_safe_error(stderr) or f"Pipeline exited with code {proc.returncode}.")

    stage, completed = sessions.infer_progress(session_id)
    result_path = sessions.analysis_dir(session_id) / "result.json"
    if not result_path.is_file():
        raise RuntimeError("Analysis finished without a result.json report.")
    raw = json.loads(result_path.read_text(encoding="utf-8"))
    meta = raw.get("meta") or {}
    methods = meta.get("methods") or {}
    diarization_method = methods.get("speaker_count") or methods.get("clustering")
    pipeline_wall = meta.get("pipeline_wall_s")
    reviewed = _after_pipeline(session_id, raw, wav_path, mic_wav, mic_problem)
    # Video has its own failure handling, so it can never cost the class its audio report.
    reviewed["video_analytics"] = _video_section(session_id, reviewed, source_video)
    _store_results(session_id, reviewed)
    _persist_outputs(session_id, wav_path, source_video)
    sessions.update_session(
        session_id,
        status="completed",
        stage="report_ready",
        completed_stages=completed if "generating_report" in completed else completed + ["generating_report"],
        processing_finished_at=sessions.utc_now(),
        processing_duration_s=pipeline_wall,
        diarization_method=diarization_method,
        error=None,
    )
    log.info("analysis completed for session %s", session_id)
    _compare_by_meaning(session_id)


def _compare_by_meaning(session_id: str) -> None:
    """Start the comparison with the lesson plan. The report is finished and stays finished if this fails."""
    from classroom_analytics.api import lesson_meaning

    try:
        lesson_meaning.start(session_id)  # waits until no recording is being analysed
    except Exception:  # noqa: BLE001
        log.exception("comparison by meaning could not start for session %s", session_id)


def _store_results(session_id: str, automated: dict) -> None:
    """Save the automated result, then the copy with any existing corrections applied."""
    review_store.save_automated(session_id, automated)
    reviewed = review_store.load_current(session_id)
    if review_store.read_corrections(session_id):
        reviewed = refresh_intelligence(session_id, reviewed)
    review_store.save_reviewed(session_id, reviewed)


def lesson_plan(doc: dict) -> dict:
    """What the teacher planned for a session."""
    return {
        "subject": doc.get("subject"),
        "lesson_title": doc.get("lesson_title"),
        "topic": doc.get("topic"),
        "learning_objectives": doc.get("learning_objectives") or [],
        "key_concepts": doc.get("key_concepts") or [],
        "syllabus_text": doc.get("syllabus_text"),
    }


def refresh_intelligence(session_id: str, result: dict) -> dict:
    """Rebuild speaker, participation, and lesson sections from the current timeline."""
    from classroom_analytics.api.lesson_meaning import stored_meaning
    from classroom_analytics.pipeline.accounting import talk_account
    from classroom_analytics.pipeline.lesson_analytics import analyze_lesson
    from classroom_analytics.pipeline.participation import build_participation
    from classroom_analytics.pipeline.speaker_intelligence import build_speaker_intelligence

    doc = sessions.read_session(session_id)
    enriched = dict(result)
    enriched["speaker_intelligence"] = build_speaker_intelligence(enriched)
    enriched["participation"] = build_participation(enriched)
    plan = lesson_plan(doc)
    enriched["lesson_analytics"] = analyze_lesson(enriched, plan, meaning=stored_meaning(session_id, plan))
    enriched["accounting"] = talk_account(enriched)
    if enriched.get("metrics"):
        # A reviewer can confirm or reject a reply, so the list of replies decides.
        missing = len(enriched["participation"]["unanswered_teacher_questions"])
        enriched["metrics"] = {**enriched["metrics"], "teacher_questions_unanswered": missing}
    return enriched


def _after_pipeline(session_id: str, raw: dict, wav_path: Path, mic_wav: Path | None, mic_problem: str | None) -> dict:
    """Check the teacher against their microphone, then add the report sections."""
    from classroom_analytics.api.speaker_review import review_result

    try:
        reviewed = review_result(raw, mixed_wav=wav_path, mic_wav=mic_wav, mic_problem=mic_problem)
    except Exception:  # noqa: BLE001 - the automated roles are still a usable report
        log.exception("microphone review failed for session %s", session_id)
        reviewed = dict(raw)
    try:
        return refresh_intelligence(session_id, reviewed)
    except Exception:  # noqa: BLE001 - missing sections are rebuilt when the report is opened
        log.exception("report sections failed for session %s", session_id)
        return reviewed


def _video_section(session_id: str, result: dict, source_video: Path | None) -> dict:
    wanted = video_analysis_enabled() and bool(sessions.read_session(session_id).get("analyse_video"))
    try:
        if not wanted or source_video is None:
            from classroom_analytics.pipeline.video_intel import analyze_video

            return analyze_video(source_video, enabled=wanted)
        return _run_video(source_video, result)
    except Exception:  # noqa: BLE001
        log.exception("video analysis failed for session %s", session_id)
        return {"enabled": True, "status": "failed", "reason": "The video could not be analysed. The audio report is not affected."}
    finally:
        if source_video is not None and discard_source_video():
            source_video.unlink(missing_ok=True)  # keep the anonymous counts, not the footage


def _run_video(path: Path, result: dict) -> dict:
    """Analyse the video in a child process, so a damaged file cannot take the website down."""
    request = {"path": str(path), "audio_duration_s": (result.get("meta") or {}).get("duration_s"), "questions": result.get("questions")}
    command = [sys.executable, "-m", "classroom_analytics.pipeline.video_intel"]
    limit_s = float(os.environ.get("INTERACTIQ_PROCESS_TIMEOUT_S", "7200") or 7200)
    done = subprocess.run(command, input=json.dumps(request), capture_output=True, text=True, timeout=limit_s, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"video process ended with code {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def _persist_outputs(session_id: str, wav_path: Path, source_video: Path | None) -> None:
    """Copy the private files to object storage and the shown report to the database."""
    from classroom_analytics.api.storage import upload_private_file

    try:
        audio_store = upload_private_file("audio", f"{session_id}/class_16k_mono.wav", wav_path, "audio/wav")
        video_store = {"uploaded": False}
        if source_video is not None and source_video.is_file():
            video_store = upload_private_file("video", f"{session_id}/{source_video.name}", source_video, "video/mp4")
        sessions.update_session(
            session_id,
            storage_backend="supabase" if audio_store.get("uploaded") else "local_private",
            audio_object_key=audio_store.get("object_key") if audio_store.get("uploaded") else None,
            video_object_key=video_store.get("object_key") if video_store.get("uploaded") else None,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("private storage sync failed for session %s: %s", session_id, type(exc).__name__)
    save_shown_report(session_id)


def rebuild_report(session_id: str) -> dict:
    """Recalculate the report sections from the stored predictions, corrections, and plan, and save the shown copy."""
    from classroom_analytics.api.report_loader import load_report_result

    with review_store.EDITING:
        result = refresh_intelligence(session_id, load_report_result(session_id))
        review_store.save_reviewed(session_id, result)
    save_shown_report(session_id)
    return result


def save_shown_report(session_id: str) -> None:
    """Keep the stored copies equal to the report on screen, also after a correction."""
    from classroom_analytics.api.db import upsert_session
    from classroom_analytics.api.storage import upload_private_file

    try:
        shown = review_store.load_current(session_id)
        report_json = sessions.analysis_dir(session_id) / review_store.REVIEWED
        if report_json.is_file():
            upload_private_file("reports", f"{session_id}/{review_store.REVIEWED}", report_json, "application/json")
        upsert_session(sessions.read_session(session_id), result=shown)
    except Exception as exc:  # noqa: BLE001
        log.warning("report copy was not saved for session %s: %s", session_id, type(exc).__name__)


def report_markdown(session_id: str) -> str:
    """The text report, built from the report on screen so the two never disagree."""
    from classroom_analytics.api.report_loader import load_report_result
    from classroom_analytics.pipeline.report import render_markdown

    result = load_report_result(session_id)
    lesson = result.get("lesson_analytics") or {}
    planned = lesson.get("has_lesson_context")
    lines = [
        "",
        "## Classroom intelligence addendum",
        "",
        "These sections are automated indicators. They are not proof of learning or verified identity.",
        "",
        f"- Predicted speakers: {len(result.get('speakers') or [])}",
        f"- Lesson relevance: {lesson.get('lesson_relevance_pct') if planned else 'no lesson plan was given'}",
        f"- Off-topic duration (s): {lesson.get('off_topic_s') if planned else 'no lesson plan was given'}",
        f"- Video analysis: {(result.get('video_analytics') or {}).get('status', 'skipped')}",
        "",
    ]
    return render_markdown(result) + "\n".join(lines)


def _safe_error(stderr: str) -> str:
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    # Keep the last pipeline message; never include audio bytes.
    interesting = [
        ln
        for ln in lines
        if "error" in ln.lower() or "failed" in ln.lower() or "validation" in ln.lower()
    ]
    text = interesting[-1] if interesting else (lines[-1] if lines else "")
    return text[:400]
