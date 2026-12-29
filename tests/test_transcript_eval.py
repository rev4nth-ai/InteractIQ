"""Scoring against a speaker-labelled transcript. Synthetic text, no audio."""

from __future__ import annotations

import time

from classroom_analytics.pipeline.transcript_eval import align, normalize, parse_reference, score_transcript

SRT = """1
00:00:01,000 --> 00:00:03,000
PROFESSOR: What is a prime
number?

2
00:00:03,500 --> 00:00:05,000
AUDIENCE: A number with
two factors.

3
00:00:05,500 --> 00:00:07,000
PROFESSOR: Exactly. [LAUGHTER]
AUDIENCE: [INAUDIBLE].
"""


def _result(*turns: tuple[str, str], questions: list[dict] | None = None) -> dict:
    words, clock = [], 0.0
    for role, text in turns:
        for word in text.split():
            words.append({"text": word, "start_s": clock, "end_s": clock + 0.3, "role": role, "speaker_id": role[0].upper()})
            clock += 0.4
    return {"words": words, "questions": questions or []}


def test_captions_with_labels_inside_a_cue() -> None:
    ref = parse_reference(SRT)
    assert ref.turn_speakers == ["PROFESSOR", "AUDIENCE", "PROFESSOR", "AUDIENCE"]
    assert ref.roles["PROFESSOR"], ref.roles["AUDIENCE"] == ("teacher", "student")
    assert [w.text for w in ref.words][:5] == ["what", "is", "a", "prime", "number"]
    assert ref.unclear["AUDIENCE"] == 1
    assert "laughter" not in {w.text for w in ref.words}
    assert len(ref.questions) == 1


def test_running_text_keeps_the_sentence_before_a_name() -> None:
    text = "MARVIN MINSKY: I work on AI. MARVIN MINSKY: Yes. AUDIENCE: Why? MARVIN MINSKY: Because. Teacher: not a label here"
    ref = parse_reference(text)
    assert set(ref.roles) == {"MARVIN MINSKY", "AUDIENCE"}
    assert ref.roles["MARVIN MINSKY"] == "teacher"
    assert "ai" in {w.text for w in ref.words if w.speaker == "MARVIN MINSKY"}


def test_typed_transcript_with_numbered_students() -> None:
    ref = parse_reference("Teacher: Who can add these?\nStudent 1: Five sixths.\nStudent 2: I got it too.\n")
    assert ref.roles == {"TEACHER": "teacher", "STUDENT 1": "student", "STUDENT 2": "student"}


def test_perfect_result_scores_perfectly() -> None:
    result = _result(("teacher", "What is a prime number?"), ("student", "A number with two factors."), ("teacher", "Exactly."))
    result["questions"] = [{"text": "What is a prime number?", "start_s": 0.0, "asker_role": "teacher"}]
    scores = score_transcript(result, parse_reference(SRT))
    assert scores["transcription"]["wer"] == 0.0
    assert scores["speakers"]["student_words_found"] == 1.0
    assert scores["speakers"]["words_called_student_that_were"] == 1.0
    assert (scores["questions"]["precision"], scores["questions"]["recall"], scores["questions"]["right_asker_role"]) == (1.0, 1.0, 1.0)
    assert scores["student_turns"]["4-10 words"] == {"total": 1, "heard": 1, "credited": 1}


def test_student_answer_given_to_the_teacher_is_counted() -> None:
    result = _result(("teacher", "What is a prime number? A number with two factors. Exactly."))
    scores = score_transcript(result, parse_reference(SRT))
    assert scores["transcription"]["student_words_heard"] == 1.0
    assert scores["speakers"]["student_words_found"] == 0.0
    assert scores["student_turns"]["4-10 words"] == {"total": 1, "heard": 1, "credited": 0}


def test_unheard_student_is_not_blamed_on_speaker_separation() -> None:
    # The student says "with two factors", which shares no word with the teacher.
    reference = parse_reference(SRT.replace("AUDIENCE: A number with", "AUDIENCE: Only with"))
    result = _result(("teacher", "What is a prime number? Exactly."))
    scores = score_transcript(result, reference)
    assert scores["transcription"]["student_words_heard"] == 0.0
    assert scores["speakers"]["student_words_credited_to_students"] is None
    assert scores["speakers"]["teacher_words_credited_to_teacher"] == 1.0


def test_a_clip_is_located_inside_a_longer_transcript() -> None:
    whole = "TEACHER: " + " ".join(f"alpha{i}" for i in range(200)) + " STUDENT: " + " ".join(f"beta{i}" for i in range(20)) + "."
    clip = _result(("teacher", " ".join(f"alpha{i}" for i in range(150, 200))), ("student", " ".join(f"beta{i}" for i in range(10))))
    scores = score_transcript(clip, parse_reference(whole))
    assert scores["transcription"]["wer"] == 0.0
    assert scores["reference"]["words"] == 60


def test_time_window_limits_the_reference() -> None:
    scores = score_transcript(_result(("student", "A number with two factors.")), parse_reference(SRT), start_s=3.0, end_s=5.2)
    assert (scores["reference"]["words"], scores["transcription"]["wer"]) == (5, 0.0)


def test_normalising_ignores_fillers_case_and_small_number_spelling() -> None:
    assert normalize("Um, Two well-known FACTS, it's 7.") == ["2", "well", "known", "facts", "it's", "7"]


def test_alignment_counts_each_kind_of_error() -> None:
    pairs = align(["a", "b", "c"], ["a", "x", "c", "d"])
    assert pairs == [(0, 0), (1, 1), (2, 2), (None, 3)]
    assert align([], ["a"]) == [(None, 0)]
    assert align(["a"], []) == [(0, None)]


def test_an_hour_of_words_is_scored_quickly() -> None:
    words = [f"w{(i * 7919) % 900}" for i in range(9000)]
    started = time.perf_counter()
    pairs = align(words, words[:4000] + words[4005:])
    assert time.perf_counter() - started < 20
    assert sum(1 for i, j in pairs if j is None) == 5
