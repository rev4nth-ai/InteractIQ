"""Post-pipeline speaker review. Does not change clustering defaults.

A teacher microphone reference can be compared with diarized speakers after the
existing CPU pipeline finishes. The mixed classroom recording still does not
carry participant identities by itself.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from classroom_analytics.audio import AudioData, load_wav
from classroom_analytics.pipeline.role_metrics import is_speaker, sync_roles

WINDOW_S = 1.5
MIN_WINDOWS = 3
MAX_COMPARED = 20
CLOSER_DB = 4.0
UNHEARD_DB = -50.0  # below this the microphone was muted
MIN_SIMILARITY = 0.55
ALIGN_STEP_S = 0.05
ALIGN_REACH_S = 60.0


def review_result(
    result: dict[str, Any],
    *,
    mixed_wav: Path,
    mic_wav: Path | None,
    mic_problem: str | None = None,
) -> dict[str, Any]:
    speakers = list(result.get("speakers") or [])
    timeline = list(result.get("timeline") or [])
    review: dict[str, Any] = {
        "mixed_audio_preserves_identities": False,
        "speaker_count_predicted": len(speakers),
        "expected_participants_not_assumed": True,
        "teacher_reference": "unavailable",
        "teacher_match_speaker_id": None,
        "teacher_match_similarity": None,
        "teacher_match_closer_by_db": None,
        "separation_uncertain": True,
        "role_uncertain": True,
        "notes": [
            "A mixed recording does not inherently preserve individual participant identities.",
            "Speaker roles are automated predictions and have not been human-verified.",
        ],
    }
    if len(speakers) < 3:
        review["notes"].append(
            "Fewer than three speakers were separated. Student identities are uncertain."
        )
    else:
        review["notes"].append(
            "Predicted speaker clusters are automated and have not been checked against known speaker identities."
        )

    methods = (result.get("meta") or {}).get("methods") or {}
    if methods.get("teacher_uncertain"):
        review["notes"].append("The pipeline marked the teacher assignment uncertain.")

    if mic_wav is None or not Path(mic_wav).is_file():
        review["teacher_reference"] = "unusable" if mic_problem else "unavailable"
        review["notes"].append(
            f"The teacher microphone recording could not be used: {mic_problem}"
            if mic_problem
            else "No teacher microphone reference was available for voice matching."
        )
        return _attach(result, review)

    try:
        match = _match_in_child(mixed_wav, Path(mic_wav), timeline, speakers)
    except Exception as exc:  # noqa: BLE001
        review["teacher_reference"] = "failed"
        review["notes"].append(f"Microphone teacher matching could not run: {exc}")
        return _attach(result, review)

    review.update(match)
    reviewed = dict(result)
    if match.get("teacher_reference") == "matched" and match.get("teacher_match_speaker_id"):
        reviewed = reassign_teacher(reviewed, str(match["teacher_match_speaker_id"]))
        review["notes"].append(
            "Microphone matching agreed with a predicted speaker, but roles remain unverified."
        )
        review["role_uncertain"] = True
        review["separation_uncertain"] = True
    else:
        review["notes"].append(_why_not_matched(match))
        review["role_uncertain"] = True
    return _attach(reviewed, review)


def _why_not_matched(match: dict[str, Any]) -> str:
    """Say what was wrong with the microphone, so the next class can do better."""
    kept = "The automatic choice of the teacher was kept."
    state = match.get("teacher_reference")
    if state == "insufficient_overlap":
        return f"The teacher microphone recording and the class have too little speech in common. {kept}"
    if match.get("teacher_mic_silent"):
        return f"The teacher microphone was almost silent during the class. Check that it is not muted and that the right microphone is chosen. {kept}"
    if match.get("teacher_match_similarity") is not None:
        return (
            f"The teacher microphone did not hold the voice that speaks in the class recording (similarity {match['teacher_match_similarity']:.2f}, "
            f"at least {MIN_SIMILARITY} is needed). This happens when the teacher speaks in a video or far from that microphone. {kept}"
        )
    return f"No voice was clearly closer to the teacher microphone than the others. {kept}"


def _match_in_child(mixed_wav: Path, mic_wav: Path, timeline: list[dict[str, Any]], speakers: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare voices in a process of its own, so the voice model does not stay in the website's memory."""
    request = {"mixed": str(mixed_wav), "mic": str(mic_wav), "timeline": timeline, "speakers": speakers}
    command = [sys.executable, "-m", "classroom_analytics.api.speaker_review"]
    done = subprocess.run(command, input=json.dumps(request), capture_output=True, text=True, timeout=900, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"the voice comparison ended with code {done.returncode}")
    return json.loads(done.stdout.splitlines()[-1])


def match_teacher_from_mic(
    mixed_wav: Path,
    mic_wav: Path,
    timeline: list[dict[str, Any]],
    speakers: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Find the voice that is closest to the teacher's microphone.

    The microphone hears its wearer much louder than the class recording does, and everyone
    else not. That holds for a quiet microphone and when it picks up students faintly.
    Voice prints then confirm that both recordings hold the same voice at the same moment,
    which fails for a file from another class.
    """
    mixed = load_wav(mixed_wav, force_resample=True)
    mic = _started_together(load_wav(mic_wav, force_resample=True), mixed)
    windows = _speech_windows(timeline, min(mixed.duration_s, mic.duration_s))
    closeness = _closeness(windows, mic, mixed)
    found = closest_voice(windows, closeness)
    if found["teacher_reference"] != "closest":
        return found

    from classroom_analytics.pipeline.embeddings import embed_waveforms

    own = [i for i, window in enumerate(windows) if window["speaker_id"] == found["teacher_match_speaker_id"]]
    clearest = sorted(own, key=lambda i: -closeness[i])[: max(MIN_WINDOWS, len(own) // 2)]
    chosen = [clearest[i] for i in np.unique(np.linspace(0, len(clearest) - 1, MAX_COMPARED).astype(int))]
    prints = [
        embed_waveforms([_slice(source, windows[i]) for i in chosen], sample_rate=source.sample_rate) for source in (mic, mixed)
    ]
    similarity = float(np.mean(np.sum(prints[0] * prints[1], axis=1)))
    same_voice = similarity >= MIN_SIMILARITY
    return {
        **found,
        "teacher_reference": "matched" if same_voice else "uncertain",
        "teacher_match_speaker_id": found["teacher_match_speaker_id"] if same_voice else None,
        "teacher_match_similarity": round(similarity, 4),
    }


def closest_voice(windows: list[dict[str, Any]], closeness: Sequence[float]) -> dict[str, Any]:
    """The voice the microphone hears best, if it stands out from every other voice."""
    by_voice: dict[str, list[float]] = {}
    for window, level in zip(windows, closeness):
        by_voice.setdefault(str(window["speaker_id"]), []).append(level)
    ranked = sorted(
        ((float(np.median(levels)), voice) for voice, levels in by_voice.items() if len(levels) >= MIN_WINDOWS), reverse=True
    )
    answer: dict[str, Any] = {
        "teacher_reference": "insufficient_overlap",
        "teacher_match_speaker_id": None,
        "teacher_match_similarity": None,
        "teacher_match_closer_by_db": None,
        "teacher_match_windows": 0,
    }
    if not ranked:
        return answer
    level, voice = ranked[0]
    lead = level - ranked[1][0] if len(ranked) > 1 else None
    heard = level > UNHEARD_DB and (lead is None or lead >= CLOSER_DB)
    return {
        **answer,
        "teacher_reference": "closest" if heard else "uncertain",
        "teacher_mic_silent": level <= UNHEARD_DB,
        "teacher_match_speaker_id": voice if heard else None,
        "teacher_match_closer_by_db": None if lead is None else round(lead, 1),
        "teacher_match_windows": len(by_voice[voice]),
    }


def reassign_teacher(result: dict[str, Any], teacher_id: str) -> dict[str, Any]:
    """Make ``teacher_id`` the teacher. Overlap and unknown speech stays unattributed."""
    current = {str(s.get("speaker_id")): str(s.get("role") or "student") for s in result.get("speakers") or []}
    reviewed = dict(result)
    if current.get(teacher_id) != "teacher" or sum(role == "teacher" for role in current.values()) != 1:
        roles = {
            speaker_id: "student" if role == "teacher" else role
            for speaker_id, role in current.items()
        }
        roles[teacher_id] = "teacher"
        reviewed = sync_roles(result, roles)

    meta = dict(result.get("meta") or {})
    methods = dict(meta.get("methods") or {})
    methods["teacher_rule"] = "microphone_reference"
    # The microphone is better evidence than speaking habits, so their confidence no longer applies.
    methods["teacher_confidence"], methods["teacher_uncertain"] = None, False
    meta["methods"] = methods
    reviewed["meta"] = meta
    return reviewed


def _speech_windows(timeline: list[dict[str, Any]], limit_s: float) -> list[dict[str, Any]]:
    """Pieces of up to 1.5 s from every turn, away from its edges."""
    windows: list[dict[str, Any]] = []
    for turn in timeline:
        if turn.get("role") == "silence" or not is_speaker(turn.get("speaker_id")):
            continue
        start = max(0.0, float(turn.get("start_s") or 0))
        length = min(limit_s, float(turn.get("end_s") or 0)) - start
        if length < 0.6:
            continue
        count = max(1, int(length // WINDOW_S))
        half = min(WINDOW_S, length) / 2
        for i in range(count):
            middle = start + length * (i + 0.5) / count
            windows.append({"start_s": middle - half, "end_s": middle + half, "speaker_id": turn["speaker_id"]})
    return windows


def _started_together(mic: AudioData, mixed: AudioData) -> AudioData:
    """
    Shift the microphone so that both recordings start at the same moment. Two devices rarely do.

    The rhythm of speech is compared, not its loudness. In a discussion the microphone is
    quiet exactly when students talk, so loud parts alone can line up with the wrong place.
    """

    def rhythm(audio: AudioData) -> np.ndarray:
        size = int(ALIGN_STEP_S * audio.sample_rate)
        steps = len(audio.waveform) // size
        power = np.mean(np.square(audio.waveform[: steps * size].reshape(steps, size)), axis=1)
        if steps < 3:
            return np.zeros(0)
        change = np.diff(np.log(power + max(1e-10, float(np.percentile(power, 30)))))
        return np.clip(change / (float(change.std()) + 1e-9), -3.0, 3.0)

    ours, theirs = rhythm(mic), rhythm(mixed)
    if not len(ours) or not len(theirs):
        return mic
    size = len(ours) + len(theirs)
    match = np.fft.irfft(np.fft.rfft(ours, size) * np.conj(np.fft.rfft(theirs, size)), size)

    def best(reach_s: float) -> int:
        reach = min(int(reach_s / ALIGN_STEP_S), size // 2 - 1)
        lags = np.arange(-reach, reach + 1)
        return int(lags[int(np.argmax(match[lags]))])

    # The website starts both recordings together, so a large difference has to be clear.
    far, near = best(ALIGN_REACH_S), best(0.5)
    late = int((far if match[far] >= 1.6 * match[near] else near) * ALIGN_STEP_S * mic.sample_rate)
    waveform = mic.waveform[late:] if late >= 0 else np.concatenate([np.zeros(-late, dtype=np.float32), mic.waveform])
    return replace(mic, waveform=waveform, duration_s=len(waveform) / mic.sample_rate)


def _closeness(windows: list[dict[str, Any]], mic: AudioData, mixed: AudioData) -> list[float]:
    """How much louder the microphone hears each piece than the class recording does, in dB, without the microphone's own noise."""
    size = int(WINDOW_S * mic.sample_rate)
    pieces = len(mic.waveform) // size
    power = [float(np.mean(np.square(mic.waveform[i * size : (i + 1) * size]))) for i in range(pieces)]
    noise = float(np.percentile(power, 5)) if power else 0.0
    levels = []
    for window in windows:
        near = max(0.0, float(np.mean(np.square(_slice(mic, window)))) - 2 * noise)
        room = float(np.mean(np.square(_slice(mixed, window))))
        levels.append(10 * float(np.log10((near + 1e-14) / (room + 1e-10))))
    return levels


def _slice(audio: AudioData, window: dict[str, Any]) -> np.ndarray:
    begin = max(0, int(round(window["start_s"] * audio.sample_rate)))
    piece = audio.waveform[begin : int(round(window["end_s"] * audio.sample_rate))]
    return np.ascontiguousarray(piece, dtype=np.float32) if piece.size else np.zeros(audio.sample_rate // 2, dtype=np.float32)


def _attach(result: dict[str, Any], review: dict[str, Any]) -> dict[str, Any]:
    payload = dict(result)
    payload["speaker_review"] = review
    return payload


if __name__ == "__main__":
    asked = json.loads(sys.stdin.read())
    print(json.dumps(match_teacher_from_mic(Path(asked["mixed"]), Path(asked["mic"]), asked["timeline"], asked["speakers"])))
