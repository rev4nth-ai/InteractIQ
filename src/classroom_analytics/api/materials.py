"""Teaching materials: text extraction, chunking, and retrieval within one classroom.

Only the extracted text is kept. The uploaded file is discarded after extraction.
Search works without a language model. When an embedding model is available, its
similarity is combined with word overlap.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
from collections import Counter
from typing import Any

import numpy as np

from classroom_analytics.api.documents import MAX_BYTES, MaterialError, extract
from classroom_analytics.pipeline.lesson_analytics import STOPWORDS, _tokens, fold

__all__ = ["MAX_BYTES", "MaterialError", "chunk", "extract", "extract_safely", "rank"]

CHUNK_WORDS = 160
OVERLAP_WORDS = 30
EXTRACT_TIMEOUT_S = 60.0
_ONE_AT_A_TIME = threading.BoundedSemaphore(1)
_CHILD_SETTINGS = ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "LANG", "TEMP", "TMP")


def extract_safely(filename: str, data: bytes) -> dict[str, Any]:
    """Read a document in a child process that cannot exhaust the server or see its settings."""
    settings = {name: os.environ[name] for name in _CHILD_SETTINGS if name in os.environ}
    settings["PYTHONPATH"] = os.pathsep.join(path for path in sys.path if path)
    command = [sys.executable, "-m", "classroom_analytics.api.documents", filename]
    try:
        with _ONE_AT_A_TIME:
            done = subprocess.run(command, input=data, capture_output=True, timeout=EXTRACT_TIMEOUT_S, env=settings, check=False)
        answer = json.loads(done.stdout)
    except subprocess.TimeoutExpired as exc:
        raise MaterialError("The document took too long to read. Split it into smaller files.") from exc
    except ValueError as exc:  # it ran out of memory or crashed, so it said nothing
        raise MaterialError("The document could not be read. It may be damaged or too large.") from exc
    if "error" in answer:
        raise MaterialError(answer["error"])
    return {**answer["document"], "pages": [tuple(page) for page in answer["document"]["pages"]]}


def chunk(pages: list[tuple[str, str]]) -> list[dict[str, str]]:
    """Overlapping word windows that never cross a page, so every citation has one location."""
    out = []
    for locator, text in pages:
        words = text.split()
        start = 0
        while start < len(words):
            out.append({"locator": locator, "text": " ".join(words[start : start + CHUNK_WORDS])})
            if start + CHUNK_WORDS >= len(words):
                break
            start += CHUNK_WORDS - OVERLAP_WORDS
    return out


def _terms(text: str) -> list[str]:
    return [fold(token) for token in _tokens(text) if token not in STOPWORDS]


def lexical_scores(query: str, texts: list[str]) -> np.ndarray:
    """
    BM25 with standard constants, scaled to 0..1.

    The best passage gets 1 only if it holds every important word of the question. Without
    this, one shared word such as "plants" would look like a perfect match.
    """
    docs = [Counter(_terms(text)) for text in texts]
    if not docs:
        return np.zeros(0)
    lengths = np.asarray([max(1, sum(d.values())) for d in docs], dtype=np.float64)
    mean = float(lengths.mean())
    scores, covered, total = np.zeros(len(docs)), np.zeros(len(docs)), 0.0
    for term in set(_terms(query)):
        frequency = np.asarray([d.get(term, 0) for d in docs], dtype=np.float64)
        present = int((frequency > 0).sum())
        idf = math.log(1 + (len(docs) - present + 0.5) / (present + 0.5))
        total += idf
        if present:
            covered += idf * (frequency > 0)
            scores += idf * frequency * 2.5 / (frequency + 1.5 * (0.25 + 0.75 * lengths / mean))
    top = float(scores.max())
    return scores / top * covered / total if top > 0 else scores


def rank(query: str, chunks: list[dict[str, Any]], query_vector: np.ndarray | None, *, limit: int = 4) -> list[dict[str, Any]]:
    """
    Best chunks for a query. Chunks that do not fit are left out, even when nothing else is left.

    One shared word is not enough once meaning is known. Otherwise a question about grammar
    finds a passage on volcanoes, and the language model is asked to answer from it.
    """
    if not chunks:
        return []
    lexical = lexical_scores(query, [c["text"] for c in chunks])
    semantic = np.zeros(len(chunks))
    usable = np.zeros(len(chunks), dtype=bool)
    if query_vector is not None:
        for i, item in enumerate(chunks):
            if item.get("embedding") and item.get("dims") == query_vector.size:
                semantic[i] = float(np.frombuffer(item["embedding"], dtype=np.float32) @ query_vector)
                usable[i] = True
    # A new document has no vectors until its embedding job has run. Until then its meaning
    # counts as unrelated, so only a strong word match can put it first.
    semantic = np.where(usable, semantic, UNRELATED)
    combined = 0.6 * semantic + 0.4 * lexical if usable.any() else lexical
    relevant = np.where(usable, (semantic >= MIN_SEMANTIC) | (lexical >= MOST_WORDS), lexical > 0)
    order = [i for i in np.argsort(-combined, kind="stable").tolist() if relevant[i]][:limit]
    return [
        {
            "material_id": chunks[i]["material_id"],
            "title": chunks[i]["title"],
            "locator": chunks[i]["locator"],
            "text": chunks[i]["text"],
            "score": round(float(combined[i]), 4),
            "method": "words_and_meaning" if usable[i] else "words",
        }
        for i in order
    ]


# Measured for qwen3-embedding:0.6b on 47 questions about two sets of lesson texts and 16
# off-topic ones: right passages scored 0.43 or more, off-topic questions 0.36 or less.
MIN_SEMANTIC = 0.37
UNRELATED = 0.30
# A passage that holds nearly every important word of the question fits without a similar
# meaning. Any value from 0.5 to 0.99 gave the same results.
MOST_WORDS = 0.8
