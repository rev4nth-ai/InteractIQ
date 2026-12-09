#!/usr/bin/env python3
"""CLI wrapper: python scripts/evaluate.py result.json --labels-dir labels --out-dir results."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running without install when repo root is cwd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from classroom_analytics.pipeline.eval_metrics import (  # noqa: E402
    evaluate_result,
    format_report_text,
    write_results_tables,
)
import json  # noqa: E402


def main() -> int:
    import argparse

    p = argparse.ArgumentParser(description="Evaluate classroom-analytics result.json vs labels")
    p.add_argument("result_json", type=Path)
    p.add_argument("--labels-dir", type=Path, default=Path("labels"))
    p.add_argument("--out-dir", type=Path, default=Path("results"))
    p.add_argument("--collar", type=float, default=0.25)
    args = p.parse_args()

    result = json.loads(args.result_json.read_text(encoding="utf-8"))
    report = evaluate_result(result, labels_dir=args.labels_dir, collar_s=args.collar)
    print(format_report_text(report))
    jpath, mpath = write_results_tables(report, args.out_dir)
    print(f"\nWrote {jpath}")
    print(f"Wrote {mpath}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
