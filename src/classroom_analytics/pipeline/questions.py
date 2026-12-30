"""Question detection from text (pitch optional / lightweight). DESIGN §8.1.

Phase 10: conservative sentence-level classification.
Prefer precision over inflated counts. Incomplete mid-clause fragments
that merely contain WH/aux words are rejected.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Any

from classroom_analytics.constants import LANGUAGE_MISMATCH, UNSUPPORTED_LANGUAGE
from classroom_analytics.pipeline.word_assign import SENTENCE_END, SENTENCE_GAP_S, AssignedWord

if TYPE_CHECKING:
    import numpy as np

_ASKED = re.compile(r"[?\u061f\uff1f][\"')\]]*\s*$")
# "Right?" and "OK, all right?" keep a class moving. They do not ask for an answer.
_CHECK_IN = re.compile(
    r"^\W*(?:(?:so|and|but|well|now|ok|okay|all right|oh|ah|um+|uh+)\W+)?"
    r"(?:right|ok|okay|all right|alright|yeah|yes|no|ah+|oh|huh|hm+|mm+|um+|uh+|really|you know|see|correct)\W*$",
    re.I,
)

_WH = re.compile(
    r"^\s*(who|what|when|where|why|how|which)\b",
    re.I,
)
_AUX_Q = re.compile(
    r"^\s*(is|are|do|does|did|can|could|would|will|shall|may|might|"
    r"have|has|was|were)\b",
    re.I,
)
_INVERTED_AUX = re.compile(
    r"^\s*(is|are|do|does|did|can|could|would|will|shall|have|has|was|were)\s+"
    r"(i|you|we|they|he|she|it|anyone|someone|anybody)\b",
    re.I,
)
_PEDAGOGIC = re.compile(
    r"\b(can anyone|does anyone|who can|raise your hand|what do you think|"
    r"any questions|tell me|how many of you|does that make sense)\b",
    re.I,
)
_RHETORICAL = re.compile(
    r"\b(right\?|okay\?|ok\?|yeah\?|(?<!do )(?<!did )(?<!would )you know\?|makes sense\?|ah\?|oh\?|huh\?)\s*$",
    re.I,
)
_BARE_TAG = re.compile(
    r"^\s*(ah|oh|huh|mm|hmm|right|okay|ok|yeah|yes|no)\s*\??\s*$",
    re.I,
)
_DECLARATIVE_WH = re.compile(
    r"^\s*(what|when|where|why|how|which)\s+"
    r"(i|we|you)\s+(want|mean|think|say|do|have|need|call|are|were)\b",
    re.I,
)
_INCOMPLETE_AUX_SUBJ = re.compile(
    r"\b(do|does|did|can|could|would|will|shall|is|are|was|were|have|has)\s+"
    r"(we|you|i|they|he|she|it)\s*$",
    re.I,
)
_INCOMPLETE_TAIL = re.compile(
    r"\b(is|are|was|were|be|been|being|that is|i mean|about|from|of|to|for|"
    r"and|or|but|with|by|as|than|which|who|what|when|where|why|how|"
    r"the|a|an|this|that|these|those|my|your|our)\s*$",
    re.I,
)
# "What you do is ..." and "When you type an address, ..." open a statement. In a question the
# verb comes first: "What do you do?"
_STATEMENT_WH = re.compile(
    r"^\s*(?:what|when|where|why|how|which|who)\s+(?:i|you|we|they|he|she|it|the|this|that|these|those|my|your|our|their|his|her|people|somebody|someone)\b",
    re.I,
)
# A question that somebody tells about: 'He says, "What do you see?"' It was not put to the class.
# "How do we solve that." is still a question, whatever mark the transcriber wrote.
_VERB_FIRST_WH = re.compile(
    r"^\s*(?:what|when|where|why|how|which|who)(?: \w+)? (?:is|are|do|does|did|can|could|would|will|should|was|were)\b (?:i|you|we|they|he|she|it|the|this|that|a|an|there|your|our|my|people)\b",
    re.I,
)
# Words that turn to the people in the room, so the sentence is no quotation.
_TO_THE_CLASS = re.compile(r"\b(?:who wants|who can|who knows|any(?:one|body)|how many of you|some(?:one|body) (?:want|tell))\b", re.I)
_REPORTED = re.compile(
    r"\b(?:he|she|they|somebody|someone|i|it)(?:'s|'m)?(?: \w+){0,4}? (?:says|said|saying|goes)\s*[,:]?\s*[,:\"\u201c]\s*[^\"\u201c\u201d]*\?[\"\u201d]?\s*$",
    re.I,
)
_CLOSING_QUOTE = re.compile(r"\?[\"\u201d]\s*$")
_FILLER_PREFIX = re.compile(
    r"^\s*(um+|uh+|so|well|and|but|now|okay|ok|alright|all right)[,:]?\s+",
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
    question_type: str = "unclear"
    confidence: float = 0.5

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
        text = " ".join(w.text for w in cur)
        turns.append(
            Turn(
                speaker_id=spk,
                role=role if role in {"teacher", "student", "unknown"} else "unknown",
                start_s=cur[0].start_s,
                end_s=cur[-1].end_s,
                text=text,
                words=list(cur),
            )
        )
        cur = []

    for w in words:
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


def _sentence_spans(turn: Turn) -> list[tuple[str, float, float]]:
    """Sentences with the times of their own first and last word."""
    out: list[tuple[str, float, float]] = []
    current: list[AssignedWord] = []
    for i, word in enumerate(turn.words):
        if word.language not in {UNSUPPORTED_LANGUAGE, LANGUAGE_MISMATCH} and word.text.strip():
            current.append(word)
        if current and (i == len(turn.words) - 1 or SENTENCE_END.search(current[-1].text.strip())):
            out.append((" ".join(w.text for w in current).strip(), current[0].start_s, current[-1].end_s))
            current = []
    return out


def _strip_fillers(text: str) -> str:
    t = text.strip()
    for _ in range(3):
        nxt = _FILLER_PREFIX.sub("", t)
        if nxt == t:
            break
        t = nxt.strip()
    return t


def _looks_complete(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    if t.endswith(("?", "!", ".")):
        return True
    # Incomplete clause tail without terminal punctuation → reject.
    if _INCOMPLETE_TAIL.search(t):
        return False
    return True


def _is_question_utterance(text: str, *, role: str) -> bool:
    """
    Conservative interrogative detector.

    Categories intentionally rejected:
    - Incomplete fragments ("And what I mean by that is")
    - Mid-clause relative clauses ("which has a billion letters")
    - Definitional tails ("is what we call algorithmic thinking")
    - Bare rhetorical tags without pedagogic force
    """
    raw = text.strip()
    if not raw:
        return False
    if _ASKED.search(raw):
        # The transcriber hears the tone and writes the mark. On three lectures with human
        # transcripts, trusting it found 34 of 39 questions with 3 false ones. Rules on
        # wording alone found 27 with 4 false ones.
        # One word is enough from a teacher ("Ready?"). From a student it is often noise.
        return len(re.findall(r"\w+", raw)) >= (2 if role == "student" else 1) and not _CHECK_IN.match(raw)

    t = _strip_fillers(raw)
    n_words = len(t.split())
    has_qmark = "?" in t
    pedagogic = _PEDAGOGIC.search(t) is not None
    wh = _WH.search(t) is not None
    aux = _AUX_Q.search(t) is not None

    # Bare backchannel tags (ah?, ok?) — leave uncertain / non-question.
    if _BARE_TAG.match(t):
        return False

    # Declarative WH: "what I want…", "when I say…" — not interrogative.
    if _DECLARATIVE_WH.search(t) and not pedagogic:
        return False

    # Truncated aux+subject with no complement: "why do we", "was the first"
    if _INCOMPLETE_AUX_SUBJ.search(t) and not has_qmark:
        return False

    # Relative "which/who has|is ..." clauses without '?' are not questions.
    if not has_qmark and re.match(
        r"^(which|who)\s+(has|have|is|are|was|were|will|would|had)\b",
        t,
        re.I,
    ):
        return False

    # Definitional / cleft fragments: "is what we call ...", "is that ..."
    if not has_qmark and re.match(
        r"^(is|are|was|were)\s+(what|that|how|why|where|when)\b",
        t,
        re.I,
    ):
        return False

    # Trailing comma / ellipsis without '?' → incomplete, unless a clear
    # pedagogic / WH interrogative (ASR often drops '?' → "articles, ah?").
    if not has_qmark and re.search(r"[,:;]\s*$", t):
        if not (pedagogic or (wh and n_words >= 4)):
            return False

    # Relative-clause / definitional false friends: WH/aux not sentence-initial
    # after filler strip, and no '?'.
    if not has_qmark and not pedagogic and not wh and not aux:
        return False

    if _RHETORICAL.search(t) and has_qmark and not pedagogic and n_words <= 4:
        return False

    if not _looks_complete(t) and not (has_qmark and pedagogic):
        return False

    if role == "student":
        if n_words < 2 and not has_qmark:
            return False
        if not has_qmark and (_STATEMENT_WH.search(t) or t.endswith(".") and not _VERB_FIRST_WH.search(t)):
            return False
        if has_qmark:
            # Reject tag-like / single-token noise with '?'.
            # Allow long classroom student questions (multi-clause).
            return 2 <= n_words <= 40 and not _BARE_TAG.match(t)
        # Without '?': WH starts, or an inverted auxiliary such as "can you".
        # A modal statement such as "might depend..." is not a question.
        inverted = _INVERTED_AUX.search(t) is not None
        return (wh or inverted) and 3 <= n_words <= 24 and _looks_complete(t)

    # Teacher — pedagogic lexicon alone is not enough on long statements.
    if pedagogic:
        if has_qmark:
            return True
        if (wh or aux) and 3 <= n_words <= 16 and _looks_complete(t):
            return True
        return False
    if has_qmark:
        if wh or aux:
            return 2 <= n_words <= 22
        # Bare '?' prompts only when short contentful (e.g. "Ready?").
        return 1 <= n_words <= 6 and not _BARE_TAG.match(t)
    # Terminal '.' without '?' → statement (even if AUX-initial ASR fragment).
    if t.endswith("."):
        return False
    # No '?': WH-only short prompts. Bare AUX without '?' is often declarative
    # ("was the first", "have this effect").
    if wh and 3 <= n_words <= 10 and _looks_complete(t):
        if re.search(r"\b(this|that|these|those|it|them)\s*$", t, re.I):
            return False
        return True
    return False


def _estimate_f0_hz(wav: Any, sample_rate: int) -> float | None:
    """Very light autocorrelation F0 estimate (CPU). Returns None if unreliable."""
    import numpy as np

    x = np.asarray(wav, dtype=np.float64)
    if x.size < int(0.04 * sample_rate):
        return None
    x = x - x.mean()
    if float(np.std(x)) < 1e-6:
        return None
    # Search 80–400 Hz (classroom speech)
    min_lag = max(1, int(sample_rate / 400))
    max_lag = min(x.size - 1, int(sample_rate / 80))
    if max_lag <= min_lag + 2:
        return None
    best_lag = None
    best_corr = -1.0
    for lag in range(min_lag, max_lag + 1):
        a = x[:-lag]
        b = x[lag:]
        denom = float(np.sqrt(np.dot(a, a) * np.dot(b, b))) + 1e-12
        corr = float(np.dot(a, b) / denom)
        if corr > best_corr:
            best_corr = corr
            best_lag = lag
    if best_lag is None or best_corr < 0.35:
        return None
    return float(sample_rate) / float(best_lag)


def pitch_end_rise(
    waveform: Any,
    sample_rate: int,
    start_s: float,
    end_s: float,
    *,
    rise_ratio: float = 1.08,
) -> bool:
    """True if mean F0 in the final third exceeds the first third (rising cue)."""
    import numpy as np

    i0 = max(0, int(start_s * sample_rate))
    i1 = min(int(waveform.shape[0]), int(end_s * sample_rate))
    if i1 - i0 < int(0.12 * sample_rate):
        return False
    chunk = np.asarray(waveform[i0:i1], dtype=np.float64)
    n = chunk.shape[0]
    third = max(1, n // 3)
    f0_a = _estimate_f0_hz(chunk[:third], sample_rate)
    f0_b = _estimate_f0_hz(chunk[-third:], sample_rate)
    if f0_a is None or f0_b is None or f0_a <= 0:
        return False
    return f0_b >= rise_ratio * f0_a


def _student_context_question(
    sent: str,
    *,
    prior_teacher_asked: bool,
) -> bool:
    """
    Conversational student question: after a teacher prompt, accept clear WH/aux
    or confirmation tags with '?'. Does not fire on bare rising pitch alone.
    """
    t = _strip_fillers(sent)
    n_words = len(t.split())
    has_qmark = "?" in t
    if not has_qmark and (_STATEMENT_WH.search(t) or t.endswith(".") and not _VERB_FIRST_WH.search(t)):
        return False
    wh = _WH.search(t) is not None
    aux = _AUX_Q.search(t) is not None
    if prior_teacher_asked and has_qmark and n_words >= 3 and not _BARE_TAG.match(t):
        return True
    if prior_teacher_asked and (wh or aux) and 3 <= n_words <= 28 and _looks_complete(t):
        return True
    # Soft confirmation after teacher pedagogic cue.
    if prior_teacher_asked and has_qmark and re.search(
        r"\b(is that right|does that mean|could it be|would that)\b", t, re.I
    ):
        return True
    return False


def _question_type(text: str, role: str) -> tuple[str, float]:
    cleaned = _strip_fillers(text)
    # "Is that right?" asks something. "That gives five, right?" does not.
    # "What you do is square the error, right?" only looks like one that does.
    asks = (_WH.search(cleaned) or _AUX_Q.search(cleaned)) and not _STATEMENT_WH.search(cleaned)
    if _BARE_TAG.match(cleaned) or (_RHETORICAL.search(cleaned) and not asks):
        return "rhetorical", 0.55
    if _is_reported(text):
        return "reported", 0.55
    if "?" not in cleaned and not (_WH.search(cleaned) or _AUX_Q.search(cleaned) or _PEDAGOGIC.search(cleaned)):
        return "asr_artifact", 0.35
    if role == "teacher":
        return "teacher_question", 0.82 if "?" in cleaned else 0.64
    if role == "student":
        return "student_question", 0.8 if "?" in cleaned else 0.6
    return "unclear", 0.4


def _is_reported(text: str) -> bool:
    """A quoted question. A closing quotation mark without an opening one ends a longer quotation."""
    if _CLOSING_QUOTE.search(text) and len(re.findall(r"[\"\u201c\u201d]", text)) % 2:
        return True
    if _TO_THE_CLASS.search(text):
        return False
    start = _strip_fillers(text)
    return _REPORTED.search(text) is not None and not (_WH.search(start) or _AUX_Q.search(start))


JOIN_GAP_S = 2.5


def _join_cut_questions(questions: list[Question], words: list[AssignedWord]) -> list[Question]:
    """
    Put a question back together when a short sound cut it in two.

    "How many of you plan to get your diploma," / "on the blockchain?" was counted twice,
    because an "um" between the halves had been given to another voice.
    """
    out: list[Question] = []
    for question in questions:
        before = out[-1] if out else None
        if (
            before is not None
            and before.asker_speaker_id == question.asker_speaker_id
            and not SENTENCE_END.search(before.text.strip())
            and 0 <= question.start_s - before.end_s <= JOIN_GAP_S
            and sum(before.end_s <= w.start_s < question.start_s for w in words) <= 2
        ):
            text = f"{before.text} {question.text}"
            kind, confidence = _question_type(text, before.asker_role)
            out[-1] = replace(before, text=text, end_s=question.end_s, question_type=kind, confidence=confidence)
        else:
            out.append(question)
    return [replace(q, id=f"Q{i}") for i, q in enumerate(out, start=1)]


def _duplicate_question(previous: Question, text: str, start_s: float) -> bool:
    same = previous.text.strip().lower() == text.strip().lower()
    return same and abs(float(previous.start_s) - start_s) <= 1.5


def detect_questions(
    words: list[AssignedWord],
    *,
    gap_s: float = SENTENCE_GAP_S,
    method: str = "text",
    waveform: Any | None = None,
    sample_rate: int | None = None,
) -> list[Question]:
    """
    Detect questions from assigned words.

    ``method``:
      - ``text``: conservative text rules + conversational context (default)
      - ``text+pitch``: pitch may *corroborate* weak student text cues (never alone)
    """
    use_pitch = method == "text+pitch" and waveform is not None and sample_rate
    turns = collapse_turns(words, gap_s=gap_s)
    questions: list[Question] = []
    q_i = 1
    prior_teacher_asked = False
    for turn in turns:
        role = turn.role if turn.role in {"teacher", "student"} else "unknown"
        if turn.speaker_id == "UNKNOWN":
            role = "unknown"
        for sent, start_s, end_s in _sentence_spans(turn):
            is_q = _is_question_utterance(sent, role=role)
            q_method = "text"
            if not is_q and role == "student":
                if _student_context_question(sent, prior_teacher_asked=prior_teacher_asked):
                    is_q = True
                    q_method = "text+context"
            # Pitch only corroborates: needs WH/aux/soft cue already, not bare rise.
            if (
                not is_q
                and use_pitch
                and role == "student"
                and prior_teacher_asked
                and len(sent.split()) >= 3
                and (
                    _WH.search(sent) is not None
                    or _AUX_Q.search(sent) is not None
                    or "?" in sent
                )
                and pitch_end_rise(waveform, int(sample_rate), start_s, end_s)
            ):
                is_q = True
                q_method = "text+pitch"
            if is_q:
                q_type, confidence = _question_type(sent, role)
                if questions and _duplicate_question(questions[-1], sent, float(start_s)):
                    continue
                questions.append(
                    Question(
                        id=f"Q{q_i}",
                        text=sent,
                        start_s=float(start_s),
                        end_s=float(end_s),
                        asker_speaker_id=turn.speaker_id,
                        asker_role=role,
                        method=q_method,
                        question_type=q_type,
                        confidence=confidence,
                    )
                )
                q_i += 1
                if role == "teacher":
                    prior_teacher_asked = True
            elif role == "teacher" and _PEDAGOGIC.search(sent):
                prior_teacher_asked = True
            elif role == "student" and len(sent.split()) >= 4:
                # Long student content turn consumes the open floor.
                prior_teacher_asked = False
    return _join_cut_questions(questions, words)
