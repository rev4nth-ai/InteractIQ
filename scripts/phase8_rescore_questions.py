#!/usr/bin/env python3
"""Re-run Phase-8 question detector on existing result.json (no ASR re-run)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from classroom_analytics.pipeline.eval_metrics import evaluate_result, write_results_tables
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.word_assign import AssignedWord


def words_from_result(doc: dict) -> list[AssignedWord]:
    out: list[AssignedWord] = []
    for w in doc.get("words") or []:
        out.append(
            AssignedWord(
                text=w["text"],
                start_s=float(w["start_s"]),
                end_s=float(w["end_s"]),
                language=w.get("language") or "en",
                speaker_id=w.get("speaker_id") or "UNKNOWN",
                role=w.get("role") or "unknown",
            )
        )
    return out


def main() -> int:
    specs = [
        ("yt_rec_a", "auto", ROOT / "outputs/yt_rec_a/result.json"),
        ("yt_rec_a", "fixed2", ROOT / "outputs/phase7/yt_rec_a_fixed2/yt_rec_a/result.json"),
        ("yt_rec_b", "auto", ROOT / "outputs/phase7/yt_rec_b_auto/yt_rec_b/result.json"),
        ("yt_rec_b", "fixed2", ROOT / "outputs/phase7/yt_rec_b_fixed2/yt_rec_b/result.json"),
        ("yt_rec_c", "auto", ROOT / "outputs/phase7/yt_rec_c_auto/yt_rec_c/result.json"),
        ("yt_rec_c", "fixed2", ROOT / "outputs/phase7/yt_rec_c_fixed2/yt_rec_c/result.json"),
    ]
    summary = []
    for rid, mode, path in specs:
        if not path.is_file():
            print("MISSING", path)
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        assigned = words_from_result(doc)
        qs = detect_questions(assigned)
        doc["questions"] = [q.to_dict() for q in qs]
        # refresh question counts in metrics
        m = doc.get("metrics") or {}
        m["questions_teacher"] = sum(1 for q in qs if q.asker_role == "teacher")
        m["questions_student"] = sum(1 for q in qs if q.asker_role == "student")
        doc["metrics"] = m
        out_dir = ROOT / "outputs" / "phase8" / f"{rid}_{mode}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_json = out_dir / "result.json"
        out_json.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        report = evaluate_result(doc, labels_dir=ROOT / "labels")
        write_results_tables(report, ROOT / "results" / f"phase8_{rid}_{mode}")
        summary.append(
            {
                "recording_id": rid,
                "mode": mode,
                "n_questions": len(qs),
                "der_like": report.der,
                "q_teacher_f1": report.questions_teacher.f1,
                "q_student_f1": report.questions_student.f1,
                "q_teacher": {
                    "precision": report.questions_teacher.precision,
                    "recall": report.questions_teacher.recall,
                    "f1": report.questions_teacher.f1,
                    "tp": report.questions_teacher.tp,
                    "fp": report.questions_teacher.fp,
                    "fn": report.questions_teacher.fn,
                },
                "q_student": {
                    "precision": report.questions_student.precision,
                    "recall": report.questions_student.recall,
                    "f1": report.questions_student.f1,
                    "tp": report.questions_student.tp,
                    "fp": report.questions_student.fp,
                    "fn": report.questions_student.fn,
                },
            }
        )
        print(
            f"{rid}/{mode}: Q={len(qs)} T-F1={report.questions_teacher.f1:.3f} "
            f"S-F1={report.questions_student.f1:.3f}"
        )
    out = ROOT / "reports" / "phase8_question_rescore.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
