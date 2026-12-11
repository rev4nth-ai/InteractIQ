#!/usr/bin/env python3
"""
Read-only ASR quality / VAD coverage audit over existing fixtures + bench outputs.

Writes reports/asr_quality_vad_audit_raw.json (no pipeline algorithm changes).
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from classroom_analytics.audio import load_wav  # noqa: E402
from classroom_analytics.constants import SAMPLE_RATE_HZ  # noqa: E402
from classroom_analytics.language_tags import (  # noqa: E402
    dominant_unsupported_script,
    script_name,
    tag_language_for_text,
)
from classroom_analytics.pipeline.asr import pad_speech_intervals  # noqa: E402
from classroom_analytics.pipeline.vad import run_vad  # noqa: E402


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff\u3040-\u30ff]+", "", t.lower())


def _load_words(path: Path) -> list[dict]:
    words = []
    if not path.is_file():
        return words
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        words.append(json.loads(line))
    return words


def _word_bag(words: list[dict]) -> Counter:
    return Counter(_norm(w["text"]) for w in words if _norm(w["text"]))


def _repeated_phrases(words: list[dict], min_len: int = 2, min_repeats: int = 3) -> list[dict]:
    toks = [_norm(w["text"]) for w in words if _norm(w["text"])]
    found: list[dict] = []
    # consecutive identical tokens
    run_tok = None
    run_n = 0
    for t in toks:
        if t == run_tok:
            run_n += 1
        else:
            if run_tok and run_n >= min_repeats:
                found.append({"type": "consecutive_token", "token": run_tok, "count": run_n})
            run_tok = t
            run_n = 1
    if run_tok and run_n >= min_repeats:
        found.append({"type": "consecutive_token", "token": run_tok, "count": run_n})

    # bigrams
    bigrams = [f"{toks[i]} {toks[i+1]}" for i in range(len(toks) - 1)]
    for bg, n in Counter(bigrams).items():
        if n >= min_repeats and len(bg) >= min_len:
            found.append({"type": "bigram", "phrase": bg, "count": n})
    return found


def _boundary_analysis(
    words: list[dict],
    intervals: list[tuple[float, float]],
    *,
    edge_s: float = 0.25,
) -> dict:
    """Words near padded-interval edges; possible clips / dups."""
    if not intervals:
        return {"near_start": [], "near_end": [], "outside_intervals": []}
    near_start = []
    near_end = []
    outside = []
    for w in words:
        mid = 0.5 * (float(w["start_s"]) + float(w["end_s"]))
        in_any = False
        for a, b in intervals:
            if a - 1e-3 <= mid <= b + 1e-3:
                in_any = True
                if mid - a <= edge_s:
                    near_start.append(
                        {"text": w["text"], "start_s": w["start_s"], "interval": [a, b]}
                    )
                if b - mid <= edge_s:
                    near_end.append(
                        {"text": w["text"], "start_s": w["start_s"], "interval": [a, b]}
                    )
        if not in_any:
            outside.append({"text": w["text"], "start_s": w["start_s"], "end_s": w["end_s"]})
    return {
        "near_start": near_start[:40],
        "near_end": near_end[:40],
        "outside_intervals": outside[:40],
        "n_near_start": len(near_start),
        "n_near_end": len(near_end),
        "n_outside": len(outside),
    }


def _script_stats(text: str) -> dict:
    counts: Counter[str] = Counter()
    for ch in text:
        s = script_name(ch)
        if s:
            counts[s] += 1
    return dict(counts.most_common(10))


def analyze_fixture(name: str, wav_path: Path, bench_root: Path, pad_s: float = 0.15) -> dict:
    audio = load_wav(wav_path)
    dur = audio.duration_s
    vad = run_vad(audio.waveform, audio.sample_rate)
    segs = [(s.start_s, s.end_s) for s in vad]
    speech_s = sum(b - a for a, b in segs)
    short = [s for s in segs if (s[1] - s[0]) < 0.5]
    gaps = []
    ordered = sorted(segs)
    for i in range(len(ordered) - 1):
        gaps.append(ordered[i + 1][0] - ordered[i][1])

    padded = pad_speech_intervals(segs, pad_s=pad_s, duration_s=dur)
    gated_s = sum(b - a for a, b in padded)

    # Load transcripts from prior bench if present
    full_dir = bench_root / f"vadcmp_full_file_{wav_path.stem}"
    seg_dir = bench_root / f"vadcmp_per_segment_{wav_path.stem}"
    full_words = _load_words(full_dir / "transcript.jsonl")
    seg_words = _load_words(seg_dir / "transcript.jsonl")
    full_bag = _word_bag(full_words)
    seg_bag = _word_bag(seg_words)
    both = full_bag & seg_bag
    only_full = full_bag - seg_bag
    only_seg = seg_bag - full_bag

    full_text = " ".join(w["text"] for w in full_words)
    seg_text = " ".join(w["text"] for w in seg_words)

    # Per-segment first/last words relative to each raw VAD interval
    seg_edges = []
    for a, b in ordered:
        in_seg = [
            w
            for w in seg_words
            if float(w["start_s"]) >= a - 0.05 and float(w["end_s"]) <= b + 0.35
        ]
        if not in_seg:
            seg_edges.append(
                {
                    "interval": [a, b],
                    "first": None,
                    "last": None,
                    "n_words": 0,
                    "empty_after_asr": True,
                }
            )
            continue
        seg_edges.append(
            {
                "interval": [a, b],
                "first": {"text": in_seg[0]["text"], "start_s": in_seg[0]["start_s"]},
                "last": {"text": in_seg[-1]["text"], "start_s": in_seg[-1]["start_s"]},
                "n_words": len(in_seg),
                "empty_after_asr": False,
            }
        )

    # Language tagging diagnostics on stored text (as if declared en / zh / auto)
    lang_diag = {
        "declared_en_tag": tag_language_for_text(full_text, "en"),
        "declared_zh_tag": tag_language_for_text(full_text, "zh"),
        "declared_auto_tag": tag_language_for_text(full_text, None),
        "dominant_unsupported_script": dominant_unsupported_script(full_text),
        "script_counts_full": _script_stats(full_text),
        "script_counts_seg": _script_stats(seg_text),
        "full_word_languages": dict(Counter(w.get("language", "?") for w in full_words)),
        "seg_word_languages": dict(Counter(w.get("language", "?") for w in seg_words)),
        "full_unsupported_word_count": sum(
            1 for w in full_words if w.get("language") == "unsupported"
        ),
        "seg_unsupported_word_count": sum(
            1 for w in seg_words if w.get("language") == "unsupported"
        ),
    }

    # Words in full_file whose midpoint falls in silence (outside raw VAD) — hallucination candidates
    hall_cands = []
    for w in full_words:
        mid = 0.5 * (float(w["start_s"]) + float(w["end_s"]))
        in_speech = any(a <= mid <= b for a, b in ordered)
        if not in_speech:
            hall_cands.append(
                {
                    "text": w["text"],
                    "start_s": w["start_s"],
                    "end_s": w["end_s"],
                    "language": w.get("language"),
                }
            )

    # Missed speech heuristic: VAD interval with no overlapping gated words,
    # while full_file has words overlapping the same interval
    missed = []
    for a, b in ordered:
        seg_hit = [
            w
            for w in seg_words
            if not (float(w["end_s"]) < a or float(w["start_s"]) > b)
        ]
        full_hit = [
            w
            for w in full_words
            if not (float(w["end_s"]) < a or float(w["start_s"]) > b)
        ]
        if full_hit and not seg_hit:
            missed.append(
                {
                    "interval": [a, b],
                    "full_words": [w["text"] for w in full_hit[:12]],
                    "n_full": len(full_hit),
                }
            )

    return {
        "file": name,
        "duration_s": dur,
        "sample_rate": audio.sample_rate,
        "vad": {
            "num_intervals": len(segs),
            "speech_s": speech_s,
            "speech_ratio": speech_s / dur if dur else None,
            "very_short_lt_0_5s": len(short),
            "short_intervals": [{"start_s": a, "end_s": b, "dur_s": b - a} for a, b in short],
            "gaps_s": gaps,
            "gap_mean_s": (sum(gaps) / len(gaps)) if gaps else None,
            "gap_max_s": max(gaps) if gaps else None,
            "intervals": [{"start_s": a, "end_s": b, "dur_s": b - a} for a, b in ordered],
        },
        "padded": {
            "pad_s": pad_s,
            "num_intervals": len(padded),
            "gated_audio_s": gated_s,
            "retained_pct_of_file": 100.0 * gated_s / dur if dur else None,
            "retained_pct_of_speech": 100.0 * gated_s / speech_s if speech_s else None,
            "intervals": [{"start_s": a, "end_s": b} for a, b in padded],
        },
        "transcripts": {
            "full_file": {
                "path": str(full_dir / "transcript.jsonl"),
                "n_words": len(full_words),
                "preview": full_text[:500],
                "repeats": _repeated_phrases(full_words),
            },
            "per_segment": {
                "path": str(seg_dir / "transcript.jsonl"),
                "n_words": len(seg_words),
                "preview": seg_text[:500],
                "repeats": _repeated_phrases(seg_words),
            },
            "overlap": {
                "types_both": len(both),
                "types_only_full": len(only_full),
                "types_only_seg": len(only_seg),
                "only_full_top": only_full.most_common(40),
                "only_seg_top": only_seg.most_common(40),
                "both_top": both.most_common(40),
            },
        },
        "boundary": {
            "per_vad_segment_edges": seg_edges,
            "gated_edge_words": _boundary_analysis(seg_words, padded),
            "full_words_in_silence": {
                "count": len(hall_cands),
                "examples": hall_cands[:40],
            },
            "possible_missed_speech_intervals": missed,
        },
        "language": lang_diag,
    }


def main() -> int:
    fixtures = [
        "opensource_2spk_30s.wav",
        "opensource_2spk_60s.wav",
        "opensource_3spk_40s.wav",
    ]
    bench = ROOT / "outputs" / "_vad_gated_bench"
    out = {
        "note": "Audit uses re-run Silero VAD + existing bench transcripts; no ASR re-inference.",
        "fixtures": [],
    }
    for name in fixtures:
        path = ROOT / "data" / "raw" / name
        if not path.is_file():
            print(f"MISSING {path}", file=sys.stderr)
            return 2
        print(f"Analyzing {name} ...", flush=True)
        out["fixtures"].append(analyze_fixture(name, path, bench))

    dest = ROOT / "reports" / "asr_quality_vad_audit_raw.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {dest}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
