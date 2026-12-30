"""What a question asks for, judged by its wording only.

A small language model called nearly every question of real classes "recall". Fixed rules
do better, give the same answer every time, and can be explained to a teacher:

- recall: a fact, a name, a number, or a yes or no
- understanding: why, how, or what something means
- application: solve something, or use an idea on a case
- other: running the class, or a piece of a sentence

Wording is a clue, not proof. "What is a poverty line?" can start a long discussion.
"""

from __future__ import annotations

import re

KIND_TEXT = {
    "recall": "asks for a fact, or yes or no",
    "understanding": "asks why, how, or what something means",
    "application": "asks to solve or use an idea",
    "other": "class talk or unclear",
}
KINDS = tuple(KIND_TEXT)

_LEAD = re.compile(
    r"^(?:(?:uh|um|er|so|and|but|or|well|ok(?:ay)?|now|al+ ?right|right|actually|like|yeah|yes|no|oh|hey|sorry|then|because|basically|again|wait)\b[\s,.-]*)+",
    re.I,
)
_REPEAT = re.compile(r"\b((?:\w+'?\w*)(?: \w+'?\w*)?)(?:,? \1\b)+", re.I)
# "Who knows why it failed?" asks why it failed.
_ASKING = re.compile(
    r"^(?:(?:who|does any(?:one|body)|do you(?: guys)?|can (?:any(?:one|body)|someone|you)) (?:knows?|remembers?|tell (?:me|us))|(?:and )?(?:do|would) you (?:think|say)|what do you think(?: about)?|i wonder)\b[\s,]*",
    re.I,
)
_CLASS_TALK = re.compile(
    r"\bwho wants\b|^(?:how many (?:of you|people)|who(?:'s| is| has| had| would| else| agrees| thinks)|(?:did|do|have) you (?:guys|have|got|get|need|want|like|hear|bring|finish)|(?:is|are|has|have|does|did|do)? ?(?:any|every)(?:one|body)\b|any (?:of you|other|more|questions?|thoughts?|ideas?|comments?|advice)|which one$|what else$|what about it$|what was it$)"
    r"|\b(?:clear (?:to you|now)|(?:is|are) (?:that|this|it|you|we|things) clear|make sense|do you understand|you (?:ready|with me|following|comfortable)|feeling comfortable"
    r"|can you (?:hear|see) (?:me|us|it|this|that)|could you (?:open|repeat|say|show|pass|speak|move)|you (?:want|need) (?:it|to|me|some)"
    r"|are you (?:saying|going to|gonna|done|okay|ok|trying)|were you (?:trying|going)|you mean|how are you|what time|what(?:'s| is) that|what are you doing|let you|move on|see a message)\b",
    re.I,
)
_APPLICATION = re.compile(
    r"\b(?:what if|what would you (?:do|have done|use|change)|how (?:would|could|might) (?:you|we|i|they)|what (?:do|will|would|did) (?:you|we|i) (?:get|have|add|choose|need)|what (?:will|would) the (?:result|answer|output)|"
    r"(?:what|which|where)\b[^?]* (?:should|shall) (?:the|we|you|i|it)|where (?:am i|do (?:i|we)) (?:going to )?put|calculate|compute|solve|work out)\b",
    re.I,
)
_UNDERSTANDING = re.compile(
    r"\b(?:why|explain|how (?:do|does|did|can|is|are|was|were|come|it|they|he|she)\b|what (?:happens|makes|causes|determines|happened)|what(?:'s| is)? ?(?:actually |really )?going on|"
    r"what (?:does|do|did|will|would) [^?]*\bmean|what(?:'s| is| are| was) the (?:difference|reason|purpose|point|idea|relationship|connection)|in what way|your guess|do you think (?:people|that comes|it comes))\b",
    re.I,
)
_FACT = re.compile(r"\b(?:what|which|who|whose|when|where|how (?:much|many|long|old|far|big|often|fast|tall|deep))\b", re.I)
_YES_NO = re.compile(
    r"(?:^|, )(?:is|are|was|were|am|do|does|did|can|could|will|would|has|have|had|should|may|must|(?:is|are|was|were|do|does|did|ca|could|wo|would|has|have|should)n't)\b|\b(?:is|are|does|do|did|can|would|will|has|have) (?:it|this|that|they|there|we|the|a)\b",
    re.I,
)


PURPOSE_TEXT = {
    "teacher_knowledge_check": "teacher checks a fact or an answer",
    "teacher_conceptual": "teacher asks why, how, or to use an idea",
    "teacher_clarification": "teacher asks a student to say more or repeat",
    "teacher_rhetorical": "teacher expects no answer",
    "student_clarification": "student wants something explained or confirmed",
    "student_conceptual": "student asks why, how, or what if",
    "student_discussion": "student puts a point to the class",
    "administrative": "running the class, not the lesson",
    "uncertain": "not clear from the words",
}
# "How many of you ..." and "Can you hear me?" keep a class going.
_ADMINISTRATIVE = re.compile(
    r"\b(?:how many (?:of you|people|students|hands)|raise your hand|can (?:you|everyone|everybody) (?:hear|see) (?:me|us|this|that|it|the screen)|who wants|any (?:questions?|more questions?|other questions?|volunteers?|thoughts?|comments?)|"
    r"(?:did|have|has) (?:you|everyone|everybody|anyone|anybody|somebody)(?: guys| all)? (?:get|got|finish|finished|bring|sign|signed|submit|submitted|read|do the reading)|"
    r"(?:you|everybody|everyone) ready|do you (?:have|want|need) (?:a|to|another|some|any) (?:question|copy|minute|break|ask|say something|add)|(?:was|is) there (?:a|another) question|did you have a question|^questions?\b|what(?:'s| is) your (?:question|name)|"
    r"what time|when is (?:the|this|it) (?:due|exam|test|deadline)|shall we (?:start|begin|move on)|should we (?:start|begin|move on)|you want to\b|move on|see a message)",
    re.I,
)
_CLARIFYING = re.compile(
    r"\b(?:you mean|(?:do|did) you mean|what do you mean|are you saying|(?:is|was) that what|you(?:'re| are) saying|say (?:that|it) again|can you (?:repeat|say|explain|clarify|elaborate|expand)|could you (?:repeat|say|explain|clarify|elaborate|expand)|"
    r"does (?:that|this|it) mean|so (?:is|are|does|do) (?:that|this|it|they|we)\b|is (?:that|this|it) (?:right|correct|true|the same)|what(?:'s| is| was) that|(?:did|do) i (?:understand|get)|i (?:didn't|don't|did not|do not) (?:understand|get|follow)|"
    r"wait,? (?:so|you|is|are|what)|what did (?:you|he|she|they) say|say more|tell (?:me|us) more|you think you|who(?:'s| is) saying)\b|^(?:sorry|pardon|what|huh)$",
    re.I,
)
_DISCUSSION = re.compile(
    r"\b(?:isn't|aren't|doesn't|don't|didn't|wouldn't|shouldn't|couldn't|can't|won't|wasn't) (?:it|that|this|they|we|you|there|the)\b|\b(?:what about|how about|but what|what if|but how|but why|but isn't|do(?:n't)? (?:you|we) think|should we|shouldn't we)\b",
    re.I,
)


def purpose_of(text: str, role: str, question_type: str = "") -> str:
    """
    One of ``PURPOSE_TEXT``: what the question is for, judged by its words and who asked.

    When the words do not settle it, the answer is "uncertain".
    """
    if role not in {"teacher", "student"}:
        return "uncertain"
    if question_type in {"rhetorical", "reported"}:
        return "teacher_rhetorical" if role == "teacher" else "student_discussion"
    said = _said(text)
    if _ADMINISTRATIVE.search(said):
        return "administrative"
    if _CLARIFYING.search(said):
        return f"{role}_clarification"
    kind = kind_of(text)
    if role == "student" and _DISCUSSION.search(said):
        return "student_discussion"
    if kind in {"understanding", "application"}:
        return f"{role}_conceptual"
    if kind == "recall":
        return "teacher_knowledge_check" if role == "teacher" else "student_clarification"
    return "uncertain"


def _said(text: str) -> str:
    """The last question in ``text`` without hesitations, repeats, and an opening such as "so" or "well"."""
    asked = [part.strip() for part in re.split(r"(?<=[.!?])[\"']?\s+", text.strip()) if part.strip()]
    said = re.sub(r"[?.!\"]+$", "", asked[-1] if asked else "").strip()
    return _LEAD.sub("", _REPEAT.sub(r"\1", re.sub(r",? \b(?:uh|um|er)\b,?", "", f" {said}").strip()))


def kind_of(text: str) -> str:
    """One of ``KINDS`` for the last question in ``text``."""
    said = _said(text)
    if _CLASS_TALK.search(said):
        return "other"
    inner = _ASKING.sub("", said)
    if re.fullmatch(r"(?:why|how)(?: not| so| come)?", inner, re.I):
        return "understanding"
    if len(inner.split()) < 3:
        return "other"
    if _APPLICATION.search(inner):
        return "application"
    if _UNDERSTANDING.search(inner):
        return "understanding"
    return "recall" if _FACT.search(inner) or _YES_NO.search(inner) else "other"
