"""Diarization policy: automatic runs use one path, the others stay selectable."""

from __future__ import annotations

import pytest

from classroom_analytics.pipeline.diarization_policy import resolve_diarization_mode


@pytest.mark.parametrize(
    ("requested", "used"), [("auto", "legacy"), ("legacy", "legacy"), ("teacher_first", "teacher_first"), ("biggest_cluster", "biggest_cluster")]
)
def test_only_auto_is_decided_for_the_user(requested: str, used: str) -> None:
    assert resolve_diarization_mode(requested) == used
