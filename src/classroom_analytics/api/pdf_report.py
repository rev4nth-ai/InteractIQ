"""Server-generated PDF reports from persisted session analytics."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from classroom_analytics.files import swap_in
from classroom_analytics.pipeline.question_kinds import PURPOSE_TEXT
from classroom_analytics.pipeline.report_summary import LIMITS, measured, suggestions
from classroom_analytics.pipeline.turns import is_counted_question, text_of, words_by_turn

TEACHER, STUDENT, OTHER, UNCLEAR, SILENT, EMPTY = (colors.HexColor(c) for c in ("#d6336c", "#1f7a5c", "#7a5cc9", "#c9842a", "#d5dbe1", "#eef1f5"))
ACCOUNT = (
    ("teacher", "Teacher", TEACHER),
    ("student", "Students", STUDENT),
    ("other_voice", "Other voices, not part of the class", OTHER),
    ("overlap", "Two voices at once", colors.HexColor("#b45f06")),
    ("unnamed", "Unclear voice", UNCLEAR),
    ("silence", "Silence", SILENT),
)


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
    heading = ParagraphStyle("IQHeading", parent=styles["Heading2"], textColor=colors.HexColor("#1f2a44"), spaceAfter=8, spaceBefore=10, keepWithNext=1)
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
    participation = result.get("participation") or {}
    profiles = list(speakers.get("profiles") or result.get("speakers") or [])
    people = [p for p in profiles if p.get("speaker_id") != "SX"]
    students = sum(1 for p in people if p.get("role") == "student")
    others = sum(1 for p in people if p.get("role") not in {"teacher", "student"})
    voices = f"{sum(1 for p in people if p.get('role') == 'teacher')} teacher, at least {students} student{'' if students == 1 else 's'}" + (f", {others} not part of the class" if others else "")
    rows = [
        ["Session", _clip(session.get("title"))],
        ["Session ID", str(session.get("session_id") or "")],
        ["Subject / topic", f"{session.get('subject') or '—'} / {session.get('topic') or '—'}"],
        ["Lesson title", _clip(session.get("lesson_title"))],
        ["Recording", f"{_clock(meta.get('duration_s') or session.get('duration_s'))}, {str(session.get('source_type') or 'live_meeting').replace('_', ' ')}"],
        ["Voices told apart", voices],
        ["Checked by a person", _checked(result)],
    ]
    story.append(_table(rows, col_widths=[45 * mm, 130 * mm]))

    story.append(Paragraph("Summary", heading))
    story.append(Paragraph("<b>Measured by the software</b>", body))
    story += [Paragraph(_escape(f"\u2022 {line}"), body) for line in measured(result)]
    advice = suggestions(result)
    if advice:
        story.append(Paragraph("<b>Suggestions, from fixed rules on these numbers</b>", body))
        story += [Paragraph(_escape(f"\u2022 {line}"), body) for line in advice]

    account = result.get("accounting") or {}
    story.append(Paragraph("Talk-time distribution", heading))
    parts = account.get("parts_s") or {
        "teacher": metrics.get("teacher_talk_s") or 0,
        "student": metrics.get("student_talk_s") or 0,
        "unnamed": metrics.get("uncertain_s") or 0,
        "silence": metrics.get("silence_s") or 0,
    }
    shown = [(name, float(parts.get(key) or 0), color) for key, name, color in ACCOUNT if float(parts.get(key) or 0) > 0.05]
    whole = sum(value for _, value, _ in shown)
    if shown:
        story.append(_stacked(shown))
        story.append(
            _table(
                [["Part", "Time", "Share"]] + [[name, _seconds(value), _pct(100 * value / whole)] for name, value, _ in shown] + [["Whole recording", _seconds(whole), "100.0%"]],
                header=True,
                col_widths=[95 * mm, 40 * mm, 40 * mm],
            )
        )
    if account and not account.get("consistent", True):
        wrong = "; ".join(f"{row['name']}: {row['shown_s']} s shown, {row['timeline_s']} s in the timeline" for row in account.get("disagreements") or [])
        story.append(Paragraph(_escape(f"Warning: some figures do not agree with each other. {wrong}."), body))

    story.append(Paragraph("Participation measurements", heading))
    detail = {str(row.get("speaker_id")): row for row in participation.get("speakers") or []}
    speaker_rows = [["Voice", "Talk time", "Turns", "Average", "Longest", "Asked", "Replies", "How it took part", "How sure"]]
    if not profiles:
        speaker_rows.append(["—"] * 7 + ["No speaker profiles were stored.", "—"])
    for profile in sorted(profiles, key=lambda p: -float(p.get("talk_s") or p.get("total_speech_s") or 0)):
        row = detail.get(str(profile.get("speaker_id"))) or {}
        patterns = ", ".join((participation.get("pattern_text") or {}).get(key, key) for key in row.get("patterns") or [])
        speaker_rows.append(
            [
                str(profile.get("anonymous_label") or profile.get("speaker_id") or ""),
                _seconds(profile.get("talk_s") or profile.get("total_speech_s")),
                str(profile.get("turn_count") or "—"),
                _seconds(row.get("average_turn_s")),
                _seconds(row.get("longest_turn_s")),
                str(row.get("questions_asked", "—")),
                str(row.get("replies_to_teacher", "—")) if profile.get("role") == "student" else "",
                patterns,
                "; ".join(profile.get("doubts") or []) or ("check this voice" if profile.get("uncertain") else "clear"),
            ]
        )
    story.append(_table(speaker_rows, header=True, col_widths=[w * mm for w in (24, 17, 12, 16, 16, 13, 14, 31, 32)]))
    if participation.get("disclaimer"):
        story.append(Paragraph(_escape(str(participation["disclaimer"])), small))

    activity = participation.get("activity") or {}
    if activity.get("voices"):
        story.append(Paragraph("Speaking-turn timeline", heading))
        story.append(_strips(activity, [(names.get(str(r.get("speaker_id")), str(r.get("speaker_id"))), str(r.get("speaker_id")), str(r.get("role"))) for r in participation.get("speakers") or []]))
        story.append(Paragraph(f"One box is {_clock(activity.get('part_s'))} long. A darker box means more speech.", small))

    story.append(Paragraph("Questions", heading))
    counted = [q for q in questions if is_counted_question(q.get("question_type"))]
    uncounted = [q for q in questions if not is_counted_question(q.get("question_type"))]
    replies = {str(r.get("question_id")): r for r in participation.get("student_responses_to_teacher_questions") or []}
    silent = {str(r.get("question_id")): r for r in [*(participation.get("unanswered_teacher_questions") or []), *(participation.get("questions_followed_by_another") or [])]}
    if not counted:
        story.append(Paragraph("No questions were stored.", small))
    else:
        by_role = {role: sum(1 for q in counted if q.get("asker_role") == role) for role in ("teacher", "student")}
        story.append(
            Paragraph(
                _escape(
                    f"Teacher {by_role['teacher']}, students {by_role['student']}"
                    + (f", unclear voice {len(counted) - sum(by_role.values())}" if len(counted) > sum(by_role.values()) else "")
                    + f". Another {len(uncounted)} expect no answer and are not counted. Sorted by wording, so check them."
                ),
                body,
            )
        )
        purposes = [(PURPOSE_TEXT[key], sum(1 for q in counted if q.get("purpose") == key)) for key in PURPOSE_TEXT]
        if any(n for _, n in purposes):
            story.append(_table([["What the questions are for", "Count"]] + [[text, str(n)] for text, n in purposes if n], header=True, col_widths=[120 * mm, 55 * mm]))
            story.append(Spacer(1, 4))
        outcome_text = participation.get("outcome_text") or {}
        outcomes = [(outcome_text.get(key, key), n) for key, n in (participation.get("question_outcomes") or {}).items() if n]
        if outcomes:
            story.append(_table([["What followed a teacher question", "Count"]] + [[text, str(n)] for text, n in outcomes], header=True, col_widths=[120 * mm, 55 * mm]))
        rows = [["Time", "Voice", "Question", "Purpose", "What followed"]]
        for question in counted:
            key = str(question.get("id"))
            found = replies.get(key) or silent.get(key) or {}
            who = ", ".join(names.get(str(v), str(v)) for v in (found.get("response_speaker_ids") or []))
            rows.append(
                [
                    _clock(question.get("start_s")),
                    names.get(str(question.get("asker_speaker_id")), str(question.get("asker_role") or "unknown")),
                    str(question.get("text") or ""),
                    PURPOSE_TEXT.get(str(question.get("purpose")), "") + (" (checked)" if question.get("review") else ""),
                    (outcome_text.get(str(found.get("outcome")), "") + (f" ({who})" if who else "") + (", unsure" if found.get("certainty") == "weak" else "")) if question.get("asker_role") == "teacher" else "",
                ]
            )
        story.append(Spacer(1, 6))
        story.append(_table(rows, header=True, col_widths=[w * mm for w in (14, 22, 74, 34, 31)]))

    exchanges = participation.get("exchanges") or {}
    if exchanges:
        story.append(Paragraph("Who spoke after whom", heading))
        story.append(
            Paragraph(
                f"Teacher, then a student: {exchanges.get('teacher_to_student', 0)}. A student, then the teacher: {exchanges.get('student_to_teacher', 0)}. "
                f"A student, then another student: {exchanges.get('student_to_student', 0)}. The order does not show who was meant.",
                body,
            )
        )

    story.append(Paragraph("Lesson alignment", heading))
    if not lesson.get("has_lesson_context"):
        story.append(Paragraph(_escape(str(lesson.get("status_text") or "Lesson objectives not configured, so no relevance is shown.")), body))
        if lesson.get("frequent_terms"):
            story.append(Paragraph(_escape("Said often in this class: " + ", ".join(f"{row['term']} ({row['times']})" for row in lesson["frequent_terms"]) + "."), body))
    else:
        story.append(Paragraph(_escape(str(lesson.get("disclaimer") or "Lesson scores are alignment indicators, not proof of learning.")), body))
        shares, meanings = lesson.get("shares_pct") or {}, lesson.get("definitions") or {}
        rows = [["", "Share of speech", "Time", "Meaning"]]
        for key, name in (("on_topic", "On-topic"), ("related", "Related"), ("off_topic", "Off-topic"), ("unclear", "Unclear")):
            rows.append([name, _pct(shares.get(key)), _seconds(lesson.get(f"{key}_s")), meanings.get(key, "")])
        rows.append(["Lesson relevance", _pct(lesson.get("lesson_relevance_pct")), "", meanings.get("relevance", "")])
        rows.append(["Concept coverage", _pct(lesson.get("concept_coverage_pct")), "", meanings.get("coverage", "")])
        story.append(_table(rows, header=True, col_widths=[w * mm for w in (32, 28, 22, 93)]))
        covered = lesson.get("covered_concepts") or lesson.get("concepts_covered") or []
        missing = lesson.get("missing_concepts") or lesson.get("concepts_missing") or []
        if covered or missing:
            story.append(Paragraph(f"Covered concepts: {_escape(', '.join(str(item) for item in covered) or 'none')}.", body))
            story.append(Paragraph(f"Missing concepts: {_escape(', '.join(str(item) for item in missing) or 'none')}.", body))
        level_text = lesson.get("level_text") or {}
        evidence = [row for row in lesson.get("concept_evidence") or [] if row.get("turns")]
        if evidence:
            rows = [["Concept", "How it came up", "About", "Example"]]
            for row in evidence:
                quote = (row.get("quotes") or [{}])[0]
                rows.append(
                    [
                        row["concept"],
                        "; ".join(level_text.get(key, key) for key, yes in row["levels"].items() if yes),
                        f"{_seconds(row['speech_s'])} in {row['turns']} turns",
                        f"{_clock(quote.get('start_s'))} {quote.get('role') or ''}: {quote.get('text') or ''}" if quote else "",
                    ]
                )
            story.append(_table(rows, header=True, col_widths=[w * mm for w in (30, 45, 26, 74)]))
            story.append(Paragraph("Hearing a concept, even from a student, does not show that anybody understood it.", small))
        objectives = lesson.get("objective_coverage") or []
        if objectives:
            rows = [["Objective", "Came up", "Moments"]]
            for row in objectives:
                rows.append([row["objective"], "yes" if row.get("mentioned") else "not detected", "; ".join(f"{_clock(e['start_s'])} ({e['why']})" for e in row.get("evidence") or [])])
            story.append(_table(rows, header=True, col_widths=[w * mm for w in (80, 24, 71)]))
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
                        f"{_clock(turn.get('start_s'))} · {names.get(str(turn.get('speaker_id')), turn.get('speaker_id') or '—')} · predicted {turn.get('role') or 'unknown'}"
                    ),
                    small,
                )
            )
            story.append(Paragraph(_escape(str(turn.get("text") or "No assigned words in this turn.")), body))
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
    if uncounted:
        story.append(Paragraph("Questions that expect no answer", heading))
        why = {"rhetorical": "check-in", "reported": "quoted", "rejected": "rejected by a person"}
        for question in uncounted:
            story.append(Paragraph(_escape(f"{_clock(question.get('start_s'))} · {why.get(str(question.get('question_type')), '')} · {question.get('text') or ''}"), small))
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
    story.append(Paragraph("Limits of this report", heading))
    story += [Paragraph(_escape(f"\u2022 {line}"), body) for line in LIMITS]
    story.append(Paragraph("Processing metadata", heading))
    story.append(
        _table(
            [
                ["Processing time", _seconds(session.get("processing_duration_s") or meta.get("pipeline_wall_s"))],
                ["Transcription / voices", f"{session.get('asr_model') or meta.get('asr_model') or '—'} / {session.get('diarization_method') or 'custom agglomerative'}"],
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
    wrapped = [[Paragraph(_escape(str(cell)), ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=11)) for cell in row] for row in rows]
    table = Table(wrapped, hAlign="LEFT", colWidths=col_widths, repeatRows=1 if header else 0)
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


def _stacked(parts: list[tuple[str, float, Any]]) -> Drawing:
    """One bar for the whole recording."""
    width, whole, x = 500.0, sum(value for _, value, _ in parts) or 1.0, 0.0
    drawing = Drawing(width, 26)
    for _, value, color in parts:
        length = width * value / whole
        drawing.add(Rect(x, 6, length, 16, fillColor=color, strokeColor=None))
        x += length
    return drawing


def _strips(activity: dict[str, Any], voices: list[tuple[str, str, str]]) -> Drawing:
    """A row of boxes for each voice: when it spoke, and how much."""
    row_h, left, width = 13.0, 92.0, 408.0
    drawing = Drawing(left + width, row_h * len(voices) + 4)
    part_s = float(activity.get("part_s") or 1)
    for i, (name, voice, role) in enumerate(voices):
        y = row_h * (len(voices) - 1 - i) + 2
        drawing.add(String(0, y + 2, name[:18], fontName="Times-Roman", fontSize=8))
        parts = activity["voices"].get(voice) or []
        step = width / max(1, len(parts))
        for k, value in enumerate(parts):
            drawing.add(Rect(left + k * step, y, step - 0.6, row_h - 3, fillColor=EMPTY, strokeColor=None))
            if value > 0:
                color = TEACHER if role == "teacher" else STUDENT
                drawing.add(Rect(left + k * step, y, step - 0.6, row_h - 3, fillColor=color, strokeColor=None, fillOpacity=0.25 + 0.75 * min(1.0, value / part_s)))
    return drawing


def _checked(result: dict[str, Any]) -> str:
    review, status = result.get("speaker_review") or {}, str((result.get("human_verification") or {}).get("status") or "")
    parts = ["corrected by a person" if review.get("manual_corrections_applied") else "not corrected"]
    parts.append("accuracy measured by ear" if status == "verified" else "accuracy not measured by ear")
    return ", ".join(parts)


def _clock(value: Any) -> str:
    if value is None or value == "":
        return "—"
    total = int(float(value))
    hours, minutes, seconds = total // 3600, total % 3600 // 60, total % 60
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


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
