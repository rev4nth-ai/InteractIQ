"""Question detection from text (pitch optional / lightweight). DESIGN §8.1."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from classroom_analytics.constants import UNSUPPORTED_LANGUAGE
from classroom_analytics.pipeline.word_assign import AssignedWord

_WH_AUX = re.compile(
    r"\b(who|what|when|where|why|how|which|is|are|do|does|did|can|could|"
    r"would|will|shall|may|might)\b",
    re.I,
)
_PEDAGOGIC = re.compile(
    r"\b(can anyone|does anyone|who can|raise your hand|what do you think|"
    r"any questions|tell me)\b",
    re.I,
)


@dataclass
class Question:
    id: str
    text: str
    start_s: float
    end_s: float
    asker_speaker_id: str
    asker_role: str
    method: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Turn:
    speaker_id: str
    role: str
    start_s: float
    end_s: float
    text: str
    words: list[AssignedWord]


def collapse_turns(
    words: list[AssignedWord],
    *,
    gap_s: float = 0.6,
) -> list[Turn]:
    turns: list[Turn] = []
    cur: list[AssignedWord] = []

    def flush() -> None:
        nonlocal cur
        if not cur:
            return
        spk = cur[0].speaker_id
        role = cur[0].role
        if role == "unknown":
            role = "student"
        text = " ".join(w.text for w in cur)
        turns.append(
            Turn(
                speaker_id=spk,
                role=role if role in {"teacher", "student"} else "student",
                start_s=cur[0].start_s,
                end_s=cur[-1].end_s,
                text=text,
                words=list(cur),
            )
        )
        cur = []

    for w in words:
        if w.speaker_id == "UNKNOWN":
            flush()
            continue
        if w.language == UNSUPPORTED_LANGUAGE:
            # keep in turn for speaker continuity but exclude from question text later
            pass
        if not cur:
            cur = [w]
            continue
        if (
            w.speaker_id == cur[-1].speaker_id
            and w.start_s - cur[-1].end_s <= gap_s
        ):
            cur.append(w)
        else:
            flush()
            cur = [w]
    flush()
    return turns


def _text_question_score(turn: Turn) -> float:
    # Exclude unsupported-only turns
    usable = [w for w in turn.words if w.language != UNSUPPORTED_LANGUAGE]
    if not usable:
        return 0.0
    text = " ".join(w.text for w in usable)
    score = 0.0
    if "?" in text:
        score += 1.0
    head = " ".join(text.split()[:5])
    if _WH_AUX.search(head):
        score += 0.5
    if _PEDAGOGIC.search(text):
        score += 0.5
    return score


def detect_questions(
    words: list[AssignedWord],
    *,
    gap_s: float = 0.6,
    method: str = "text",
) -> list[Question]:
    """
    Detect questions from assigned words.

    ``method``: ``text`` (default). ``text+pitch`` reserved; without waveform
    we fall back to text-only and still label method as requested only when
    pitch is actually used.
    """
    turns = collapse_turns(words, gap_s=gap_s)
    questions: list[Question] = []
    q_i = 1
    for turn in turns:
        if turn.speaker_id == "UNKNOWN":
            continue
        ts = _text_question_score(turn)
        head = " ".join(turn.text.split()[:5])
        is_q = ("?" in turn.text) or (ts >= 1.0) or (
            _WH_AUX.search(head) is not None and ts >= 0.5
        )
        if not is_q:
            continue
        # Build display text without unsupported tokens
        display_words = [
            w.text for w in turn.words if w.language != UNSUPPORTED_LANGUAGE
        ]
        display = " ".join(display_words).strip()
        if not display or display.replace("<unsupported>", "").strip() == "":
            continue
        role = turn.role if turn.role in {"teacher", "student"} else "student"
        questions.append(
            Question(
                id=f"Q{q_i}",
                text=display,
                start_s=turn.start_s,
                end_s=turn.end_s,
                asker_speaker_id=turn.speaker_id,
                asker_role=role,
                method="text",
            )
        )
        q_i += 1
    return questions
