"""Map internal SPK_* labels to mentor scoring IDs: T, S1, S2, ..."""

from __future__ import annotations

from classroom_analytics.pipeline.timeline import OVERLAP_SPEAKER_ID, SpeakerSegment, speaker_totals


KEPT_IDS = ("SX", "UNKNOWN")


def mentor_id_map(
    role_map: dict[str, str],
    segments: list[SpeakerSegment],
    *,
    teacher_speaker_id: str | None,
) -> dict[str, str]:
    """
    Return mapping old_id -> mentor_id.

    Teacher → ``T``. Students ordered by descending talk time → ``S1``, ``S2``, ...
    Unassigned / unknown keep a stable ``U`` / ``U2`` style only if present.
    """
    totals = speaker_totals(segments)
    mapping: dict[str, str] = {}

    teacher = teacher_speaker_id
    if teacher is None:
        for spk, role in role_map.items():
            if role == "teacher":
                teacher = spk
                break

    if teacher is not None and teacher in role_map:
        mapping[teacher] = "T"

    students = [
        spk
        for spk, role in role_map.items()
        if role == "student" and spk not in {teacher, *KEPT_IDS}
    ]
    students.sort(key=lambda s: (-totals.get(s, 0.0), s))
    for i, spk in enumerate(students, start=1):
        mapping[spk] = f"S{i}"

    # Not single people, so they never get a number.
    mapping.update({spk: spk for spk in KEPT_IDS if spk in role_map})

    if OVERLAP_SPEAKER_ID in role_map or any(seg.speaker_id == OVERLAP_SPEAKER_ID for seg in segments):
        mapping[OVERLAP_SPEAKER_ID] = OVERLAP_SPEAKER_ID

    # Any remaining roles (e.g. unassigned)
    rest = [spk for spk in role_map if spk not in mapping]
    rest.sort()
    for i, spk in enumerate(rest, start=1):
        mapping[spk] = "U" if i == 1 else f"U{i}"

    return mapping


def remap_role_map(role_map: dict[str, str], id_map: dict[str, str]) -> dict[str, str]:
    return {id_map[k]: v for k, v in role_map.items() if k in id_map}
