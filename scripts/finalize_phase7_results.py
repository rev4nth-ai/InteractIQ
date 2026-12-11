#!/usr/bin/env python3
"""Compile measured Phase 7 results into reports/phase7_results.json + summary md."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def eval_block(eval_path: Path, result_path: Path) -> dict:
    e = load(eval_path)
    r = load(result_path)
    meta = r.get("meta") or {}
    m = r.get("metrics") or {}
    return {
        "result_json": str(result_path.as_posix()),
        "eval_json": str(eval_path.as_posix()),
        "audio_duration_s": meta.get("audio_duration_s") or meta.get("duration_s"),
        "pipeline_realtime_factor": meta.get("pipeline_realtime_factor"),
        "eval_realtime_factor": e.get("realtime_factor"),
        "speaker_count_pred": e.get("speaker_count_pred"),
        "speaker_count_gt": e.get("speaker_count_gt"),
        "speaker_count_error": e.get("speaker_count_error"),
        "speaker_count_method": e.get("speaker_count_method"),
        "der_like": e.get("der"),
        "der_components": e.get("der_components"),
        "der_caveat": "Project frame-based DER-like score; not NIST DER.",
        "teacher_talk_pred_s": e.get("teacher_talk_pred_s"),
        "teacher_talk_gt_s": e.get("teacher_talk_gt_s"),
        "teacher_talk_abs_error_s": e.get("teacher_talk_abs_error_s"),
        "teacher_talk_rel_error": e.get("teacher_talk_rel_error"),
        "questions_teacher": e.get("questions_teacher"),
        "questions_student": e.get("questions_student"),
        "teacher_rule": e.get("teacher_rule"),
        "mapping": e.get("mapping"),
        "pipeline_talk": {
            "teacher_talk_s": m.get("teacher_talk_s"),
            "student_talk_s": m.get("student_talk_s"),
            "silence_s": m.get("silence_s"),
            "teacher_talk_pct": m.get("teacher_talk_pct"),
            "student_talk_pct": m.get("student_talk_pct"),
            "silence_pct": m.get("silence_pct"),
            "questions_teacher": m.get("questions_teacher"),
            "questions_student": m.get("questions_student"),
        },
        "n_speakers_pipeline": len(r.get("speakers") or []),
        "n_questions_pipeline": len(r.get("questions") or []),
    }


def main() -> int:
    specs = {
        "yt_rec_a": {
            "profile": "teacher_led",
            "auto_result": ROOT / "outputs/yt_rec_a/result.json",
            "auto_eval": ROOT / "results/phase7_yt_rec_a_auto/yt_rec_a_eval.json",
            "fixed2_result": ROOT / "outputs/phase7/yt_rec_a_fixed2/yt_rec_a/result.json",
            "fixed2_eval": ROOT / "results/phase7_yt_rec_a_fixed2/yt_rec_a_eval.json",
        },
        "yt_rec_b": {
            "profile": "interactive_qa",
            "auto_result": ROOT / "outputs/phase7/yt_rec_b_auto/yt_rec_b/result.json",
            "auto_eval": ROOT / "results/phase7_yt_rec_b_auto/yt_rec_b_eval.json",
            "fixed2_result": ROOT / "outputs/phase7/yt_rec_b_fixed2/yt_rec_b/result.json",
            "fixed2_eval": ROOT / "results/phase7_yt_rec_b_fixed2/yt_rec_b_eval.json",
        },
        "yt_rec_c": {
            "profile": "multi_speaker_discussion",
            "auto_result": ROOT / "outputs/phase7/yt_rec_c_auto/yt_rec_c/result.json",
            "auto_eval": ROOT / "results/phase7_yt_rec_c_auto/yt_rec_c_eval.json",
            "fixed2_result": ROOT / "outputs/phase7/yt_rec_c_fixed2/yt_rec_c/result.json",
            "fixed2_eval": ROOT / "results/phase7_yt_rec_c_fixed2/yt_rec_c_eval.json",
        },
    }

    missing = []
    recordings = {}
    for rid, sp in specs.items():
        for k in ("auto_result", "auto_eval", "fixed2_result", "fixed2_eval"):
            if not sp[k].is_file():
                missing.append(str(sp[k]))
        if missing:
            continue
        auto = eval_block(sp["auto_eval"], sp["auto_result"])
        fixed2 = eval_block(sp["fixed2_eval"], sp["fixed2_result"])
        recordings[rid] = {
            "profile": sp["profile"],
            "clip_duration_s": 600,
            "labels": "OCW-SRT transcript-derived (not model predictions)",
            "auto": auto,
            "fixed2": fixed2,
            "ablation_a1": {
                "speaker_count_auto": auto["speaker_count_pred"],
                "speaker_count_fixed2": fixed2["speaker_count_pred"],
                "der_like_auto": auto["der_like"],
                "der_like_fixed2": fixed2["der_like"],
                "teacher_talk_abs_error_auto": auto["teacher_talk_abs_error_s"],
                "teacher_talk_abs_error_fixed2": fixed2["teacher_talk_abs_error_s"],
                "q_teacher_f1_auto": (auto.get("questions_teacher") or {}).get("f1"),
                "q_teacher_f1_fixed2": (fixed2.get("questions_teacher") or {}).get("f1"),
                "q_student_f1_auto": (auto.get("questions_student") or {}).get("f1"),
                "q_student_f1_fixed2": (fixed2.get("questions_student") or {}).get("f1"),
            },
        }

    if missing:
        print("MISSING:")
        for m in missing:
            print(" ", m)
        return 2

    out = {
        "phase": "7",
        "status": "measured_complete",
        "compiled_at_utc": datetime.now(timezone.utc).isoformat(),
        "device": "cpu",
        "asr_mode": "full_file",
        "asr_model": "nano",
        "clip_seconds": 600,
        "fabricated_scores": False,
        "der_note": "DER-like is project frame-based; do not equate to NIST DER.",
        "recordings": recordings,
    }
    out_path = REPORTS / "phase7_results.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Phase 7 — Evaluation summary (measured)",
        "",
        f"**Compiled:** {out['compiled_at_utc']}",
        "**Device:** CPU · **ASR:** full_file nano · **Clip:** 600 s each",
        "",
        "> DER-like is the project's frame-based score (collar 0.25 s). **Not** NIST DER.",
        "",
        "## Status board",
        "",
        "| Work item | Status |",
        "|-----------|--------|",
        "| YouTube/OCW discovery + selection | Completed |",
        "| Local mono 16 kHz WAVs | Completed |",
        "| GT labels ≥10 min (OCW transcript-timed) | Completed |",
        "| Analyze A/B/C auto + fixed2 | Completed |",
        "| Eval + A1 ablation | Completed |",
        "",
        "## Measured results",
        "",
        "| Rec | Mode | RTF | Spk p/g | DER-like | T talk \|err\| (rel) | Q-T F1 | Q-S F1 |",
        "|-----|------|-----|---------|----------|---------------------|--------|--------|",
    ]
    for rid, rec in recordings.items():
        for mode in ("auto", "fixed2"):
            b = rec[mode]
            qt = b.get("questions_teacher") or {}
            qs = b.get("questions_student") or {}
            lines.append(
                f"| {rid} | {mode} | {b.get('pipeline_realtime_factor'):.3f} | "
                f"{b.get('speaker_count_pred')}/{b.get('speaker_count_gt')} | "
                f"{b.get('der_like'):.3f} | "
                f"{b.get('teacher_talk_abs_error_s'):.1f}s ({b.get('teacher_talk_rel_error'):.3f}) | "
                f"{qt.get('f1', 0):.3f} | {qs.get('f1', 0):.3f} |"
            )

    lines.extend(
        [
            "",
            "## A1 ablation notes",
            "",
            "Compare auto vs fixed2 rows per recording in the table above "
            "(same audio + labels).",
            "",
            f"Raw JSON: `{out_path.as_posix()}`",
            "",
        ]
    )
    summary = REPORTS / "phase7_evaluation_summary.md"
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    print(f"Wrote {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
