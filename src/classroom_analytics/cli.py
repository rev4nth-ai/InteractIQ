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
        help="full_file (default) or per_segment (VAD slices; slower, stretch-aware).",
    ),
) -> None:
    """
    Run the offline pipeline on a classroom recording.

    P1: VAD + Cohere Transcribe 2 → vad_segments.json, transcript.jsonl, p1_summary.json.
    Later phases add clustering, teacher ID, metrics, report.
    """
    if device != "cpu":
        console.print(
            "[red]error:[/red] only --device cpu is allowed (no GPU / cloud)."
        )
        raise typer.Exit(code=2)

    if asr_model not in {"nano", "full"}:
        console.print("[red]error:[/red] --asr-model must be 'nano' or 'full'.")
        raise typer.Exit(code=2)

    if asr_mode not in {"full_file", "per_segment"}:
        console.print("[red]error:[/red] --asr-mode must be full_file or per_segment.")
        raise typer.Exit(code=2)

    lang = _parse_language(language)
    rid = recording_id or audio.stem
    run_dir = out_dir / rid if out_dir.name != rid else out_dir

    console.print(
        f"[bold]P1[/bold] VAD + ASR on [cyan]{audio.name}[/cyan] "
        f"(model={asr_model}, language={lang or 'auto'}, device=cpu)"
    )

    try:
        from classroom_analytics.pipeline.p1 import run_p1

        art = run_p1(
            audio,
            run_dir,
            recording_id=rid,
            asr_model=asr_model,  # type: ignore[arg-type]
            language=lang,
            force_resample=force_resample,
            asr_mode=asr_mode,  # type: ignore[arg-type]
        )
    except AudioValidationError as exc:
        console.print(f"[red]audio validation:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except FileNotFoundError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except Exception as exc:  # noqa: BLE001 — surface model/hub errors cleanly
        console.print(f"[red]P1 failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title="P1 artifacts")
    table.add_column("Item")
    table.add_column("Value")
    table.add_row("out_dir", str(art.out_dir))
    table.add_row("duration_s", f"{art.audio.duration_s:.2f}")
    table.add_row("vad_segments", str(len(art.vad_segments)))
    table.add_row("words", str(len(art.asr.words)))
    table.add_row("unsupported_words", str(sum(1 for w in art.asr.words if w.language == 'unsupported')))
    table.add_row("RTF", f"{art.realtime_factor:.3f}")
    table.add_row("timings", str({k: round(v, 2) for k, v in art.timings_s.items()}))
    console.print(table)
    console.print(
        "[dim]P2+ not run yet (clustering / teacher / metrics / report).[/dim]"
    )


@app.command("eval")
def eval_cmd(
    result_json: Path = typer.Argument(
        ...,
        help="Pipeline result JSON to score.",
    ),
    labels_dir: Path = typer.Option(
        Path("labels"),
        "--labels-dir",
        help="Directory containing ground-truth label files.",
    ),
) -> None:
    """Compare result JSON to hand labels (DER, talk-time error, question F1, RTF)."""
    console.print(
        f"[yellow]stub[/yellow]: eval is not implemented yet "
        f"(planned in P6). got result={result_json} labels_dir={labels_dir}"
    )
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
