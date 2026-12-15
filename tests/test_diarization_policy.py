from classroom_analytics.pipeline.diarization_policy import resolve_diarization_mode


def test_auto_picks_teacher_first_for_interactive_recovery() -> None:
    mode = resolve_diarization_mode(
        "auto",
        recovery_stats={"speech_s_before": 100000, "speech_s_after": 110000},
        clustering_k=2,
        clustering_silhouette=0.15,
    )
    assert mode == "teacher_first"


def test_auto_keeps_legacy_for_lecture() -> None:
    mode = resolve_diarization_mode(
        "auto",
        recovery_stats={"speech_s_before": 480000, "speech_s_after": 480000},
        clustering_k=1,
        clustering_silhouette=0.0,
    )
    assert mode == "legacy"


def test_explicit_mode_unchanged() -> None:
    assert resolve_diarization_mode("legacy") == "legacy"
    assert resolve_diarization_mode("teacher_first") == "teacher_first"
