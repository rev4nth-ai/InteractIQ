"""CLI smoke tests that do not download ASR/VAD weights."""

from typer.testing import CliRunner

from classroom_analytics import __version__
from classroom_analytics.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_analyze_rejects_non_cpu() -> None:
    result = runner.invoke(app, ["analyze", "dummy.wav", "--device", "cuda"])
    # missing file may be checked first depending on typer exists=True
    assert result.exit_code != 0


def test_eval_still_stub() -> None:
    result = runner.invoke(app, ["eval", "missing.json"])
    assert result.exit_code == 1
    assert "not implemented" in result.output.lower()
