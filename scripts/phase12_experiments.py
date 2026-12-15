#!/usr/bin/env python3
"""Phase 12 experiments: ASR modes, windows, diarization modes, ablations, quant.

Writes under reports/phase12/ — does not overwrite Phase 11 trees.
"""

from __future__ import annotations

import json
import platform
import time
import traceback
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "phase12"
PERF = OUT / "performance"
EVAL_DIR = OUT / "evaluation"
ABL = OUT / "ablation"
LID_DIR = OUT / "language_detection"
TF_DIR = OUT / "teacher_first"


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def peak_rss_mb() -> float:
    p = psutil.Process()
    try:
        return p.memory_info().peak_wset / (1024 * 1024)  # Windows
    except Exception:
        return rss_mb()


def teacher_err_pct(pred_s: float, gt_s: float) -> float | None:
    if gt_s <= 1e-9:
        return None
    return abs(pred_s - gt_s) / gt_s * 100.0


def load_words(path: Path):
    from classroom_analytics.pipeline.asr import Word

    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        words.append(
            Word(
                text=row["text"],
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                language=row.get("language", "en"),
            )
        )
    return words


def word_boundary_stats(words_ff, words_ps, vad_edges: list[float]) -> dict:
    """Compare full_file vs per_segment at VAD edges."""
    ff_texts = [w.text.lower() for w in words_ff]
    ps_texts = [w.text.lower() for w in words_ps]
    # Simple bag overlap
    from collections import Counter

    c_ff, c_ps = Counter(ff_texts), Counter(ps_texts)
    missing = sum((c_ff - c_ps).values())
    dup_extra = sum((c_ps - c_ff).values())

    near_edge_ps = 0
    for w in words_ps:
        mid = 0.5 * (w.start_s + w.end_s)
        if any(abs(mid - e) < 0.08 for e in vad_edges):
            near_edge_ps += 1

    # Timestamp agreement for shared ordered prefix
    n = min(len(words_ff), len(words_ps), 80)
    start_deltas = []
    for i in range(n):
        if words_ff[i].text.lower() == words_ps[i].text.lower():
            start_deltas.append(abs(words_ff[i].start_s - words_ps[i].start_s))
    return {
        "missing_vs_full_file": int(missing),
        "extra_vs_full_file": int(dup_extra),
        "words_near_vad_edge_ps": near_edge_ps,
        "matched_prefix_n": len(start_deltas),
        "median_start_delta_s": float(np.median(start_deltas)) if start_deltas else None,
        "p90_start_delta_s": float(np.percentile(start_deltas, 90)) if start_deltas else None,
    }


def run_asr_bench() -> dict:
    """full_file vs per_segment ASR + light e2e P2 timing on 30s fixture."""
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import (
        load_asr,
        transcribe_segments,
        transcribe_waveform,
        warmup_asr,
    )
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    audio_path = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
    configure_cpu_threads(4)
    rss0 = rss_mb()
    audio = load_wav(audio_path)
    load_asr("nano")
    warmup_asr("nano")

    rows = []
    # --- full_file ---
    t0 = time.perf_counter()
    asr_ff = transcribe_waveform(audio.waveform, asr_model="nano", language="en")
    ff_asr_s = time.perf_counter() - t0
    vad = run_vad(audio.waveform, audio.sample_rate)
    t0 = time.perf_counter()
    out_ff = ROOT / "outputs" / "phase12" / "asr_bench_full" / "opensource_2spk_30s"
    out_ff.mkdir(parents=True, exist_ok=True)
    p2_ff = run_p2(audio, vad, out_ff, recording_id="opensource_2spk_30s", speaker_count="auto")
    ff_pipe_s = ff_asr_s + (time.perf_counter() - t0)
    rows.append(
        {
            "mode": "full_file",
            "asr_wall_s": round(ff_asr_s, 3),
            "asr_rtf": round(ff_asr_s / audio.duration_s, 4),
            "pipeline_asr_plus_p2_s": round(ff_pipe_s, 3),
            "pipeline_rtf": round(ff_pipe_s / audio.duration_s, 4),
            "words": len(asr_ff.words),
            "full_text_chars": len(asr_ff.full_text or ""),
            "rss_mb": round(rss_mb(), 1),
            "peak_rss_mb": round(peak_rss_mb(), 1),
            "has_timestamps": all(w.end_s > w.start_s for w in asr_ff.words[:20]),
            "p2_embed_s": p2_ff.timings_s.get("embed_s"),
        }
    )

    # --- per_segment ---
    t0 = time.perf_counter()
    asr_ps = transcribe_segments(
        audio.waveform,
        audio.sample_rate,
        [(s.start_s, s.end_s) for s in vad],
        asr_model="nano",
        language="en",
        pad_s=0.15,
    )
    ps_asr_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    out_ps = ROOT / "outputs" / "phase12" / "asr_bench_perseg" / "opensource_2spk_30s"
    out_ps.mkdir(parents=True, exist_ok=True)
    p2_ps = run_p2(audio, vad, out_ps, recording_id="opensource_2spk_30s", speaker_count="auto")
    ps_pipe_s = ps_asr_s + (time.perf_counter() - t0)

    edges: list[float] = []
    for s in vad:
        edges.extend([s.start_s, s.end_s])
    bstats = word_boundary_stats(asr_ff.words, asr_ps.words, edges)

    rows.append(
        {
            "mode": "per_segment",
            "asr_wall_s": round(ps_asr_s, 3),
            "asr_rtf": round(ps_asr_s / audio.duration_s, 4),
            "pipeline_asr_plus_p2_s": round(ps_pipe_s, 3),
            "pipeline_rtf": round(ps_pipe_s / audio.duration_s, 4),
            "words": len(asr_ps.words),
            "full_text_chars": len(asr_ps.full_text or ""),
            "vad_segments": len(vad),
            "rss_mb": round(rss_mb(), 1),
            "peak_rss_mb": round(peak_rss_mb(), 1),
            "has_timestamps": all(w.end_s > w.start_s for w in asr_ps.words[:20])
            if asr_ps.words
            else False,
            "word_delta_vs_full_file": len(asr_ps.words) - len(asr_ff.words),
            "boundary": bstats,
            "p2_embed_s": p2_ps.timings_s.get("embed_s"),
        }
    )

    report = {
        "fixture": str(audio_path),
        "duration_s": audio.duration_s,
        "rss_start_mb": round(rss0, 1),
        "cpu": platform.processor() or platform.machine(),
        "rows": rows,
        "default_remains": "full_file / nano",
        "recommendation": (
            "keep full_file"
            if ff_asr_s <= ps_asr_s * 1.15
            else "consider per_segment for speed; check boundary quality"
        ),
        "note": "Warm Nano after preload+warmup; ASR+P2 only (not full A/B/C analyze).",
    }
    PERF.mkdir(parents=True, exist_ok=True)
    path = PERF / "asr_full_vs_per_segment_30s.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("ASR_BENCH", json.dumps(rows, indent=2))
    return report


def recluster_eval(
    rid: str,
    *,
    window_s: float,
    hop_s: float,
    diarization_mode: str,
    speaker_count: str,
    speech_recovery: bool,
    tag: str,
    question_method: str = "text",
    use_pitch_audio: bool = False,
) -> dict:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.eval_metrics import evaluate_result, write_results_tables
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.p3 import run_p3
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.speech_recovery import recover_speech_segments
    from classroom_analytics.pipeline.teacher import TeacherDecision
    from classroom_analytics.pipeline.teacher_first import biggest_cluster_teacher, run_teacher_first
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(4)
    wav = ROOT / "data" / "raw" / f"{rid}.wav"
    src = ROOT / "outputs" / "phase11" / rid
    if not (src / "transcript.jsonl").is_file():
        src = ROOT / "outputs" / "phase10" / rid
    out = ROOT / "outputs" / "phase12" / tag / rid
    out.mkdir(parents=True, exist_ok=True)

    rss0 = rss_mb()
    audio = load_wav(wav)
    words = load_words(src / "transcript.jsonl")
    t0 = time.perf_counter()
    vad = run_vad(audio.waveform, audio.sample_rate)
    if speech_recovery:
        vad, rec_stats = recover_speech_segments(
            audio.waveform,
            audio.sample_rate,
            vad,
            words=words,
            duration_s=audio.duration_s,
        )
    else:
        rec_stats = {"enabled": False}

    p2 = run_p2(
        audio,
        vad,
        out,
        recording_id=rid,
        speaker_count=speaker_count,  # type: ignore[arg-type]
        window_s=window_s,
        hop_s=hop_s,
    )

    teacher_override = None
    if diarization_mode == "teacher_first":
        assert p2.embeddings is not None
        tf = run_teacher_first(
            p2.embeddings,
            p2.windows,
            duration_s=audio.duration_s,
            speaker_count=speaker_count,
        )
        decision = TeacherDecision(
            teacher_speaker_id=tf.teacher_speaker_id,
            role_map=tf.role_map,
            rule="teacher_first",
        )
        segments = tf.segments
        teacher_override = tf.teacher_talk_s
        independent_teacher_s = tf.teacher_talk_s
        (out / "roles.json").write_text(
            json.dumps(
                {
                    "recording_id": rid,
                    "teacher_speaker_id": tf.teacher_speaker_id,
                    "role_map": tf.role_map,
                    "rule": "teacher_first",
                    "teacher_talk_s_independent": tf.teacher_talk_s,
                    "num_students": tf.num_students,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    elif diarization_mode == "biggest_cluster":
        durs = np.asarray([w.duration_s for w in p2.windows], dtype=np.float64)
        role_map, teacher_spk, segs = biggest_cluster_teacher(
            p2.embeddings if p2.embeddings is not None else np.zeros((0, 192)),
            p2.windows,
            p2.clustering,
            duration_s=audio.duration_s,
            durations=durs,
        )
        decision = TeacherDecision(
            teacher_speaker_id=teacher_spk,
            role_map=role_map,
            rule="biggest_cluster",
        )
        segments = segs
        independent_teacher_s = None
        (out / "roles.json").write_text(
            json.dumps(
                {
                    "recording_id": rid,
                    "teacher_speaker_id": teacher_spk,
                    "role_map": role_map,
                    "rule": "biggest_cluster",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        p3 = run_p3(
            p2.segments,
            out,
            recording_id=rid,
            words=words,
            teacher_rule="T1+T2",
        )
        decision = p3.decision
        segments = p2.segments
        independent_teacher_s = None

    wall_mid = time.perf_counter() - t0
    p4 = run_p4(
        recording_id=rid,
        out_dir=out,
        audio_basename=wav.name,
        duration_s=audio.duration_s,
        segments=segments,
        role_decision=decision,
        words=words,
        vad_segments=vad,
        asr_model_id="reuse",
        speaker_count_method=p2.clustering.method,
        clustering_method=diarization_mode,
        pipeline_wall_s=wall_mid,
        pipeline_realtime_factor=wall_mid / max(audio.duration_s, 1e-9),
        question_method=question_method,
        teacher_talk_override_s=teacher_override,
        waveform=audio.waveform if use_pitch_audio else None,
        sample_rate=audio.sample_rate if use_pitch_audio else None,
    )
    wall = time.perf_counter() - t0

    result = json.loads(p4.result_path.read_text(encoding="utf-8"))
    report = evaluate_result(result, labels_dir=ROOT / "labels", collar_s=0.25)
    write_results_tables(report, out)
    evj = report.to_dict()

    gt_teacher = float(evj.get("teacher_talk_gt_s") or 0.0)
    pred_teacher = float(
        evj.get("teacher_talk_pred_s")
        or result["metrics"].get("teacher_talk_s")
        or 0.0
    )

    row = {
        "tag": tag,
        "rid": rid,
        "window_s": window_s,
        "hop_s": hop_s,
        "diarization_mode": diarization_mode,
        "speaker_count": speaker_count,
        "speech_recovery": speech_recovery,
        "question_method": question_method,
        "wall_s": round(wall, 3),
        "rtf_recluster": round(wall / audio.duration_s, 4),
        "rss_mb": round(rss_mb(), 1),
        "rss_delta_mb": round(rss_mb() - rss0, 1),
        "k_pred": int(evj.get("speaker_count_pred", p2.clustering.k)),
        "k_gt": int(evj.get("speaker_count_gt", -1)),
        "der": evj.get("der"),
        "teacher_talk_abs_error_s": evj.get("teacher_talk_abs_error_s"),
        "teacher_talk_error_pct": teacher_err_pct(pred_teacher, gt_teacher),
        "teacher_talk_pred_s": pred_teacher,
        "teacher_talk_gt_s": gt_teacher,
        "independent_teacher_talk_s": independent_teacher_s,
        "student_talk_s": result["metrics"].get("student_talk_s"),
        "num_students": result["metrics"].get("num_students"),
        "q_t_f1": (evj.get("questions_teacher") or {}).get("f1"),
        "q_s_f1": (evj.get("questions_student") or {}).get("f1"),
        "num_windows": len(p2.windows),
        "embed_s": p2.timings_s.get("embed_s"),
        "cluster_s": p2.timings_s.get("cluster_s"),
        "recovery": rec_stats,
        "speaker_ids": [s["speaker_id"] for s in result["speakers"]],
        "run": result.get("run"),
    }
    print(json.dumps(row, indent=2))
    return row


def run_window_matrix() -> list[dict]:
    windows = [(1.5, 0.75), (2.0, 1.5), (3.0, 1.5)]
    rids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    rows = []
    for w, h in windows:
        tag = f"win_{w}_{h}_legacy".replace(".", "p")
        for rid in rids:
            rows.append(
                recluster_eval(
                    rid,
                    window_s=w,
                    hop_s=h,
                    diarization_mode="legacy",
                    speaker_count="auto",
                    speech_recovery=True,
                    tag=tag,
                )
            )
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    path = EVAL_DIR / "window_matrix.json"
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def run_teacher_first_eval() -> list[dict]:
    modes = ["legacy", "biggest_cluster", "teacher_first"]
    rids = ["yt_rec_a", "yt_rec_b", "yt_rec_c"]
    rows = []
    for mode in modes:
        for rid in rids:
            rows.append(
                recluster_eval(
                    rid,
                    window_s=1.5,
                    hop_s=0.75,
                    diarization_mode=mode,
                    speaker_count="auto",
                    speech_recovery=True,
                    tag=f"tf_{mode}",
                )
            )
    TF_DIR.mkdir(parents=True, exist_ok=True)
    path = TF_DIR / "diarization_modes.json"
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def run_ablations() -> list[dict]:
    """One-variable ablations on yt_rec_a (labelled)."""
    rid = "yt_rec_a"
    base = dict(
        rid=rid,
        window_s=1.5,
        hop_s=0.75,
        diarization_mode="legacy",
        speaker_count="auto",
        speech_recovery=True,
        question_method="text",
        use_pitch_audio=False,
    )
    experiments = [
        ("abl_recovery_on", {**base, "speech_recovery": True, "tag": "abl_recovery_on"}),
        ("abl_recovery_off", {**base, "speech_recovery": False, "tag": "abl_recovery_off"}),
        ("abl_k_auto", {**base, "speaker_count": "auto", "tag": "abl_k_auto"}),
        ("abl_k_fixed2", {**base, "speaker_count": "fixed2", "tag": "abl_k_fixed2"}),
        ("abl_legacy", {**base, "diarization_mode": "legacy", "tag": "abl_legacy"}),
        (
            "abl_teacher_first",
            {**base, "diarization_mode": "teacher_first", "tag": "abl_teacher_first"},
        ),
        (
            "abl_pitch_off",
            {**base, "question_method": "text", "use_pitch_audio": False, "tag": "abl_pitch_off"},
        ),
        (
            "abl_pitch_on",
            {
                **base,
                "question_method": "text+pitch",
                "use_pitch_audio": True,
                "tag": "abl_pitch_on",
            },
        ),
    ]
    rows = []
    for _name, kwargs in experiments:
        rows.append(recluster_eval(**kwargs))
    ABL.mkdir(parents=True, exist_ok=True)
    path = ABL / "controlled_ablations.json"
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def run_quant_probe() -> dict:
    """Probe int8 dynamic quantization on ECAPA encode path."""
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    import torch

    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.embeddings import embed_waveforms, load_ecapa, reset_ecapa_cache
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.pipeline.windows import extract_window_waveforms, make_windows
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(4)
    audio = load_wav(ROOT / "data" / "raw" / "opensource_2spk_30s.wav")
    vad = run_vad(audio.waveform, audio.sample_rate)
    windows = make_windows(vad, window_s=1.5, hop_s=0.75)
    wavs = extract_window_waveforms(audio.waveform, audio.sample_rate, windows)[:24]
    if not wavs:
        return {"error": "no windows"}

    reset_ecapa_cache()
    t0 = time.perf_counter()
    emb_fp32 = embed_waveforms(wavs, batch_size=16)
    fp32_s = time.perf_counter() - t0

    classifier = load_ecapa()
    supported = False
    reason = ""
    emb_q = None
    quant_s = None
    cos_mean = None
    try:
        # SpeechBrain EncoderClassifier wraps modules; try dynamic quant on mods.
        mods = []
        if hasattr(classifier, "mods"):
            mods = list(classifier.mods.modules()) if hasattr(classifier.mods, "modules") else []
        # Prefer quantizing the underlying torch module if Linear/LSTM present
        target = getattr(classifier, "mods", None) or classifier
        q_mod = torch.ao.quantization.quantize_dynamic(
            target,
            {torch.nn.Linear},
            dtype=torch.qint8,
        )
        supported = True
        # Replace temporarily
        if hasattr(classifier, "mods"):
            orig = classifier.mods
            classifier.mods = q_mod
            try:
                t0 = time.perf_counter()
                emb_q = embed_waveforms(wavs, batch_size=16)
                quant_s = time.perf_counter() - t0
            finally:
                classifier.mods = orig
        else:
            reason = "no mods attribute to swap; architecture probe only"
            supported = False
        if emb_q is not None:
            # Cosine similarity per row
            a = emb_fp32 / (np.linalg.norm(emb_fp32, axis=1, keepdims=True) + 1e-12)
            b = emb_q / (np.linalg.norm(emb_q, axis=1, keepdims=True) + 1e-12)
            cos = (a * b).sum(axis=1)
            cos_mean = float(np.mean(cos))
            if cos_mean < 0.98:
                reason = f"accuracy drop: mean cos={cos_mean:.4f} < 0.98 — do not adopt"
            else:
                reason = f"cos ok ({cos_mean:.4f}); still experimental — default remains fp32"
    except Exception as exc:  # noqa: BLE001
        supported = False
        reason = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()

    report = {
        "architecture": "speechbrain EncoderClassifier / ECAPA",
        "int8_dynamic_attempted": True,
        "int8_supported_in_practice": supported,
        "fp32_embed_s": round(fp32_s, 3),
        "int8_embed_s": round(quant_s, 3) if quant_s is not None else None,
        "mean_cosine_fp32_vs_int8": cos_mean,
        "n_windows": len(wavs),
        "adopt": False,
        "reason": reason or "probe complete",
        "default_remains": "fp32 ECAPA",
    }
    PERF.mkdir(parents=True, exist_ok=True)
    path = PERF / "ecapa_int8_quant_probe.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("QUANT", json.dumps(report, indent=2))
    return report


def run_lid_smoke() -> dict:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.constants import LANGUAGE_MISMATCH, UNSUPPORTED_LANGUAGE
    from classroom_analytics.language_tags import tag_language_for_text, tag_language_stretches

    cases = {
        "short_en": tag_language_for_text("Hi", "en"),
        "short_auto": tag_language_for_text("Ok", None),
        "hindi": tag_language_for_text("नमस्ते", "en"),
        "mixed": tag_language_for_text("Hello नमस्ते class", "en"),
        "cjk_mismatch": tag_language_for_text("我们今天", "en"),
    }
    words = [
        {"text": "Hello", "start_s": 0.0, "end_s": 0.3},
        {"text": "class", "start_s": 0.3, "end_s": 0.6},
        {"text": "नमस्ते", "start_s": 1.0, "end_s": 1.4},
        {"text": "आप", "start_s": 1.4, "end_s": 1.7},
        {"text": "Ready", "start_s": 2.5, "end_s": 2.8},
    ]
    stretches = tag_language_stretches(words, declared_language="en")
    report = {
        "cases": cases,
        "stretches": stretches,
        "expect": {
            "short_en": "en",
            "short_auto": "en",
            "hindi": UNSUPPORTED_LANGUAGE,
            "cjk_mismatch": LANGUAGE_MISMATCH,
        },
    }
    LID_DIR.mkdir(parents=True, exist_ok=True)
    path = LID_DIR / "lid_smoke.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("LID", json.dumps(report, indent=2))
    return report


def write_comparison_table(
    asr: dict | None,
    windows: list[dict] | None,
    tf: list[dict] | None,
    abl: list[dict] | None,
    quant: dict | None,
) -> Path:
    lines = [
        "# Phase 12 comparison",
        "",
        "## ASR (Nano, 30s opensource)",
        "",
        "| Mode | ASR s | ASR RTF | ASR+P2 s | Words | Boundary note |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    if asr:
        for r in asr.get("rows", []):
            b = r.get("boundary") or {}
            note = (
                f"miss={b.get('missing_vs_full_file')} extra={b.get('extra_vs_full_file')} "
                f"medΔ={b.get('median_start_delta_s')}"
                if b
                else "baseline"
            )
            lines.append(
                f"| {r['mode']} | {r['asr_wall_s']} | {r['asr_rtf']} | "
                f"{r.get('pipeline_asr_plus_p2_s')} | {r['words']} | {note} |"
            )
        lines.append("")
        lines.append(f"Default: **{asr.get('default_remains')}** ({asr.get('recommendation')})")
    lines += ["", "## Windows (legacy, auto-K, recovery ON)", ""]
    lines += [
        "| Rec | win/hop | DER | Teach err% | Stud talk s | K pred/gt | Q-t F1 | RTF |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for r in windows or []:
        lines.append(
            f"| {r['rid']} | {r['window_s']}/{r['hop_s']} | {r.get('der')} | "
            f"{None if r.get('teacher_talk_error_pct') is None else round(r['teacher_talk_error_pct'], 1)} | "
            f"{r.get('student_talk_s')} | {r.get('k_pred')}/{r.get('k_gt')} | "
            f"{r.get('q_t_f1')} | {r.get('rtf_recluster')} |"
        )
    lines += ["", "## Diarization modes (1.5/0.75)", ""]
    lines += [
        "| Rec | Mode | DER | Teach err% | Stud talk | Students | Q-t F1 | RTF |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in tf or []:
        lines.append(
            f"| {r['rid']} | {r['diarization_mode']} | {r.get('der')} | "
            f"{None if r.get('teacher_talk_error_pct') is None else round(r['teacher_talk_error_pct'], 1)} | "
            f"{r.get('student_talk_s')} | {r.get('num_students')} | {r.get('q_t_f1')} | "
            f"{r.get('rtf_recluster')} |"
        )
    lines += ["", "## Ablations (yt_rec_a)", ""]
    lines += [
        "| Tag | DER | Teach err% | Q-t F1 | Q-s F1 | RTF |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in abl or []:
        lines.append(
            f"| {r['tag']} | {r.get('der')} | "
            f"{None if r.get('teacher_talk_error_pct') is None else round(r['teacher_talk_error_pct'], 1)} | "
            f"{r.get('q_t_f1')} | {r.get('q_s_f1')} | {r.get('rtf_recluster')} |"
        )
    if quant:
        lines += [
            "",
            "## ECAPA int8 probe",
            "",
            f"- Supported in practice: {quant.get('int8_supported_in_practice')}",
            f"- Mean cosine vs fp32: {quant.get('mean_cosine_fp32_vs_int8')}",
            f"- Adopt: {quant.get('adopt')} — {quant.get('reason')}",
        ]
    lines += [
        "",
        "## Remaining limitations",
        "",
        "- Full-file Nano ASR still dominates end-to-end RTF on long classroom audio.",
        "- Offline LID is script-heuristic (not neural LID); Latin-script non-English may pass as en.",
        "- Teacher-first helps isolate teacher talk from student K; student DER can still be noisy.",
        "- int8 ECAPA not adopted by default (accuracy / architecture constraints).",
        "",
    ]
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    path = EVAL_DIR / "phase12_comparison.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(path.read_text(encoding="utf-8"))
    return path


if __name__ == "__main__":
    import argparse
    import sys

    sys.path.insert(0, str(ROOT / "src"))

    ap = argparse.ArgumentParser()
    ap.add_argument("--asr-bench", action="store_true")
    ap.add_argument("--windows", action="store_true")
    ap.add_argument("--teacher-first", action="store_true")
    ap.add_argument("--ablation", action="store_true")
    ap.add_argument("--quant", action="store_true")
    ap.add_argument("--lid", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--summary", action="store_true", help="Rebuild comparison from saved JSONs")
    args = ap.parse_args()

    asr = windows = tf = abl = quant = None
    if args.all or args.asr_bench:
        asr = run_asr_bench()
    if args.all or args.windows:
        windows = run_window_matrix()
    if args.all or args.teacher_first:
        tf = run_teacher_first_eval()
    if args.all or args.ablation:
        abl = run_ablations()
    if args.all or args.quant:
        quant = run_quant_probe()
    if args.all or args.lid:
        run_lid_smoke()
    if args.all or args.summary:
        def _load(p: Path):
            return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

        asr = asr or _load(PERF / "asr_full_vs_per_segment_30s.json")
        windows = windows or _load(EVAL_DIR / "window_matrix.json")
        tf = tf or _load(TF_DIR / "diarization_modes.json")
        abl = abl or _load(ABL / "controlled_ablations.json")
        quant = quant or _load(PERF / "ecapa_int8_quant_probe.json")
        write_comparison_table(asr, windows, tf, abl, quant)
