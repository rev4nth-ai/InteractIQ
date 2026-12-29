"""Synthetic classroom scenarios for the latest-report regression set.

These fixtures check pipeline contracts. They do not establish real-world accuracy.
"""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.clustering import cluster_embeddings, l2_normalize
from classroom_analytics.pipeline.mic_activity import refine_labels_with_microphone
from classroom_analytics.pipeline.participation import build_participation
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.resegmentation import absorb_sandwiched_islands
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline
from classroom_analytics.pipeline.windows import SpeechWindow, make_windows, voiced_duration_s
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words


def _voices(counts: list[int], dim: int = 12) -> np.ndarray:
    rows = []
    for index, count in enumerate(counts):
        center = np.zeros(dim, dtype=np.float64)
        center[index] = 1.0
        rng = np.random.default_rng(index + 3)
        rows.append(l2_normalize(rng.normal(size=(count, dim)) * 0.03 + center))
    return np.vstack(rows)


def test_one_teacher_and_one_student_auto_k() -> None:
    result = cluster_embeddings(_voices([18, 16]), speaker_count="auto", max_cluster_windows=80)
    assert result.k == 2


def test_one_teacher_and_two_students_auto_k() -> None:
    result = cluster_embeddings(_voices([16, 14, 14]), speaker_count="auto", max_cluster_windows=80)
    assert result.k == 3


def test_one_teacher_and_ten_students_is_not_forced_to_three() -> None:
    result = cluster_embeddings(_voices([12] * 11), speaker_count="auto", k_max=12, max_cluster_windows=140)
    assert result.k != 3 or result.k >= 4
    assert result.k >= 4


def test_short_acknowledgement_keeps_its_speaker() -> None:
    segs = [
        SpeakerSegment("T", 0.0, 3.0),
        SpeakerSegment("S1", 3.0, 3.4),
        SpeakerSegment("T", 3.4, 6.0),
    ]
    kept = absorb_sandwiched_islands(segs, words=[Word("okay", 3.05, 3.28, "en")])
    assert [seg.speaker_id for seg in kept] == ["T", "S1", "T"]


def test_long_student_answer_stays_one_turn() -> None:
    words = [
        Word("Machine", 4.0, 4.4, "en"),
        Word("learning", 4.4, 5.0, "en"),
        Word("finds", 5.0, 5.4, "en"),
        Word("patterns.", 5.4, 6.2, "en"),
    ]
    assigned = assign_words(words, [SpeakerSegment("S1", 3.8, 6.4)], {"S1": "student"})
    assert {word.speaker_id for word in assigned} == {"S1"}


def test_teacher_question_then_student_answer() -> None:
    words = [
        AssignedWord("What", 1.0, 1.2, "en", "T", "teacher"),
        AssignedWord("is", 1.2, 1.4, "en", "T", "teacher"),
        AssignedWord("AI?", 1.4, 1.8, "en", "T", "teacher"),
        AssignedWord("AI", 3.0, 3.2, "en", "S1", "student"),
        AssignedWord("is", 3.2, 3.4, "en", "S1", "student"),
        AssignedWord("software.", 3.4, 4.0, "en", "S1", "student"),
    ]
    questions = detect_questions(words)
    assert len(questions) == 1
    assert questions[0].asker_role == "teacher"
    result = {
        "meta": {"duration_s": 6.0},
        "metrics": {"teacher_talk_s": 2.0, "student_talk_s": 2.0, "silence_s": 2.0},
        "timeline": [
            {"start_s": 1.0, "end_s": 1.8, "speaker_id": "T", "role": "teacher"},
            {"start_s": 3.0, "end_s": 4.0, "speaker_id": "S1", "role": "student"},
        ],
        "questions": [questions[0].to_dict()],
        "words": [],
    }
    participation = build_participation(result)
    assert participation["student_responses_to_teacher_questions"]


def test_rapid_speaker_changes_split_the_timeline() -> None:
    windows = [
        SpeechWindow(0, 0.0, 0.6),
        SpeechWindow(1, 0.6, 1.2),
        SpeechWindow(2, 1.2, 1.8),
        SpeechWindow(3, 1.8, 2.4),
    ]
    labels = np.array([0, 1, 0, 1], dtype=np.int64)
    segments = build_timeline(windows, labels, duration_s=2.4, merge_gap_s=0.0)
    assert [seg.speaker_id for seg in segments] == ["SPK_00", "SPK_01", "SPK_00", "SPK_01"]


def test_similar_voices_are_not_forced_apart() -> None:
    center = np.zeros(8)
    center[0] = 1.0
    x = l2_normalize(np.random.default_rng(4).normal(size=(24, 8)) * 0.02 + center)
    result = cluster_embeddings(x, speaker_count="auto", max_cluster_windows=40)
    assert result.k == 1


def test_silence_window_has_no_voiced_duration() -> None:
    silent = np.zeros(16000, dtype=np.float32)
    assert voiced_duration_s(silent, 16000) == 0.0
    windows = make_windows([VadSegment(0.0, 1.5)])
    assert windows


def test_overlapping_windows_keep_an_unknown_state() -> None:
    windows = [SpeechWindow(0, 0.0, 1.0), SpeechWindow(1, 0.0, 1.0)]
    labels = np.array([0, 1], dtype=np.int64)
    segments = build_timeline(windows, labels, duration_s=1.0, merge_gap_s=0.0)
    assert any(seg.speaker_id == "OVERLAP" for seg in segments)
    assigned = assign_words(
        [Word("both", 0.2, 0.6, "en")],
        segments,
        {"SPK_00": "teacher", "SPK_01": "student"},
    )
    assert assigned[0].speaker_id == "UNKNOWN"
    assert assigned[0].role == "unknown"


def test_hop_speaker_change_is_not_all_overlap() -> None:
    windows = [SpeechWindow(0, 0.0, 1.5), SpeechWindow(1, 0.75, 2.25)]
    labels = np.array([0, 1], dtype=np.int64)
    segments = build_timeline(windows, labels, duration_s=2.25, merge_gap_s=0.0)
    overlap = sum(seg.duration_s for seg in segments if seg.speaker_id == "OVERLAP")
    assert overlap < 0.2
    assert {seg.speaker_id for seg in segments} >= {"SPK_00", "SPK_01"}


def test_brief_speaker_is_not_absorbed_only_for_short_duration() -> None:
    from classroom_analytics.pipeline.clustering import absorb_small_clusters

    x = np.vstack([l2_normalize(np.ones((20, 6))), l2_normalize(-np.ones((3, 6)))])
    labels = np.array([0] * 20 + [1] * 3, dtype=np.int64)
    out = absorb_small_clusters(x, labels, durations_s=np.array([1.5] * 20 + [0.7] * 3))
    assert len(set(out.tolist())) == 2


def test_teacher_microphone_and_meeting_audio_together() -> None:
    sample_rate = 16000
    n = sample_rate * 3
    mixed = np.zeros(n, dtype=np.float32)
    mic = np.zeros(n, dtype=np.float32)
    tone = 0.2 * np.sin(2 * np.pi * 190 * np.arange(sample_rate) / sample_rate).astype(np.float32)
    mixed[:sample_rate] = tone
    mic[:sample_rate] = tone
    mixed[sample_rate + 800 : sample_rate + 800 + tone.size // 2] = tone[: tone.size // 2]
    teacher = np.array([1.0, 0.0, 0.0])
    student = np.array([0.0, 1.0, 0.0])
    embeddings = np.vstack(
        [
            l2_normalize(np.random.default_rng(1).normal(size=(3, 3)) * 0.02 + teacher),
            l2_normalize(np.random.default_rng(2).normal(size=(3, 3)) * 0.02 + student),
        ]
    )
    labels = np.array([0, 0, 0, 0, 1, 1], dtype=np.int64)
    windows = [
        SpeechWindow(0, 0.0, 0.4),
        SpeechWindow(1, 0.4, 0.8),
        SpeechWindow(2, 0.8, 1.0),
        SpeechWindow(3, 1.2, 1.6),
        SpeechWindow(4, 1.7, 2.1),
        SpeechWindow(5, 2.1, 2.5),
    ]
    refined, info = refine_labels_with_microphone(embeddings, labels, windows, mixed, mic, sample_rate)
    assert info["usable"] is True
    assert refined[0] == 0
    assert refined[3] == 1


def test_unknown_question_is_not_assigned_to_the_teacher() -> None:
    from classroom_analytics.pipeline.word_assign import AssignedWord

    questions = detect_questions(
        [
            AssignedWord("What", 2.0, 2.2, "en", "UNKNOWN", "unknown"),
            AssignedWord("is", 2.2, 2.4, "en", "UNKNOWN", "unknown"),
            AssignedWord("AI?", 2.4, 2.8, "en", "UNKNOWN", "unknown"),
        ]
    )
    assert len(questions) == 1
    assert questions[0].asker_role == "unknown"
    assert questions[0].question_type == "unclear"


def test_overlap_is_not_counted_as_student_talk() -> None:
    from classroom_analytics.pipeline.metrics import compute_metrics
    from classroom_analytics.pipeline.teacher import identify_teacher

    segments = [
        SpeakerSegment("SPK_00", 0.0, 4.0),
        SpeakerSegment("OVERLAP", 4.0, 5.0),
        SpeakerSegment("SPK_01", 5.0, 8.0),
    ]
    decision = identify_teacher(segments)
    assert decision.role_map.get("OVERLAP") == "unknown"
    assert decision.teacher_speaker_id != "OVERLAP"
    metrics = compute_metrics(segments, decision.role_map, [], duration_s=8.0)
    assert metrics.uncertain_s == 1.0
    assert metrics.student_talk_s == 3.0


def test_corrections_do_not_rewrite_original_result(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from classroom_analytics.api import sessions
    from classroom_analytics.api.app import app

    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_DATABASE_URL", raising=False)
    client = TestClient(app)
    created = client.post("/api/sessions", json={"title": "Correct", "consent_recording": True}).json()
    session_id = created["session_id"]
    analysis = sessions.analysis_dir(session_id)
    analysis.mkdir(parents=True, exist_ok=True)
    original = {
        "meta": {"duration_s": 4.0},
        "speakers": [{"speaker_id": "T", "role": "teacher", "total_speech_s": 2.0}],
        "timeline": [{"start_s": 0.0, "end_s": 2.0, "speaker_id": "T", "role": "teacher"}],
        "words": [],
        "questions": [],
        "metrics": {"teacher_talk_s": 2.0, "student_talk_s": 0.0, "silence_s": 2.0},
    }
    (analysis / "result.json").write_text(__import__("json").dumps(original), encoding="utf-8")
    sessions.update_session(session_id, status="completed", stage="report_ready")
    response = client.post(
        f"/api/sessions/{session_id}/speaker-corrections",
        json={"corrections": [{"action": "set_role", "speaker_id": "T", "role": "student"}]},
    )
    assert response.status_code == 200
    saved = __import__("json").loads((analysis / "result.json").read_text(encoding="utf-8"))
    assert saved["speakers"][0]["role"] == "teacher"
    reviewed = __import__("json").loads((analysis / "result_reviewed.json").read_text(encoding="utf-8"))
    assert reviewed["original_predictions"]["speakers"][0]["role"] == "teacher"
