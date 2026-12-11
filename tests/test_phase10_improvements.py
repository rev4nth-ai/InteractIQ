"""Phase 10 unit tests: clustering MCS, questions conservatism, bumper teacher."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.clustering import (
    absorb_opening_outlier_clusters,
    absorb_small_clusters,
    cluster_embeddings,
    l2_normalize,
)
from classroom_analytics.pipeline.questions import _is_question_utterance, detect_questions
from classroom_analytics.pipeline.teacher import identify_teacher, score_t1
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words


def _blob(center: np.ndarray, n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, center.size)) * 0.04 + center
    return l2_normalize(x)


def test_absorb_small_clusters_merges_tiny_outlier() -> None:
    # High-similarity fragment of the main speaker (not a distinct student).
    dim = 16
    center = np.array([1.0] + [0.0] * (dim - 1))
    main = _blob(center, 40, seed=0)
    tiny = _blob(center, 3, seed=1)
    x = np.vstack([main, tiny])
    labels = np.array([0] * 40 + [1] * 3, dtype=np.int64)
    durs = np.array([1.5] * 40 + [1.5] * 3, dtype=np.float64)
    out = absorb_small_clusters(
        x, labels, durations_s=durs, min_cluster_speech_s=20.0, min_cluster_windows=8
    )
    assert len(set(out.tolist())) == 1


def test_absorb_opening_outlier() -> None:
    dim = 8
    main = _blob(np.ones(dim), 30, seed=2)
    bump = _blob(-np.ones(dim), 5, seed=3)
    x = np.vstack([bump, main])
    labels = np.array([1] * 5 + [0] * 30, dtype=np.int64)
    starts = np.array([0.0, 2.0, 4.0, 6.0, 8.0] + list(np.linspace(60, 200, 30)))
    ends = starts + 1.5
    out = absorb_opening_outlier_clusters(
        x, labels, starts, ends, opening_s=45.0, max_opening_share=0.20
    )
    assert len(set(out.tolist())) == 1


def test_cluster_auto_still_separates_two_blobs() -> None:
    dim = 16
    a = _blob(np.array([1.0] + [0.0] * (dim - 1)), 25, seed=4)
    b = _blob(np.array([-1.0] + [0.0] * (dim - 1)), 25, seed=5)
    x = np.vstack([a, b])
    # Equal mass — MCS must not collapse genuine two-speaker case.
    durs = np.ones(50) * 1.5
    starts = np.linspace(0, 200, 50)
    ends = starts + 1.5
    result = cluster_embeddings(
        x,
        speaker_count="auto",
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
        max_cluster_windows=100,
    )
    assert result.k == 2


def test_question_rejects_incomplete_fragments() -> None:
    assert not _is_question_utterance("And what I mean by that is", role="teacher")
    assert not _is_question_utterance(
        "which has a billion letters in its alphabet.", role="teacher"
    )
    assert not _is_question_utterance(
        "is what we call algorithmic thinking,", role="teacher"
    )
    assert _is_question_utterance("What is a peak?", role="teacher")
    assert _is_question_utterance("Ready?", role="teacher")


def test_detect_questions_ready_prompt() -> None:
    words = [
        AssignedWord("Ready?", 1.0, 1.5, "en", "SPK_00", "teacher"),
    ]
    qs = detect_questions(words)
    assert len(qs) == 1


def test_bumper_skip_affects_early_floor() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 20.0),  # bumper-looking early mass
        SpeakerSegment("SPK_01", 40.0, 200.0),  # real teacher
    ]
    words = [
        Word("Creative", 1.0, 1.2, "en"),
        Word("Commons", 1.2, 1.5, "en"),
        Word("license", 1.5, 1.9, "en"),
        Word("OpenCourseWare", 2.0, 2.5, "en"),
    ]
    # Without bumper awareness SPK_00 can win early floor; with skip, SPK_01 wins T1.
    d = identify_teacher(segs, words, rule="T1")
    assert d.teacher_speaker_id == "SPK_01"
    assert "bumper_skip" in d.rule


def test_tiny_speaker_may_be_unassigned() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 2.0),
        SpeakerSegment("SPK_01", 5.0, 100.0),
    ]
    d = identify_teacher(segs, None, rule="T1", unassigned_max_share=0.05)
    assert d.teacher_speaker_id == "SPK_01"
    assert d.role_map["SPK_00"] == "unassigned"


def test_resolve_asr_mode_auto() -> None:
    from classroom_analytics.pipeline.p1 import resolve_asr_mode
    from classroom_analytics.pipeline.vad import VadSegment

    sparse = [VadSegment(0.0, 5.0)]
    assert resolve_asr_mode("auto", sparse, 20.0) == "per_segment"
    dense = [VadSegment(0.0, 18.0)]
    assert resolve_asr_mode("auto", dense, 20.0) == "full_file"
    assert resolve_asr_mode("full_file", sparse, 20.0) == "full_file"


def test_wider_silence_eps_recovers_near_gap_word() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 1.0), SpeakerSegment("SPK_00", 1.4, 2.0)]
    role_map = {"SPK_00": "teacher"}
    words = [Word("hello", 1.15, 1.25, "en")]
    assigned = assign_words(words, segs, role_map, silence_eps_s=0.55)
    assert assigned[0].speaker_id == "SPK_00"
