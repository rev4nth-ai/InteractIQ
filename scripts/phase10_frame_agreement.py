#!/usr/bin/env python3
"""Compute frame-role agreement + unassigned speech for Phase 10 results."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> int:
    out = {}
    for rid in ("yt_rec_a", "yt_rec_b", "yt_rec_c"):
        result_path = ROOT / "outputs" / "phase10" / rid / "result.json"
        turns_path = ROOT / "labels" / f"{rid}.turns.jsonl"
        if not result_path.is_file() or not turns_path.is_file():
            continue
        pred = json.loads(result_path.read_text(encoding="utf-8"))
        turns = load_jsonl(turns_path)
        meta = json.loads((ROOT / "labels" / f"{rid}.meta.json").read_text(encoding="utf-8"))
        start = float(meta["labelled_range"]["start_s"])
        end = float(meta["labelled_range"]["end_s"])
        step = 0.25
        n = int((end - start) / step)
        gt = ["silence"] * n
        for t in turns:
            i0 = max(0, int((t["start_s"] - start) / step))
            i1 = min(n, int((t["end_s"] - start) / step))
            lab = t["label"]
            role = "teacher" if lab == "T" else ("student" if lab == "S" else "silence")
            for i in range(i0, i1):
                gt[i] = role
        pr = ["silence"] * n
        for seg in pred.get("timeline") or []:
            i0 = max(0, int((seg["start_s"] - start) / step))
            i1 = min(n, int((float(seg["end_s"]) - start) / step))
            role = seg.get("role") or "silence"
            if role not in {"teacher", "student", "silence", "unassigned"}:
                role = "silence"
            if role == "unassigned":
                role = "silence"  # count as non-teacher/student for agreement
            for i in range(i0, i1):
                pr[i] = role
        agree = sum(1 for a, b in zip(gt, pr) if a == b) / n if n else 0.0
        unassigned_s = sum(
            max(0.0, float(s["end_s"]) - float(s["start_s"]))
            for s in pred.get("timeline") or []
            if s.get("role") == "unassigned"
        )
        false_student_s = sum(
            max(0.0, float(s["end_s"]) - float(s["start_s"]))
            for s in pred.get("timeline") or []
            if s.get("role") == "student"
        )
        out[rid] = {
            "frame_role_agreement": round(agree, 4),
            "unassigned_speech_s": round(unassigned_s, 3),
            "pred_student_speech_s": round(false_student_s, 3),
            "metrics": pred.get("metrics"),
            "speakers": pred.get("speakers"),
            "pipeline_rtf": pred.get("meta", {}).get("pipeline_realtime_factor"),
        }
    path = ROOT / "reports" / "phase10_frame_agreement.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
