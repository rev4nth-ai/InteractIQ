"""Server-generated PDF reports from persisted session analytics."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from classroom_analytics.files import swap_in
from classroom_analytics.pipeline.question_kinds import KIND_TEXT
from classroom_analytics.pipeline.turns import text_of, words_by_turn


def build_pdf(path: Path, session: dict[str, Any], result: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    names = {str(p.get("speaker_id")): str(p.get("anonymous_label")) for p in (result.get("speaker_intelligence") or {}).get("profiles") or []}
    doc = SimpleDocTemplate(
        str(unfinished),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"InteractIQ report {session.get('session_id')}",
    )
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("IQHeading", parent=styles["Heading2"], textColor=colors.HexColor("#1f2a44"), spaceAfter=8, spaceBefore=10)
    body = ParagraphStyle("IQBody", parent=styles["BodyText"], leading=14, spaceAfter=4)
    small = ParagraphStyle("IQSmall", parent=styles["BodyText"], fontSize=8, leading=11, spaceAfter=2)
    story: list[Any] = [
        Paragraph("InteractIQ", styles["Title"]),
        Paragraph("Classroom intelligence report", heading),
        Paragraph("An AI Ready School initiative", body),
        Spacer(1, 6),
        Paragraph("Session details", heading),
    ]
    metrics = result.get("metrics") or {}
    meta = result.get("meta") or {}
    lesson = result.get("lesson_analytics") or {}
    speakers = result.get("speaker_intelligence") or {}
    video = result.get("video_analytics") or {}
    questions = list(result.get("questions") or [])
    timeline = list(result.get("timeline") or [])
    rows = [
        ["Session", _clip(session.get("title"))],
        ["Session ID", str(session.get("session_id") or "")],
        ["Classroom", str(session.get("classroom_id") or "—")],
        ["Subject / topic", f"{session.get('subject') or '—'} / {session.get('topic') or '—'}"],
        ["Lesson title", _clip(session.get("lesson_title"))],
        ["Recording duration", _seconds(meta.get("duration_s") or session.get("duration_s"))],
        ["Processing duration", _seconds(session.get("processing_duration_s") or meta.get("pipeline_wall_s"))],
        ["Detected speakers", str(len(result.get("speakers") or speakers.get("profiles") or []))],
        ["Teacher talk", f"{_seconds(metrics.get('teacher_talk_s'))} · {_pct(metrics.get('teacher_talk_pct'))}"],
        ["Student talk", f"{_seconds(metrics.get('student_talk_s'))} · {_pct(metrics.get('student_talk_pct'))}"],
        ["Silence / other", f"{_seconds(metrics.get('silence_s'))} · {_pct(metrics.get('silence_pct'))}"],
        ["Questions", str((metrics.get("questions_teacher") or 0) + (metrics.get("questions_student") or 0))],
        ["Lesson relevance", _pct(lesson.get("lesson_relevance_pct"))],
        ["Concept coverage", _pct(lesson.get("concept_coverage_pct"))],
        ["Off-topic duration", _seconds(lesson.get("off_topic_s"))],
        ["Video analysis", str(video.get("status") or "skipped")],
        ["ASR / diarization", f"{session.get('asr_model') or meta.get('asr_model') or '—'} / {session.get('diarization_method') or 'custom agglomerative'}"],
    ]
    story.append(_table(rows, col_widths=[55 * mm, 120 * mm]))
    story.append(Paragraph("Talk-time distribution", heading))
    story.append(
        _bars(
            [
                ("Teacher", float(metrics.get("teacher_talk_s") or 0)),
                ("Students", float(metrics.get("student_talk_s") or 0)),
                ("Silence / other", float(metrics.get("silence_s") or 0)),
            ]
        )
    )
    story.append(Paragraph("Speaker participation", heading))
    speaker_rows = [["Speaker", "Role", "Talk time", "Turns", "Uncertainty"]]
    profiles = list(speakers.get("profiles") or result.get("speakers") or [])
    if not profiles:
        speaker_rows.append(["—", "—", "—", "—", "No speaker profiles were stored."])
    for profile in profiles:
        speaker_rows.append(
            [
                str(profile.get("anonymous_label") or profile.get("speaker_id") or ""),
                str(profile.get("role") or ""),
                _seconds(profile.get("talk_s") or profile.get("total_speech_s")),
                str(profile.get("turn_count") or "—"),
                "uncertain" if profile.get("uncertain") else "provisional",
            ]
        )
    story.append(_table(speaker_rows, header=True))
    story.append(Paragraph("Speaking-turn timeline", heading))
    turn_rows = [["Start", "End", "Speaker", "Role"]]
    speech_turns = [turn for turn in timeline if turn.get("role") != "silence"]
    if not speech_turns:
        turn_rows.append(["—", "—", "—", "No speaking turns were stored."])
    for turn in speech_turns:
        turn_rows.append(
            [
                _seconds(turn.get("start_s")),
                _seconds(turn.get("end_s")),
                names.get(str(turn.get("speaker_id")), str(turn.get("speaker_id") or "—")),
                str(turn.get("role") or "—"),
            ]
        )
    story.append(_table(turn_rows, header=True))
    story.append(Paragraph("Question distribution", heading))
    story.append(
        _table(
            [
                ["Teacher questions", str(metrics.get("questions_teacher") or 0)],
                ["Student questions", str(metrics.get("questions_student") or 0)],
            ],
            col_widths=[55 * mm, 120 * mm],
        )
    )
    if not questions:
        story.append(Paragraph("No questions were stored.", small))
    for question in questions:
        story.append(
            Paragraph(
                _escape(
                    f"{_seconds(question.get('start_s'))} · {question.get('asker_role') or 'unknown'} · "
                    f"{question.get('question_type') or 'question'}"
                    f"{', ' + KIND_TEXT[question['kind']] if question.get('kind') in KIND_TEXT else ''} · "
                    f"confidence {question.get('confidence') if question.get('confidence') is not None else '—'} · "
                    f"{question.get('text') or ''}"
                ),
                small,
            )
        )
    story.append(Paragraph("Silence distribution", heading))
    silence_turns = [turn for turn in timeline if turn.get("role") == "silence"]
    story.append(
        Paragraph(
            f"Silence turns: {len(silence_turns)}. Total silence / other: {_seconds(metrics.get('silence_s'))} ({_pct(metrics.get('silence_pct'))}).",
            body,
        )
    )
    story.append(Paragraph("Lesson alignment", heading))
    story.append(Paragraph(str(lesson.get("disclaimer") or "Lesson scores are alignment indicators, not proof of learning."), body))
    story.append(
        Paragraph(
            f"On-topic {_seconds(lesson.get('on_topic_s'))}; related {_seconds(lesson.get('related_s'))}; "
            f"off-topic {_seconds(lesson.get('off_topic_s'))}; unclear {_seconds(lesson.get('unclear_s'))}.",
            body,
        )
    )
    covered = lesson.get("covered_concepts") or lesson.get("concepts_covered") or []
    missing = lesson.get("missing_concepts") or lesson.get("concepts_missing") or []
    if covered or missing:
        story.append(Paragraph(f"Covered concepts: {_escape(', '.join(str(item) for item in covered) or 'none')}.", body))
        story.append(Paragraph(f"Missing concepts: {_escape(', '.join(str(item) for item in missing) or 'none')}.", body))
    off_topic = lesson.get("off_topic_segments") or lesson.get("off_topic_examples") or []
    if off_topic:
        story.append(Paragraph("Off-topic discussion", heading))
        for item in off_topic:
            if isinstance(item, dict):
                story.append(Paragraph(_escape(str(item.get("text") or item.get("label") or item)), small))
            else:
                story.append(Paragraph(_escape(str(item)), small))
    story.append(Paragraph("Full transcript", heading))
    words = list(result.get("words") or [])
    if any(ord(c) > 0x24F and c.isalpha() for w in words for c in str(w.get("text") or "")):
        story.append(Paragraph("This PDF can print Latin letters only. Open the report page to read the full transcript.", body))
    transcript_turns = _transcript_turns(timeline, words)
    if not transcript_turns:
        story.append(Paragraph("No transcript words were stored.", body))
    else:
        spoken = sum(1 for turn in transcript_turns for _ in str(turn.get("text") or "").split())
        story.append(
            Paragraph(
                f"This transcript includes every stored spoken word: {spoken} words across {len(transcript_turns)} speaking turns.",
                body,
            )
        )
        for turn in transcript_turns:
            story.append(
                Paragraph(
                    _escape(
                        f"{_seconds(turn.get('start_s'))} · {names.get(str(turn.get('speaker_id')), turn.get('speaker_id') or '—')} · predicted {turn.get('role') or 'unknown'}"
                    ),
                    small,
                )
            )
            story.append(Paragraph(_escape(str(turn.get("text") or "No assigned words in this turn.")), body))
    participation = result.get("participation") or {}
    if participation:
        story.append(Paragraph("Participation measurements", heading))
        story.append(Paragraph(_escape(str(participation.get("disclaimer") or "")), body))
        recon = participation.get("duration_reconciliation") or {}
        if recon:
            story.append(
                Paragraph(
                    _escape(
                        f"Duration check: recording {recon.get('recording_s')}s, accounted {recon.get('accounted_s')}s, "
                        f"delta {recon.get('delta_s')}s, tolerance {recon.get('tolerance_s')}s."
                    ),
                    body,
                )
            )
        for row in participation.get("speakers") or []:
            story.append(
                Paragraph(
                    _escape(
                        f"{names.get(str(row.get('speaker_id')), row.get('speaker_id'))} · {row.get('turn_count')} turns · average {row.get('average_turn_s')}s · "
                        f"short {row.get('short_responses')} · long {row.get('long_responses')}"
                    ),
                    small,
                )
            )
        story.append(
            Paragraph(
                f"Student responses linked to teacher questions: {len(participation.get('student_responses_to_teacher_questions') or [])}. "
                f"Teacher questions without a detected student reply: {len(participation.get('unanswered_teacher_questions') or [])}. "
                f"Uncertain or overlapping words: {participation.get('uncertain_word_count') or 0}.",
                body,
            )
        )
    short_speakers = [
        profile
        for profile in (speakers.get("profiles") or result.get("speakers") or [])
        if float(profile.get("talk_s") or profile.get("total_speech_s") or 0) < 5.0
    ]
    if short_speakers:
        story.append(
            Paragraph(
                "Review warning: at least one predicted speaker has less than 5 seconds of attributed speech. The speaker count may be unreliable.",
                body,
            )
        )
    story.append(Paragraph("Video analysis", heading))
    if video.get("status") == "completed":
        people, raises = video.get("visible_people") or {}, video.get("hand_raises") or {}
        if people:
            story.append(Paragraph(_escape(f"In view: usually {people.get('typical')}, at most {people.get('most')}. {people.get('note')}"), body))
        if raises.get("status") == "completed":
            story.append(Paragraph(_escape(f"Possible hand raises: {raises.get('event_count')}, of which {raises.get('near_a_question')} came during or just after a teacher question. {raises.get('note')}"), body))
        story.append(Paragraph(_escape(str(video.get("disclaimer") or "")), body))
    else:
        story.append(Paragraph(_escape(str(video.get("reason") or "Video analysis was skipped for this session.")), body))
    story.append(Paragraph("Confidence and uncertainty", heading))
    review = result.get("speaker_review") or {}
    notes = review.get("notes") or speakers.get("notes") or ["Speaker roles are automated estimates and are not verified identities."]
    for note in notes:
        story.append(Paragraph(_escape(str(note)), body))
    methods = meta.get("methods") or {}
    if methods:
        if methods.get("teacher_rule") == "microphone_reference":
            sure = "confirmed by the teacher's own microphone."
        elif methods.get("teacher_confidence") is not None:
            sure = f"{methods['teacher_confidence']:.2f} of 1.00."
        else:
            sure = "not measured for this recording."
        story.append(Paragraph("How sure the teacher assignment is: " + sure, body))
    evaluation = result.get("evaluation") or {}
    if evaluation.get("available"):
        story.append(
            Paragraph(
                f"Verified ground-truth DER: {(evaluation.get('diarization') or {}).get('der')}.",
                body,
            )
        )
    else:
        story.append(Paragraph("Ground-truth accuracy percentages are withheld until annotations are verified.", body))
    story.append(Paragraph("Processing metadata", heading))
    story.append(
        _table(
            [
                ["Device", str(session.get("device") or meta.get("device") or "cpu")],
                ["Source", str(session.get("source_type") or "live_meeting")],
                ["Audio format", str(session.get("audio_format") or "—")],
                ["Sample rate", str(session.get("sample_rate_hz") or "—")],
                ["Storage backend", str(session.get("storage_backend") or "local_private")],
                ["Roles verified", "no"],
            ],
            col_widths=[55 * mm, 120 * mm],
        )
    )
    story.append(Paragraph("These metrics describe classroom interaction. They are not measures of student intelligence or teacher quality.", body))

    def _footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Times-Roman", 9)
        canvas.drawString(16 * mm, 10 * mm, "InteractIQ")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    try:
        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        swap_in(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)
    return path


def _table(rows: list[list[str]], header: bool = False, col_widths: list[float] | None = None) -> Table:
    wrapped = [[Paragraph(_escape(str(cell)), ParagraphStyle("cell", fontName="Times-Roman", fontSize=8, leading=11)) for cell in row] for row in rows]
    table = Table(wrapped, hAlign="LEFT", colWidths=col_widths)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff") if header else colors.HexColor("#f7f8fb")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d5dbe7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    table.setStyle(TableStyle(style))
    return table


def _bars(items: list[tuple[str, float]]) -> Table:
    peak = max((value for _, value in items), default=0.0) or 1.0
    rows = []
    for label, value in items:
        width = max(2, int(round(80 * (value / peak))))
        bar = "█" * width
        rows.append([label, f"{bar}  {value:.1f}s"])
    return _table(rows, col_widths=[40 * mm, 135 * mm])


def _seconds(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return f"{float(value):.1f}s"


def _pct(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return f"{float(value):.1f}%"


def _clip(value: Any) -> str:
    text = str(value or "—")
    return text if len(text) <= 180 else text[:177] + "..."


def _transcript_turns(timeline: list[dict[str, Any]], words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group every stored word under its speaking turn, matching the on-screen report."""
    speech_turns = [turn for turn in timeline if turn.get("role") != "silence"]
    by_turn, loose = words_by_turn(speech_turns, words)
    grouped: list[dict[str, Any]] = [
        {"start_s": turn.get("start_s"), "speaker_id": turn.get("speaker_id"), "role": turn.get("role"), "text": text_of(spoken)}
        for turn, spoken in zip(speech_turns, by_turn)
    ]
    leftover = [word for word in loose if str(word.get("text") or "").strip()]
    if leftover and grouped:
        grouped.append({"start_s": leftover[0].get("start_s"), "speaker_id": "—", "role": "unknown", "text": text_of(leftover)})
    if not grouped and words:
        grouped.append(
            {
                "start_s": words[0].get("start_s"),
                "speaker_id": words[0].get("speaker_id") or "—",
                "role": words[0].get("role") or "unknown",
                "text": " ".join(str(word.get("text") or "").strip() for word in words if str(word.get("text") or "").strip()),
            }
        )
    return grouped


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
