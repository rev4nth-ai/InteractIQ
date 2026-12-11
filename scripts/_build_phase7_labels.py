#!/usr/bin/env python3
"""
Build InteractIQ GT labels from official MIT OCW timed transcripts (SRT/VTT).

Independent of pipeline predictions. Speaker tags come from OCW captions
(PROFESSOR / AUDIENCE / named instructors). Not a substitute for full human
listening QA — documented as transcript-derived labels.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "data" / "raw" / "_staging"
LABELS = ROOT / "labels"
RANGE_END = 600.0
GAP_SILENCE = 0.6  # seconds between cues → insert silence
MERGE_GAP = 0.35  # merge same-speaker cues closer than this


def parse_ts(h: str, mi: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0


def parse_timed_text(path: Path) -> list[tuple[float, float, str]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    # normalize VTT header
    raw = re.sub(r"^WEBVTT.*?\n\n", "", raw, count=1, flags=re.S)
    blocks = re.split(r"\n\s*\n", raw.strip())
    cues: list[tuple[float, float, str]] = []
    time_re = re.compile(
        r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
    )
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        tline = next((ln for ln in lines if "-->" in ln), None)
        if not tline:
            continue
        # strip VTT alignment junk after timestamps
        tline = tline.split(" align:")[0].split(" position:")[0]
        m = time_re.search(tline)
        if not m:
            continue
        start = parse_ts(*m.groups()[:4])
        end = parse_ts(*m.groups()[4:])
        body_lines = []
        seen_t = False
        for ln in lines:
            if "-->" in ln:
                seen_t = True
                continue
            if not seen_t and re.fullmatch(r"\d+", ln):
                continue  # SRT index
            # drop VTT cue settings / tags
            ln = re.sub(r"<[^>]+>", "", ln)
            body_lines.append(ln)
        body = " ".join(body_lines).strip()
        body = re.sub(r"\s+", " ", body)
        if body:
            cues.append((start, end, body))
    cues.sort(key=lambda x: x[0])
    return cues


def map_speaker(body: str, student_map: dict[str, str]) -> tuple[str, str]:
    """Return (label, clean_text)."""
    m = re.match(r"^([A-Z][A-Z0-9 .'\-]{0,40}):\s*(.*)$", body)
    if m:
        who, rest = m.group(1).strip(), m.group(2).strip()
        key = who.upper()
        if key in {"PROFESSOR", "INSTRUCTOR", "TEACHER"} or "FREEMAN" in key or "DEVADAS" in key or "MINSKY" in key:
            return "T", rest or body
        if key.startswith("AUDIENCE") or key.startswith("STUDENT"):
            sid = student_map.setdefault(who, f"S{len(student_map) + 1}")
            return sid, rest or body
        # co-instructor counted as teacher for classroom talk-time (single T)
        if key in {"ERIK DOMANE", "ERIK DEMAINE", "DEMAINE"}:
            return "T", rest or body
        # unknown named speaker → new student bucket
        sid = student_map.setdefault(who, f"S{len(student_map) + 1}")
        return sid, rest or body
    # no tag: assume continuing teacher (OCW default for lecture)
    return "T", body


def cues_to_turns(
    cues: list[tuple[float, float, str]],
    end_s: float,
    *,
    source_start_s: float = 0.0,
) -> tuple[list[dict], list[dict], dict]:
    """
    Build turns for a clip whose WAV starts at source_start_s in the original media.
    Label timestamps are relative to the clip (0 .. end_s).
    """
    student_map: dict[str, str] = {}
    segs: list[tuple[float, float, str, str]] = []  # start,end,label,text
    source_end = source_start_s + end_s
    for start, end, body in cues:
        if end <= source_start_s:
            continue
        if start >= source_end:
            break
        start = max(start, source_start_s) - source_start_s
        end = min(end, source_end) - source_start_s
        if end <= start:
            continue
        # skip pure non-speech markers
        if body.startswith("[") and body.endswith("]") and "INAUDIBLE" not in body.upper():
            if any(x in body.upper() for x in ("LAUGHTER", "APPLAUSE", "MUSIC", "SILENCE")):
                continue
        label, text = map_speaker(body, student_map)
        if not text.strip():
            continue
        segs.append((start, end, label, text))

    # merge same-label adjacent
    merged: list[tuple[float, float, str, str]] = []
    for s, e, lab, text in segs:
        if merged and merged[-1][2] == lab and s - merged[-1][1] <= MERGE_GAP:
            ps, pe, pl, pt = merged[-1]
            merged[-1] = (ps, max(pe, e), pl, (pt + " " + text).strip())
        else:
            merged.append((s, e, lab, text))

    # fill silence and clamp to [0, end_s]
    turns: list[dict] = []
    cursor = 0.0
    for s, e, lab, _text in merged:
        s = max(s, 0.0)
        e = min(e, end_s)
        if e <= s:
            continue
        if s - cursor >= GAP_SILENCE:
            turns.append({"start_s": round(cursor, 2), "end_s": round(s, 2), "label": "silence"})
        elif turns and turns[-1]["label"] == "silence":
            pass
        elif s > cursor and turns and turns[-1]["label"] != "silence":
            # tiny gap: extend previous or insert silence
            if s - cursor >= 0.15:
                turns.append({"start_s": round(cursor, 2), "end_s": round(s, 2), "label": "silence"})
        # avoid overlap: start at cursor if overlapping
        if s < cursor:
            s = cursor
        if e <= s:
            continue
        turns.append({"start_s": round(s, 2), "end_s": round(e, 2), "label": lab})
        cursor = e
    if cursor < end_s - 0.05:
        turns.append({"start_s": round(cursor, 2), "end_s": round(end_s, 2), "label": "silence"})

    # questions from text containing '?'
    questions: list[dict] = []
    for s, e, lab, text in merged:
        if "?" not in text:
            continue
        if lab == "silence":
            continue
        # take span of cue as question utterance
        questions.append(
            {
                "start_s": round(max(0.0, s), 2),
                "end_s": round(min(end_s, e), 2),
                "label": lab if lab == "T" or lab.startswith("S") else "T",
                "text": text[:240],
            }
        )
    return turns, questions, student_map


def write_labels(
    recording_id: str,
    source_path: Path,
    notes: str,
    *,
    source_start_s: float = 0.0,
) -> None:
    cues = parse_timed_text(source_path)
    turns, questions, student_map = cues_to_turns(
        cues, RANGE_END, source_start_s=source_start_s
    )
    meta = {
        "recording_id": recording_id,
        "labelled_range": {"start_s": 0.0, "end_s": RANGE_END},
        "annotator": "OCW-SRT",
        "notes": notes
        + f" Derived from {source_path.name}; source_start_s={source_start_s}; "
        f"student_map={student_map}. "
        "Transcript-timed labels (not model predictions).",
    }
    (LABELS / f"{recording_id}.meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )
    with (LABELS / f"{recording_id}.turns.jsonl").open("w", encoding="utf-8") as f:
        for t in turns:
            f.write(json.dumps(t) + "\n")
    with (LABELS / f"{recording_id}.questions.jsonl").open("w", encoding="utf-8") as f:
        for q in questions:
            f.write(json.dumps(q) + "\n")
    speech = sum(t["end_s"] - t["start_s"] for t in turns if t["label"] != "silence")
    print(
        f"{recording_id}: turns={len(turns)} questions={len(questions)} "
        f"speech_s={speech:.1f} students={student_map}"
    )


def main() -> None:
    # A: teacher-led opening (0–600s); no AUDIENCE in this window per OCW SRT.
    write_labels(
        "yt_rec_a",
        STAGING / "HtSuA80QTyo.srt",
        "MIT 6.006 Lec 1 Peak Finding; clip 0–600s teacher-led; CC BY-NC-SA.",
        source_start_s=0.0,
    )
    # B: interactive window where OCW SRT shows AUDIENCE (≈2205s+).
    write_labels(
        "yt_rec_b",
        STAGING / "-FHm2pQmiSM.srt",
        "MIT 6.003 Signals Lec 1; clip 2100–2700s interactive; CC BY-NC-SA.",
        source_start_s=2100.0,
    )
    # C: Q&A from start. Prefer speaker-tagged SRT if present; else VTT.
    c_src = STAGING / "LuJFPVY1Nzo_speakers.srt"
    if not c_src.is_file() or c_src.stat().st_size < 100:
        c_src = STAGING / "LuJFPVY1Nzo.en.vtt"
    write_labels(
        "yt_rec_c",
        c_src,
        "MIT 6.868J Society of Mind Q&A 1; clip 0–600s; CC BY-NC-SA. "
        "If source lacks AUDIENCE tags, student turns may be incomplete.",
        source_start_s=0.0,
    )


if __name__ == "__main__":
    main()
