"""One-page teacher-facing report (Markdown + HTML). No audio embedded."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class ReportArtifacts:
    out_dir: Path
    md_path: Path
    html_path: Path


def _fmt_s(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    s = float(seconds)
    m = int(s // 60)
    rem = s - 60 * m
    if m <= 0:
        return f"{rem:.1f}s"
    return f"{m}m {rem:04.1f}s"


def _fmt_ts(seconds: float) -> str:
    s = max(0.0, float(seconds))
    m = int(s // 60)
    rem = s - 60 * m
    return f"{m:02d}:{rem:05.2f}"


def _timeline_ascii(timeline: list[dict[str, Any]], *, width: int = 64) -> str:
    """Compact character bar: T=teacher, S=student, .=silence."""
    if not timeline:
        return "(no timeline)"
    duration = max(float(row.get("end_s") or 0) for row in timeline)
    if duration <= 0:
        return "(empty)"
    chars = ["."] * width
    for row in timeline:
        a = float(row.get("start_s") or 0)
        b = float(row.get("end_s") or 0)
        role = str(row.get("role") or "silence")
        i0 = int(a / duration * width)
        i1 = max(i0 + 1, int(b / duration * width))
        i0 = max(0, min(width - 1, i0))
        i1 = max(0, min(width, i1))
        ch = {"teacher": "T", "student": "S", "silence": ".", "unknown": "?", "unassigned": "?"}.get(role, "?")
        for i in range(i0, i1):
            chars[i] = ch
    return "".join(chars)


def _timeline_html_bar(timeline: list[dict[str, Any]]) -> str:
    if not timeline:
        return "<p><em>No timeline</em></p>"
    duration = max(float(row.get("end_s") or 0) for row in timeline) or 1.0
    colors = {
        "teacher": "#2c6eac",
        "student": "#3d9a5f",
        "silence": "#d9d9d9",
        "unknown": "#c9842a",
        "unassigned": "#c9842a",
    }
    parts = [
        '<div class="timeline" role="img" aria-label="Talk-time timeline">'
    ]
    for row in timeline:
        a = float(row.get("start_s") or 0)
        b = float(row.get("end_s") or 0)
        role = str(row.get("role") or "silence")
        pct = max(0.05, 100.0 * (b - a) / duration)
        color = colors.get(role, "#ccc")
        title = f"{role} {_fmt_ts(a)}–{_fmt_ts(b)}"
        parts.append(
            f'<span class="seg" title="{html.escape(title)}" '
            f'style="width:{pct:.3f}%;background:{color}"></span>'
        )
    parts.append("</div>")
    parts.append(
        '<p class="legend"><span class="swatch t"></span> Teacher '
        '<span class="swatch s"></span> Student '
        '<span class="swatch z"></span> Silence</p>'
    )
    return "\n".join(parts)


def _example_questions(result: dict[str, Any]) -> list[dict[str, Any]]:
    questions = {q["id"]: q for q in result.get("questions") or [] if "id" in q}
    ids = (result.get("report_examples") or {}).get("example_questions") or []
    out: list[dict[str, Any]] = []
    for qid in ids:
        if qid in questions:
            out.append(questions[qid])
    if not out:
        out = list((result.get("questions") or [])[:3])
    return out[:3]


def render_markdown(result: dict[str, Any]) -> str:
    meta = result.get("meta") or {}
    metrics = result.get("metrics") or {}
    timeline = result.get("timeline") or []
    examples = _example_questions(result)
    bar = _timeline_ascii(timeline)

    lines = [
        f"# Classroom talk-time report — `{meta.get('recording_id', 'unknown')}`",
        "",
        f"- Audio: `{meta.get('audio_path_basename', '')}` (basename only; audio not embedded)",
        f"- Duration: {_fmt_s(meta.get('duration_s'))}",
        f"- Device: `{meta.get('device', 'cpu')}` · tool v{meta.get('tool_version', '')}",
        f"- Teacher rule: `{(meta.get('methods') or {}).get('teacher_rule', '')}`",
    ]
    methods = meta.get("methods") or {}
    if methods.get("teacher_confidence") is not None:
        conf = methods.get("teacher_confidence")
        lines.append(f"- Teacher assignment confidence: `{conf}`")
        if methods.get("teacher_uncertain"):
            lines.append(
                "- **Uncertainty:** teacher/student assignment confidence is low; "
                "treat talk-time splits and student count as provisional."
            )
    lines.extend(
        [
        "",
        "## Talk-time timeline",
        "",
        "```text",
        bar,
        "T = teacher · S = student · ? = uncertain/overlap · . = silence",
        "```",
        "",
        "## Key metrics",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Teacher talk | {metrics.get('teacher_talk_pct')}% ({_fmt_s(metrics.get('teacher_talk_s'))}) |",
        f"| Student talk | {metrics.get('student_talk_pct')}% ({_fmt_s(metrics.get('student_talk_s'))}) |",
        f"| Silence | {metrics.get('silence_pct')}% ({_fmt_s(metrics.get('silence_s'))}) |",
        f"| Uncertain / overlap | {_fmt_s(metrics.get('uncertain_s'))} |",
        f"| Distinct students | {metrics.get('num_distinct_students')} |",
        f"| Teacher questions | {metrics.get('questions_teacher')} |",
        f"| Student questions | {metrics.get('questions_student')} |",
        f"| Longest teacher stretch | {_fmt_s(metrics.get('longest_uninterrupted_teacher_s'))} |",
        f"| Avg wait after teacher Q | {_fmt_s(metrics.get('wait_time_avg_s'))} |",
        f"| Unanswered teacher Qs | {metrics.get('teacher_questions_unanswered', 0)} |",
        "",
        "## Review notes",
        "",
        ]
    )
    participation = result.get("participation") or {}
    recon = participation.get("duration_reconciliation") or {}
    if recon:
        lines.append(
            f"- Duration check: accounted {recon.get('accounted_s')}s of {recon.get('recording_s')}s "
            f"(delta {recon.get('delta_s')}s, tolerance {recon.get('tolerance_s')}s)."
        )
    speakers = result.get("speakers") or []
    if any(float(speaker.get("total_speech_s") or 0) < 5 for speaker in speakers):
        lines.append(
            "- Review warning: at least one predicted speaker has less than 5 seconds of speech. "
            "The speaker count may be unreliable."
        )
    if participation.get("uncertain_word_count"):
        lines.append(
            f"- Uncertain or overlapping words: {participation.get('uncertain_word_count')}."
        )
    if methods.get("speaker_count_uncertain"):
        lines.append(
            "- Review warning: automatic speaker-count selection was close to another K. "
            "Treat the predicted speaker count as uncertain."
        )
    uncertain_rows = [
        row for row in timeline if row.get("role") in {"unknown", "unassigned"} or row.get("speaker_id") == "OVERLAP"
    ]
    if uncertain_rows:
        lines.append("- Transcript sections that need human review:")
        for row in uncertain_rows[:12]:
            lines.append(
                f"  - {_fmt_ts(float(row.get('start_s') or 0))}–{_fmt_ts(float(row.get('end_s') or 0))} "
                f"{row.get('speaker_id') or 'UNKNOWN'}"
            )
    lines.append("- Speaker roles are automated predictions and have not been human-verified.")
    verification = result.get("human_verification") or {}
    evaluation = result.get("evaluation") or {}
    lines.append(f"- Human verification status: {verification.get('status') or 'unverified'}.")
    if evaluation.get("available"):
        der = ((evaluation.get("diarization") or {}).get("der"))
        lines.append(f"- Ground-truth DER: {der}.")
    else:
        lines.append("- Ground-truth accuracy percentages are withheld until annotations are verified.")
    lines.extend(
        [
        "",
        "## Example questions",
        "",
        ]
    )
    if not examples:
        lines.append("_No questions detected._")
    else:
        for q in examples:
            lines.append(
                f"- **{q.get('id')}** ({q.get('asker_role')}, "
                f"{_fmt_ts(float(q.get('start_s', 0)))}) — {q.get('text', '')}"
            )
    lines.extend(
        [
            "",
            "---",
            "Provisional schema · offline CPU pipeline · no classroom audio in this report.",
            "",
        ]
    )
    return "\n".join(lines)


def render_html(result: dict[str, Any]) -> str:
    meta = result.get("meta") or {}
    metrics = result.get("metrics") or {}
    timeline = result.get("timeline") or []
    examples = _example_questions(result)
    rid = html.escape(str(meta.get("recording_id", "unknown")))
    audio_bn = html.escape(str(meta.get("audio_path_basename", "")))
    methods = meta.get("methods") or {}
    conf_note = ""
    if methods.get("teacher_confidence") is not None:
        conf_note = (
            f"<br/>Teacher assignment confidence "
            f"<code>{html.escape(str(methods.get('teacher_confidence')))}</code>"
        )
        if methods.get("teacher_uncertain"):
            conf_note += (
                " — <strong>low confidence; treat speaker splits as provisional</strong>"
            )

    q_rows = []
    if not examples:
        q_rows.append("<li><em>No questions detected.</em></li>")
    else:
        for q in examples:
            q_rows.append(
                "<li><strong>{id}</strong> ({role}, {ts}) — {text}</li>".format(
                    id=html.escape(str(q.get("id", ""))),
                    role=html.escape(str(q.get("asker_role", ""))),
                    ts=html.escape(_fmt_ts(float(q.get("start_s", 0)))),
                    text=html.escape(str(q.get("text", ""))),
                )
            )

    def metric_row(label: str, value: str) -> str:
        return f"<tr><th>{html.escape(label)}</th><td>{html.escape(value)}</td></tr>"

    metric_rows = "\n".join(
        [
            metric_row(
                "Teacher talk",
                f"{metrics.get('teacher_talk_pct')}% ({_fmt_s(metrics.get('teacher_talk_s'))})",
            ),
            metric_row(
                "Student talk",
                f"{metrics.get('student_talk_pct')}% ({_fmt_s(metrics.get('student_talk_s'))})",
            ),
            metric_row(
                "Silence",
                f"{metrics.get('silence_pct')}% ({_fmt_s(metrics.get('silence_s'))})",
            ),
            metric_row("Distinct students", str(metrics.get("num_distinct_students"))),
            metric_row("Teacher questions", str(metrics.get("questions_teacher"))),
            metric_row("Student questions", str(metrics.get("questions_student"))),
            metric_row(
                "Longest teacher stretch",
                _fmt_s(metrics.get("longest_uninterrupted_teacher_s")),
            ),
            metric_row(
                "Avg wait after teacher Q",
                _fmt_s(metrics.get("wait_time_avg_s")),
            ),
            metric_row(
                "Unanswered teacher Qs",
                str(metrics.get("teacher_questions_unanswered", 0)),
            ),
        ]
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Classroom talk-time — {rid}</title>
  <style>
    :root {{
      --ink: #1a1a1a;
      --muted: #5a5a5a;
      --paper: #f7f4ef;
      --line: #e2ddd4;
      --teacher: #2c6eac;
      --student: #3d9a5f;
      --silence: #d9d9d9;
    }}
    body {{
      margin: 0;
      font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
      color: var(--ink);
      background: linear-gradient(180deg, #efe8dc 0%, var(--paper) 28%, #fff 100%);
      line-height: 1.45;
    }}
    main {{
      max-width: 720px;
      margin: 0 auto;
      padding: 2rem 1.25rem 3rem;
    }}
    h1 {{ font-size: 1.55rem; margin: 0 0 0.35rem; letter-spacing: -0.02em; }}
    .meta {{ color: var(--muted); font-size: 0.95rem; margin-bottom: 1.5rem; }}
    h2 {{ font-size: 1.1rem; margin: 1.6rem 0 0.6rem; }}
    .timeline {{
      display: flex;
      width: 100%;
      height: 28px;
      border-radius: 6px;
      overflow: hidden;
      border: 1px solid var(--line);
      background: var(--silence);
    }}
    .seg {{ display: block; height: 100%; }}
    .legend {{ font-size: 0.85rem; color: var(--muted); }}
    .swatch {{
      display: inline-block; width: 0.75rem; height: 0.75rem;
      border-radius: 2px; margin: 0 0.25rem 0 0.7rem; vertical-align: middle;
    }}
    .swatch.t {{ background: var(--teacher); margin-left: 0; }}
    .swatch.s {{ background: var(--student); }}
    .swatch.z {{ background: var(--silence); border: 1px solid #bbb; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.95rem;
    }}
    th, td {{
      text-align: left;
      padding: 0.45rem 0.35rem;
      border-bottom: 1px solid var(--line);
    }}
    th {{ width: 55%; font-weight: 600; }}
    td {{ text-align: right; font-variant-numeric: tabular-nums; }}
    ul.questions {{ padding-left: 1.1rem; }}
    footer {{
      margin-top: 2rem;
      padding-top: 0.75rem;
      border-top: 1px solid var(--line);
      color: var(--muted);
      font-size: 0.8rem;
    }}
  </style>
</head>
<body>
  <main>
    <h1>Classroom talk-time report</h1>
    <p class="meta">
      Recording <strong>{rid}</strong> · file <code>{audio_bn}</code><br/>
      Duration {_fmt_s(meta.get("duration_s"))} · device {html.escape(str(meta.get("device", "cpu")))}
      · teacher rule <code>{html.escape(str((meta.get("methods") or {}).get("teacher_rule", "")))}</code>
      {conf_note}
    </p>

    <h2>Talk-time timeline</h2>
    {_timeline_html_bar(timeline)}

    <h2>Key metrics</h2>
    <table>
      <tbody>
        {metric_rows}
      </tbody>
    </table>

    <h2>Example questions</h2>
    <ul class="questions">
      {"".join(q_rows)}
    </ul>

    <footer>
      Provisional schema · offline CPU pipeline · no classroom audio embedded in this report.
    </footer>
  </main>
</body>
</html>
"""


def write_reports(result: dict[str, Any], out_dir: Path) -> ReportArtifacts:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "report.md"
    html_path = out_dir / "report.html"
    md_path.write_text(render_markdown(result), encoding="utf-8")
    html_path.write_text(render_html(result), encoding="utf-8")
    return ReportArtifacts(out_dir=out_dir, md_path=md_path, html_path=html_path)


def write_reports_from_result_json(result_path: Path, out_dir: Path | None = None) -> ReportArtifacts:
    result_path = Path(result_path)
    doc = json.loads(result_path.read_text(encoding="utf-8"))
    return write_reports(doc, out_dir or result_path.parent)
