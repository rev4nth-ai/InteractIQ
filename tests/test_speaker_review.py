"""Microphone teacher matching without loading ECAPA."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from classroom_analytics.api.speaker_review import _started_together, closest_voice, match_teacher_from_mic, reassign_teacher
from classroom_analytics.audio import load_wav


def _pieces(*voices: str) -> list[dict]:
    return [{"speaker_id": voice, "start_s": float(i), "end_s": i + 1.0} for i, voice in enumerate(voices)]


def test_confident_mic_match_selects_best_speaker() -> None:
    match = closest_voice(_pieces("S1", "S1", "S1", "T", "T", "T"), [2.0, 1.0, 3.0, -15.0, -12.0, -14.0])
    assert (match["teacher_reference"], match["teacher_match_speaker_id"]) == ("closest", "S1")
    assert match["teacher_match_closer_by_db"] == 16.0


def test_mic_active_windows_ignore_quiet_remote_turns() -> None:
    """Pauses inside the teacher's own turns do not count against the teacher."""
    match = closest_voice(_pieces("T", "T", "T", "T"), [1.0, 0.0, 2.0, -60.0])
    assert match["teacher_match_speaker_id"] == "T"


def test_weak_margin_stays_uncertain() -> None:
    match = closest_voice(_pieces("A", "B", "A", "B", "A", "B"), [0.0, -1.0, 1.0, -2.0, 0.5, 0.0])
    assert match["teacher_reference"] == "uncertain"
    assert match["teacher_match_speaker_id"] is None


def test_a_short_remark_or_a_muted_microphone_decides_nothing() -> None:
    assert closest_voice(_pieces("S1", "S1"), [9.0, 9.0])["teacher_reference"] == "insufficient_overlap"
    assert closest_voice(_pieces("T", "T", "T"), [-90.0, -90.0, -90.0])["teacher_match_speaker_id"] is None


def _recordings(tmp_path: Path, volume: float, bleed: float) -> tuple[Path, Path, list[dict]]:
    """Two voices taking turns. The microphone hears the first, and the second faintly."""
    rate, rng = 16_000, np.random.default_rng(0)
    room, mic, timeline = [], [], []
    for turn in range(12):
        voice = "T" if turn % 2 == 0 else "S1"
        sound = 0.1 * rng.standard_normal(4 * rate)
        room += [sound, np.zeros(rate)]
        mic += [volume * (1.0 if voice == "T" else bleed) * sound, np.zeros(rate)]
        timeline.append({"start_s": turn * 5.0, "end_s": turn * 5.0 + 4.0, "speaker_id": voice, "role": "student"})
    paths = tmp_path / "room.wav", tmp_path / "mic.wav"
    for path, parts in zip(paths, (room, mic)):
        sf.write(path, (np.concatenate(parts) + 1e-4 * rng.standard_normal(12 * 5 * rate)).astype(np.float32), rate)
    return *paths, timeline


@pytest.mark.parametrize(("volume", "bleed", "expected"), [(1.0, 0.1, "T"), (0.05, 0.1, "T"), (1.0, 1.0, None), (0.0, 0.0, None)])
def test_the_microphone_wearer_is_found_at_any_volume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, volume: float, bleed: float, expected: str | None) -> None:
    monkeypatch.setattr("classroom_analytics.pipeline.embeddings.embed_waveforms", lambda clips, **_: np.tile([1.0, 0.0], (len(clips), 1)))
    room, mic, timeline = _recordings(tmp_path, volume, bleed)
    match = match_teacher_from_mic(room, mic, timeline, [])
    assert match["teacher_match_speaker_id"] == expected
    assert match["teacher_reference"] == ("matched" if expected else "uncertain")


@pytest.mark.parametrize("late_s", [1.5, -2.5])
def test_two_devices_may_start_at_different_moments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, late_s: float) -> None:
    heard = []
    monkeypatch.setattr("classroom_analytics.pipeline.embeddings.embed_waveforms", lambda clips, **_: heard.append(clips) or np.tile([1.0, 0.0], (len(clips), 1)))
    room, mic, timeline = _recordings(tmp_path, 1.0, 0.1)
    sound, rate = sf.read(mic, dtype="float32")
    shift = int(late_s * rate)
    sf.write(mic, np.concatenate([np.zeros(shift, np.float32), sound]) if shift > 0 else sound[-shift:], rate)
    match = match_teacher_from_mic(room, mic, timeline, [])
    assert (match["teacher_match_speaker_id"], match["teacher_reference"]) == ("T", "matched")
    near, far = heard  # the same moment from both recordings
    assert min(np.corrcoef(a, b[: len(a)])[0, 1] for a, b in zip(near, far)) > 0.99


def test_a_microphone_that_is_silent_during_student_talk_is_lined_up(tmp_path: Path) -> None:
    """In a live test, comparing loudness found a delay of 48.7 s between recordings that started together."""
    rate, rng = 16_000, np.random.default_rng(3)
    syllables = np.repeat(rng.uniform(0.1, 1.0, 120 * 5), rate // 5)  # speech rises and falls about five times a second
    room = 0.1 * syllables * rng.standard_normal(120 * rate)
    teacher = np.zeros(120 * rate)
    for start, end in ((2, 38), (40, 47), (52, 53), (58, 59), (80, 82), (87, 91), (95, 97)):
        teacher[start * rate : end * rate] = 1.0
    room[teacher == 0] *= 1.6  # the students are louder in the room
    paths = tmp_path / "room.wav", tmp_path / "mic.wav"
    sf.write(paths[0], room.astype(np.float32), rate)
    sf.write(paths[1], (0.5 * room * teacher + 3e-4 * rng.standard_normal(len(room))).astype(np.float32), rate)
    mixed, mic = (load_wav(p, force_resample=True) for p in paths)
    assert abs(len(_started_together(mic, mixed).waveform) - len(mic.waveform)) <= 0.05 * rate
    late = replace(mic, waveform=np.concatenate([np.zeros(3 * rate, np.float32), mic.waveform]))
    assert abs(len(late.waveform) - len(_started_together(late, mixed).waveform) - 3 * rate) <= 0.05 * rate


def test_a_recording_of_another_voice_is_not_a_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prints = iter([[1.0, 0.0], [0.0, 1.0]])
    monkeypatch.setattr("classroom_analytics.pipeline.embeddings.embed_waveforms", lambda clips, **_: np.tile(next(prints), (len(clips), 1)))
    room, mic, timeline = _recordings(tmp_path, 1.0, 0.1)
    match = match_teacher_from_mic(room, mic, timeline, [])
    assert (match["teacher_reference"], match["teacher_match_speaker_id"], match["teacher_match_similarity"]) == ("uncertain", None, 0.0)


def test_reassign_teacher_updates_roles_and_questions() -> None:
    result = {
        "meta": {"duration_s": 10, "methods": {}},
        "speakers": [
            {"speaker_id": "T", "role": "teacher", "total_speech_s": 4},
            {"speaker_id": "S1", "role": "student", "total_speech_s": 3},
        ],
        "timeline": [
            {"start_s": 0, "end_s": 4, "speaker_id": "S1", "role": "student"},
            {"start_s": 4, "end_s": 7, "speaker_id": "T", "role": "teacher"},
        ],
        "words": [{"text": "hello", "speaker_id": "S1", "role": "student"}],
        "questions": [{"asker_speaker_id": "S1", "asker_role": "student"}],
        "metrics": {},
    }
    reviewed = reassign_teacher(result, "S1")
    roles = {row["speaker_id"]: row["role"] for row in reviewed["speakers"]}
    assert roles["S1"] == "teacher"
    assert roles["T"] == "student"
    assert reviewed["questions"][0]["asker_role"] == "teacher"
    assert reviewed["metrics"]["questions_teacher"] == 1
    assert reviewed["meta"]["methods"] == {"teacher_rule": "microphone_reference", "teacher_confidence": None, "teacher_uncertain": False}


@pytest.mark.parametrize(
    ("match", "reason"),
    [
        ({"teacher_reference": "uncertain", "teacher_mic_silent": True}, "almost silent"),
        ({"teacher_reference": "uncertain", "teacher_match_similarity": 0.16}, "did not hold the voice"),  # the Digital ID class
        ({"teacher_reference": "insufficient_overlap"}, "too little speech in common"),
        ({"teacher_reference": "uncertain", "teacher_match_similarity": None}, "No voice was clearly closer"),
    ],
)
def test_the_report_says_why_the_microphone_did_not_help(match: dict, reason: str) -> None:
    from classroom_analytics.api.speaker_review import _why_not_matched

    note = _why_not_matched(match)
    assert reason in note and "was kept" in note
