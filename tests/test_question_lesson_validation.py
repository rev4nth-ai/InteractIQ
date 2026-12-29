"""Question and lesson validation cases. These are contract tests, not classroom accuracy."""

from classroom_analytics.pipeline.lesson_analytics import analyze_lesson
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.word_assign import AssignedWord


def _words(tokens: list[str], speaker: str, role: str, start: float = 1.0) -> list[AssignedWord]:
    words = []
    t = start
    for token in tokens:
        words.append(AssignedWord(token, t, t + 0.25, "en", speaker, role))
        t += 0.25
    return words


def test_direct_teacher_question() -> None:
    found = detect_questions(_words(["What", "is", "AI?"], "T", "teacher"))
    assert found and found[0].asker_role == "teacher"


def test_rhetorical_tag_is_not_counted() -> None:
    assert detect_questions(_words(["Okay?"], "T", "teacher")) == []


def test_student_question_keeps_student_attribution() -> None:
    found = detect_questions(_words(["Why", "is", "that", "wrong?"], "S1", "student"))
    assert found and found[0].asker_role == "student"


def test_short_question_with_mark() -> None:
    found = detect_questions(_words(["Ready?"], "T", "teacher"))
    assert found and found[0].text.endswith("?")


def test_question_without_punctuation() -> None:
    found = detect_questions(_words(["What", "is", "machine", "learning"], "T", "teacher"))
    assert found and found[0].question_type == "teacher_question"


def test_asr_artifact_is_not_forced_into_a_question() -> None:
    assert detect_questions(_words(["A", "is", "the", "ability"], "S1", "student")) == []


def test_duplicate_questions_are_not_counted_twice() -> None:
    words = _words(["What", "is", "AI?"], "T", "teacher") + _words(["What", "is", "AI?"], "T", "teacher", start=1.8)
    found = detect_questions(words)
    assert len(found) == 1


def test_unknown_question_stays_unknown() -> None:
    found = detect_questions(_words(["What", "is", "AI?"], "UNKNOWN", "unknown"))
    assert found and found[0].asker_role == "unknown"


def test_student_answer_after_teacher_prompt_can_be_related() -> None:
    result = {
        "timeline": [
            {"start_s": 0.0, "end_s": 2.0, "speaker_id": "T", "role": "teacher"},
            {"start_s": 2.2, "end_s": 5.0, "speaker_id": "S1", "role": "student"},
        ],
        "words": [
            {"text": "What", "start_s": 0.1},
            {"text": "is", "start_s": 0.4},
            {"text": "machine", "start_s": 0.7},
            {"text": "learning?", "start_s": 1.1},
            {"text": "It", "start_s": 2.3},
            {"text": "finds", "start_s": 2.6},
            {"text": "patterns", "start_s": 3.0},
            {"text": "in", "start_s": 3.4},
            {"text": "examples.", "start_s": 3.7},
        ],
        "questions": [],
    }
    lesson = analyze_lesson(
        result,
        {
            "topic": "Machine learning",
            "key_concepts": ["Machine Learning"],
            "learning_objectives": ["Explain machine learning."],
            "syllabus_text": "Machine learning learns patterns from data.",
        },
    )
    labels = {row["label"] for row in lesson["segments"]}
    assert "on_topic" in labels or "related" in labels
    assert all(row.get("reason") for row in lesson["segments"])
    assert "proof of learning" in lesson["disclaimer"]
