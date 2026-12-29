"""Evidence-backed lesson alignment. Indicators only, not proof of learning."""

from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache
from typing import Any

from classroom_analytics.pipeline.turns import text_of, words_by_turn

STOPWORDS = frozenset(
    """
    the a an and or but to of in on for is are was were be been being am this that these those it its we you i they he
    she do does did can could would should will shall may might must have has had with as at by from about into onto over
    under after before during through between out up down off what why how when where who whom which whose your our their
    his her my me us them him so if then than too very just not no nor yes okay ok um uh all any some each every both few
    more most much many other another such only own same also because while until there here now again once let let's get
    got going gonna like well right yeah
    """.split()
)
# Words that appear in most lesson plans and most lessons. Hearing one says nothing about the topic.
GENERIC = frozenset(
    """
    student teacher pupil child class classroom lesson learn learning learner understand understanding explain describe
    identify know able use using used make making work working group example question answer today week unit chapter topic
    introduction introduce basic different one two three first second new thing people time way want need part give take
    show see look find think say said good idea word number name kind point start end next last
    """.split()
)
EXAMPLE_MARKERS = re.compile(
    r"\b(for example|for instance|such as|like when|suppose|imagine|let's say)\b",
    re.I,
)
TOKEN = re.compile(r"[a-z0-9']+")
SENTENCE = re.compile(r"[.!?\u2026\u0964\u061f\uff1f\u3002]+")
_ENDINGS = ("s", "es", "d", "ed", "ing", "er", "ers", "al", "ly")


def analyze_lesson(result: dict[str, Any], lesson: dict[str, Any] | None) -> dict[str, Any]:
    lesson = lesson or {}
    concepts = [term for term in _match_terms(lesson) if _key_words(term)]
    coverage_concepts = _coverage_concepts(lesson)
    turns = _turns(result)
    classified = _classify_with_context(turns, concepts, lesson)
    spoken = [row for row in classified if row["duration_s"] > 0]
    total_s = sum(row["duration_s"] for row in spoken) or 0.0
    on_topic_s = sum(row["duration_s"] for row in spoken if row["label"] == "on_topic")
    related_s = sum(row["duration_s"] for row in spoken if row["label"] == "related")
    off_topic_s = sum(row["duration_s"] for row in spoken if row["label"] == "off_topic")
    unclear_s = sum(row["duration_s"] for row in spoken if row["label"] == "unclear")
    teacher_on = sum(
        row["duration_s"] for row in spoken if row["role"] == "teacher" and row["label"] == "on_topic"
    )
    student_on = sum(
        row["duration_s"] for row in spoken if row["role"] == "student" and row["label"] == "on_topic"
    )
    questions = list(result.get("questions") or [])
    related_words = _related_words(lesson)
    relevant_student_questions = []
    for question in questions:
        if question.get("asker_role") != "student":
            continue
        label = _classify_text(str(question.get("text") or ""), concepts, related_words)["label"]
        if label in {"on_topic", "related"}:
            relevant_student_questions.append(
                {
                    "text": question.get("text"),
                    "start_s": question.get("start_s"),
                    "end_s": question.get("end_s"),
                    "label": label,
                }
            )
    covered = sorted(
        {
            concept
            for row in spoken
            for concept in row["matched_concepts"]
            if concept in coverage_concepts
        }
    )
    objectives = [str(item).strip() for item in (lesson.get("learning_objectives") or []) if str(item).strip()]
    objective_hits = []
    heard = {token for row in spoken for sentence in sentences_of(row["text"]) for token in sentence}
    for objective in objectives:
        # "Students will understand how plants make food" is about plants and food.
        keys = [key for key in _key_words(objective) if key not in GENERIC]
        hit = bool(keys) and sum(_heard(key, heard) for key in keys) >= math.ceil(2 * len(keys) / 3)
        objective_hits.append({"objective": objective, "mentioned": hit})
    relevance = round(100.0 * (on_topic_s + 0.5 * related_s) / total_s, 2) if total_s else None
    return {
        "method": "lexical_lesson_alignment",
        "disclaimer": (
            "These scores measure transcript alignment with the teacher-provided lesson terms. "
            "They are not proof of learning, teaching quality, or student ability."
        ),
        "lesson": {
            "subject": lesson.get("subject"),
            "lesson_title": lesson.get("lesson_title"),
            "topic": lesson.get("topic"),
            "learning_objectives": objectives,
            "key_concepts": concepts,
        },
        "has_lesson_context": bool(concepts or objectives or lesson.get("topic") or lesson.get("subject")),
        "lesson_relevance_pct": relevance,
        "on_topic_s": round(on_topic_s, 3),
        "related_s": round(related_s, 3),
        "off_topic_s": round(off_topic_s, 3),
        "unclear_s": round(unclear_s, 3),
        "teacher_content_coverage_s": round(teacher_on, 3),
        "student_academic_participation_s": round(student_on, 3),
        "relevant_student_questions": relevant_student_questions,
        "concept_explanation_count": sum(1 for row in spoken if row["role"] == "teacher" and row["matched_concepts"]),
        "practical_example_count": sum(1 for row in spoken if row["example"]),
        "concepts_mentioned": covered,
        "covered_concepts": covered,
        "missing_concepts": [concept for concept in coverage_concepts if concept not in covered],
        "concept_coverage_pct": round(100.0 * len(covered) / len(coverage_concepts), 2) if coverage_concepts else None,
        "off_topic_segments": [
            {
                "start_s": row["start_s"],
                "end_s": row["end_s"],
                "text": row["text"],
                "label": row["label"],
                "reason": row.get("reason"),
                "confidence": row.get("confidence"),
            }
            for row in classified
            if row["label"] == "off_topic"
        ],
        "coverage_concepts": coverage_concepts,
        "objective_coverage": objective_hits,
        "topic_breakdown": _topic_breakdown(classified),
        "segments": classified,
    }


def _coverage_concepts(lesson: dict[str, Any]) -> list[str]:
    """Concepts whose discussion should count toward coverage."""
    values: list[str] = []
    for item in lesson.get("key_concepts") or []:
        text = str(item).strip().lower()
        if text and text not in values:
            values.append(text)
    return values


def _match_terms(lesson: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ("subject", "lesson_title", "topic"):
        raw = str(lesson.get(key) or "").strip()
        if raw:
            values.append(raw.lower())
    values.extend(_coverage_concepts(lesson))
    for objective in lesson.get("learning_objectives") or []:
        text = str(objective).strip().lower()
        if text:
            values.append(text)
    # Single syllabus words are too common to put a turn on topic. They only make it "related".
    unique = []
    for item in values:
        if item not in unique:
            unique.append(item)
    return unique[:60]


def _related_words(lesson: dict[str, Any]) -> frozenset[str]:
    """
    Single words that bring a turn near the topic without naming it.

    Every word of a planned concept counts, so "learn" is near "machine learning". From
    titles and objectives, words found in any lesson plan are left out.
    """
    named = [str(lesson.get(key) or "") for key in ("subject", "topic")] + _coverage_concepts(lesson)
    described = [str(lesson.get("lesson_title") or ""), *(str(item) for item in lesson.get("learning_objectives") or [])]
    return frozenset(key for term in named for key in _key_words(term.casefold())) | frozenset(
        key for term in described for key in _key_words(term.casefold()) if key not in GENERIC
    )


def _turns(result: dict[str, Any]) -> list[dict[str, Any]]:
    speech = [turn for turn in result.get("timeline") or [] if turn.get("role") != "silence"]
    grouped, _ = words_by_turn(speech, result.get("words") or [])
    rows = []
    for turn, spoken in zip(speech, grouped):
        start = float(turn.get("start_s") or 0)
        end = float(turn.get("end_s") or start)
        text = text_of(spoken)
        rows.append(
            {
                "start_s": start,
                "end_s": end,
                "duration_s": max(0.0, end - start),
                "role": turn.get("role"),
                "speaker_id": turn.get("speaker_id"),
                "text": text,
            }
        )
    return rows


def _classify_with_context(
    turns: list[dict[str, Any]],
    concepts: list[str],
    lesson: dict[str, Any],
) -> list[dict[str, Any]]:
    syllabus_tokens = {
        tok[:6]
        for tok in _tokens(str(lesson.get("syllabus_text") or ""))
        if tok not in STOPWORDS and fold(tok) not in GENERIC and len(tok) >= 6
    }
    related_words = _related_words(lesson)
    classified: list[dict[str, Any]] = []
    previous_teacher: dict[str, Any] | None = None
    for turn in turns:
        row = _classify_turn(turn, concepts, related_words)
        tokens = [tok for tok in _tokens(turn["text"]) if tok not in STOPWORDS]
        if row["label"] == "off_topic" and syllabus_tokens:
            shared = [tok for tok in tokens if len(tok) >= 6 and fold(tok) not in GENERIC and tok[:6] in syllabus_tokens]
            if shared:
                row["label"] = "related"
                row["confidence"] = 0.48
                row["evidence"] = f"Shared syllabus wording: {', '.join(shared[:6])}."
                row["reason"] = row["evidence"]
        if (
            row["label"] == "off_topic"
            and turn.get("role") == "student"
            and previous_teacher is not None
            and previous_teacher.get("label") in {"on_topic", "related"}
            and 0 <= float(turn["start_s"]) - float(previous_teacher["end_s"]) <= 8.0
        ):
            row["label"] = "related"
            row["confidence"] = 0.42
            row["evidence"] = (
                "Student turn follows a teacher prompt already aligned with the lesson; "
                "the answer itself did not repeat the lesson terms."
            )
            row["reason"] = row["evidence"]
        classified.append(row)
        if turn.get("role") == "teacher" and row["duration_s"] > 0:
            previous_teacher = row
    return classified


def _classify_turn(turn: dict[str, Any], concepts: list[str], related_words: frozenset[str]) -> dict[str, Any]:
    scored = _classify_text(turn["text"], concepts, related_words)
    return {
        **turn,
        **scored,
        "reason": scored.get("evidence"),
        "example": bool(EXAMPLE_MARKERS.search(turn["text"] or "")),
    }


def _classify_text(text: str, concepts: list[str], related_words: frozenset[str]) -> dict[str, Any]:
    tokens = [tok for tok in _tokens(text) if tok not in STOPWORDS]
    if not concepts:
        return {
            "label": "unclear",
            "matched_concepts": [],
            "confidence": 0.0,
            "evidence": "No lesson terms were provided.",
        }
    sentences = [set(sentence) for sentence in sentences_of(text)]
    matched = [concept for concept in concepts if any(mentions(concept, sentence) for sentence in sentences)]
    if len(tokens) < 2 and not matched:
        return {
            "label": "unclear",
            "matched_concepts": [],
            "confidence": 0.2,
            "evidence": "Too little speech to judge lesson alignment.",
        }
    if matched:
        return {
            "label": "on_topic",
            "matched_concepts": matched,
            "confidence": min(0.95, 0.55 + 0.08 * len(matched)),
            "evidence": f"Matched lesson terms: {', '.join(matched[:6])}.",
        }
    related = [tok for tok in tokens if _shares_stem(fold(tok), related_words)]
    if related:
        return {
            "label": "related",
            "matched_concepts": [],
            "confidence": 0.45,
            "evidence": f"Related terms without a direct concept match: {', '.join(related[:6])}.",
        }
    return {
        "label": "off_topic",
        "matched_concepts": [],
        "confidence": 0.4,
        "evidence": "No lesson terms were found in this turn.",
    }


def fold(word: str) -> str:
    """The singular of an English plural, so a plan for "fractions" matches "a fraction"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "xes", "sses", "zes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is", "ics")) and word not in {"news", "lens"}:
        return word[:-1]
    return word


@lru_cache(maxsize=4096)
def _key_words(term: str) -> tuple[str, ...]:
    """What must be heard for a term to count. "States of matter" needs "state" and "matter"."""
    tokens = _tokens(term)
    keys = [fold(token) for token in tokens if token not in STOPWORDS]
    # A lesson on "between" is possible. A subject called "IT" must not match the word "it".
    return tuple(dict.fromkeys(keys or [token for token in tokens if len(token) > 3]))


def sentences_of(text: str) -> list[list[str]]:
    return [tokens for part in SENTENCE.split(text or "") if (tokens := _tokens(part))]


def _heard(key: str, spoken: set[str]) -> bool:
    if key in spoken or any(fold(token) == key for token in spoken):
        return True
    if len(key) < 4:
        return False
    forms = {key + ending for ending in _ENDINGS}
    if key.endswith("e"):
        forms.add(key[:-1] + "ing")
    if key.endswith("y"):
        forms.add(key[:-1] + "ied")
    return bool(forms & spoken)


def mentions(term: str, sentence: set[str]) -> bool:
    """True when one sentence contains every word that matters in the term, in any common form."""
    keys = _key_words(term.casefold())
    return bool(keys) and all(_heard(key, sentence) for key in keys)


def _shares_stem(token: str, words: frozenset[str]) -> bool:
    """Same word, or one extends the other from its start ("learn" / "learning")."""
    if token in words:
        return True
    return any(
        min(len(token), len(word)) >= 4 and (word.startswith(token) or token.startswith(word)) for word in words
    )


def _topic_breakdown(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, float] = {}
    for row in segments:
        label = str(row.get("label") or "unclear")
        totals[label] = totals.get(label, 0.0) + float(row.get("duration_s") or 0)
    return [{"label": label, "duration_s": round(duration, 3)} for label, duration in totals.items()]


def _tokens(text: str) -> list[str]:
    lowered = (text or "").lower().replace("\u2019", "'")
    if lowered.isascii():
        found = TOKEN.findall(lowered)
    else:
        # Hindi, Arabic, and others attach vowel signs (category M) to the letters.
        found = "".join(c if c.isalnum() or c == "'" or unicodedata.category(c)[0] == "M" else " " for c in lowered).split()
    return [token for part in found if (token := part.strip("'"))]
