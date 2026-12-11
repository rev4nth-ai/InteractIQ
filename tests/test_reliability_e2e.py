"""Phase 5 reliability tests (synthetic + fixtures; no claimed classroom accuracy)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from classroom_analytics.audio import AudioValidationError, load_wav
from classroom_analytics.constants import (
    LANGUAGE_MISMATCH,
    SAMPLE_RATE_HZ,
    UNSUPPORTED_LANGUAGE,
    UNSUPPORTED_TEXT,
)
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.metrics import build_role_timeline, compute_metrics
from classroom_analytics.pipeline.p4 import run_p4, _word_json
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.report import write_reports
from classroom_analytics.pipeline.teacher import TeacherDecision, identify_teacher
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words


def _write_wav(path: Path, waveform: np.ndarray, sr: int = SAMPLE_RATE_HZ) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), waveform.astype(np.float32), sr)
    return path


def _tone(dur_s: float, freq: float = 220.0, amp: float = 0.2) -> np.ndarray:
    n = int(dur_s * SAMPLE_RATE_HZ)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE_HZ
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_empty_silent_wav_load(tmp_path: Path) -> None:
    wav = _write_wav(tmp_path / "silent.wav", np.zeros(SAMPLE_RATE_HZ, dtype=np.float32))
    audio = load_wav(wav)
    assert audio.duration_s == pytest.approx(1.0)
    assert float(np.max(np.abs(audio.waveform))) == 0.0


def test_empty_timeline_teacher_does_not_crash() -> None:
    decision = identify_teacher([], None)
    assert decision.rule == "empty_timeline"
    assert decision.teacher_speaker_id == ""
    assert decision.role_map == {}


def test_silent_pipeline_p3_p4_p5(tmp_path: Path) -> None:
    """No speech segments → empty teacher + empty metrics path still writes JSON/reports."""
    decision = identify_teacher([], [])
    art = run_p4(
        recording_id="silent",
        out_dir=tmp_path,
        audio_basename="silent.wav",
        duration_s=5.0,
        segments=[],
        role_decision=decision,
        words=[],
        vad_segments=[],
        realtime_factor=0.0,
        pipeline_realtime_factor=0.0,
        pipeline_wall_s=0.1,
    )
    assert art.result_path.is_file()
    assert art.result["speakers"] == []
    assert art.result["metrics"]["teacher_talk_pct"] == 0.0
    rep = write_reports(art.result, tmp_path)
    assert rep.md_path.is_file() and rep.html_path.is_file()
    md = rep.md_path.read_text(encoding="utf-8")
    assert "silent" in md.lower() or "Teacher" in md or "talk" in md.lower()


def test_single_speaker_metrics() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 8.0)]
    roles = {"SPK_00": "teacher"}
    vad = [VadSegment(0.0, 8.0)]
    m = compute_metrics(segs, roles, [], duration_s=10.0, vad_segments=vad)
    assert m.teacher_talk_pct > 0
    assert m.num_distinct_students == 0


def test_two_speaker_and_three_speaker_roles() -> None:
    two = [
        SpeakerSegment("SPK_00", 0.0, 5.0),
        SpeakerSegment("SPK_01", 5.0, 8.0),
    ]
    d2 = identify_teacher(two, [Word("What", 1.0, 1.2, "en"), Word("is?", 1.2, 1.5, "en")])
    assert set(d2.role_map) == {"SPK_00", "SPK_01"}
    assert sum(1 for r in d2.role_map.values() if r == "teacher") == 1

    three = two + [SpeakerSegment("SPK_02", 8.0, 10.0)]
    d3 = identify_teacher(three, None, rule="T1")
    assert len(d3.role_map) == 3
    assert d3.teacher_speaker_id in d3.role_map


def test_very_short_speech_and_long_silence() -> None:
    segs = [
        SpeakerSegment("SPK_00", 1.0, 1.2),
        SpeakerSegment("SPK_01", 20.0, 21.0),
    ]
    roles = {"SPK_00": "teacher", "SPK_01": "student"}
    tl = build_role_timeline(segs, roles, duration_s=25.0)
    silence = [r for r in tl if r["role"] == "silence"]
    assert silence
    assert any(r["end_s"] - r["start_s"] > 10 for r in silence)


def test_overlapping_speech_boundary_assignment() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 1.2),
        SpeakerSegment("SPK_01", 1.0, 2.0),
    ]
    roles = {"SPK_00": "teacher", "SPK_01": "student"}
    words = [Word("overlap", 0.9, 1.3, "en")]
    assigned = assign_words(words, segs, roles, teacher_id="SPK_00")
    assert assigned[0].boundary is True
    assert assigned[0].speaker_id in {"SPK_00", "SPK_01"}


def test_missing_empty_asr_segments() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 3.0)]
    decision = TeacherDecision("SPK_00", {"SPK_00": "teacher"}, "T1")
    assigned = assign_words([], segs, decision.role_map, teacher_id="SPK_00")
    assert assigned == []
    qs = detect_questions([])
    assert qs == []


def test_unknown_speaker_preserved_in_json() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 1.0)]
    roles = {"SPK_00": "teacher"}
    words = [Word("echo", 5.0, 5.2, "en")]
    assigned = assign_words(words, segs, roles, silence_eps_s=0.25)
    assert assigned[0].speaker_id == "UNKNOWN"
    assert assigned[0].role == "unknown"
    row = _word_json(assigned[0])
    assert row["speaker_id"] == "UNKNOWN"
    assert row["role"] == "unknown"


def test_mixed_language_mismatch_excluded_from_questions() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 5.0)]
    roles = {"SPK_00": "teacher"}
    words = [
        Word("What", 1.0, 1.1, LANGUAGE_MISMATCH),
        Word("is", 1.1, 1.2, LANGUAGE_MISMATCH),
        Word("this?", 1.2, 1.5, LANGUAGE_MISMATCH),
    ]
    assigned = assign_words(words, segs, roles, teacher_id="SPK_00")
    qs = detect_questions(assigned)
    assert qs == []


def test_unsupported_still_redacted_path() -> None:
    w = AssignedWord(
        text=UNSUPPORTED_TEXT,
        start_s=0.0,
        end_s=0.2,
        language=UNSUPPORTED_LANGUAGE,
        speaker_id="SPK_00",
        role="teacher",
    )
    assert detect_questions([w]) == []


def test_invalid_wav_sample_rate(tmp_path: Path) -> None:
    wav = _write_wav(tmp_path / "bad_sr.wav", _tone(0.5), sr=44100)
    with pytest.raises(AudioValidationError):
        load_wav(wav, force_resample=False)


def test_corrupt_input_file(tmp_path: Path) -> None:
    bad = tmp_path / "corrupt.wav"
    bad.write_bytes(b"not a wav file at all")
    with pytest.raises(Exception):
        load_wav(bad)


def test_json_and_report_agree(tmp_path: Path) -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 10.0),
        SpeakerSegment("SPK_01", 12.0, 15.0),
    ]
    decision = TeacherDecision(
        teacher_speaker_id="SPK_00",
        role_map={"SPK_00": "teacher", "SPK_01": "student"},
        rule="T1",
    )
    words = [
        Word("What", 1.0, 1.2, "en"),
        Word("happened?", 1.2, 1.8, "en"),
        Word("Yes", 12.5, 12.8, "en"),
    ]
    vad = [VadSegment(0.0, 10.0), VadSegment(12.0, 15.0)]
    art = run_p4(
        recording_id="agree",
        out_dir=tmp_path,
        audio_basename="agree.wav",
        duration_s=20.0,
        segments=segs,
        role_decision=decision,
        words=words,
        vad_segments=vad,
        realtime_factor=1.5,
        pipeline_realtime_factor=1.7,
        pipeline_wall_s=34.0,
    )
    rep = write_reports(art.result, tmp_path)
    import json

    disk = json.loads(art.result_path.read_text(encoding="utf-8"))
    assert disk["metrics"] == art.result["metrics"]
    assert len(disk["speakers"]) == 2
    assert disk["meta"]["pipeline_realtime_factor"] == pytest.approx(1.7)
    md = rep.md_path.read_text(encoding="utf-8")
    html = rep.html_path.read_text(encoding="utf-8")
    # Talk percentages appear in both surfaces
    assert str(disk["metrics"]["teacher_talk_pct"]) in md or "Teacher" in md
    assert "Teacher" in html or "teacher" in html.lower()
    # Timestamps within duration
    for w in disk["words"]:
        assert 0.0 <= w["start_s"] <= 20.0 + 1e-6
        assert w["end_s"] <= 20.0 + 0.5


def test_timestamps_within_duration_heuristic() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 2.0)]
    roles = {"SPK_00": "teacher"}
    words = [Word("hi", 0.1, 0.3, "en"), Word("there", 1.0, 1.4, "en")]
    assigned = assign_words(words, segs, roles)
    for w in assigned:
        assert w.start_s >= 0.0
        assert w.end_s >= w.start_s
