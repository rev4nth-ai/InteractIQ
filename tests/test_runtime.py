"""CPU thread configuration smoke test."""

from classroom_analytics.runtime import configure_cpu_threads


def test_configure_cpu_threads() -> None:
    info = configure_cpu_threads(2)
    assert info["threads"] == 2
    assert info["logical_cpus"] >= 1
