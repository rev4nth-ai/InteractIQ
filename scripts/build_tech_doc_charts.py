"""Generate evaluation charts for InteractIQ technical documentation (read-only data)."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "documentation" / "assets" / "charts"
EVAL = ROOT / "results" / "phase11"
NAVY = "#0B1F33"
BLUE = "#1F4E79"
CYAN = "#2E86AB"
GRAY = "#5C6B7A"


def load_eval(rid: str) -> dict:
    return json.loads((EVAL / rid / f"{rid}_eval.json").read_text(encoding="utf-8"))


def style():
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.edgecolor": NAVY,
            "axes.labelcolor": NAVY,
            "xtick.color": NAVY,
            "ytick.color": NAVY,
            "figure.facecolor": "white",
            "axes.facecolor": "#F7F9FC",
            "axes.grid": True,
            "grid.color": "#D9E2EC",
            "grid.linewidth": 0.6,
        }
    )


def chart_der():
    style()
    ids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    labels = ["Recording A", "Recording B", "Recording C"]
    ders = [load_eval(i)["der"] for i in ids]
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    bars = ax.bar(labels, ders, color=[BLUE, CYAN, NAVY], width=0.55)
    ax.set_ylabel("DER-like (collar 0.25 s)")
    ax.set_title("Diarization Error Rate (frame-level, non-NIST)")
    ax.set_ylim(0, 0.45)
    for b, v in zip(bars, ders):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.01, f"{v:.3f}", ha="center", va="bottom", fontsize=10, color=NAVY)
    fig.tight_layout()
    fig.savefig(OUT / "phase11_der.png", dpi=160)
    plt.close(fig)


def chart_teacher_error():
    style()
    ids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    labels = ["Recording A", "Recording B", "Recording C"]
    errs = [load_eval(i)["teacher_talk_abs_error_s"] for i in ids]
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    bars = ax.bar(labels, errs, color=[BLUE, CYAN, NAVY], width=0.55)
    ax.set_ylabel("Absolute error (seconds)")
    ax.set_title("Teacher Talk-Time Absolute Error")
    ax.set_ylim(0, 100)
    for b, v in zip(bars, errs):
        ax.text(b.get_x() + b.get_width() / 2, v + 2, f"{v:.1f}s", ha="center", va="bottom", fontsize=10, color=NAVY)
    fig.tight_layout()
    fig.savefig(OUT / "phase11_teacher_talk_error.png", dpi=160)
    plt.close(fig)


def chart_question_f1():
    style()
    ids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    labels = ["A", "B", "C"]
    qt = [load_eval(i)["questions_teacher"]["f1"] for i in ids]
    qs = [load_eval(i)["questions_student"]["f1"] for i in ids]
    x = range(len(labels))
    w = 0.35
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    ax.bar([i - w / 2 for i in x], qt, width=w, label="Teacher Q F1", color=BLUE)
    ax.bar([i + w / 2 for i in x], qs, width=w, label="Student Q F1", color=CYAN)
    ax.set_xticks(list(x), labels)
    ax.set_ylabel("F1")
    ax.set_ylim(0, 1.05)
    ax.set_title("Question Detection F1")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "phase11_question_f1.png", dpi=160)
    plt.close(fig)


def chart_speakers():
    style()
    ids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    labels = ["Recording A", "Recording B", "Recording C"]
    pred = [load_eval(i)["speaker_count_pred"] for i in ids]
    gt = [load_eval(i)["speaker_count_gt"] for i in ids]
    x = range(len(labels))
    w = 0.35
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    ax.bar([i - w / 2 for i in x], gt, width=w, label="Ground truth", color=GRAY)
    ax.bar([i + w / 2 for i in x], pred, width=w, label="Predicted", color=BLUE)
    ax.set_xticks(list(x), labels)
    ax.set_ylabel("Speaker count")
    ax.set_ylim(0, 4)
    ax.set_title("Predicted vs Ground-Truth Speakers")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "phase11_speaker_counts.png", dpi=160)
    plt.close(fig)


def chart_p10_p11_compare():
    """Values from reports/phase11_final_report.md comparison table."""
    style()
    metrics = ["DER A", "DER B", "DER C", "T-err A", "T-err B", "T-err C"]
    # Normalize for dual scale: DER as-is, talk err /100
    p10 = [0.146, 0.271, 0.301, 0.650, 0.831, 0.447]
    p11 = [0.146, 0.287, 0.300, 0.620, 0.810, 0.358]
    display = ["DER A", "DER B", "DER C", "T|err|/100 A", "T|err|/100 B", "T|err|/100 C"]
    x = range(len(display))
    w = 0.35
    fig, ax = plt.subplots(figsize=(8.5, 4.0))
    ax.bar([i - w / 2 for i in x], p10, width=w, label="Phase 10", color=GRAY)
    ax.bar([i + w / 2 for i in x], p11, width=w, label="Phase 11", color=BLUE)
    ax.set_xticks(list(x), display, rotation=20, ha="right")
    ax.set_title("Previous baseline vs final system (DER; teacher |err| /100)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "phase10_vs_phase11.png", dpi=160)
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    chart_der()
    chart_teacher_error()
    chart_question_f1()
    chart_speakers()
    chart_p10_p11_compare()
    print("charts_written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
