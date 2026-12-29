"""Telling voices apart. Artificial voice prints, no audio and no model."""

from __future__ import annotations

import numpy as np
import pytest

from classroom_analytics.pipeline.clustering import cluster_embeddings, l2_normalize, split_mixed_voices
from classroom_analytics.pipeline.p4 import _word_json
from classroom_analytics.pipeline.teacher import exchange_share, identify_teacher
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.word_assign import AssignedWord, voices_without_speech

HOP = 0.75


def _voices(count: int, *, alike: float = 0.2, seed: int = 0) -> np.ndarray:
    """``count`` voice prints that share a room, so different people are about ``alike`` similar."""
    rng = np.random.default_rng(seed)
    basis, _ = np.linalg.qr(rng.normal(size=(192, count + 1)))
    return np.stack([np.sqrt(alike) * basis[:, 0] + np.sqrt(1 - alike) * basis[:, i + 1] for i in range(count)])


def _lesson(turns: list[tuple[int, int]], voices: np.ndarray, *, spread: float = 0.75, seed: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Windows for ``(voice, number of windows)`` turns. ``spread`` gives the similarity seen in real rooms."""
    rng = np.random.default_rng(seed)
    who = np.concatenate([[v] * n for v, n in turns])
    noise = rng.normal(size=(len(who), 192))
    noise /= np.linalg.norm(noise, axis=1, keepdims=True)
    return l2_normalize(voices[who] + spread * noise), who, np.arange(len(who)) * HOP


def _cluster(x: np.ndarray, starts: np.ndarray) -> np.ndarray:
    return cluster_embeddings(x, window_durations_s=np.full(len(x), 1.5), window_starts_s=starts, window_ends_s=starts + 1.5).labels


def test_one_lecturer_stays_one_voice() -> None:
    voices = _voices(1)
    x, _, starts = _lesson([(0, 400)], voices)
    drift = l2_normalize(np.random.default_rng(3).normal(size=(1, 192)))[0]
    moving = l2_normalize(x + 0.35 * np.sin(np.linspace(0, 12, 400))[:, None] * drift)  # walks about while talking
    assert set(split_mixed_voices(moving, np.zeros(400, dtype=int), starts).tolist()) == {0}


def test_students_are_told_apart_and_the_teacher_is_the_largest_voice() -> None:
    """Five students together say more than the teacher. They must not become one big "teacher"."""
    turns = [turn for _ in range(6) for turn in ((0, 14), (1, 6), (0, 6), (2, 7), (3, 6), (0, 5), (4, 6), (5, 7))]
    x, who, starts = _lesson(turns, _voices(6))
    labels = _cluster(x, starts)
    assert len(set(labels.tolist())) == 6
    for person in range(6):
        found, sizes = np.unique(labels[who == person], return_counts=True)
        assert sizes.max() / sizes.sum() > 0.95
    largest = np.bincount(labels).argmax()
    assert (who[labels == largest] == 0).mean() > 0.95


def test_a_few_odd_windows_do_not_make_a_new_person() -> None:
    x, _, starts = _lesson([(0, 150), (1, 5), (0, 150)], _voices(2))
    assert set(split_mixed_voices(x, np.zeros(305, dtype=int), starts).tolist()) == {0}


def test_flickering_noise_is_not_a_second_person() -> None:
    """Every other window sounds different, as with a rattling fan. People do not take turns that fast."""
    x, _, starts = _lesson([(i % 2, 1) for i in range(120)], _voices(2))
    assert set(split_mixed_voices(x, np.zeros(120, dtype=int), starts).tolist()) == {0}


def test_one_person_found_in_two_groups_is_joined_again() -> None:
    x, who, starts = _lesson([(0, 40), (1, 20), (0, 40), (2, 20)], _voices(3))
    mixed = np.where(starts < starts[60], 0, 1)  # the teacher sits in both groups
    voices = split_mixed_voices(x, mixed, starts)
    assert len(set(voices.tolist())) == 3
    assert len(set(voices[who == 0].tolist())) == 1


def test_a_fixed_count_is_not_overruled() -> None:
    x, _, starts = _lesson([(0, 60), (1, 30), (2, 30)], _voices(3))
    fixed = cluster_embeddings(x, speaker_count="fixed2", window_durations_s=np.full(120, 1.5), window_starts_s=starts, window_ends_s=starts + 1.5)
    assert fixed.k == 2


def _said(text: str, voice: str, start: float) -> list[AssignedWord]:
    return [AssignedWord(w, start + i * 0.2, start + i * 0.2 + 0.15, "en", voice, "student") for i, w in enumerate(text.split())]


def test_hesitation_sounds_are_not_a_student() -> None:
    roles = {"T": "teacher", "S1": "student", "S2": "student", "S3": "student"}
    sounds = [SpeakerSegment("S1", t, t + 0.6) for t in (5.0, 30.0, 60.0, 90.0)]
    quiet = [SpeakerSegment("S2", t, t + 2.5) for t in (10.0, 40.0, 70.0)]  # speech that was not understood
    short = [SpeakerSegment("S3", t, t + 0.6) for t in (15.0, 45.0, 75.0)]  # "Yes." "Seven." "No, sir."
    words = [*_said("um", "S1", 5.0), *_said("Uh,", "S1", 30.0), *_said("Yes.", "S3", 15.0), *_said("Seven.", "S3", 45.0), *_said("No, sir.", "S3", 75.0)]
    assert voices_without_speech(words, [*sounds, *quiet, *short], roles) == ["S1"]


@pytest.mark.parametrize(("role", "written"), [("unassigned", "unassigned"), ("student", "student"), ("odd", "unknown")])
def test_words_of_an_announcer_are_not_student_words(role: str, written: str) -> None:
    assert _word_json(AssignedWord("Hello", 0.0, 0.4, "en", "U", role))["role"] == written


# --- which voice is the teacher


def _class(*turns: tuple[str, float]) -> list[SpeakerSegment]:
    segments, clock = [], 0.0
    for voice, seconds in turns:
        segments.append(SpeakerSegment(voice, clock, clock + seconds))
        clock += seconds + 0.5
    return segments


def test_a_student_who_talks_longest_is_not_the_teacher() -> None:
    """Seen in a real class: one student explained for three minutes, and the professor led the discussion."""
    turns = [("T", 5.0), ("A", 180.0), ("T", 6.0)]
    for student in "BCDEFGH":
        turns += [(student, 12.0), ("T", 6.0)]
    decision = identify_teacher(_class(*turns))
    assert decision.teacher_speaker_id == "T"
    assert decision.confidence < 0.5  # talk time disagrees, so a person should check


def test_a_lecturer_is_a_sure_choice() -> None:
    decision = identify_teacher(_class(("T", 300.0), ("A", 4.0), ("T", 200.0), ("B", 3.0), ("T", 100.0)))
    assert (decision.teacher_speaker_id, decision.confidence) == ("T", 1.0)


def test_changes_after_a_long_pause_do_not_count_as_an_exchange() -> None:
    segments = [SpeakerSegment("T", 0, 10), SpeakerSegment("A", 10.5, 12), SpeakerSegment("B", 40, 45)]
    assert exchange_share(segments) == {"T": 1.0, "A": 1.0, "B": 0.0}
