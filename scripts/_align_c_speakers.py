#!/usr/bin/env python3
"""Align speaker-tagged OCW transcript text to timed VTT for yt_rec_c."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VTT = ROOT / "data" / "raw" / "_staging" / "LuJFPVY1Nzo.en.vtt"
TRANSCRIPT = ROOT / "data" / "raw" / "_staging" / "LuJFPVY1Nzo_speakers.txt"
OUT_SRT = ROOT / "data" / "raw" / "_staging" / "LuJFPVY1Nzo_speakers.srt"


def parse_vtt(path: Path) -> list[tuple[float, float, str]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"^WEBVTT.*?\n\n", "", raw, count=1, flags=re.S)
    time_re = re.compile(
        r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
    )

    def ts(h, mi, s, ms):
        return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0

    cues = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        tline = next((ln for ln in lines if "-->" in ln), None)
        if not tline:
            continue
        tline = tline.split(" align:")[0]
        m = time_re.search(tline)
        if not m:
            continue
        start, end = ts(*m.groups()[:4]), ts(*m.groups()[4:])
        body = " ".join(
            re.sub(r"<[^>]+>", "", ln)
            for ln in lines
            if "-->" not in ln and not re.fullmatch(r"\d+", ln)
        )
        body = re.sub(r"\s+", " ", body).strip()
        if body:
            cues.append((start, end, body))
    return cues


def tokenize(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", s.lower()))


def split_speaker_script(text: str) -> list[tuple[str, str]]:
    # Normalize names
    text = text.replace("MARVIN MINSKY:", "PROFESSOR:")
    parts = re.split(r"(?=(?:PROFESSOR|AUDIENCE):)", text)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        m = re.match(r"^(PROFESSOR|AUDIENCE):\s*(.*)$", p, flags=re.S)
        if not m:
            continue
        who, body = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()
        if body:
            out.append((who, body))
    return out


def fmt_ts(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    cues = parse_vtt(VTT)
    script = split_speaker_script(TRANSCRIPT.read_text(encoding="utf-8", errors="replace"))
    # Flatten script into word windows with speaker ownership
    owned: list[tuple[str, str]] = []  # (speaker, word)
    for who, body in script:
        for w in re.findall(r"[A-Za-z0-9']+|\[INAUDIBLE\]|\?", body):
            owned.append((who, w.lower().strip(".,;:")))

    # Sliding align: for each cue, take next N words from owned stream by greedy match
    idx = 0
    lines = []
    n = 1
    for start, end, body in cues:
        words = re.findall(r"[a-z0-9']+", body.lower())
        if not words:
            continue
        # find best offset near idx
        best_i, best_score = idx, -1.0
        window = words
        for i in range(max(0, idx - 40), min(len(owned), idx + 200)):
            chunk = [w for _, w in owned[i : i + max(len(window), 1)]]
            if not chunk:
                continue
            inter = len(set(window) & set(chunk[: len(window) + 5]))
            score = inter / max(len(set(window)), 1)
            if score > best_score:
                best_score = score
                best_i = i
        # majority speaker in matched span
        span = owned[best_i : best_i + max(len(window), 4)]
        if not span:
            who = "PROFESSOR"
        else:
            counts: dict[str, int] = {}
            for sp, _ in span:
                counts[sp] = counts.get(sp, 0) + 1
            who = max(counts, key=counts.get)
        idx = best_i + max(1, len(window) // 2)
        lines.append(f"{n}\n{fmt_ts(start)} --> {fmt_ts(end)}\n{who}: {body}\n")
        n += 1

    OUT_SRT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # stats first 600s
    from collections import Counter

    c = Counter()
    for start, end, body in cues:
        if start >= 600:
            break
    # recount from written
    text = OUT_SRT.read_text(encoding="utf-8")
    for start_line in re.finditer(
        r"(\d{2}:\d{2}:\d{2},\d{3}) --> .*?\n(PROFESSOR|AUDIENCE):", text
    ):
        h, m, s, ms = re.match(
            r"(\d+):(\d+):(\d+),(\d+)", start_line.group(1)
        ).groups()
        t = int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
        if t < 600:
            c[start_line.group(2)] += 1
    print(f"Wrote {OUT_SRT} cues={n-1} first600 speaker_cues={dict(c)}")


if __name__ == "__main__":
    main()
