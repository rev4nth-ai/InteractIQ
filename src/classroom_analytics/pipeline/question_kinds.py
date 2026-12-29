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


def kind_of(text: str) -> str:
    """One of ``KINDS`` for the last question in ``text``."""
    asked = [part.strip() for part in re.split(r"(?<=[.!?])[\"']?\s+", text.strip()) if part.strip()]
    said = re.sub(r"[?.!\"]+$", "", asked[-1] if asked else "").strip()
    said = _LEAD.sub("", _REPEAT.sub(r"\1", re.sub(r",? \b(?:uh|um|er)\b,?", "", f" {said}").strip()))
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
