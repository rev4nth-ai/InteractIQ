"""Regression checks for the latest classroom attribution failures.

These tests use synthetic fixtures. They do not establish real-world accuracy.
"""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.clustering import l2_normalize, refine_assigned_clusters
from classroom_analytics.pipeline.lesson_analytics import analyze_lesson
from classroom_analytics.pipeline.mic_activity import refine_labels_with_microphone
from classroom_analytics.pipeline.participation import build_participation
from classroom_analytics.api.pdf_report import build_pdf
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.windows import SpeechWindow
from classroom_analytics.pipeline.word_assign import assign_words
from classroom_analytics.pipeline.asr import Word
from pypdf import PdfReader


def _blob(center: np.ndarray, n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return l2_normalize(rng.normal(size=(n, center.size)) * 0.03 + center)


def test_short_distinct_speaker_is_not_absorbed_only_for_duration() -> None:
    from classroom_analytics.pipeline.clustering import absorb_small_clusters

    teacher = l2_normalize(np.ones((24, 8)))
    student = l2_normalize(-np.ones((3, 8)))
    x = np.vstack([teacher, student])
    labels = np.array([0] * 24 + [1] * 3, dtype=np.int64)
    durs = np.array([1.5] * 24 + [0.8] * 3, dtype=np.float64)
    out = absorb_small_clusters(
        x,
        labels,
        durations_s=durs,
        min_cluster_speech_s=20.0,
        noise_max_speech_s=4.0,
        absorb_min_cosine=0.55,
    )
    assert len(set(out.tolist())) == 2


def test_short_spoken_acknowledgement_is_not_smoothed_away() -> None:
    from classroom_analytics.pipeline.resegmentation import absorb_sandwiched_islands

    segs = [
        SpeakerSegment("T", 0.0, 4.0),
        SpeakerSegment("S1", 4.0, 4.5),
        SpeakerSegment("T", 4.5, 8.0),
    ]
    words = [Word("yes", 4.1, 4.35, "en")]
    kept = absorb_sandwiched_islands(segs, words=words)
    assert [seg.speaker_id for seg in kept] == ["T", "S1", "T"]
    smoothed = absorb_sandwiched_islands(segs)
    assert [seg.speaker_id for seg in smoothed] == ["T"]


def test_centroid_refine_recovers_windows_left_on_the_wrong_speaker() -> None:
    teacher = np.array([1.0, 0.0, 0.0, 0.0])
    student = np.array([0.0, 1.0, 0.0, 0.0])
    x = np.vstack([_blob(teacher, 12, 1), _blob(student, 10, 2)])
    labels = np.array([0] * 12 + [1] * 4 + [0] * 6, dtype=np.int64)
    refined, flips = refine_assigned_clusters(x, labels, min_margin=0.04)
    assert flips >= 4
    assert len(set(refined.tolist())) == 2
    assert len(set(refined[12:].tolist())) == 1
    assert refined[12] != refined[0]


def test_microphone_quiet_speech_is_not_kept_on_the_mic_speaker() -> None:
    sample_rate = 16000
    duration = 4.0
    n = int(duration * sample_rate)
    mixed = np.zeros(n, dtype=np.float32)
    mic = np.zeros(n, dtype=np.float32)
    # Teacher mic and mixed audio share the first two seconds.
    t = np.arange(int(2.0 * sample_rate)) / sample_rate
    tone = 0.2 * np.sin(2 * np.pi * 180 * t).astype(np.float32)
    mixed[: tone.size] = tone
    mic[: tone.size] = tone
    # Later mixed speech has no microphone energy.
    mixed[int(2.2 * sample_rate) : int(3.6 * sample_rate)] = tone[: int(1.4 * sample_rate)]
    teacher = np.array([1.0, 0.0, 0.0])
    student = np.array([0.0, 1.0, 0.0])
    embeddings = np.vstack([_blob(teacher, 3, 4), _blob(student, 3, 5)])
    labels = np.array([0, 0, 0, 0, 0, 0], dtype=np.int64)
    windows = [
        SpeechWindow(0, 0.0, 0.6),
        SpeechWindow(1, 0.7, 1.3),
        SpeechWindow(2, 1.4, 2.0),
        SpeechWindow(3, 2.2, 2.7),
        SpeechWindow(4, 2.8, 3.2),
        SpeechWindow(5, 3.2, 3.6),
    ]
    # Give the later windows a student-like embedding so reassignment has a target cluster.
    labels[3:] = 1
    labels[3] = 0
    refined, info = refine_labels_with_microphone(
        embeddings, labels, windows, mixed, mic, sample_rate
    )
    assert info["applied"] is True
    assert refined[3] == 1
    assert refined[0] == 0


def test_boundary_tie_is_not_forced_onto_the_teacher() -> None:
    words = [Word("yes", 1.0, 1.4, "en")]
    segments = [
        SpeakerSegment("T", 0.0, 1.2),
        SpeakerSegment("S1", 1.2, 2.0),
    ]
    assigned = assign_words(words, segments, {"T": "teacher", "S1": "student"}, teacher_id="T")
    assert assigned[0].speaker_id == "UNKNOWN"
    assert assigned[0].boundary is True
    assert assigned[0].assignment_rule == "uncertain_overlap"


def test_modal_student_statement_is_not_counted_as_a_question() -> None:
    from classroom_analytics.pipeline.word_assign import AssignedWord

    words = [
        AssignedWord("might", 1.0, 1.2, "en", "S1", "student"),
        AssignedWord("depend", 1.2, 1.5, "en", "S1", "student"),
        AssignedWord("too", 1.5, 1.7, "en", "S1", "student"),
        AssignedWord("much", 1.7, 1.9, "en", "S1", "student"),
        AssignedWord("on", 1.9, 2.0, "en", "S1", "student"),
        AssignedWord("AI.", 2.0, 2.3, "en", "S1", "student"),
    ]
    assert detect_questions(words) == []


def test_question_keeps_student_attribution_and_type() -> None:
    from classroom_analytics.pipeline.word_assign import AssignedWord

    words = [
        AssignedWord("Why", 4.0, 4.2, "en", "S1", "student"),
        AssignedWord("is", 4.2, 4.3, "en", "S1", "student"),
        AssignedWord("that", 4.3, 4.5, "en", "S1", "student"),
        AssignedWord("wrong?", 4.5, 4.9, "en", "S1", "student"),
    ]
    questions = detect_questions(words)
    assert len(questions) == 1
    assert questions[0].asker_role == "student"
    assert questions[0].question_type == "student_question"
    assert questions[0].confidence > 0.5


def test_lesson_coverage_counts_supplied_concepts_only() -> None:
    result = {
        "timeline": [{"start_s": 0.0, "end_s": 4.0, "speaker_id": "T", "role": "teacher"}],
        "words": [
            {"text": "Machine", "start_s": 0.2},
            {"text": "learning", "start_s": 0.6},
            {"text": "uses", "start_s": 1.0},
            {"text": "data", "start_s": 1.3},
        ],
        "questions": [],
    }
    lesson = analyze_lesson(
        result,
        {
            "topic": "Artificial intelligence",
            "key_concepts": ["Machine Learning", "Spam Detection"],
            "syllabus_text": "Machine learning learns patterns from data.",
            "learning_objectives": ["Explain machine learning."],
        },
    )
    assert lesson["concept_coverage_pct"] == 50.0
    assert "machine learning" in lesson["concepts_mentioned"]
    assert lesson["segments"][0]["reason"]
    assert "proof of learning" in lesson["disclaimer"]
    assert "spam detection" in lesson["missing_concepts"]


def test_participation_and_duration_reconciliation() -> None:
    result = {
        "meta": {"duration_s": 10.0},
        "metrics": {"teacher_talk_s": 4.0, "student_talk_s": 3.0, "silence_s": 3.0},
        "timeline": [
            {"start_s": 0.0, "end_s": 4.0, "speaker_id": "T", "role": "teacher"},
            {"start_s": 4.2, "end_s": 5.0, "speaker_id": "S1", "role": "student"},
            {"start_s": 5.0, "end_s": 7.2, "speaker_id": "S1", "role": "student"},
            {"start_s": 7.2, "end_s": 10.0, "speaker_id": None, "role": "silence"},
        ],
        "questions": [
            {"id": "Q1", "asker_role": "teacher", "start_s": 1.0, "end_s": 3.8, "text": "What is AI?"}
        ],
        "words": [{"text": "yes", "start_s": 4.3, "speaker_id": "UNKNOWN", "boundary": True}],
    }
    participation = build_participation(result)
    assert participation["duration_reconciliation"]["within_tolerance"] is True
    assert participation["student_responses_to_teacher_questions"]
    assert participation["uncertain_word_count"] == 1
    assert "not evidence of inattention" in participation["disclaimer"]


def test_pdf_includes_participation_warning(tmp_path) -> None:
    pdf_path = tmp_path / "report.pdf"
    build_pdf(
        pdf_path,
        {"session_id": "s", "title": "Class", "duration_s": 10.0},
        {
            "meta": {"duration_s": 10.0},
            "metrics": {"teacher_talk_s": 4.0, "student_talk_s": 1.0, "silence_s": 5.0, "questions_teacher": 1, "questions_student": 0},
            "speakers": [{"speaker_id": "S2", "role": "student", "total_speech_s": 1.2}],
            "speaker_intelligence": {"profiles": [{"speaker_id": "S2", "talk_s": 1.2, "role": "student"}]},
            "timeline": [{"start_s": 0.0, "end_s": 1.2, "speaker_id": "S2", "role": "student"}],
            "words": [{"text": "hello", "start_s": 0.1, "end_s": 0.4}],
            "questions": [{"start_s": 0.2, "asker_role": "student", "question_type": "student_question", "confidence": 0.8, "text": "Ready?", "purpose": "student_clarification"}],
            "participation": {
                "disclaimer": "Participation figures are observed speaking measurements.",
                "speakers": [{"speaker_id": "S2", "turn_count": 1, "average_turn_s": 1.2, "short_responses": 1, "long_responses": 0}],
                "student_responses_to_teacher_questions": [],
                "unanswered_teacher_questions": [],
                "uncertain_word_count": 0,
                "duration_reconciliation": {"recording_s": 10.0, "accounted_s": 10.0, "delta_s": 0.0, "tolerance_s": 0.75},
            },
            "lesson_analytics": {},
            "video_analytics": {"enabled": False, "status": "skipped", "reason": "Video analysis is disabled."},
        },
    )
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    assert "Participation measurements" in text
    assert "less than 5 seconds" in text
    # The PDF used to print the internal name "student_question". It now says in words what a
    # question is for, and who asked how many.
    assert "Ready?" in text and "student_question" not in text
    assert "Teacher 0, students 1" in text and "student wants something explained" in " ".join(text.split())
