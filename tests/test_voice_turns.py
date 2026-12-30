"""Voice groups checked by whole turns. The voices are made of random directions, not recordings."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.p3 import settle_voices
from classroom_analytics.pipeline.speaker_ids import mentor_id_map
from classroom_analytics.pipeline.speaker_intelligence import build_speaker_intelligence
from classroom_analytics.pipeline.teacher import TeacherDecision
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline
from classroom_analytics.pipeline.voice_turns import (
    ROLE_CONFIDENCE,
    add_turn_confidence,
    describe_voices,
    leftover_groups,
    role_confidence,
    settle_leftovers,
    split_merged_people,
    turn_runs,
)
from classroom_analytics.pipeline.windows import SpeechWindow
from classroom_analytics.pipeline.word_assign import AssignedWord, group_sounds_to_unclear

DIMS = 192


class Room:
    """People with their own voice. Every window is that voice plus noise."""

    def __init__(self, people: int, *, noise: float = 0.75, seed: int = 0) -> None:
        self.rng = np.random.default_rng(seed)
        self.voices = np.linalg.qr(self.rng.normal(size=(DIMS, people)))[0].T
        self.noise = noise
        self.x: list[np.ndarray] = []
        self.labels: list[int] = []
        self.starts: list[float] = []
        self.at = 0.0

    def say(self, voice: np.ndarray | int, windows: int, label: int, *, gap: float = 0.0) -> None:
        self.at += gap
        base = self.voices[voice] if isinstance(voice, int) else voice
        for _ in range(windows):
            noise = self.rng.normal(size=DIMS)
            v = base / np.linalg.norm(base) + self.noise * noise / np.linalg.norm(noise)
            self.x.append(v / np.linalg.norm(v))
            self.labels.append(label)
            self.starts.append(self.at)
            self.at += 0.75

    def arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return np.stack(self.x), np.asarray(self.labels, dtype=np.int64), np.asarray(self.starts)


def _mixed_room() -> Room:
    """A teacher, and six students who ended up in one group, as in a long class."""
    room = Room(7)
    for round_ in range(3):
        for student in range(1, 7):
            room.say(0, 8, 0)
            room.say(student, 6, 1)
    return room


def test_a_group_of_several_people_is_taken_apart() -> None:
    x, labels, starts = _mixed_room().arrays()
    out = split_merged_people(x, labels, starts)
    assert set(out[labels == 0].tolist()) == {0}  # the teacher stays one voice
    students = out[labels == 1].reshape(3, 6, 6)
    assert len(set(students.ravel().tolist())) == 6
    for person in range(6):
        assert len(set(students[:, person].ravel().tolist())) == 1  # the same person in every round


def test_one_person_is_never_split() -> None:
    room = Room(2)
    for _ in range(20):
        room.say(0, 7, 0)
        room.say(1, 6, 1)
    x, labels, starts = room.arrays()
    assert np.array_equal(split_merged_people(x, labels, starts), labels)


def test_a_group_of_short_sounds_is_not_a_student() -> None:
    """The teacher's own "um" sounded different enough to become a student with 134 turns."""
    room = Room(40)
    hesitation = [0.42 * room.voices[0] + 0.9 * room.voices[k] for k in range(5, 25)]
    for sound in hesitation:
        room.say(0, 8, 0)
        room.say(sound, 1, 2)
        room.say(0, 8, 0)
        room.say(1, 7, 1)
    x, labels, starts = room.arrays()
    assert leftover_groups(describe_voices(x, labels, starts)) == [2]
    settled = settle_leftovers(x, labels, starts, teacher=0)
    pieces = settled.labels[labels == 2]
    assert 2 not in settled.labels  # the group is gone
    assert (pieces == 0).sum() >= 0.8 * len(pieces)  # its sounds went back to the teacher
    assert settled.info["pieces"] == 20


def test_short_replies_of_many_students_do_not_become_one_person_or_the_teacher() -> None:
    room = Room(30)
    for student in range(5, 25):
        room.say(0, 8, 0)
        room.say(student, 2, 2)
        room.say(1, 6, 1)
    x, labels, starts = room.arrays()
    settled = settle_leftovers(x, labels, starts, teacher=0)
    pieces = settled.labels[labels == 2]
    assert (pieces == settled.group).sum() >= 0.8 * len(pieces)
    assert (pieces == 0).sum() == 0


def test_a_quiet_student_with_a_steady_voice_is_kept() -> None:
    room = Room(3, noise=0.6)
    for _ in range(8):
        room.say(0, 9, 0)
        room.say(1, 1, 1)
    x, labels, starts = room.arrays()
    settled = settle_leftovers(x, labels, starts, teacher=0)
    assert settled.info["groups"] == 0
    assert np.array_equal(settled.labels, labels)


def test_a_window_that_fits_both_sides_is_not_forced() -> None:
    room = Room(3, noise=0.2)
    between = room.voices[0] + room.voices[1]
    for _ in range(4):
        room.say(0, 6, 0)
        room.say(between, 1, 1)  # between two different voices: nobody can tell
        room.say(1, 6, 1, gap=0)
    room.say(0, 6, 0)
    room.say(between, 1, 1)  # the teacher before and after: it is the teacher
    room.say(0, 6, 0)
    x, labels, starts = room.arrays()
    settled = settle_leftovers(x, labels, starts, teacher=0)
    assert settled.info["joined_neighbour"] == 1
    last = np.flatnonzero(labels == 1)[-1]
    assert settled.labels[last] == 0


def test_recordings_without_voices_do_not_fail() -> None:
    empty = np.zeros((0, DIMS)), np.zeros(0, dtype=np.int64), np.zeros(0)
    assert turn_runs(empty[1], empty[2]) == []
    assert len(split_merged_people(*empty)) == 0
    one = np.eye(1, DIMS), np.zeros(1, dtype=np.int64), np.zeros(1)
    assert settle_leftovers(*one, teacher=0).labels.tolist() == [0]


def test_confidence_is_the_measured_share_and_grows_with_the_lead() -> None:
    shares = [role_confidence(lead) for lead in (-0.5, 0.05, 0.15, 0.25, 0.35, 0.9)]
    assert shares == sorted(shares)
    assert set(shares) <= {share for _, share in ROLE_CONFIDENCE}
    timeline = [
        {"start_s": 0.0, "end_s": 10.0, "speaker_id": "T", "role": "teacher"},
        {"start_s": 10.0, "end_s": 11.0, "speaker_id": "S1", "role": "student"},
        {"start_s": 11.0, "end_s": 12.0, "speaker_id": "UNKNOWN", "role": "unknown"},
        {"start_s": 12.0, "end_s": 13.0, "speaker_id": None, "role": "silence"},
    ]
    add_turn_confidence(timeline, [(0.0, 10.0, 0.6), (10.0, 11.0, 0.12)])
    assert [row.get("certainty") for row in timeline] == ["clear", "weak", None, None]


def test_the_timeline_names_unclear_speech_and_students_not_told_apart() -> None:
    room = Room(30)
    for student in range(5, 25):
        room.say(0, 8, 0)
        room.say(student, 2, 2)
        room.say(1, 6, 1)
    x, labels, starts = room.arrays()
    windows = [SpeechWindow(i, float(s), float(s) + 1.5) for i, s in enumerate(starts)]
    segments = build_timeline(windows, labels, duration_s=float(starts[-1]) + 2)
    decision = TeacherDecision("SPK_00", {"SPK_00": "teacher", "SPK_01": "student", "SPK_02": "student"}, "test")
    settled = settle_voices(x, windows, labels, segments, decision, duration_s=float(starts[-1]) + 2)
    assert "SPK_02" not in settled.decision.role_map
    assert settled.decision.role_map["SX"] == "student"
    ids = mentor_id_map(settled.decision.role_map, settled.segments, teacher_speaker_id="SPK_00")
    assert (ids["SPK_00"], ids["SPK_01"], ids["SX"]) == ("T", "S1", "SX")


def test_a_cough_in_the_group_is_credited_to_nobody() -> None:
    segments = [SpeakerSegment("SX", 0.0, 1.0), SpeakerSegment("SX", 5.0, 6.0)]
    words = [AssignedWord("Yes.", 0.2, 0.5, "en", "SX", "student"), AssignedWord("Um,", 5.2, 5.5, "en", "SX", "student")]
    words, segments = group_sounds_to_unclear(words, segments)
    assert [s.speaker_id for s in segments] == ["SX", "UNKNOWN"]
    assert [w.role for w in words] == ["student", "unknown"]


def test_a_doubt_names_its_reason_and_clear_voices_have_none() -> None:
    quality = {"T": {"turns_alike": 0.5, "nearest_voice": "S1", "nearest_similarity": 0.2}, "S1": {"turns_alike": 0.15, "nearest_voice": "T", "nearest_similarity": 0.2}}
    rows = [{"start_s": 40.0 * i, "end_s": 40.0 * i + 30, "speaker_id": s, "role": r} for i, (s, r) in enumerate([("T", "teacher"), ("S1", "student")] * 4)]
    result = {
        "meta": {"duration_s": 400},
        "speakers": [{"speaker_id": "T", "role": "teacher", "total_speech_s": 120}, {"speaker_id": "S1", "role": "student", "total_speech_s": 120}],
        "timeline": rows,
        "voice_quality": {"voices": quality},
        "speaker_review": {"separation_uncertain": True},
    }
    teacher, student = build_speaker_intelligence(result)["profiles"]
    assert (teacher["uncertain"], teacher["doubts"]) == (False, [])
    assert student["doubts"] == ["may be several people"]
