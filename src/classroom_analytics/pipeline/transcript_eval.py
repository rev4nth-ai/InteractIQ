"""Score a result against a transcript that says who is speaking.

Caption times are a poor reference because they count pauses as speech. This scorer
needs only words and speaker names. It aligns each reference word to a recognised word
and compares the speaker there, which is what a teacher sees in the report.

The transcript must be written or corrected by a person. The scorer cannot tell whether
it was, so callers have to state where it came from.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from classroom_analytics.pipeline.turns import is_counted_question

TEACHER_LABELS = ("teacher", "professor", "instructor", "lecturer", "faculty")
STUDENT_LABELS = ("student", "audience", "pupil", "class", "learner", "child", "children")
FILLERS = frozenset({"um", "uh", "uhm", "er", "erm", "ah", "mm", "hmm", "mhm"})
NUMBERS = {
    word: str(value)
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split()
    )
}
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_CUE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
# "DENNIS FREEMAN:" or "AUDIENCE:" anywhere, and "Student 2:" at the start of a line.
_CAPS_LABEL = r"[A-Z][A-Z0-9.'&-]+(?: [A-Z0-9][A-Z0-9.'&-]*){0,4}"
_ROLE_LABEL = r"(?i:" + "|".join(TEACHER_LABELS + STUDENT_LABELS + ("speaker",)) + r")(?: ?[A-Za-z0-9]{1,3})?"
_LABEL = re.compile(rf"(?:(?:^|(?<=\s))(?P<caps>{_CAPS_LABEL})|^(?P<role>{_ROLE_LABEL})):(?=\s|$)")
_NOTE = re.compile(r"\[[^\]]*\]|\((?:[A-Z][A-Z ]+|inaudible|unintelligible|laughs?|laughter|laughing)\)")
_UNCLEAR = re.compile(r"inaudible|unintelligible|unclear|crosstalk", re.I)
_END = re.compile(r"[.!?]+[\"')\]]*(?=\s|$)")
# These ask for no answer, so neither side counts them as questions.
_CHECK_INS = frozenset(("right", "ok", "okay", "all right", "alright", "yeah", "yes", "no", "huh", "you know", "see", "correct", "so right", "and right", "ok right", "okay right"))


@dataclass
class RefWord:
    text: str
    speaker: str
    turn: int
    sentence: int
    start_s: float | None = None


@dataclass
class Reference:
    words: list[RefWord] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)
    questions: set[int] = field(default_factory=set)
    turn_speakers: list[str] = field(default_factory=list)
    unclear: Counter = field(default_factory=Counter)

    def role(self, speaker: str) -> str:
        return self.roles.get(speaker, "other")


def normalize(text: str) -> list[str]:
    """Lower-case words without punctuation or fillers. Small numbers become digits."""
    words = _WORD.findall(text.lower().replace("\u2019", "'").replace("-", " "))
    return [NUMBERS.get(word, word) for word in words if word not in FILLERS]


def _seconds(hours: str | None, minutes: str, seconds: str, fraction: str) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + float(f"0.{fraction}")


def _label(match: re.Match[str]) -> str:
    return " ".join((match["caps"] or match["role"]).split()).upper()


def _lines(raw: str) -> list[tuple[float | None, str]]:
    raw = raw.replace("\ufeff", "").replace("\r\n", "\n")
    if "-->" not in raw:
        return [(None, line.strip()) for line in raw.splitlines() if line.strip()]
    out: list[tuple[float | None, str]] = []
    start: float | None = None
    for line in raw.splitlines():
        match = _CUE.search(line)
        if match:
            start = _seconds(*match.groups()[:4])
            continue
        line = re.sub(r"<[^>]+>", "", line).strip()
        if start is not None and line and not line.isdigit():
            out.append((start, line))
    return out


def parse_reference(raw: str, *, teachers: Iterable[str] = (), students: Iterable[str] = ()) -> Reference:
    """
    Read plain text, SRT, or VTT with speaker labels such as ``TEACHER:`` or ``AUDIENCE:``.

    ``teachers`` and ``students`` name labels that are people. If no label is a teacher,
    the named speaker with the most words is used, which suits lecture transcripts.
    """
    reference = Reference()
    speaker = ""
    sentence = 0
    lines = [(start, line.lstrip("> ").strip() if line.startswith(">>") else line) for start, line in _lines(raw)]
    seen = Counter(_label(m) for _, line in lines for m in _LABEL.finditer(line))
    for start, line in lines:
        pieces: list[tuple[str | None, str]] = []
        cursor = 0
        label: str | None = None
        for match in _LABEL.finditer(line):
            # "... about AI. MARVIN MINSKY:" is the known name plus the end of a sentence.
            found = _label(match)
            known = [k for k in seen if found.endswith(f" {k}") and seen[k] > seen[found]]
            name = max(known, key=lambda k: seen[k]) if known else found
            pieces.append((label, line[cursor : match.end() - 1 - len(name)]))
            label = name
            cursor = match.end()
        pieces.append((label, line[cursor:]))
        for name, text in pieces:
            if name is not None and (name != speaker or not reference.turn_speakers):
                speaker = name
                reference.turn_speakers.append(name)
                sentence += 1
            if not text.strip():
                continue
            if not reference.turn_speakers:
                reference.turn_speakers.append(speaker)
            for note in _NOTE.findall(text):
                if _UNCLEAR.search(note):
                    reference.unclear[speaker] += 1
            text = _NOTE.sub(" ", text)
            position = 0
            for end in [*(m.end() for m in _END.finditer(text)), len(text)]:
                part = text[position:end]
                position = end
                for word in normalize(part):
                    reference.words.append(RefWord(word, speaker, len(reference.turn_speakers) - 1, sentence, start))
                stripped = part.rstrip(" \"')]")
                if stripped.endswith("?"):
                    reference.questions.add(sentence)
                if stripped.endswith((".", "!", "?")):
                    sentence += 1
    _assign_roles(reference, teachers, students)
    return reference


def _assign_roles(reference: Reference, teachers: Iterable[str], students: Iterable[str]) -> None:
    named_teachers = {name.upper() for name in teachers}
    named_students = {name.upper() for name in students}
    for name in {*reference.turn_speakers, *(w.speaker for w in reference.words)}:
        lowered = name.lower()
        if name in named_teachers or (name not in named_students and lowered.startswith(TEACHER_LABELS)):
            reference.roles[name] = "teacher"
        elif name in named_students or lowered.startswith(STUDENT_LABELS):
            reference.roles[name] = "student"
        else:
            reference.roles[name] = "other"
    if "teacher" not in reference.roles.values():
        counts = Counter(w.speaker for w in reference.words if reference.roles[w.speaker] == "other" and w.speaker)
        if counts:
            reference.roles[counts.most_common(1)[0][0]] = "teacher"


SAME, MISSING, EXTRA = 0, 1, 2


def align(ref: list[str], hyp: list[str], *, clip: bool = False) -> list[tuple[int | None, int | None]]:
    """
    Minimum-edit alignment of two word lists as (reference index, recognised index) pairs.

    With ``clip`` the recognised words may cover only part of the reference. Reference
    words before and after that part are left out instead of being counted as missed.
    """
    codes: dict[str, int] = {}
    r = np.asarray([codes.setdefault(w, len(codes)) for w in ref], dtype=np.int64)
    h = np.asarray([codes.setdefault(w, len(codes)) for w in hyp], dtype=np.int64)
    n, m = len(ref), len(hyp)
    column = np.arange(m + 1, dtype=np.int32)
    moves = np.empty((n + 1, m + 1), dtype=np.uint8)
    moves[0], moves[:, 0] = EXTRA, MISSING
    previous = column.copy()
    last = [int(previous[m])]
    for i in range(1, n + 1):
        diagonal = previous[:-1] + (h != r[i - 1])
        above = previous[1:] + 1
        current = np.empty(m + 1, dtype=np.int32)
        current[0] = 0 if clip else i
        current[1:] = np.minimum(diagonal, above)
        # An extra word costs one, so a running minimum gives the best chain of extras.
        current = np.minimum.accumulate(current - column) + column
        moves[i, 1:] = np.where(current[1:] == diagonal, SAME, np.where(current[1:] == above, MISSING, EXTRA))
        last.append(int(current[m]))
        previous = current
    i, j = (int(np.argmin(last)) if clip and m else n), m
    pairs: list[tuple[int | None, int | None]] = []
    while i > 0 or j > 0:
        if clip and j == 0:
            break
        move = int(moves[i, j])
        if move == SAME and i > 0 and j > 0:
            i, j = i - 1, j - 1
            pairs.append((i, j))
        elif move == MISSING and i > 0:
            i -= 1
            pairs.append((i, None))
        else:
            j -= 1
            pairs.append((None, j))
    pairs.reverse()
    return pairs


def _share(part: float, whole: float) -> float | None:
    return round(part / whole, 4) if whole else None


def score_transcript(
    result: dict[str, Any], reference: Reference, *, start_s: float | None = None, end_s: float | None = None
) -> dict[str, Any]:
    """Compare a ``result.json`` with a reference transcript. Times in the reference are optional."""
    ref = [
        w
        for w in reference.words
        if w.start_s is None or ((start_s is None or w.start_s >= start_s) and (end_s is None or w.start_s < end_s))
    ]
    hyp = [
        (token, index)
        for index, word in enumerate(result.get("words") or [])
        for token in normalize(str(word.get("text") or ""))
    ]
    words = result.get("words") or []
    # A recording may cover only part of a longer transcript. Shorter gaps are real misses.
    clip = len(ref) > 1.5 * len(hyp) and len(ref) - len(hyp) > 100
    pairs = align([w.text for w in ref], [token for token, _ in hyp], clip=clip)

    predicted = [str(words[index].get("role") or "unknown") for _, index in hyp]
    predicted = [role if role in {"teacher", "student"} else "unknown" for role in predicted]
    confusion = {role: Counter() for role in ("teacher", "student")}
    same = changed = missed = extra = 0
    extra_by_role: Counter = Counter()
    other_by_role: Counter = Counter()
    turn_words: dict[int, Counter] = {}
    sentence_of_hyp: dict[int, int] = {}
    covered_sentences: set[int] = set()
    for i, j in pairs:
        if i is None:
            assert j is not None
            extra += 1
            extra_by_role[predicted[j]] += 1
            continue
        word = ref[i]
        covered_sentences.add(word.sentence)
        role = reference.role(word.speaker)
        outcome = "not_heard" if j is None else predicted[j]
        if j is None:
            missed += 1
        else:
            sentence_of_hyp[j] = word.sentence
            same += word.text == hyp[j][0]
            changed += word.text != hyp[j][0]
        if role in confusion:
            confusion[role][outcome] += 1
            turn_words.setdefault(word.turn, Counter())[outcome] += 1
        elif j is not None:
            other_by_role[outcome] += 1
    total = same + changed + missed
    teacher, student = confusion["teacher"], confusion["student"]
    student_total, teacher_total = sum(student.values()), sum(teacher.values())
    called_student = student["student"] + teacher["student"] + extra_by_role["student"] + other_by_role["student"]
    heard = {role: sum(counts.values()) - counts["not_heard"] for role, counts in confusion.items()}

    return {
        "method": "words aligned to a speaker-labelled transcript; caption times are not used for scoring",
        "reference": {
            "words": total,
            "teacher_words": teacher_total,
            "student_words": student_total,
            "labels": {name: role for name, role in sorted(reference.roles.items()) if name},
            "unclear_student_remarks": sum(n for name, n in reference.unclear.items() if reference.role(name) == "student"),
        },
        "transcription": {
            "wer": _share(changed + missed + extra, total),
            "substitutions": changed,
            "deletions": missed,
            "insertions": extra,
            "teacher_words_heard": _share(heard["teacher"], teacher_total),
            "student_words_heard": _share(heard["student"], student_total),
        },
        "speakers": {
            "confusion": {role: dict(counts) for role, counts in confusion.items()},
            "teacher_words_credited_to_teacher": _share(teacher["teacher"], heard["teacher"]),
            "student_words_credited_to_students": _share(student["student"], heard["student"]),
            "student_words_found": _share(student["student"], student_total),
            "words_called_student_that_were": _share(student["student"], called_student),
            "reference_student_share_of_words": _share(student_total, student_total + teacher_total),
            "predicted_student_share_of_words": _share(called_student, sum(1 for p in predicted if p != "unknown")),
        },
        "student_turns": _turn_table(reference, turn_words),
        "questions": _questions(result, reference, hyp, sentence_of_hyp, ref, covered_sentences),
    }


def _turn_table(reference: Reference, turn_words: dict[int, Counter]) -> dict[str, dict[str, int]]:
    """How many student turns were transcribed, and credited to a student, by length."""
    table = {name: {"total": 0, "heard": 0, "credited": 0} for name in ("1-3 words", "4-10 words", "over 10 words")}
    for turn, counts in turn_words.items():
        if reference.role(reference.turn_speakers[turn]) != "student":
            continue
        size = sum(counts.values())
        row = table["1-3 words" if size <= 3 else "4-10 words" if size <= 10 else "over 10 words"]
        row["total"] += 1
        row["heard"] += size - counts["not_heard"] >= size / 2
        row["credited"] += counts["student"] >= size / 2
    return table


def _questions(
    result: dict[str, Any],
    reference: Reference,
    hyp: list[tuple[str, int]],
    sentence_of_hyp: dict[int, int],
    ref: list[RefWord],
    covered: set[int],
) -> dict[str, Any]:
    speaker_of = {w.sentence: w.speaker for w in ref}
    said: dict[int, list[str]] = {}
    for w in ref:
        said.setdefault(w.sentence, []).append(w.text)
    real = {
        s
        for s in reference.questions
        if s in covered
        and len(said[s]) >= 2
        and " ".join(said[s]) not in _CHECK_INS
        and reference.role(speaker_of[s]) in {"teacher", "student"}
    }
    tokens = [token for token, _ in hyp]
    words = result.get("words") or []
    found: set[int] = set()
    role_right = predicted = correct = 0
    for question in result.get("questions") or []:
        wanted = normalize(str(question.get("text") or ""))
        if not wanted or not is_counted_question(question.get("question_type")):
            continue
        predicted += 1
        starts = [k for k in range(len(tokens) - len(wanted) + 1) if tokens[k : k + len(wanted)] == wanted]
        if not starts:
            continue
        asked_at = float(question.get("start_s") or 0)
        first = min(starts, key=lambda k: abs(float(words[hyp[k][1]].get("start_s") or 0) - asked_at))
        hits = Counter(sentence_of_hyp[k] for k in range(first, first + len(wanted)) if k in sentence_of_hyp)
        match = next((s for s, _ in hits.most_common() if s in real), None)
        if match is None:
            continue
        correct += 1
        if match not in found:
            found.add(match)
            role_right += reference.role(speaker_of[match]) == question.get("asker_role")
    by_role = {
        role: {
            "asked": sum(1 for s in real if reference.role(speaker_of[s]) == role),
            "found": sum(1 for s in found if reference.role(speaker_of[s]) == role),
        }
        for role in ("teacher", "student")
    }
    return {
        "reference_questions": len(real),
        "predicted_questions": predicted,
        "precision": _share(correct, predicted),
        "recall": _share(len(found), len(real)),
        "right_asker_role": _share(role_right, len(found)),
        "by_role": by_role,
    }
