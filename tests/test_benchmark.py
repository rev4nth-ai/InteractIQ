"""The benchmark adds up counts of several classes and keeps two kinds of evidence apart."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from classroom_analytics.cli import app
from classroom_analytics.pipeline.benchmark import character_errors, prf, run_benchmark

TRANSCRIPT = """TEACHER: What is a cell? AUDIENCE: The smallest part of a plant.
TEACHER: Good. Why does it have a wall? It keeps the shape and it protects the inside from many things that could harm it.
"""


def _result(swap: bool = False) -> dict:
    said = [("T", "What is a cell?"), ("S1", "The smallest part of a plant."), ("T", "Good. Why does it have a wall?"), ("T", "It keeps the shape and it protects the inside from many things that could harm it.")]
    roles = {"T": "teacher", "S1": "student"}
    words, timeline, questions, at = [], [], [], 0.0
    for voice, text in said:
        start = at
        role = roles[voice] if not swap else "teacher"
        for word in text.split():
            words.append({"text": word, "start_s": round(at, 2), "end_s": round(at + 0.28, 2), "speaker_id": voice if not swap else "T", "role": role})
            at += 0.3
        timeline.append({"start_s": start, "end_s": at, "speaker_id": voice if not swap else "T", "role": role})
        if "?" in text:
            asked = text[text.index("W") :]
            first = at - 0.3 * len(asked.split())
            questions.append({"id": f"Q{len(questions)}", "text": asked, "start_s": round(first, 2), "end_s": round(at, 2), "asker_speaker_id": "T", "asker_role": "teacher", "question_type": "teacher_question"})
        at += 0.4
    return {"meta": {"duration_s": at, "pipeline_wall_s": 1.0, "methods": {}}, "speakers": [{"speaker_id": v, "role": r} for v, r in roles.items()], "metrics": {}, "timeline": timeline, "words": words, "questions": questions}


def _manifest(folder: Path, *results: dict) -> Path:
    (folder / "said.txt").write_text(TRANSCRIPT, encoding="utf-8")
    items = []
    for i, result in enumerate(results):
        (folder / f"{i}.json").write_text(json.dumps(result), encoding="utf-8")
        items.append({"name": f"class{i}", "result": f"{i}.json", "transcript": "said.txt", "teachers": ["TEACHER"]})
    path = folder / "manifest.json"
    path.write_text(json.dumps({"items": items}), encoding="utf-8")
    return path


def test_a_perfect_result_scores_perfectly(tmp_path: Path) -> None:
    scores = run_benchmark(_manifest(tmp_path, _result()))["against_transcripts"]
    assert (scores["word_error_rate"], scores["character_error_rate"]) == (0.0, 0.0)
    assert scores["teacher_words_credited_to_teacher"] == scores["student_words_credited_to_students"] == 1.0
    assert (scores["questions"]["precision"], scores["questions"]["recall"], scores["questions"]["f1"]) == (1.0, 1.0, 1.0)
    # The first question was answered. After the second the teacher went on.
    assert scores["replies"] == {"right": 1, "wrong": 0, "missed": 0, "precision": 1.0, "recall": 1.0, "f1": 1.0}


def test_counts_of_all_classes_are_added(tmp_path: Path) -> None:
    scores = run_benchmark(_manifest(tmp_path, _result(), _result(swap=True)))
    total = scores["against_transcripts"]
    assert total["classes"] == 2
    assert total["student_words_credited_to_students"] == 0.5
    assert total["replies"]["missed"] == 1
    assert scores["human_verified_classes"] == 0


def test_only_verified_annotations_count_as_human_verified(tmp_path: Path) -> None:
    (tmp_path / "r.json").write_text(json.dumps(_result()), encoding="utf-8")
    note = {"recording_id": "r", "duration_s": 12.0, "review_status": "draft", "turns": [{"start_s": 0, "end_s": 1.2, "speaker_id": "T"}]}
    (tmp_path / "a.json").write_text(json.dumps(note), encoding="utf-8")
    (tmp_path / "m.json").write_text(json.dumps({"items": [{"result": "r.json", "annotation": "a.json"}]}), encoding="utf-8")
    scores = run_benchmark(tmp_path / "m.json")
    assert scores["human_verified_classes"] == 0
    assert scores["against_transcripts"] == {}
    assert scores["classes"][0]["annotation"]["available"] is False


def test_the_command_writes_the_full_scores(tmp_path: Path) -> None:
    out = tmp_path / "scores.json"
    done = CliRunner().invoke(app, ["benchmark", str(_manifest(tmp_path, _result())), "--out", str(out)])
    assert done.exit_code == 0, done.output
    assert json.loads(out.read_text(encoding="utf-8"))["classes"][0]["name"] == "class0"


def test_small_helpers() -> None:
    assert character_errors(["cell", "wall"], ["call"], [(0, 0), (1, None)]) == (5, 8)
    assert prf(0, 0, 0)["f1"] is None
