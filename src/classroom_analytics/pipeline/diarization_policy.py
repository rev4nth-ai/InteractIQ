"""Choose the diarization strategy (no ready-made diarizers)."""

from __future__ import annotations


def resolve_diarization_mode(requested: str) -> str:
    """
    ``auto`` clusters all voices and then chooses the teacher among them ("legacy").

    ``teacher_first`` was once the automatic choice for lively classes, because the first
    clustering merged students. Mixed voices are now split, and on the class it was used
    for, the normal path credits more words correctly (students 93% against 89%, teacher
    92% against 89%). It also measures how sure the choice of the teacher is. The other
    modes stay available for comparison with ``--diarization-mode``.
    """
    return "legacy" if requested == "auto" else requested
