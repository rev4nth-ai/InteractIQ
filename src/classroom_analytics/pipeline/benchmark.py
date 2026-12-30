"""Score many recordings with one command and add the counts up.

A manifest lists results and their references:

    {"items": [
      {"name": "class1", "result": "class1/result.json", "transcript": "class1.txt",
       "teachers": ["MS RAO"], "source": "official transcript"},
      {"name": "class2", "result": "class2/result.json", "annotation": "class2.json"}
    ]}

``transcript`` is a text with speaker names that a person wrote. ``annotation`` is an export
of the annotation page and counts only when it is marked verified. Paths are relative to the
manifest. Totals add counts, so a long class weighs more than a short one. The two kinds of
evidence are never added together.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from classroom_analytics.ground_truth import load_ground_truth
from classroom_analytics.pipeline.accounting import talk_account
from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth
from classroom_analytics.pipeline.replies import REPLIED, link_replies
from classroom_analytics.pipeline.transcript_eval import Reference, align, normalize, parse_reference, score_transcript
from classroom_analytics.pipeline.turns import is_counted_question, speaking_spans

# In the reference a reply counts when a student speaks before the teacher has said this
# many more words. The transcripts have no exact times.
WORDS_BEFORE_REPLY = 12


def _share(part: float, whole: float) -> float | None:
    return round(part / whole, 4) if whole else None


def prf(right: int, wrong: int, missed: int) -> dict[str, Any]:
    precision, recall = _share(right, right + wrong), _share(right, right + missed)
    f1 = None if not precision or not recall else round(2 * precision * recall / (precision + recall), 4)
    return {"right": right, "wrong": wrong, "missed": missed, "precision": precision, "recall": recall, "f1": f1}


def character_errors(ref: list[str], hyp: list[str], pairs: list[tuple[int | None, int | None]]) -> tuple[int, int]:
    """Character edits inside the word alignment, and the characters of the reference."""
    edits = 0
    for i, j in pairs:
        a, b = ref[i] if i is not None else "", hyp[j] if j is not None else ""
        if a == b:
            continue
        row = list(range(len(b) + 1))
        for x, ca in enumerate(a, start=1):
            previous, row[0] = row[0], x
            for y, cb in enumerate(b, start=1):
                previous, row[y] = row[y], min(row[y] + 1, row[y - 1] + 1, previous + (ca != cb))
        edits += row[-1]
    return edits, sum(len(w) for w in ref)


def reply_links(result: dict[str, Any], reference: Reference, heard: dict[int, int]) -> Counter:
    """Linked replies against who really speaks next. ``heard`` maps a word of the result to one of the reference."""
    words = result.get("words") or []
    questions = sorted(
        (q for q in result.get("questions") or [] if q.get("asker_role") == "teacher" and is_counted_question(q.get("question_type"))),
        key=lambda q: float(q["start_s"]),
    )
    spans = speaking_spans(
        [(float(r["start_s"]), float(r["end_s"]), str(r.get("role")), r.get("speaker_id")) for r in result.get("timeline") or []],
        [(float(w["start_s"]), float(w["end_s"]), str(w.get("role")), w.get("speaker_id")) for w in words],
    )
    links = link_replies([(float(q["start_s"]), float(q["end_s"])) for q in questions], spans)
    counts: Counter = Counter()
    for question, link in zip(questions, links):
        inside = [heard[i] for i, w in enumerate(words) if i in heard and float(question["start_s"]) - 0.01 <= float(w["start_s"]) < float(question["end_s"])]
        if not inside:
            continue
        last = max(inside)
        sentence = reference.words[last].sentence
        if reference.role(reference.words[last].speaker) != "teacher" or sentence not in reference.questions:
            continue
        counts[(link["outcome"] in REPLIED, _answered(reference, last, sentence))] += 1
    return counts


def _answered(reference: Reference, last: int, sentence: int) -> bool:
    said = 0
    for word in reference.words[last + 1 :]:
        role = reference.role(word.speaker)
        if role != "teacher":
            return role == "student"
        if word.sentence != sentence:
            said += 1
            if said > WORDS_BEFORE_REPLY or word.sentence in reference.questions:
                return False
    return False


def score_item(item: dict[str, Any], folder: Path) -> dict[str, Any]:
    result = json.loads((folder / item["result"]).read_text(encoding="utf-8"))
    meta = result.get("meta") or {}
    duration = float(meta.get("duration_s") or 0)
    row: dict[str, Any] = {
        "name": item.get("name") or item["result"],
        "source": item.get("source"),
        "duration_s": duration,
        "processing": {"wall_s": meta.get("pipeline_wall_s"), "times_real_time": _share(float(meta.get("pipeline_wall_s") or 0), duration), "stages": meta.get("stage_timings_s")},
        "voices": sum(1 for s in result.get("speakers") or [] if s.get("role") in {"teacher", "student"} and s.get("speaker_id") != "SX"),
        "account_consistent": talk_account(result)["consistent"],
        "teacher_unsure": bool((meta.get("methods") or {}).get("teacher_uncertain")),
    }
    if item.get("annotation"):
        row["annotation"] = evaluate_ground_truth(result, load_ground_truth(folder / item["annotation"]))
        return row
    reference = parse_reference((folder / item["transcript"]).read_text(encoding="utf-8"), teachers=item.get("teachers") or [], students=item.get("students") or [])
    row["transcript"] = score_transcript(result, reference, start_s=item.get("start_s"), end_s=item.get("end_s"))
    tokens = [(token, i) for i, word in enumerate(result.get("words") or []) for token in normalize(str(word.get("text") or ""))]
    ref = [word.text for word in reference.words]
    pairs = align(ref, [t for t, _ in tokens], clip=len(ref) > 1.5 * len(tokens) and len(ref) - len(tokens) > 100)
    edits, characters = character_errors(ref, [t for t, _ in tokens], pairs)
    links = reply_links(result, reference, {tokens[j][1]: i for i, j in pairs if i is not None and j is not None})
    # Only the part of the transcript that the recording covers is in ``pairs``.
    covered = sum(len(ref[i]) for i, _ in pairs if i is not None)
    row["characters"] = {"edits": edits, "reference": covered or characters}
    row["replies"] = prf(links[(True, True)], links[(True, False)], links[(False, True)])
    return row


def total(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts of all classes scored against transcripts, added up."""
    scored = [row for row in rows if "transcript" in row]
    if not scored:
        return {}
    add: Counter = Counter()
    short: Counter = Counter()
    for row in scored:
        t = row["transcript"]
        add.update(words=t["reference"]["words"], edits=sum(t["transcription"][k] for k in ("substitutions", "deletions", "insertions")))
        for role in ("teacher", "student"):
            for outcome, n in t["speakers"]["confusion"][role].items():
                add[f"{role}>{outcome}"] += n
        called = t["speakers"]["words_called_student_that_were"]
        right = t["speakers"]["confusion"]["student"].get("student", 0)
        add["called_student"] += round(right / called) if called else 0
        for key, value in t["student_turns"]["1-3 words"].items():
            short[key] += value
        q = t["questions"]
        found = sum(r["found"] for r in q["by_role"].values())
        correct = round((q["precision"] or 0) * q["predicted_questions"])
        add.update(q_right=correct, q_wrong=q["predicted_questions"] - correct, q_found=found, q_asked=q["reference_questions"])
        add.update(char_edits=row["characters"]["edits"], chars=row["characters"]["reference"])
        add.update(r_right=row["replies"]["right"], r_wrong=row["replies"]["wrong"], r_missed=row["replies"]["missed"])
    heard = {role: sum(n for key, n in add.items() if key.startswith(f"{role}>") and not key.endswith("not_heard")) for role in ("teacher", "student")}
    precision, recall = _share(add["q_right"], add["q_right"] + add["q_wrong"]), _share(add["q_found"], add["q_asked"])
    return {
        "classes": len(scored),
        "hours": round(sum(row["duration_s"] for row in scored) / 3600, 2),
        "word_error_rate": _share(add["edits"], add["words"]),
        "character_error_rate": _share(add["char_edits"], add["chars"]),
        "teacher_words_credited_to_teacher": _share(add["teacher>teacher"], heard["teacher"]),
        "student_words_credited_to_students": _share(add["student>student"], heard["student"]),
        "words_called_student_that_were": _share(add["student>student"], add["called_student"]),
        "words_with_unclear_voice": add["teacher>unknown"] + add["student>unknown"],
        "student_turns_of_1_to_3_words": dict(short),
        "questions": {
            "asked": add["q_asked"],
            "found": add["q_found"],
            "false": add["q_wrong"],
            "precision": precision,
            "recall": recall,
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision and recall else None,
        },
        "replies": prf(add["r_right"], add["r_wrong"], add["r_missed"]),
        "teacher_unsure": sum(row["teacher_unsure"] for row in scored),
    }


def run_benchmark(manifest: Path) -> dict[str, Any]:
    items = json.loads(manifest.read_text(encoding="utf-8"))["items"]
    rows = [score_item(item, manifest.parent) for item in items]
    verified = [row for row in rows if (row.get("annotation") or {}).get("available")]
    return {
        "note": (
            "Transcripts name the teacher but not single students, so they test teacher or student, not which student. "
            "Only classes marked verified by a person count as human-verified."
        ),
        "human_verified_classes": len(verified),
        "against_transcripts": total(rows),
        "classes": rows,
    }
