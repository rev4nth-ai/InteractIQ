"""Load ground-truth turn / question labels (no audio)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GtTurn:
    start_s: float
    end_s: float
    label: str  # T, S1, S2, silence, …


@dataclass(frozen=True)
class GtQuestion:
    start_s: float
    end_s: float
    label: str
    text: str = ""


@dataclass(frozen=True)
class GtMeta:
    recording_id: str
    start_s: float
    end_s: float
    annotator: str = ""
    notes: str = ""


def load_meta(path: Path) -> GtMeta:
    doc = json.loads(path.read_text(encoding="utf-8"))
    rng = doc.get("labelled_range") or {}
    return GtMeta(
        recording_id=str(doc.get("recording_id") or path.stem.replace(".meta", "")),
        start_s=float(rng.get("start_s", 0.0)),
        end_s=float(rng.get("end_s", 0.0)),
        annotator=str(doc.get("annotator") or ""),
        notes=str(doc.get("notes") or ""),
    )


def load_turns_jsonl(path: Path) -> list[GtTurn]:
    turns: list[GtTurn] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        turns.append(
            GtTurn(
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                label=str(row["label"]),
            )
        )
    return turns


def load_questions_jsonl(path: Path) -> list[GtQuestion]:
    out: list[GtQuestion] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        out.append(
            GtQuestion(
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                label=str(row["label"]),
                text=str(row.get("text") or ""),
            )
        )
    return out


def load_recording_labels(labels_dir: Path, recording_id: str) -> tuple[GtMeta, list[GtTurn], list[GtQuestion]]:
    labels_dir = Path(labels_dir)
    meta = load_meta(labels_dir / f"{recording_id}.meta.json")
    turns = load_turns_jsonl(labels_dir / f"{recording_id}.turns.jsonl")
    qpath = labels_dir / f"{recording_id}.questions.jsonl"
    questions = load_questions_jsonl(qpath) if qpath.is_file() else []
    return meta, turns, questions
