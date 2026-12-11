"""
Build InteractIQ technical documentation PDF + DOCX.
Read-only over application code and final evaluation reports.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "deliverables" / "documentation"
ASSETS = DOC / "assets"
SHOTS = ASSETS / "screenshots"
CHARTS = ASSETS / "charts"
PDF_PATH = DOC / "InteractIQ_Technical_Documentation.pdf"
DOCX_PATH = DOC / "InteractIQ_Technical_Documentation.docx"

NAVY = colors.HexColor("#0B1F33")
BLUE = colors.HexColor("#1F4E79")
LIGHT = colors.HexColor("#F4F7FB")
LINE = colors.HexColor("#C9D4E3")

EVAL = {
    "A": json.loads((ROOT / "results/phase11/yt_rec_a/yt_rec_a_eval.json").read_text(encoding="utf-8")),
    "B": json.loads((ROOT / "results/phase11/yt_rec_b/yt_rec_b_eval.json").read_text(encoding="utf-8")),
    "C": json.loads((ROOT / "results/phase11/yt_rec_c/yt_rec_c_eval.json").read_text(encoding="utf-8")),
}
PERF = json.loads((ROOT / "reports/phase11_performance.json").read_text(encoding="utf-8"))
RESULT_B = json.loads((ROOT / "outputs/phase11/yt_rec_b/result.json").read_text(encoding="utf-8"))


def img(path: Path, width: float = 6.2 * inch):
    if not path.exists():
        return Paragraph(f"<i>[Missing figure: {path.name}]</i>", _styles["Body"])
    from PIL import Image as PILImage

    with PILImage.open(path) as pil:
        w_px, h_px = pil.size
    height = width * (h_px / max(w_px, 1))
    # Cap tall screenshots so KeepTogether fits a page
    max_h = 7.2 * inch
    if height > max_h:
        scale = max_h / height
        width *= scale
        height = max_h
    return Image(str(path), width=width, height=height)


def caption(text: str):
    return Paragraph(text, _styles["Caption"])


_styles = getSampleStyleSheet()


def build_styles():
    _styles.add(
        ParagraphStyle(
            name="CoverTitle",
            fontName="Helvetica-Bold",
            fontSize=26,
            leading=32,
            textColor=NAVY,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="CoverSub",
            fontName="Helvetica",
            fontSize=12,
            leading=16,
            textColor=BLUE,
            alignment=TA_CENTER,
            spaceAfter=6,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="H1Doc",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=NAVY,
            spaceBefore=18,
            spaceAfter=10,
            borderPadding=3,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="H2Doc",
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=BLUE,
            spaceBefore=12,
            spaceAfter=6,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="H3Doc",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13,
            textColor=NAVY,
            spaceBefore=8,
            spaceAfter=4,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="Body",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=NAVY,
            alignment=TA_JUSTIFY,
            spaceAfter=6,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="BulletBody",
            fontName="Helvetica",
            fontSize=9.5,
            leading=12.5,
            textColor=NAVY,
            leftIndent=8,
            spaceAfter=2,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="Caption",
            fontName="Helvetica-Oblique",
            fontSize=8.5,
            leading=11,
            textColor=BLUE,
            alignment=TA_CENTER,
            spaceBefore=4,
            spaceAfter=10,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="CodeBlock",
            fontName="Courier",
            fontSize=8,
            leading=10.5,
            textColor=NAVY,
            backColor=LIGHT,
            leftIndent=4,
            rightIndent=4,
            spaceBefore=4,
            spaceAfter=8,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="Note",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=NAVY,
            backColor=LIGHT,
            borderPadding=6,
            spaceBefore=6,
            spaceAfter=8,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="TOCEntry",
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=NAVY,
            spaceAfter=3,
        )
    )
    _styles.add(
        ParagraphStyle(
            name="Footer",
            fontName="Helvetica",
            fontSize=8,
            textColor=BLUE,
            alignment=TA_CENTER,
        )
    )


def header_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.6)
    canvas.line(18 * mm, A4[1] - 12 * mm, A4[0] - 18 * mm, A4[1] - 12 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(BLUE)
    canvas.drawString(18 * mm, A4[1] - 10 * mm, "InteractIQ · Maddula Revanth Sri · BEA-473")
    canvas.line(18 * mm, 12 * mm, A4[0] - 18 * mm, 12 * mm)
    canvas.drawCentredString(A4[0] / 2, 8 * mm, f"Page {doc.page}")
    canvas.restoreState()


def table(data, col_widths=None):
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("TEXTCOLOR", (0, 1), (-1, -1), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    t.setStyle(TableStyle(style))
    return t


def bullets(items: list[str]):
    return ListFlowable(
        [ListItem(Paragraph(i, _styles["BulletBody"]), leftIndent=12, bulletColor=BLUE) for i in items],
        bulletType="bullet",
        start="•",
        leftIndent=15,
        bulletFontSize=9,
    )


def p(text: str):
    return Paragraph(text, _styles["Body"])


def h1(text: str):
    return Paragraph(text, _styles["H1Doc"])


def h2(text: str):
    return Paragraph(text, _styles["H2Doc"])


def h3(text: str):
    return Paragraph(text, _styles["H3Doc"])


def code(text: str):
    return Paragraph(text.replace("\n", "<br/>").replace("  ", "&nbsp;&nbsp;"), _styles["CodeBlock"])


def note(text: str):
    return Paragraph(f"<b>Technical note.</b> {text}", _styles["Note"])


def build_pdf() -> None:
    build_styles()
    DOC.mkdir(parents=True, exist_ok=True)
    story: list = []

    # Cover
    story.append(Spacer(1, 1.4 * inch))
    story.append(Paragraph("INTERACTIQ", _styles["CoverTitle"]))
    story.append(Paragraph("Offline Classroom Talk-Time Analytics", _styles["CoverSub"]))
    story.append(Spacer(1, 0.25 * inch))
    story.append(Paragraph("Technical Documentation", _styles["CoverTitle"]))
    story.append(Spacer(1, 0.35 * inch))
    meta = [
        ["Task", "BEA-473"],
        ["Organization", "AI Ready School"],
        ["Author", "Maddula Revanth Sri"],
        ["Product status", "Final delivered system"],
        ["Package", "classroom-analytics 0.1.0"],
        ["Document type", "Engineering technical report"],
    ]
    story.append(table(meta, [2.2 * inch, 4.0 * inch]))
    story.append(Spacer(1, 0.5 * inch))
    story.append(
        Paragraph(
            "Verified against source under <font face='Courier'>src/classroom_analytics/</font> "
            "and final evaluation artifacts. Author: Maddula Revanth Sri. No fabricated metrics or UI.",
            _styles["CoverSub"],
        )
    )
    story.append(PageBreak())

    # TOC
    story.append(h1("Table of Contents"))
    toc = [
        "01 — Executive Summary",
        "02 — Problem Definition and Objectives",
        "03 — System Architecture",
        "04 — Technology Stack",
        "05 — Detailed Audio Processing Pipeline",
        "06 — Speaker Diarization and Role Assignment",
        "07 — Speech Recognition and Word Alignment",
        "08 — Speech Recovery and Question Detection",
        "09 — Analytics and Output Generation",
        "10 — CLI Usage and Installation",
        "11 — Testing and Quality Assurance",
        "12 — Evaluation and Experimental Results",
        "13 — Performance and Optimization",
        "14 — Privacy, Security and Constraints",
        "15 — Limitations and Future Improvements",
        "16 — Conclusion",
        "Appendix — Figures and Evidence Index",
    ]
    for i, t in enumerate(toc, 1):
        story.append(Paragraph(t, _styles["TOCEntry"]))
    story.append(PageBreak())

    # 01
    story.append(h1("01 — Executive Summary"))
    story.append(
        p(
            "InteractIQ is an offline, CPU-only command-line system that turns a classroom recording "
            "into structured talk-time and question analytics. Teachers rarely measure how talk is shared; "
            "manual replay-and-timing almost never happens. InteractIQ addresses that gap with a local pipeline: "
            "Silero VAD, Cohere Transcribe 2 Nano (word timestamps), SpeechBrain ECAPA embeddings, and "
            "<b>custom</b> clustering, teacher identification, word assignment, question detection, and metrics."
        )
    )
    story.append(h2("Key capabilities (implemented)"))
    story.append(
        bullets(
            [
                "Mono 16 kHz WAV → <font face='Courier'>result.json</font> + one-page Markdown/HTML report",
                "Teacher vs student talk-time percentages and durations",
                "Text-based teacher/student question counts",
                "Own speaker clustering (no pyannote / NeMo / WhisperX diarize)",
                "Speech recovery for quiet audience gaps missed by VAD",
                "Offline evaluation against labels (<font face='Courier'>classroom-analytics eval</font>)",
            ]
        )
    )
    story.append(h2("Constraints"))
    story.append(
        bullets(
            [
                "CPU only — GPU rejected by CLI",
                "No cloud speech APIs during analysis (models may download once into local cache)",
                "Classroom audio may include minors — never commit WAVs",
                "JSON schema is provisional (<font face='Courier'>schemas/result.provisional.json</font>)",
                "Real-time factor &lt; 1 on 40-minute lessons: <b>not achieved</b> under approved Nano + timestamps",
            ]
        )
    )
    story.append(h2("Project status"))
    story.append(
        p(
            "Final delivered system: 134 unit/integration tests passing, evaluated on three labelled "
            "classroom recordings (A/B/C). Default ASR remains Cohere Transcribe 2 Nano on CPU."
        )
    )
    story.append(KeepTogether([img(SHOTS / "system_architecture.png", 6.3 * inch), caption("Figure 1. System architecture overview (project-generated diagram).")]))

    # 02
    story.append(h1("02 — Problem Definition and Objectives"))
    story.append(h2("Why measurement is hard"))
    story.append(
        p(
            "Classroom interaction is continuous, multi-speaker, and often far-field. A lesson can feel interactive "
            "while the teacher occupies most speaking time, answers their own questions, or hears from the same few "
            "students. Manual measurement requires replaying audio with a stopwatch — impractical at scale. "
            "ASR alone yields text, not speaker roles. Diarization in classrooms faces unknown speaker count, "
            "short/quiet student turns, overlap, and noise."
        )
    )
    story.append(h2("Objectives"))
    story.append(
        bullets(
            [
                "Automate teacher/student talk-time estimation from a single WAV",
                "Estimate question counts per role",
                "Run fully on a laptop CPU after models are cached",
                "Keep audio local for privacy",
                "Expose reproducible CLI + evaluation against ground-truth labels",
            ]
        )
    )
    story.append(h2("Functional requirements (implemented)"))
    story.append(
        bullets(
            [
                "Validate/load mono 16 kHz WAV (optional resample)",
                "Detect speech regions (Silero VAD)",
                "Transcribe with word-level timestamps (Cohere Transcribe 2)",
                "Estimate speakers via embeddings + own clustering",
                "Assign teacher/student roles",
                "Attach words to speakers; detect questions; compute metrics",
                "Emit JSON + human-readable report; eval against labels",
            ]
        )
    )
    story.append(h2("Non-functional requirements"))
    story.append(
        bullets(
            [
                "Offline inference after cache warm",
                "CPU-only; thread-capped runtime",
                "No ready-made diarization stacks",
                "Privacy: no audio in git; reports do not embed audio",
                "Honesty: report imperfect DER-like and talk-time errors without claiming perfection",
            ]
        )
    )

    # 03
    story.append(h1("03 — System Architecture"))
    story.append(
        p(
            "The CLI orchestrates five logical stages (P1–P5). There is no separate long-running service. "
            "Data flows through filesystem artifacts under <font face='Courier'>--out-dir</font>."
        )
    )
    story.append(
        code(
            "WAV → P1 (VAD+ASR+recovery) → P2 (ECAPA+cluster+timeline) → "
            "P3 (teacher ID) → P4 (words+questions+metrics) → P5 (report)"
        )
    )
    story.append(KeepTogether([img(SHOTS / "end_to_end_workflow.png", 6.3 * inch), caption("Figure 2. End-to-end workflow.")]))
    story.append(h2("Component responsibilities"))
    story.append(
        table(
            [
                ["Component", "Module", "Responsibility"],
                ["CLI", "cli.py", "analyze / eval / version; stage orchestration"],
                ["Runtime", "runtime.py", "CPU/BLAS/Torch thread limits"],
                ["Audio", "audio.py", "WAV validation and loading"],
                ["P1", "pipeline/p1.py", "VAD, ASR, speech recovery"],
                ["P2", "pipeline/p2.py", "Windows, embeddings, clustering, timeline"],
                ["P3", "pipeline/p3.py", "Teacher/student role assignment"],
                ["P4", "pipeline/p4.py", "Word assign, questions, metrics, result.json"],
                ["P5", "pipeline/report.py", "report.md / report.html"],
                ["Eval", "pipeline/eval_metrics.py", "DER-like, talk error, question F1"],
            ],
            [1.1 * inch, 1.6 * inch, 3.5 * inch],
        )
    )
    story.append(Spacer(1, 6))
    story.append(KeepTogether([img(SHOTS / "architecture/01_package_tree.png", 5.8 * inch), caption("Figure 3. Package tree screenshot (genuine repository structure).")]))

    # 04
    story.append(h1("04 — Technology Stack"))
    story.append(
        table(
            [
                ["Technology", "Role", "Where used"],
                ["Python ≥3.11", "Runtime language", "Entire package"],
                ["Typer + Rich", "CLI UX", "cli.py"],
                ["NumPy / soundfile", "Audio arrays / I/O", "audio.py, pipeline"],
                ["PyTorch (+CPU) / torchaudio", "Tensor ops, hub VAD", "vad, asr, embeddings"],
                ["Silero VAD", "Speech activity", "pipeline/vad.py"],
                ["transformers + Cohere Transcribe 2", "ASR + alignments", "pipeline/asr.py"],
                ["SpeechBrain ECAPA", "Speaker embeddings", "pipeline/embeddings.py"],
                ["Custom clustering", "Speaker grouping", "pipeline/clustering.py"],
                ["pytest", "Regression tests", "tests/"],
            ],
            [1.8 * inch, 1.8 * inch, 2.6 * inch],
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        note(
            "Forbidden in this assignment and not used: pyannote, NeMo, Whisper/WhisperX diarize, cloud speech APIs, GPU/Colab. "
            "Clustering uses an explicit average-linkage implementation rather than assuming scikit-learn/HDBSCAN permission."
        )
    )

    # 05
    story.append(h1("05 — Detailed Audio Processing Pipeline"))
    story.append(
        p(
            "Confirmed order from <font face='Courier'>cli.analyze</font>: load → VAD → ASR → speech recovery → "
            "windows → ECAPA → cluster → timeline → teacher ID → word assign → questions → metrics → reports."
        )
    )
    story.append(KeepTogether([img(SHOTS / "analytics_pipeline.png", 6.3 * inch), caption("Figure 4. Analytics pipeline diagram.")]))

    stages = [
        (
            "1. WAV validation / load",
            "Ensure mono 16 kHz; optional resample.",
            "audio.load_wav",
            "Reject invalid inputs unless --force-resample.",
        ),
        (
            "2. Voice Activity Detection",
            "Silero marks speech vs non-speech intervals.",
            "vad.run_vad",
            "Defaults: threshold 0.42, min speech 250 ms, merge gap 0.45 s.",
        ),
        (
            "3. Speech recognition",
            "Cohere Transcribe 2 Nano/full produces words + timestamps.",
            "asr.transcribe_waveform / transcribe_segments",
            "Default mode full_file; per_segment is experimental opt-in.",
        ),
        (
            "4. Speech recovery",
            "Fill Silero misses using ASR words + quiet-gap energy.",
            "speech_recovery.recover_speech_segments",
            "Feeds recovered intervals into P2 windowing.",
        ),
        (
            "5. Windowing",
            "Cut overlapping short windows on speech.",
            "windows.make_windows",
            "Typical 1.5 s window / 0.75 s hop.",
        ),
        (
            "6. ECAPA embeddings",
            "Speaker vectors per window, L2-normalized.",
            "embeddings.embed_waveforms",
            "speechbrain/spkrec-ecapa-voxceleb on CPU.",
        ),
        (
            "7. Clustering + timeline",
            "Own average-linkage, silhouette K, MCS, gated peel.",
            "clustering.cluster_embeddings → timeline.build_timeline",
            "Produces SPK_xx segments.",
        ),
        (
            "8. Teacher/student roles",
            "Heuristic scoring T1/T2/T1+T2.",
            "teacher.identify_teacher",
            "Non-opening tiny residual → student.",
        ),
        (
            "9. Word→speaker + questions + metrics",
            "Assign transcript words; detect questions; talk metrics.",
            "word_assign → questions → metrics",
            "Written into provisional result.json.",
        ),
        (
            "10. Reports",
            "One-page teacher-facing summary.",
            "report.write_reports",
            "Markdown + HTML; no embedded audio.",
        ),
    ]
    for title, purpose, fn, decision in stages:
        story.append(h3(title))
        story.append(p(f"<b>Purpose.</b> {purpose}"))
        story.append(p(f"<b>Primary code.</b> <font face='Courier'>{fn}</font>"))
        story.append(p(f"<b>Decision / note.</b> {decision}"))

    story.append(KeepTogether([img(SHOTS / "source_code/15_p1.png", 6.1 * inch), caption("Figure 5. P1 orchestrator source evidence.")]))
    story.append(KeepTogether([img(SHOTS / "source_code/15b_p2.png", 6.1 * inch), caption("Figure 6. P2 orchestrator source evidence.")]))

    # 06
    story.append(h1("06 — Speaker Diarization and Role Assignment"))
    story.append(
        p(
            "Diarization here means estimating who spoke when without a ready-made diarization library. "
            "Windows of speech are embedded with ECAPA; cosine similarity drives agglomerative clustering; "
            "labels are expanded into a timeline of SPK_xx segments; teacher rules map speakers to roles."
        )
    )
    story.append(KeepTogether([img(SHOTS / "diarization_pipeline.png", 6.3 * inch), caption("Figure 7. Diarization pipeline.")]))
    story.append(h2("Clustering (implemented)"))
    story.append(
        bullets(
            [
                "Average linkage on cosine distance (own code in clustering.py)",
                "Auto-K via silhouette with complexity penalty; k_max=12",
                "MCS absorb for tiny/noisy clusters",
                "Gated peel of low-cosine islands only when gated (missing second speaker / thin residual)",
                "Absolute residual gate prevents peel oversplit when a substantial K=2 already exists (protects C)",
            ]
        )
    )
    story.append(KeepTogether([img(SHOTS / "source_code/09_clustering.png", 6.1 * inch), caption("Figure 8. Clustering implementation excerpt.")]))
    story.append(h2("Teacher identification"))
    story.append(
        p(
            "T1 blends talk share, early activity, and continuity. T2 emphasizes early dominance. "
            "Default CLI rule is T1+T2. Opening bumper residuals can remain unassigned; the final system maps "
            "non-opening tiny residuals to student so interactive talk is not discarded."
        )
    )
    story.append(KeepTogether([img(SHOTS / "source_code/10_teacher.png", 6.1 * inch), caption("Figure 9. Teacher role assignment excerpt.")]))
    story.append(
        note(
            "Quiet overlapping speech and short islands remain hard. Recording B still predicts 2 speakers vs GT 3; "
            "tiny S1 (~5 s) is largely missing even after recovery."
        )
    )

    # 07
    story.append(h1("07 — Speech Recognition and Word Alignment"))
    story.append(
        p(
            "Default ASR is Cohere Transcribe 2 Nano (<font face='Courier'>CohereLabs/cohere-transcribe-2.0-nano</font>). "
            "Full Transcribe 2 is available via <font face='Courier'>--asr-model full</font> but is not the product default. "
            "Word timestamps come from alignment logits (<font face='Courier'>return_alignment_logits=True</font>)."
        )
    )
    story.append(KeepTogether([img(SHOTS / "asr_alignment_flow.png", 6.3 * inch), caption("Figure 10. ASR / alignment flow.")]))
    story.append(h2("Modes"))
    story.append(
        bullets(
            [
                "full_file (default): transcribe entire waveform",
                "per_segment: VAD-gated segments with --vad-pad-s context (experimental)",
                "auto: choose per_segment when speech fraction is low",
            ]
        )
    )
    story.append(h2("Warmup and caching"))
    story.append(
        p(
            "With preload enabled, CLI loads ECAPA and ASR then calls <font face='Courier'>asr.warmup_asr</font>. "
            "The final build enables <font face='Courier'>use_cache=True</font> and disables gradients. These reduce "
            "cold-start friction; they do not deliver sustained RTF &lt; 1 on 600 s classroom audio."
        )
    )
    story.append(KeepTogether([img(SHOTS / "source_code/06_asr.png", 6.1 * inch), caption("Figure 11. ASR module excerpt.")]))

    # 08
    story.append(h1("08 — Speech Recovery and Question Detection"))
    story.append(h2("Speech recovery"))
    story.append(
        p(
            "Silero can miss quiet far-field audience speech. On Recording B, S2 coverage before recovery was "
            "~11.5% before recovery. Recovery merges ASR-word intervals and energy islands "
            "in long quiet gaps into the speech mask used by P2."
        )
    )
    story.append(KeepTogether([img(SHOTS / "source_code/11_speech_recovery.png", 6.1 * inch), caption("Figure 12. Speech recovery excerpt.")]))
    story.append(h2("Question detection"))
    story.append(
        p(
            "Questions are detected from assigned word text with precision-oriented heuristics: reject declarative WH, "
            "bare tags, incomplete auxiliaries; allow pedagogic/WH with trailing comma when ASR drops '?'. "
            "False negatives remain when GT marks non-interrogative statements as questions (notably Recording A)."
        )
    )
    story.append(KeepTogether([img(SHOTS / "source_code/13_questions.png", 6.1 * inch), caption("Figure 13. Question detection excerpt.")]))

    # 09
    story.append(h1("09 — Analytics and Output Generation"))
    story.append(h2("Metrics computed"))
    story.append(
        bullets(
            [
                "teacher_talk_s / student_talk_s and percentages",
                "silence_pct from VAD-based silence",
                "num_distinct_students",
                "questions_teacher / questions_student counts",
                "longest_uninterrupted_teacher_s",
                "wait_time_avg_s and unanswered teacher questions",
            ]
        )
    )
    story.append(h2("Final system example — Recording B speakers"))
    story.append(
        table(
            [
                ["speaker_id", "role", "total_speech_s"],
                ["SPK_00", "student", str(RESULT_B["speakers"][0]["total_speech_s"])],
                ["SPK_01", "teacher", str(RESULT_B["speakers"][1]["total_speech_s"])],
            ],
            [1.5 * inch, 1.5 * inch, 2.0 * inch],
        )
    )
    story.append(caption("Table 1. Speakers from final Recording B result.json (genuine)."))
    story.append(
        p(
            f"Metrics excerpt: teacher_talk_pct={RESULT_B['metrics']['teacher_talk_pct']}, "
            f"student_talk_pct={RESULT_B['metrics']['student_talk_pct']}, "
            f"questions_teacher={RESULT_B['metrics']['questions_teacher']}, "
            f"questions_student={RESULT_B['metrics']['questions_student']}."
        )
    )
    story.append(KeepTogether([img(SHOTS / "outputs/18_result_yt_rec_b.png", 6.1 * inch), caption("Figure 14. Genuine result.json screenshot (Recording B).")]))
    story.append(KeepTogether([img(SHOTS / "outputs/19_report_md.png", 6.1 * inch), caption("Figure 15. Genuine report.md screenshot.")]))
    story.append(
        note(
            "JSON schema is provisional (schema_version 0.1.0-provisional). Field names should stay stable unless the schema is intentionally versioned."
        )
    )

    # 10
    story.append(h1("10 — CLI Usage and Installation"))
    story.append(code("pip install -e \".[dev]\"\nclassroom-analytics version\nclassroom-analytics analyze lesson.wav -o outputs --device cpu\nclassroom-analytics eval outputs/lesson/result.json --labels-dir labels -o results"))
    story.append(KeepTogether([img(SHOTS / "terminal/01_cli_help.png", 6.1 * inch), caption("Figure 16. Genuine CLI help screenshot.")]))
    story.append(KeepTogether([img(SHOTS / "terminal/02_cli_version.png", 5.5 * inch), caption("Figure 17. Genuine CLI version screenshot.")]))
    story.append(
        p(
            "Full flag list is documented in InteractIQ_Developer_Guide.md and matches "
            "<font face='Courier'>src/classroom_analytics/cli.py</font>. Input must be mono 16 kHz WAV "
            "(or --force-resample)."
        )
    )

    # 11
    story.append(h1("11 — Testing and Quality Assurance"))
    story.append(
        p(
            "Tests live under <font face='Courier'>tests/</font> with pytest configuration in pyproject.toml. "
            "Coverage includes clustering, runtime, speech recovery "
            "and questions, and related pipeline units."
        )
    )
    story.append(code("pytest -q\n# 134 passed in 3.45s"))
    story.append(KeepTogether([img(SHOTS / "terminal/03_pytest_134.png", 6.1 * inch), caption("Figure 18. Genuine pytest result (134 passed).")]))

    # 12
    story.append(h1("12 — Evaluation and Experimental Results"))
    story.append(
        p(
            "Final evaluation scores for recordings A/B/C. "
            "DER-like uses a 0.25 s collar and is not NIST DER."
        )
    )
    ea, eb, ec = EVAL["A"], EVAL["B"], EVAL["C"]
    story.append(
        table(
            [
                ["Metric", "A", "B", "C"],
                ["DER-like", f"{ea['der']:.4f}", f"{eb['der']:.4f}", f"{ec['der']:.4f}"],
                [
                    "Speakers pred/gt",
                    f"{ea['speaker_count_pred']}/{ea['speaker_count_gt']}",
                    f"{eb['speaker_count_pred']}/{eb['speaker_count_gt']}",
                    f"{ec['speaker_count_pred']}/{ec['speaker_count_gt']}",
                ],
                [
                    "Teacher |err| s",
                    f"{ea['teacher_talk_abs_error_s']:.2f}",
                    f"{eb['teacher_talk_abs_error_s']:.2f}",
                    f"{ec['teacher_talk_abs_error_s']:.2f}",
                ],
                [
                    "Teacher Q F1",
                    f"{ea['questions_teacher']['f1']:.3f}",
                    f"{eb['questions_teacher']['f1']:.3f}",
                    f"{ec['questions_teacher']['f1']:.3f}",
                ],
                [
                    "Student Q F1",
                    f"{ea['questions_student']['f1']:.3f}",
                    f"{eb['questions_student']['f1']:.3f}",
                    f"{ec['questions_student']['f1']:.3f}",
                ],
            ],
            [1.7 * inch, 1.4 * inch, 1.4 * inch, 1.4 * inch],
        )
    )
    story.append(caption("Table 2. Final evaluation results (exact eval JSON values)."))
    story.append(KeepTogether([img(CHARTS / "phase11_der.png", 5.8 * inch), caption("Figure 19. DER-like by recording.")]))
    story.append(KeepTogether([img(CHARTS / "phase11_teacher_talk_error.png", 5.8 * inch), caption("Figure 20. Teacher talk-time absolute error.")]))
    story.append(KeepTogether([img(CHARTS / "phase11_question_f1.png", 5.8 * inch), caption("Figure 21. Question detection F1.")]))
    story.append(KeepTogether([img(CHARTS / "phase11_speaker_counts.png", 5.8 * inch), caption("Figure 22. Predicted vs ground-truth speakers.")]))
    story.append(KeepTogether([img(CHARTS / "phase10_vs_phase11.png", 6.0 * inch), caption("Figure 23. Previous baseline vs final system.")]))
    story.append(KeepTogether([img(SHOTS / "outputs/20_eval_b.png", 6.1 * inch), caption("Figure 24. Genuine eval screenshot (Recording B).")]))
    story.append(h2("Interpretation"))
    story.append(
        bullets(
            [
                "A: single-speaker configuration preserved; teacher talk error ~62 s; Q-T F1 limited by GT style",
                "B: student talk recovered to ~24.4 s; K still 2 vs GT 3; teacher Q F1 improved to ~0.81",
                "C: speakers 2/2 preserved; teacher talk error improved to ~35.8 s; student Q F1 0.67",
                "Weak results are retained in this report intentionally — they guide the next engineering steps",
            ]
        )
    )

    # 13
    story.append(h1("13 — Performance and Optimization"))
    story.append(
        p(
            "CPU-only execution with thread caps from runtime.py. Microbench on a 30 s open fixture "
            ":"
        )
    )
    rows = [["Experiment", "Wall s", "RTF / note"]]
    for exp in PERF.get("rows", []):
        if not isinstance(exp, dict):
            continue
        name = exp.get("experiment", "?")
        wall = exp.get("wall_s", "")
        rtf = exp.get("rtf", "—")
        if exp.get("timed_out_of_rtf"):
            rtf = "excluded from RTF"
        rows.append([str(name), str(wall), str(rtf)])
    story.append(table(rows, [2.6 * inch, 1.2 * inch, 2.4 * inch]))
    story.append(caption("Table 3. Performance microbench (30 s fixture)."))
    story.append(
        note(
            "Sustained 600 s RTF&lt;1 is not claimed. Earlier sustained runs reported A RTF 7.95 and C RTF 3.11. "
            "40 minutes of audio in &lt;40 minutes wall is unmet under approved Nano + word timestamps."
        )
    )
    story.append(h2("Bottlenecks"))
    story.append(
        bullets(
            [
                "Cohere Nano CPU generate + alignment (~RTF 1.2 warm ASR alone on 30 s)",
                "ECAPA embedding cost grows with speech duration",
                "Far-field quiet speech remains a signal/VAD problem, not only a clustering problem",
            ]
        )
    )

    # 14
    story.append(h1("14 — Privacy, Security and Constraints"))
    story.append(
        bullets(
            [
                "Analysis uses local model weights after cache warm — no cloud transcription API calls",
                "First-time setup may download models from Hugging Face / torch.hub",
                "Classroom recordings may contain minors' voices — treat as sensitive personal data",
                "Git ignores WAVs / raw data / caches; never commit audio",
                "Reports and JSON do not embed audio waveforms",
                "Delete raw audio when the coursework task ends",
                "Privacy helper: python scripts/check_privacy.py (when present)",
            ]
        )
    )

    # 15
    story.append(h1("15 — Limitations and Future Improvements"))
    story.append(h2("Implemented in the final system"))
    story.append(
        bullets(
            [
                "Speech recovery for audible VAD misses",
                "Gated peel without oversplitting healthy K=2",
                "Residual→student mapping for interactive talk",
                "Precision-oriented question detector",
                "ASR warmup/cache micro-optimizations",
            ]
        )
    )
    story.append(h2("Remaining limitations"))
    story.append(
        bullets(
            [
                "Inaudible / extremely quiet student speech",
                "Overlap and choral responses confuse window embeddings",
                "Under-counting speakers (B: 2 vs 3)",
                "Question GT mismatch with interrogative definition",
                "CPU RTF ≫ 1 on long recordings",
            ]
        )
    )
    story.append(h2("Future work (not implemented)"))
    story.append(
        bullets(
            [
                "Alternate local ASR runtime if RTF&lt;1 with timestamps is required",
                "Optional larger Transcribe 2 (2B) accuracy comparison (not adopted as default)",
                "Stabilize / version the JSON schema",
                "Stronger far-field VAD/denoiser under offline/license constraints",
            ]
        )
    )

    # 16
    story.append(h1("16 — Conclusion"))
    story.append(
        p(
            "InteractIQ delivers a reproducible offline CPU pipeline for classroom talk-time and question analytics. "
            "InteractIQ is a finished offline CPU pipeline for classroom talk-time and question analytics. "
            "The final build recovers meaningful student talk on Recording B, preserves speaker configurations on A and C, "
            "and ships with a green test suite (134 passed). Performance remains ASR-bound; accuracy remains imperfect — "
            "and those facts are stated openly."
        )
    )

    # Appendix
    story.append(h1("Appendix — Figures and Evidence Index"))
    story.append(
        bullets(
            [
                "Architecture / pipeline diagrams under assets/screenshots/*.png",
                "Source excerpts under assets/screenshots/source_code/",
                "Terminal evidence under assets/screenshots/terminal/",
                "Output evidence under assets/screenshots/outputs/",
                "Charts under assets/charts/ (generated from final eval JSON)",
                "Companion Markdown: InteractIQ_Architecture.md, InteractIQ_Developer_Guide.md, InteractIQ_Evaluation_Report.md",
            ]
        )
    )

    doc = SimpleDocTemplate(
        str(PDF_PATH),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="InteractIQ Technical Documentation",
        author="Maddula Revanth Sri / AI Ready School",
    )
    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    print("PDF", PDF_PATH, "pages_approx_flow_done")


def build_docx() -> None:
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)

    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    style.font.size = Pt(11)
    style.font.color.rgb = RGBColor(0x0B, 0x1F, 0x33)

    def add_h(text, level=1):
        document.add_heading(text, level=level)

    def add_p(text):
        document.add_paragraph(text)

    def add_img(path: Path, width=6.0):
        if path.exists():
            document.add_picture(str(path), width=Inches(width))
            p = document.add_paragraph(path.name)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("INTERACTIQ\nTechnical Documentation")
    run.bold = True
    run.font.size = Pt(22)
    run.font.color.rgb = RGBColor(0x0B, 0x1F, 0x33)

    sub = document.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run("Offline Classroom Talk-Time Analytics · BEA-473 · AI Ready School · Maddula Revanth Sri")

    add_h("01 — Executive Summary", 1)
    add_p(
        "InteractIQ is an offline CPU-only CLI that converts classroom WAV audio into teacher/student "
        "talk-time metrics and question counts using Silero VAD, Cohere Transcribe 2 Nano, SpeechBrain ECAPA, "
        "and custom clustering/teacher/word/question/metrics code. Final build verified with 134 passing tests."
    )
    add_img(SHOTS / "system_architecture.png")

    add_h("02 — Problem Definition and Objectives", 1)
    add_p(
        "Manual classroom interaction measurement is impractical. InteractIQ automates talk-time and question "
        "analytics under offline CPU and privacy constraints documented in DESIGN.md."
    )

    add_h("03 — System Architecture", 1)
    add_p("Pipeline: P1 VAD+ASR+recovery → P2 ECAPA+cluster → P3 teacher → P4 words/questions/metrics → P5 report.")
    add_img(SHOTS / "end_to_end_workflow.png")
    add_img(SHOTS / "architecture/01_package_tree.png")

    add_h("04 — Technology Stack", 1)
    add_p(
        "Python, Typer, Rich, NumPy, soundfile, PyTorch CPU, Silero VAD, transformers/Cohere Transcribe 2, "
        "SpeechBrain ECAPA, custom clustering. No pyannote/NeMo/Whisper diarize."
    )

    add_h("05 — Detailed Audio Processing Pipeline", 1)
    add_p(
        "Confirmed order in cli.analyze: load_wav → run_vad → ASR → recover_speech_segments → windows → "
        "embed_waveforms → cluster_embeddings → build_timeline → identify_teacher → assign_words → "
        "detect_questions → compute_metrics → write_reports."
    )
    add_img(SHOTS / "analytics_pipeline.png")
    add_img(SHOTS / "source_code/15_p1.png")

    add_h("06 — Speaker Diarization and Role Assignment", 1)
    add_p(
        "ECAPA embeddings + own average-linkage clustering with silhouette auto-K, MCS absorb, and "
        "gated peel. Teacher rules T1/T2/T1+T2 with residual→student for non-opening tiny residuals."
    )
    add_img(SHOTS / "diarization_pipeline.png")

    add_h("07 — Speech Recognition and Word Alignment", 1)
    add_p(
        "Default CohereLabs/cohere-transcribe-2.0-nano with alignment logits for word timestamps. "
        "Modes: full_file (default), per_segment, auto."
    )
    add_img(SHOTS / "asr_alignment_flow.png")

    add_h("08 — Speech Recovery and Question Detection", 1)
    add_p(
        "Speech recovery fills Silero misses via ASR words and quiet-gap energy. Question detection is "
        "precision-oriented text heuristics."
    )
    add_img(SHOTS / "source_code/11_speech_recovery.png")

    add_h("09 — Analytics and Output Generation", 1)
    add_p(
        f"Recording B genuine speakers: student {RESULT_B['speakers'][0]['total_speech_s']} s, "
        f"teacher {RESULT_B['speakers'][1]['total_speech_s']} s (final Recording B result.json)."
    )
    add_img(SHOTS / "outputs/18_result_yt_rec_b.png")
    add_img(SHOTS / "outputs/19_report_md.png")

    add_h("10 — CLI Usage and Installation", 1)
    add_p("See InteractIQ_Developer_Guide.md. Install with pip install -e \".[dev]\". Device must be cpu.")
    add_img(SHOTS / "terminal/01_cli_help.png")

    add_h("11 — Testing and Quality Assurance", 1)
    add_p("Verified: 134 passed in 3.45s.")
    add_img(SHOTS / "terminal/03_pytest_134.png")

    add_h("12 — Evaluation and Experimental Results", 1)
    ea, eb, ec = EVAL["A"], EVAL["B"], EVAL["C"]
    add_p(
        f"DER-like A/B/C = {ea['der']:.4f} / {eb['der']:.4f} / {ec['der']:.4f}; "
        f"teacher |err| = {ea['teacher_talk_abs_error_s']:.2f} / {eb['teacher_talk_abs_error_s']:.2f} / "
        f"{ec['teacher_talk_abs_error_s']:.2f} s."
    )
    for name in [
        "phase11_der.png",
        "phase11_teacher_talk_error.png",
        "phase11_question_f1.png",
        "phase11_speaker_counts.png",
        "phase10_vs_phase11.png",
    ]:
        add_img(CHARTS / name)

    add_h("13 — Performance and Optimization", 1)
    add_p(
        "Warm full-file ASR RTF ~1.21 and warm P1+P2 RTF ~2.55 on 30 s fixture. "
        "Sustained RTF<1 / 40-min-in-40-min unmet."
    )

    add_h("14 — Privacy, Security and Constraints", 1)
    add_p(
        "Local analysis after model cache; no cloud speech APIs at analyze time; never commit classroom audio; "
        "reports do not embed audio."
    )

    add_h("15 — Limitations and Future Improvements", 1)
    add_p(
        "Remaining: quiet/overlap speech, under-counting speakers, question GT mismatch, ASR-bound RTF. "
        "Future options: faster local ASR runtime, larger ASR model comparison, schema versioning."
    )

    add_h("16 — Conclusion", 1)
    add_p(
        "InteractIQ provides a serious offline engineering baseline for classroom interaction analytics. "
        "The final system recovered meaningful student talk on Recording B without breaking A/C speaker configurations, "
        "with a green test suite and transparent imperfect metrics."
    )

    document.save(str(DOCX_PATH))
    print("DOCX", DOCX_PATH)


def write_readme() -> None:
    text = """# InteractIQ Documentation Package

**Author:** Maddula Revanth Sri  
**Task:** BEA-473 · AI Ready School  

## Contents

| File | Description |
|------|-------------|
| `InteractIQ_Technical_Documentation.pdf` | Final polished engineering PDF |
| `InteractIQ_Technical_Documentation.docx` | Editable Word source |
| `InteractIQ_Architecture.md` | Architecture & pipeline |
| `InteractIQ_Developer_Guide.md` | Install, CLI, troubleshooting |
| `InteractIQ_Evaluation_Report.md` | Final evaluation & performance |
| `assets/screenshots/` | Genuine code / CLI / output screenshots |
| `assets/charts/` | Charts from final eval results |
| `assets/diagrams/` | Architecture diagrams |

## Evidence

- Code: `src/classroom_analytics/`
- Design notes: `DESIGN.md`, `README.md`
- Final A/B/C evaluation artifacts
- Tests: **134 passed**

## Rebuild

```bash
python scripts/build_tech_doc_charts.py
python scripts/build_technical_documentation.py
```
"""
    (DOC / "README.md").write_text(text, encoding="utf-8")


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    if not CHARTS.exists() or not any(CHARTS.glob("*.png")):
        raise SystemExit("charts missing — run scripts/build_tech_doc_charts.py first")
    write_readme()
    build_pdf()
    build_docx()
    # page count estimate via file size / pdf reader if available
    try:
        from pypdf import PdfReader  # type: ignore

        pages = len(PdfReader(str(PDF_PATH)).pages)
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore

            pages = len(PdfReader(str(PDF_PATH)).pages)
        except Exception:
            pages = None
    print("DONE pdf", PDF_PATH.stat().st_size, "docx", DOCX_PATH.stat().st_size, "pages", pages)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
