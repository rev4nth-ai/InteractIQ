"""CPU thread configuration smoke test."""

from classroom_analytics.runtime import configure_cpu_threads, recommended_cpu_threads


def test_configure_cpu_threads() -> None:
    info = configure_cpu_threads(2)
    assert info["threads"] == 2
    assert info["logical_cpus"] >= 1


def test_recommended_threads_by_asr_mode() -> None:
    assert recommended_cpu_threads("full_file") <= 4
    assert recommended_cpu_threads("per_segment") <= 8
    assert recommended_cpu_threads("per_segment") >= recommended_cpu_threads("full_file")
