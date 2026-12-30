"""CLI entrypoint for BEA-473 classroom analytics."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from classroom_analytics import __version__
from classroom_analytics.audio import AudioValidationError
from classroom_analytics.constants import SUPPORTED_ASR_LANGUAGES

app = typer.Typer(
    name="classroom-analytics",
    help=(
        "Offline CPU-only classroom talk-time analytics (BEA-473). "
        "Takes a mono 16 kHz WAV and produces JSON + a one-page report."
    ),
    add_completion=False,
    no_args_is_help=True,
)
console = Console(stderr=True)


@app.callback()
def main() -> None:
    """Classroom talk-time analytics."""


@app.command("version")
def version_cmd() -> None:
    """Print package version."""
    typer.echo(__version__)


def _parse_language(value: Optional[str]) -> str | None:
    if value is None or value.lower() in {"auto", "none", "detect"}:
        return None
    value = value.lower()
    if value not in SUPPORTED_ASR_LANGUAGES:
        raise typer.BadParameter(
            f"language must be one of {sorted(SUPPORTED_ASR_LANGUAGES)} or 'auto'"
        )
    return value


@app.command("analyze")
def analyze(
    audio: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Path to mono 16 kHz WAV (must stay on this laptop; never commit).",
    ),
    out_dir: Path = typer.Option(
        Path("outputs"),
        "--out-dir",
        "-o",
        help="Directory for stage artifacts / later result.json + report.",
    ),
    asr_model: str = typer.Option(
        "nano",
        "--asr-model",
        help="ASR size: nano (Transcribe 2 Nano) or full (Transcribe 2). CPU only.",
    ),
    device: str = typer.Option(
        "cpu",
        "--device",
        help="Inference device. Only 'cpu' is supported (assignment requirement).",
    ),
    recording_id: Optional[str] = typer.Option(
        None,
        "--recording-id",
        help="Optional id for outputs (default: WAV stem).",
    ),
    language: str = typer.Option(
        "en",
        "--language",
        help="ASR language code, or 'auto' for model language detection.",
    ),
    force_resample: bool = typer.Option(
        False,
        "--force-resample",
        help="Locally downmix/resample to mono 16 kHz if input is not already.",
    ),
    asr_mode: str = typer.Option(
        "full_file",
        "--asr-mode",
        help=(
            "full_file (default), per_segment (VAD-gated), or auto "
            "(per_segment when speech fraction is low; else full_file)."
        ),
    ),
    vad_pad_s: float = typer.Option(
        0.15,
        "--vad-pad-s",
        help="Context padding (seconds) around VAD intervals when --asr-mode per_segment.",
    ),
    speaker_count: str = typer.Option(
        "auto",
        "--speaker-count",
        help="Ablation A1: auto | fixed2 | oracle (oracle needs --oracle-k).",
    ),
    oracle_k: Optional[int] = typer.Option(
        None,
        "--oracle-k",
        help="Ground-truth speaker count when --speaker-count oracle (eval only).",
    ),
    skip_asr: bool = typer.Option(
        False,
        "--skip-asr",
        help="Run VAD + P2 clustering only (faster diarization debug; no transcript).",
    ),
    teacher_rule: str = typer.Option(
        "T1+T2",
        "--teacher-rule",
        help="How the teacher is chosen: T1 (talk), T2 (questions), or T1+T2, which also uses shares of exchanges.",
    ),
    labels_dir: Optional[Path] = typer.Option(
        None,
        "--labels-dir",
        help="If set and labels exist for recording_id, score teacher ID / A2 ablation.",
    ),
    cpu_threads: Optional[int] = typer.Option(
        None,
        "--cpu-threads",
        help=(
            "Torch/BLAS thread count. Default: 4 for full_file ASR, then "
            "retuned to 8 for ECAPA after ASR weights are released."
        ),
    ),
    preload_models: bool = typer.Option(
        True,
        "--preload-models/--no-preload-models",
        help="Eager-load ASR (+ ECAPA unless --skip-asr) before timed stages.",
    ),
    window_s: float = typer.Option(
        1.5,
        "--window-s",
        help="ECAPA window length in seconds (Phase 12 experiment).",
    ),
    hop_s: float = typer.Option(
        0.75,
        "--hop-s",
        help="ECAPA hop length in seconds (Phase 12 experiment).",
    ),
    teacher_mic: Optional[Path] = typer.Option(
        None,
        "--teacher-mic",
        help="Optional teacher microphone WAV. Used only when it aligns with the class recording.",
    ),
    diarization_mode: str = typer.Option(
        "auto",
        "--diarization-mode",
        help=(
            "auto | legacy | teacher_first | biggest_cluster. "
            "auto groups all voices first and then chooses the teacher. "
            "teacher_first is kept for comparison; it did worse in discussions."
        ),
    ),
) -> None:
    """
    Run the offline pipeline on a classroom recording.

    P1: VAD + Cohere Transcribe 2 → transcript artifacts.
    P2: ECAPA + own clustering → speakers.json / timeline.json.
    P3: Teacher identification (T1/T2) → roles.json.
    """
    if device != "cpu":
        console.print(
            "[red]error:[/red] only --device cpu is allowed (no GPU / cloud)."
        )
        raise typer.Exit(code=2)

    if asr_model not in {"nano", "full"}:
        console.print("[red]error:[/red] --asr-model must be 'nano' or 'full'.")
        raise typer.Exit(code=2)

    if asr_mode not in {"full_file", "per_segment", "auto"}:
        console.print(
            "[red]error:[/red] --asr-mode must be full_file, per_segment, or auto."
        )
        raise typer.Exit(code=2)

    if vad_pad_s < 0:
        console.print("[red]error:[/red] --vad-pad-s must be >= 0.")
        raise typer.Exit(code=2)

    if speaker_count not in {"auto", "fixed2", "oracle"}:
        console.print("[red]error:[/red] --speaker-count must be auto|fixed2|oracle.")
        raise typer.Exit(code=2)

    if speaker_count == "oracle" and (oracle_k is None or oracle_k < 1):
        console.print("[red]error:[/red] --oracle-k >= 1 required with oracle mode.")
        raise typer.Exit(code=2)

    if teacher_rule not in {"T1", "T2", "T1+T2"}:
        console.print("[red]error:[/red] --teacher-rule must be T1|T2|T1+T2.")
        raise typer.Exit(code=2)

    if diarization_mode not in {
        "auto",
        "legacy",
        "teacher_first",
        "biggest_cluster",
    }:
        console.print(
            "[red]error:[/red] --diarization-mode must be "
            "auto|legacy|teacher_first|biggest_cluster."
        )
        raise typer.Exit(code=2)

    if window_s <= 0 or hop_s <= 0:
        console.print("[red]error:[/red] --window-s and --hop-s must be > 0.")
        raise typer.Exit(code=2)

    lang = _parse_language(language)
    rid = recording_id or audio.stem
    run_dir = out_dir / rid if out_dir.name != rid else out_dir

    from classroom_analytics.runtime import configure_cpu_threads

    # Mode-aware default threads; for ``auto``, use full_file default until VAD
    # resolves the path (thread retune mid-run is avoided for BLAS stability).
    thread_mode = "per_segment" if asr_mode == "per_segment" else "full_file"
    thr = configure_cpu_threads(cpu_threads, asr_mode=thread_mode)
    console.print(
        f"[dim]CPU threads={thr['threads']} "
        f"(logical={thr['logical_cpus']}, cuda={thr.get('cuda', False)}, "
        f"asr_mode={asr_mode})[/dim]"
    )

    try:
        import time as _time

        from classroom_analytics.audio import load_wav
        from classroom_analytics.pipeline.p2 import run_p2
        from classroom_analytics.pipeline.vad import run_vad

        if preload_models:
            preload_t0 = _time.perf_counter()
            # Defer ECAPA load until after ASR so Nano generate is not
            # memory-contending with the embedding encoder (~0.5–1GB).
            if skip_asr:
                from classroom_analytics.pipeline.embeddings import load_ecapa

                load_ecapa()
            else:
                from classroom_analytics.pipeline.asr import load_asr, warmup_asr

                load_asr(asr_model)  # type: ignore[arg-type]
                # Pay one-time generate/align kernels outside timed RTF.
                warmup_asr(asr_model)  # type: ignore[arg-type]
            console.print(
                f"[dim]Preloaded models in {_time.perf_counter() - preload_t0:.1f}s "
                f"(excluded from stage RTF; ECAPA deferred until P2)[/dim]"
            )

        pipeline_t0 = _time.perf_counter()

        if skip_asr:
            console.print(
                f"[bold]P1 (VAD only)[/bold] on [cyan]{audio.name}[/cyan] (--skip-asr)"
            )
            audio_data = load_wav(audio, force_resample=force_resample)
            vad_segments = run_vad(audio_data.waveform, audio_data.sample_rate)
            # minimal VAD artifact
            import json

            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "vad_segments.json").write_text(
                json.dumps(
                    {
                        "recording_id": rid,
                        "duration_s": audio_data.duration_s,
                        "num_segments": len(vad_segments),
                        "segments": [s.to_dict() for s in vad_segments],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            p1_audio = audio_data
            p1_vad = vad_segments
            p1_words = None
            p1_table = Table(title="P1 (VAD only)")
            p1_table.add_column("Item")
            p1_table.add_column("Value")
            p1_table.add_row("vad_segments", str(len(vad_segments)))
            p1_table.add_row("duration_s", f"{audio_data.duration_s:.2f}")
            console.print(p1_table)
        else:
            console.print(
                f"[bold]P1[/bold] VAD + ASR on [cyan]{audio.name}[/cyan] "
                f"(model={asr_model}, language={lang or 'auto'}, device=cpu)"
            )
            from classroom_analytics.pipeline.p1 import run_p1

            p1 = run_p1(
                audio,
                run_dir,
                recording_id=rid,
                asr_model=asr_model,  # type: ignore[arg-type]
                language=lang,
                force_resample=force_resample,
                asr_mode=asr_mode,  # type: ignore[arg-type]
                vad_pad_s=vad_pad_s,
            )
            p1_audio = p1.audio
            p1_vad = p1.vad_segments
            p1_words = list(p1.asr.words)
            table = Table(title="P1 artifacts")
            table.add_column("Item")
            table.add_column("Value")
            table.add_row("out_dir", str(p1.out_dir))
            table.add_row("duration_s", f"{p1.audio.duration_s:.2f}")
            table.add_row("vad_segments", str(len(p1.vad_segments)))
            table.add_row("words", str(len(p1.asr.words)))
            table.add_row(
                "unsupported_words",
                str(sum(1 for w in p1.asr.words if w.language == "unsupported")),
            )
            table.add_row("RTF", f"{p1.realtime_factor:.3f}")
            console.print(table)

        # Free ASR weights before ECAPA so laptop RAM is not double-booked.
        # Transcript words are already materialized in memory / on disk.
        if not skip_asr:
            from classroom_analytics.pipeline.asr import reset_asr_cache

            reset_asr_cache()
        # Embedding benefits from more threads than Nano full_file generate.
        configure_cpu_threads(cpu_threads if cpu_threads is not None else 8)
        from classroom_analytics.pipeline.embeddings import load_ecapa

        load_ecapa()

        console.print(
            f"[bold]P2[/bold] ECAPA + own clustering "
            f"(--speaker-count {speaker_count})"
        )
        mic_audio = None
        if teacher_mic is not None:
            from classroom_analytics.audio import load_wav

            mic_audio = load_wav(teacher_mic, force_resample=True)
        p2 = run_p2(
            p1_audio,
            p1_vad,
            run_dir,
            recording_id=rid,
            speaker_count=speaker_count,  # type: ignore[arg-type]
            oracle_k=oracle_k,
            window_s=window_s,
            hop_s=hop_s,
            teacher_mic=mic_audio,
        )

        t2 = Table(title="P2 artifacts")
        t2.add_column("Item")
        t2.add_column("Value")
        t2.add_row("K", str(p2.clustering.k))
        t2.add_row("method", p2.clustering.method)
        t2.add_row("windows", str(len(p2.windows)))
        t2.add_row("segments", str(len(p2.segments)))
        t2.add_row("window/hop", f"{window_s}/{hop_s}")
        t2.add_row("silhouette", str(p2.clustering.silhouette))
        t2.add_row("timings", str({k: round(v, 2) for k, v in p2.timings_s.items()}))
        t2.add_row("speakers", str(p2.speakers_path))
        t2.add_row("timeline", str(p2.timeline_path))
        console.print(t2)

        from classroom_analytics.pipeline.p3 import load_words_jsonl, run_p3
        from classroom_analytics.pipeline.teacher import TeacherDecision

        words = p1_words
        if words is None:
            words = load_words_jsonl(run_dir / "transcript.jsonl") or None

        from classroom_analytics.pipeline.diarization_policy import (
            resolve_diarization_mode,
        )

        resolved_diar = resolve_diarization_mode(diarization_mode)
        if resolved_diar != diarization_mode:
            console.print(
                f"[dim]diarization auto → {resolved_diar} "
                f"(requested={diarization_mode})[/dim]"
            )

        console.print(
            f"[bold]P3[/bold] diarization_mode={resolved_diar} "
            f"(--teacher-rule {teacher_rule})"
        )
        teacher_talk_override_s = None
        settled = None
        if resolved_diar == "teacher_first":
            from classroom_analytics.pipeline.teacher_first import run_teacher_first

            if p2.embeddings is None:
                console.print("[red]error:[/red] teacher_first requires P2 embeddings.")
                raise typer.Exit(code=2)
            tf = run_teacher_first(
                p2.embeddings,
                p2.windows,
                duration_s=p1_audio.duration_s,
                speaker_count=speaker_count,
                oracle_k=oracle_k,
            )
            decision = TeacherDecision(
                teacher_speaker_id=tf.teacher_speaker_id,
                role_map=tf.role_map,
                rule="teacher_first",
                confidence=None,
            )
            p2_segments = tf.segments
            teacher_talk_override_s = tf.teacher_talk_s
            # Write roles.json manually
            import json as _json

            roles_doc = {
                "recording_id": rid,
                "teacher_speaker_id": tf.teacher_speaker_id,
                "role_map": tf.role_map,
                "rule": "teacher_first",
                "teacher_talk_s_independent": tf.teacher_talk_s,
                "num_students": tf.num_students,
            }
            (run_dir / "roles.json").write_text(
                _json.dumps(roles_doc, indent=2), encoding="utf-8"
            )
            t3 = Table(title="P3 teacher_first")
            t3.add_column("Item")
            t3.add_column("Value")
            t3.add_row("teacher", tf.teacher_speaker_id)
            t3.add_row("num_students", str(tf.num_students))
            t3.add_row("teacher_talk_s", f"{tf.teacher_talk_s:.2f}")
            t3.add_row("role_map", str(tf.role_map))
            console.print(t3)
            p3_decision = decision
        elif resolved_diar == "biggest_cluster":
            from classroom_analytics.pipeline.teacher_first import biggest_cluster_teacher
            import numpy as np

            durs = np.asarray([w.duration_s for w in p2.windows], dtype=np.float64)
            role_map, teacher_spk, segs = biggest_cluster_teacher(
                p2.embeddings if p2.embeddings is not None else np.zeros((0, 192)),
                p2.windows,
                p2.clustering,
                duration_s=p1_audio.duration_s,
                durations=durs,
            )
            p2_segments = segs
            p3_decision = TeacherDecision(
                teacher_speaker_id=teacher_spk,
                role_map=role_map,
                rule="biggest_cluster",
                confidence=None,
            )
            import json as _json

            (run_dir / "roles.json").write_text(
                _json.dumps(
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
            console.print(f"teacher={teacher_spk} role_map={role_map}")
        else:
            p3 = run_p3(
                p2.segments,
                run_dir,
                recording_id=rid,
                words=words,
                teacher_rule=teacher_rule,  # type: ignore[arg-type]
                labels_dir=labels_dir,
            )
            from classroom_analytics.pipeline.p3 import settle_voices

            settled = settle_voices(
                p2.embeddings if speaker_count == "auto" else None, p2.windows, p2.clustering.labels, p2.segments, p3.decision, duration_s=p1_audio.duration_s
            )
            p2_segments = settled.segments
            p3_decision = settled.decision
            t3 = Table(title="P3 artifacts")
            t3.add_column("Item")
            t3.add_column("Value")
            t3.add_row("teacher", p3.decision.teacher_speaker_id)
            t3.add_row("rule_used", p3.decision.rule)
            t3.add_row("role_map", str(p3.decision.role_map))
            t3.add_row("roles_json", str(p3.roles_path))
            if p3.eval_results:
                for ev in p3.eval_results:
                    t3.add_row(
                        f"A2:{ev.rule}",
                        f"correct={ev.teacher_correct} | talk_err_s={ev.teacher_talk_abs_error_s:.2f}",
                    )
            console.print(t3)

        console.print("[bold]P4[/bold] word assign + questions + metrics → result.json")
        from classroom_analytics.pipeline.p4 import run_p4

        asr_model_id = None
        rtf = None
        p1_timings: dict = {}
        summary_path = run_dir / "p1_summary.json"
        if summary_path.is_file():
            import json as _json

            p1sum = _json.loads(summary_path.read_text(encoding="utf-8"))
            asr_model_id = p1sum.get("asr_model_id")
            rtf = p1sum.get("realtime_factor")
            p1_timings = dict(p1sum.get("timings_s") or {})

        pipeline_wall_s = _time.perf_counter() - pipeline_t0
        # P4/P5 are fast; wall here is nearly full analyze (report write follows).
        pipeline_rtf = (
            pipeline_wall_s / p1_audio.duration_s if p1_audio.duration_s > 0 else None
        )
        stage_timings = {
            "p1": p1_timings,
            "p2": dict(p2.timings_s),
            "pipeline_wall_s_before_report": round(pipeline_wall_s, 3),
        }

        p4 = run_p4(
            recording_id=rid,
            out_dir=run_dir,
            audio_basename=audio.name,
            duration_s=p1_audio.duration_s,
            segments=p2_segments,
            role_decision=p3_decision,
            words=words,
            vad_segments=p1_vad,
            asr_model_id=asr_model_id,
            speaker_count_method=p2.clustering.method,
            clustering_method=resolved_diar,
            realtime_factor=rtf,
            pipeline_realtime_factor=pipeline_rtf,
            pipeline_wall_s=pipeline_wall_s,
            stage_timings_s=stage_timings,
            teacher_talk_override_s=teacher_talk_override_s,
            voices=settled.voices if settled else None,
            settled=settled.info if settled else None,
            turn_leads=settled.leads if settled else None,
        )
        t4 = Table(title="P4 artifacts")
        t4.add_column("Item")
        t4.add_column("Value")
        t4.add_row("result.json", str(p4.result_path))
        t4.add_row("words", str(len(p4.assigned_words)))
        t4.add_row("questions", str(len(p4.questions)))
        # Prefer result.json metrics (includes teacher-first talk-time override).
        display_metrics = p4.result.get("metrics") or {}
        t4.add_row(
            "talk %",
            f"T={display_metrics.get('teacher_talk_pct', p4.metrics.teacher_talk_pct)} "
            f"S={display_metrics.get('student_talk_pct', p4.metrics.student_talk_pct)} "
            f"sil={display_metrics.get('silence_pct', p4.metrics.silence_pct)}",
        )
        t4.add_row(
            "wait_avg_s",
            str(display_metrics.get("avg_wait_time_s", p4.metrics.wait_time_avg_s)),
        )
        console.print(t4)

        console.print("[bold]P5[/bold] one-page report (Markdown + HTML)")
        from classroom_analytics.pipeline.report import write_reports

        rep = write_reports(p4.result, run_dir)
        t5 = Table(title="P5 artifacts")
        t5.add_column("Item")
        t5.add_column("Value")
        t5.add_row("report.md", str(rep.md_path))
        t5.add_row("report.html", str(rep.html_path))
        console.print(t5)
        console.print(
            "[dim]Next: classroom-analytics eval <result.json> --labels-dir labels[/dim]"
        )
    except AudioValidationError as exc:
        console.print(f"[red]audio validation:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except FileNotFoundError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]analyze failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("eval")
def eval_cmd(
    result_json: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Pipeline result JSON to score.",
    ),
    labels_dir: Path = typer.Option(
        Path("labels"),
        "--labels-dir",
        help="Directory containing ground-truth label files.",
    ),
    out_dir: Path = typer.Option(
        Path("results"),
        "--out-dir",
        "-o",
        help="Where to write per-recording eval tables (no audio).",
    ),
    collar: float = typer.Option(
        0.25,
        "--collar",
        help="DER collar in seconds around GT boundaries.",
    ),
) -> None:
    """Compare result JSON to hand labels (DER, talk-time error, question F1, RTF)."""
    import json

    from classroom_analytics.pipeline.eval_metrics import (
        evaluate_result,
        format_report_text,
        write_results_tables,
    )

    try:
        result = json.loads(result_json.read_text(encoding="utf-8"))
        report = evaluate_result(result, labels_dir=labels_dir, collar_s=collar)
    except FileNotFoundError as exc:
        console.print(f"[red]labels missing:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]eval failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(format_report_text(report))
    jpath, mpath = write_results_tables(report, out_dir)
    console.print(f"\n[green]Wrote[/green] {jpath}")
    console.print(f"[green]Wrote[/green] {mpath}")
    console.print(
        "[dim]Ablation A1: compare runs with --speaker-count auto vs fixed2; "
        "method is recorded in meta.methods.speaker_count. "
        "See FAILURES.md for known failure modes.[/dim]"
    )


@app.command("score-transcript")
def score_transcript_cmd(
    result_json: Path = typer.Argument(..., exists=True, dir_okay=False, help="Pipeline result.json to score."),
    transcript: Path = typer.Argument(..., exists=True, dir_okay=False, help="Text, SRT, or VTT with speaker labels such as TEACHER: and STUDENT:."),
    start_s: Optional[float] = typer.Option(None, "--start", help="First second of the transcript that the recording covers."),
    end_s: Optional[float] = typer.Option(None, "--end", help="Last second of the transcript that the recording covers."),
    teacher: list[str] = typer.Option([], "--teacher", help="A label that is a teacher. Repeat for several."),
    student: list[str] = typer.Option([], "--student", help="A label that is a student. Repeat for several."),
) -> None:
    """Compare a result with a transcript that a person wrote, without using caption times."""
    import json

    from classroom_analytics.pipeline.transcript_eval import parse_reference, score_transcript

    reference = parse_reference(transcript.read_text(encoding="utf-8"), teachers=teacher, students=student)
    scores = score_transcript(json.loads(result_json.read_text(encoding="utf-8")), reference, start_s=start_s, end_s=end_s)
    typer.echo(json.dumps(scores, indent=2, ensure_ascii=False))


@app.command("benchmark")
def benchmark_cmd(
    manifest: Path = typer.Argument(..., exists=True, dir_okay=False, help="JSON list of results with their transcripts or annotations."),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write the full scores here. The totals are always printed."),
) -> None:
    """Score several recordings against human transcripts or annotations and add the counts up."""
    import json

    from classroom_analytics.pipeline.benchmark import run_benchmark

    scores = run_benchmark(manifest)
    if out is not None:
        out.write_text(json.dumps(scores, indent=2, ensure_ascii=False), encoding="utf-8")
    typer.echo(json.dumps({key: scores[key] for key in ("note", "human_verified_classes", "against_transcripts")}, indent=2, ensure_ascii=False))


@app.command("score-annotation")
def score_annotation_cmd(
    result_json: Path = typer.Argument(..., exists=True, dir_okay=False, help="Pipeline result.json to score."),
    annotation: Path = typer.Argument(..., exists=True, dir_okay=False, help="Annotation JSON exported from the annotation page."),
) -> None:
    """Compare a result with an annotation made in InteractIQ."""
    import json

    from classroom_analytics.ground_truth import GroundTruthError, load_ground_truth
    from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth

    try:
        scores = evaluate_ground_truth(json.loads(result_json.read_text(encoding="utf-8")), load_ground_truth(annotation))
    except (GroundTruthError, ValueError) as exc:
        console.print(f"[red]not scored:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(scores, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    app()
