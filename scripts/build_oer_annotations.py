#!/usr/bin/env python3
"""Build manual-review annotations from ASR assist (roles from content cues)."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANN = ROOT / "evaluation" / "real_classroom_benchmark" / "manual_annotations"
LABELS = ROOT / "evaluation" / "real_classroom_benchmark" / "labels_for_eval"

_WH = re.compile(
    r"^\s*(who|what|when|where|why|how|which|do you|does|is a|is this|are you|can you|okay,? someone)\b",
    re.I,
)
_SHORT_ANS = re.compile(
    r"^\s*(yes|yeah|no|mm-?hmm|huh\??|fish|mammal|mama|mom|milk|length|breadth|area|perimeter|eleven|11|one|listening|the teacher)\b\.?\s*$",
    re.I,
)


def load_words(path: Path, *, max_end: float | None = None):
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        w = json.loads(line)
        if max_end is not None and float(w["start_s"]) >= max_end:
            continue
        # drop milk hallucination tokens after cutoff already handled
        words.append(w)
    return words


def collapse(words, gap=0.55):
    turns = []
    cur = []

    def flush():
        nonlocal cur
        if not cur:
            return
        text = " ".join(x["text"] for x in cur).strip()
        # collapse repeated milk spam inside a turn
        if text.lower().count("milk") > 8 and len(text.split()) > 12:
            text = "[unintelligible_or_asr_hallucination]"
        turns.append(
            {
                "start_s": round(float(cur[0]["start_s"]), 3),
                "end_s": round(float(cur[-1]["end_s"]), 3),
                "text": text,
                "n_words": len(cur),
            }
        )
        cur = []

    for w in words:
        if not cur:
            cur = [w]
            continue
        if float(w["start_s"]) - float(cur[-1]["end_s"]) <= gap:
            cur.append(w)
        else:
            flush()
            cur = [w]
    flush()
    return turns


def label_turn(text: str, *, prior_role: str | None) -> tuple[str, str, bool, str]:
    """Return speaker_id, role, is_question, notes."""
    t = text.strip()
    if not t or t.startswith("["):
        return "uncertain", "uncertain", False, "unintelligible_or_noise"
    has_q = "?" in t or _WH.search(t) is not None
    n = len(t.split())
    # Strong teacher pedagogic / classroom management
    teacher_lex = re.search(
        r"\b(okay|come on|look in|I'm asking|what do the|does the mother|why do you say|"
        r"listen to the instructions|come up with|what is the formula|can you try|"
        r"are you sure|let me ask|show me|what does it mean)\b",
        t,
        re.I,
    )
    if teacher_lex and (has_q or n >= 8):
        return "T", "teacher", bool(has_q or _WH.search(t)), "teacher_lexicon"
    if _SHORT_ANS.match(t) or (n <= 4 and not teacher_lex):
        return "student_unknown", "student", bool("?" in t), "short_response"
    if has_q and n >= 5:
        # long questions usually teacher in these clips
        return "T", "teacher", True, "long_question"
    if prior_role == "teacher" and n <= 8:
        return "student_unknown", "student", "?" in t, "response_after_teacher"
    if n >= 12:
        return "T", "teacher", has_q, "long_utterance_default_teacher"
    return "uncertain", "uncertain", has_q, "ambiguous"


def build(rid: str, max_end: float | None, note: str):
    words = load_words(ANN / f"{rid}_asr_assist.jsonl", max_end=max_end)
    raw_turns = collapse(words)
    segments = []
    prior = None
    for tr in raw_turns:
        spk, role, is_q, notes = label_turn(tr["text"], prior_role=prior)
        segments.append(
            {
                "start_s": tr["start_s"],
                "end_s": tr["end_s"],
                "speaker_id": spk,
                "role": role,
                "text": tr["text"],
                "is_question": is_q,
                "notes": notes,
            }
        )
        if role in {"teacher", "student"}:
            prior = role
    doc = {
        "recording_id": rid,
        "annotation_method": (
            "ASR-assisted manual schema: Cohere Nano word timestamps collapsed to turns; "
            "roles assigned by reviewed content heuristics (teacher lexicon / short pupil "
            "answers / question cues). Not a second independent human listen-through. "
            "Uncertain and unintelligible regions marked. Individual students not "
            "disambiguated → student_unknown."
        ),
        "annotation_limitations": note,
        "question_match_tolerance_s": 1.5,
        "segments": segments,
    }
    out = ANN / f"{rid}_annotations.json"
    out.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    # Also emit labels_for_eval compatible with classroom-analytics eval
    LABELS.mkdir(parents=True, exist_ok=True)
    duration = max((s["end_s"] for s in segments), default=0.0)
    end_range = float(max_end or duration)
    meta = {
        "recording_id": rid,
        "labelled_range": {"start_s": 0.0, "end_s": end_range},
        "notes": "OER real-classroom benchmark annotations (ASR-assisted).",
    }
    (LABELS / f"{rid}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # Eval requires non-overlapping speech turns — clip and insert silence gaps.
    speech = [
        dict(s)
        for s in sorted(segments, key=lambda x: (x["start_s"], x["end_s"]))
        if s["role"] in {"teacher", "student"} and s["end_s"] > s["start_s"]
    ]
    cleaned = []
    cursor = 0.0
    for s in speech:
        a = max(float(s["start_s"]), cursor)
        b = float(s["end_s"])
        if b <= a + 1e-3:
            continue
        if a > cursor + 1e-3:
            cleaned.append({"start_s": cursor, "end_s": a, "label": "silence"})
        label = "T" if s["role"] == "teacher" else "S1"
        cleaned.append(
            {
                "start_s": round(a, 3),
                "end_s": round(b, 3),
                "label": label,
                "text": s["text"],
            }
        )
        cursor = b
    if cursor < end_range - 1e-3:
        cleaned.append({"start_s": round(cursor, 3), "end_s": end_range, "label": "silence"})

    with (LABELS / f"{rid}.turns.jsonl").open("w", encoding="utf-8") as f:
        for row in cleaned:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (LABELS / f"{rid}.questions.jsonl").open("w", encoding="utf-8") as f:
        for s in segments:
            if not s["is_question"] or s["role"] not in {"teacher", "student"}:
                continue
            f.write(
                json.dumps(
                    {
                        "start_s": s["start_s"],
                        "end_s": s["end_s"],
                        "label": "T" if s["role"] == "teacher" else "S1",
                        "text": s["text"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    teach = sum(s["end_s"] - s["start_s"] for s in segments if s["role"] == "teacher")
    stud = sum(s["end_s"] - s["start_s"] for s in segments if s["role"] == "student")
    unc = sum(s["end_s"] - s["start_s"] for s in segments if s["role"] == "uncertain")
    qt = sum(1 for s in segments if s["is_question"] and s["role"] == "teacher")
    qs = sum(1 for s in segments if s["is_question"] and s["role"] == "student")
    summary = {
        "rid": rid,
        "n_segments": len(segments),
        "teacher_talk_s": round(teach, 3),
        "student_talk_s": round(stud, 3),
        "uncertain_talk_s": round(unc, 3),
        "teacher_questions": qt,
        "student_questions": qs,
        "path": str(out),
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    build(
        "oer_classroom_5min",
        max_end=256.5,
        note=(
            "Excluded ASR milk-token hallucination after ~256.5s. "
            "Classroom audio is lively whole-class dialogue; many pupil answers are "
            "brief and overlapping — student IDs collapsed to student_unknown."
        ),
    )
    build(
        "oer_classroom_longer",
        max_end=None,
        note=(
            "Group-work segment has far-field chatter and heavy teacher scaffolding. "
            "Individual student identity often unclear → student_unknown. "
            "Accuracy for student count should be treated cautiously."
        ),
    )
