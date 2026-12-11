#!/usr/bin/env python3
"""Phase 9 accuracy spot-check: pred vs GT + independent annotation notes."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def main() -> int:
    pred = json.loads((ROOT / "outputs" / "yt_rec_a" / "result.json").read_text(encoding="utf-8"))
    turns = load_jsonl(ROOT / "labels" / "yt_rec_a.turns.jsonl")
    gt_q = load_jsonl(ROOT / "labels" / "yt_rec_a.questions.jsonl")
    qs = pred.get("questions") or []

    # Frame-ish role agreement on 0.25s grid over labelled range
    dur = 600.0
    step = 0.25
    n = int(dur / step)
    gt_role = ["silence"] * n
    for t in turns:
        i0 = int(t["start_s"] / step)
        i1 = int(t["end_s"] / step)
        lab = t["label"]
        role = "teacher" if lab == "T" else ("student" if lab == "S" else "silence")
        for i in range(max(0, i0), min(n, i1)):
            gt_role[i] = role
    pred_role = ["silence"] * n
    for seg in pred.get("timeline") or []:
        i0 = int(seg["start_s"] / step)
        i1 = int(float(seg["end_s"]) / step)
        role = seg.get("role") or "silence"
        if role not in {"teacher", "student", "silence"}:
            role = "silence"
        for i in range(max(0, i0), min(n, i1)):
            pred_role[i] = role

    agree = sum(1 for a, b in zip(gt_role, pred_role) if a == b)
    teacher_gt = sum(1 for r in gt_role if r == "teacher")
    teacher_pred = sum(1 for r in pred_role if r == "teacher")
    student_pred = sum(1 for r in pred_role if r == "student")
    silence_gt = sum(1 for r in gt_role if r == "silence")
    silence_pred = sum(1 for r in pred_role if r == "silence")

    # Regions where pred says student but GT says teacher/silence
    student_fp_windows = []
    i = 0
    while i < n:
        if pred_role[i] == "student" and gt_role[i] != "student":
            j = i
            while j < n and pred_role[j] == "student" and gt_role[j] != "student":
                j += 1
            student_fp_windows.append((i * step, j * step, gt_role[i]))
            i = j
        else:
            i += 1

    # Question overlap vs GT (IoU-ish start proximity 15s)
    matched = []
    used = set()
    for q in qs:
        qs_ = float(q.get("start_s", q.get("start", 0)))
        qe = float(q.get("end_s", q.get("end", qs_)))
        best = None
        for gi, g in enumerate(gt_q):
            if gi in used:
                continue
            ov = overlap(qs_, qe, g["start_s"], g["end_s"])
            if ov <= 0 and abs(qs_ - g["start_s"]) > 15:
                continue
            score = ov + (1.0 if abs(qs_ - g["start_s"]) < 10 else 0)
            if best is None or score > best[0]:
                best = (score, gi, g, ov)
        if best and (best[3] > 0 or abs(qs_ - best[2]["start_s"]) < 10):
            used.add(best[1])
            matched.append((q, best[2], best[3]))

    out = {
        "recording_id": "yt_rec_a",
        "frame_role_agreement": round(agree / n, 4),
        "teacher_frames_gt": teacher_gt,
        "teacher_frames_pred": teacher_pred,
        "student_frames_pred": student_pred,
        "silence_frames_gt": silence_gt,
        "silence_frames_pred": silence_pred,
        "student_fp_windows_vs_gt": [
            {"start_s": a, "end_s": b, "gt_role_at_start": g} for a, b, g in student_fp_windows
        ],
        "pred_questions": [
            {
                "start_s": q.get("start_s", q.get("start")),
                "end_s": q.get("end_s", q.get("end")),
                "role": q.get("role"),
                "text": (q.get("text") or "")[:160],
            }
            for q in qs
        ],
        "gt_questions": gt_q,
        "question_matches": [
            {
                "pred_start": m[0].get("start_s", m[0].get("start")),
                "pred_role": m[0].get("role"),
                "pred_text": (m[0].get("text") or "")[:120],
                "gt_start": m[1]["start_s"],
                "gt_label": m[1]["label"],
                "gt_text": (m[1].get("text") or "")[:120],
                "overlap_s": round(m[2], 3),
            }
            for m in matched
        ],
        "metrics_from_result": pred.get("metrics"),
        "speakers": pred.get("speakers"),
    }
    path = ROOT / "reports" / "phase9_accuracy_spotcheck.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in out if k not in {"pred_questions", "gt_questions", "question_matches"}}, indent=2))
    print("Wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
