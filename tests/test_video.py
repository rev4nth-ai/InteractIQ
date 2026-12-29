"""Video: true times, people in view, and possible hand raises. Synthetic input only."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from classroom_analytics.api import sessions, worker
from classroom_analytics.pipeline import hand_raise, video_frames, video_intel

needs_ffmpeg = pytest.mark.skipif(not video_frames.available(), reason="needs FFmpeg")


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _person(*, wrist: tuple[float, float], elbow: tuple[float, float], face: bool = True, x: float = 100.0) -> np.ndarray:
    """A seated person: eyes at 45, shoulders at 80, elbows at 110 by default."""
    points = np.zeros((17, 3), dtype=float)
    points[:5] = [[x, 50, 0.9 * face], [x - 5, 45, 0.9 * face], [x + 5, 45, 0.9 * face], [x - 10, 48, 0.9], [x + 10, 48, 0.9]]
    points[5:11] = [[x - 20, 80, 0.9], [x + 20, 80, 0.9], [x - 25, 110, 0.9], [x + elbow[0], elbow[1], 0.9], [x - 25, 135, 0.9], [x + wrist[0], wrist[1], 0.9]]
    return points


@pytest.mark.parametrize(
    ("wrist", "elbow", "raised"),
    [
        ((30, 5), (32, 55), True),  # straight up
        ((25, 40), (35, 72), True),  # bent, hand beside the head
        ((8, 58), (30, 105), False),  # chin on hand
        ((28, 135), (25, 110), False),  # arm down
        ((60, 38), (45, 45), False),  # reaching sideways at eye height, forearm not up
    ],
)
def test_a_hand_is_raised_only_above_the_eyes(wrist, elbow, raised: bool) -> None:
    assert (hand_raise.raised_side(_person(wrist=wrist, elbow=elbow)) == "right") is raised


def test_a_hidden_face_needs_a_higher_hand() -> None:
    assert hand_raise.raised_side(_person(wrist=(30, 5), elbow=(32, 55), face=False)) == "right"
    assert hand_raise.raised_side(_person(wrist=(25, 62), elbow=(35, 85), face=False)) is None


UP, DOWN = _person(wrist=(30, 5), elbow=(32, 55)), _person(wrist=(28, 135), elbow=(25, 110))


def _seen(*people: tuple[float, np.ndarray]) -> list[dict]:
    return [{"box": [x, 0, x + 80, 200], "score": 0.9, "points": points} for x, points in people]


def test_one_long_raise_is_one_event_and_a_flicker_is_none() -> None:
    counter = hand_raise.HandRaiseCounter(step_s=1.0)
    for t in range(20):
        first = UP if 3 <= t <= 8 and t != 5 else DOWN  # one missed detection in the middle
        second = _person(wrist=(25, 40), elbow=(35, 72), x=400) if t == 12 else _person(wrist=(28, 135), elbow=(25, 110), x=400)  # touches the head once
        counter.add(float(t), _seen((0, first), (300, second)))
    found = counter.finish()
    assert [(e["start_s"], e["end_s"]) for e in found["events"]] == [(3.0, 9.0)]
    assert [t["track_id"] for t in counter.long_tracks(10)] == ["P1", "P2"]


def test_one_arm_inside_several_boxes_is_one_raise() -> None:
    """Seen in a real class: with overlapping people, one arm was reported in three boxes."""
    counter = hand_raise.HandRaiseCounter(step_s=1.0)
    for t in range(8):
        boxes = [{"box": box, "score": score, "points": UP} for box, score in (([60, 0, 140, 200], 0.9), ([0, 0, 140, 210], 0.6), ([60, 0, 260, 200], 0.5))]
        counter.add(float(t), boxes[: 3 if t in {3, 4} else 1] if 2 <= t <= 5 else [])
    assert [(e["start_s"], e["end_s"]) for e in counter.finish()["events"]] == [(2.0, 6.0)]


def test_a_brief_raise_counts_only_with_a_stretched_arm() -> None:
    low = _person(wrist=(25, 40), elbow=(35, 72))  # beside the head, as when touching the hair
    for points, expected in ((UP, 1), (low, 0)):
        counter = hand_raise.HandRaiseCounter(step_s=1.0)
        for t in range(5):
            counter.add(float(t), _seen((0, points if t == 2 else DOWN)))
        assert counter.finish()["event_count"] == expected


def test_hands_up_together_are_counted_apart() -> None:
    counter = hand_raise.HandRaiseCounter(step_s=0.5)
    for i in range(12):
        up = 2 <= i <= 8
        people = [(x, _person(wrist=(30, 5) if up else (28, 135), elbow=(32, 55) if up else (25, 110), x=x + 100)) for x in (0, 200, 400)]
        counter.add(i * 0.5, _seen(*people))
    found = counter.finish()
    assert (found["event_count"], found["most_at_once"]) == (3, 3)


def test_raises_are_linked_to_teacher_questions() -> None:
    raises = {"events": [{"start_s": 12.0, "end_s": 14.0}, {"start_s": 40.0, "end_s": 42.0}]}
    questions = [{"id": "Q1", "asker_role": "teacher", "start_s": 8, "end_s": 10}, {"id": "Q2", "asker_role": "student", "start_s": 38, "end_s": 39}]
    video_intel._link_questions(raises, questions)
    assert ([e["question_id"] for e in raises["events"]], raises["near_a_question"]) == (["Q1", None], 1)


@needs_ffmpeg
def test_times_are_right_when_the_frame_rate_changes(tmp_path: Path) -> None:
    """Browsers record fewer frames when little happens. The flash is at 12 to 13 seconds."""
    path = tmp_path / "vfr.mkv"
    keep = "select='if(lt(t,10),not(mod(n,15)),1)'"
    _ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=20", "-vf", f"drawbox=color=white:t=fill:enable='between(t,12,13)',{keep}", "-fps_mode", "vfr", "-c:v", "libx264", str(path))
    bright = [t for t, frame in video_frames.sample(path, per_second=4) if frame.mean() > 128]
    assert (bright[0], bright[-1]) == (pytest.approx(12.0, abs=0.3), pytest.approx(13.0, abs=0.3))


@needs_ffmpeg
def test_a_late_sound_track_is_measured(tmp_path: Path) -> None:
    path = tmp_path / "late.mkv"
    _ffmpeg("-f", "lavfi", "-i", "color=gray:s=160x90:r=10:d=8", "-itsoffset", "2", "-f", "lavfi", "-i", "sine=d=6:r=16000", "-c:v", "libx264", "-c:a", "aac", str(path))
    assert video_frames.probe(path)["audio_delay_s"] == pytest.approx(2.0, abs=0.1)


@needs_ffmpeg
def test_visible_faces_are_a_typical_and_a_peak() -> None:
    summary = video_intel._visible_people([3, 4, 4, 9, 0], "faces")
    assert (summary["typical"], summary["most"]) == (4, 9)
    assert summary["note"].startswith("Faces") and "not attendance" in summary["note"]
    assert video_intel._visible_people([], "faces") is None


def test_movement_is_reported_without_claiming_attention(tmp_path: Path) -> None:
    path = tmp_path / "clip.mkv"  # still for a minute, then flickering
    _ffmpeg("-f", "lavfi", "-i", "color=gray:s=320x180:r=2:d=130", "-vf", "drawbox=color=white:t=fill:enable='gte(t,60)*lt(mod(t,2),1)'", "-c:v", "libx264", str(path))
    result = video_intel.analyze_video(path, enabled=True, audio_duration_s=130.0)
    minutes = [m["change_pct"] for m in result["movement"]["minutes"]]
    assert minutes[0] < 1 < 20 < minutes[1]
    assert "not a measure of attention" in result["movement"]["note"]
    assert result["synchronization"]["aligned"] is True
    if result["visible_people"]:
        assert result["visible_people"]["most"] == 0
    assert result["hand_raises"].get("event_count", 0) == 0


@needs_ffmpeg
def test_sound_only_and_damaged_files_are_explained(tmp_path: Path) -> None:
    sound, broken = tmp_path / "a.webm", tmp_path / "b.mp4"
    _ffmpeg("-f", "lavfi", "-i", "sine=d=2", "-c:a", "libopus", str(sound))
    broken.write_bytes(b"not a video" * 100)
    assert video_intel.analyze_video(sound, enabled=True)["status"] == "missing_video"
    assert video_intel.analyze_video(broken, enabled=True)["status"] == "unreadable"


@needs_ffmpeg
def test_video_runs_apart_from_the_website(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=gray:s=160x90:r=10:d=4", str(path))
    section = worker._run_video(path, {"meta": {"duration_s": 4.0}, "questions": []})
    assert (section["status"], section["sampled_frames"]) == ("completed", 4)


@pytest.mark.parametrize(("server", "chosen", "expected"), [("0", True, False), ("1", False, False), ("1", True, True)])
def test_video_needs_the_server_setting_and_the_teachers_choice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server: str, chosen: bool, expected: bool) -> None:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("INTERACTIQ_DATABASE_URL", "")
    monkeypatch.setenv("INTERACTIQ_ENABLE_VIDEO", server)
    monkeypatch.setattr(worker, "_run_video", lambda *_a: {"status": "completed"})
    session_id = sessions.create_session("S", analyse_video=chosen)["session_id"]
    footage = tmp_path / "recording.mp4"
    footage.write_bytes(b"x")
    section = worker._video_section(session_id, {}, footage)
    assert (section["status"] == "completed") is expected
    assert not footage.exists()  # the footage is discarded either way


@pytest.mark.skipif(not hand_raise.model_path().is_file() or not shutil.which("ffmpeg"), reason="needs the body-point model")
def test_the_installed_model_is_the_expected_file() -> None:
    assert hand_raise.install_model() == hand_raise.model_path()
    assert hand_raise.PoseModel()(np.zeros((120, 160, 3), dtype=np.uint8)) == []


def test_the_report_text_names_possible_raises(tmp_path: Path) -> None:
    from classroom_analytics.api.pdf_report import build_pdf
    from pypdf import PdfReader

    video = {"status": "completed", "visible_people": {"typical": 12, "most": 15, "note": "n"}, "hand_raises": {"status": "completed", "event_count": 4, "near_a_question": 3, "note": "n"}, "disclaimer": "d"}
    path = build_pdf(tmp_path / "r.pdf", {"session_id": "s"}, json.loads(json.dumps({"video_analytics": video})))
    text = " ".join(page.extract_text() for page in PdfReader(path).pages)
    assert "Possible hand raises: 4, of which 3" in " ".join(text.split())
