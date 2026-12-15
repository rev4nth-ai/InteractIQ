#!/usr/bin/env python3
"""Recluster A/B/C with accuracy pack; compare to Phase 11 baseline evals."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from phase12_experiments import recluster_eval  # noqa: E402


def main() -> None:
    out_dir = ROOT / "evaluation" / "accuracy_pack"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for rid in ("yt_rec_a", "yt_rec_b", "yt_rec_c"):
        row = recluster_eval(
            rid,
            window_s=1.5,
            hop_s=0.75,
            diarization_mode="legacy",
            speaker_count="auto",
            speech_recovery=True,
            tag="accuracy_pack_legacy",
            question_method="text",
        )
        rows.append(row)
        print(json.dumps(row, indent=2))

    # Attach phase11 baselines when present
    for row in rows:
        rid = row["rid"]
        base = ROOT / "reports" / "phase12" / "baseline" / "results_phase11" / rid / f"{rid}_eval.json"
        if not base.is_file():
            base = ROOT / "results" / "phase11" / rid / f"{rid}_eval.json"
        if base.is_file():
            prev = json.loads(base.read_text(encoding="utf-8"))
            row["phase11_der"] = prev.get("der")
            row["phase11_teacher_err_s"] = prev.get("teacher_talk_abs_error_s")
            row["phase11_teacher_err_pct"] = (
                100.0 * float(prev.get("teacher_talk_rel_error") or 0.0)
            )
            row["phase11_q_t_f1"] = (prev.get("questions_teacher") or {}).get("f1")
            row["phase11_q_s_f1"] = (prev.get("questions_student") or {}).get("f1")
            row["phase11_k_pred"] = prev.get("speaker_count_pred")
            row["der_delta"] = (
                None
                if row.get("der") is None or prev.get("der") is None
                else round(float(row["der"]) - float(prev["der"]), 4)
            )
            row["teach_err_delta_s"] = (
                None
                if row.get("teacher_talk_abs_error_s") is None
                or prev.get("teacher_talk_abs_error_s") is None
                else round(
                    float(row["teacher_talk_abs_error_s"])
                    - float(prev["teacher_talk_abs_error_s"]),
                    2,
                )
            )

    path = out_dir / "abc_accuracy_pack.json"
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    md = [
        "# Accuracy pack — A/B/C recluster eval",
        "",
        "Changes: spherical k-means refine, stronger hybrid VAD recovery,",
        "ASR-guided timeline coverage, wider word→speaker silence eps.",
        "",
        "| Rec | DER (new) | DER (P11) | Δ DER | Teach err s (new) | Teach err s (P11) | Δ | Q-t F1 | Q-s F1 | K pred/gt |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in rows:
        md.append(
            f"| {r['rid']} | {r.get('der')} | {r.get('phase11_der')} | {r.get('der_delta')} | "
            f"{r.get('teacher_talk_abs_error_s')} | {r.get('phase11_teacher_err_s')} | "
            f"{r.get('teach_err_delta_s')} | {r.get('q_t_f1')} | {r.get('q_s_f1')} | "
            f"{r.get('k_pred')}/{r.get('k_gt')} |"
        )
    (out_dir / "abc_accuracy_pack.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("Wrote", path)


if __name__ == "__main__":
    main()
