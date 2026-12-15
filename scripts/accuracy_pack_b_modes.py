#!/usr/bin/env python3
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from phase12_experiments import recluster_eval

rows = []
for mode in ("legacy", "teacher_first"):
    r = recluster_eval(
        "yt_rec_b",
        window_s=1.5,
        hop_s=0.75,
        diarization_mode=mode,
        speaker_count="auto",
        speech_recovery=True,
        tag=f"acc_b_{mode}",
        question_method="text",
    )
    rows.append(
        {
            "mode": mode,
            "der": r.get("der"),
            "teach_err_s": r.get("teacher_talk_abs_error_s"),
            "student_talk_s": r.get("student_talk_s"),
            "num_students": r.get("num_students"),
            "q_t_f1": r.get("q_t_f1"),
            "q_s_f1": r.get("q_s_f1"),
            "k_pred": r.get("k_pred"),
        }
    )
    print(json.dumps(rows[-1], indent=2))

out = ROOT / "evaluation" / "accuracy_pack" / "b_mode_compare.json"
out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
print("Wrote", out)
