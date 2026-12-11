#!/usr/bin/env python3
"""Assemble InteractIQ showcase MP4 from cinematic clips + real screenshots."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DELIV = ROOT / "deliverables"
CLIPS = DELIV / "video_assets" / "generated_clips"
ASSETS = Path(r"C:\Users\gamin\.cursor\projects\d-aiready9-11\assets")
FFMPEG = r"C:\Users\gamin\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin\ffmpeg.exe"
FFPROBE = str(Path(FFMPEG).with_name("ffprobe.exe"))


def font(size: int, bold: bool = False):
    path = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
    return ImageFont.truetype(path, size)


def title_card(path: Path, title: str, subtitle: str = "", footer: str = "") -> Path:
    img = Image.new("RGB", (1920, 1080), (14, 18, 26))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1920, 6], fill=(64, 180, 220))
    d.text((960, 420), title, fill=(236, 242, 250), font=font(72, True), anchor="mm")
    if subtitle:
        d.text((960, 520), subtitle, fill=(64, 180, 220), font=font(32), anchor="mm")
    if footer:
        d.text((960, 920), footer, fill=(140, 155, 175), font=font(22), anchor="mm")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def still_to_mp4(img: Path, out: Path, seconds: float, fps: int = 30) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    # scale/pad to 1920x1080
    vf = (
        "scale=1920:1080:force_original_aspect_ratio=decrease,"
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0e121a,"
        "format=yuv420p"
    )
    cmd = [
        FFMPEG,
        "-y",
        "-loop",
        "1",
        "-i",
        str(img),
        "-f",
        "lavfi",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-t",
        str(seconds),
        "-c:v",
        "libx264",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-shortest",
        "-vf",
        vf,
        str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def normalize_clip(src: Path, out: Path, max_seconds: float | None = None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG,
        "-y",
        "-i",
        str(src),
    ]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd += [
        "-f",
        "lavfi",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-vf",
        "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0e121a,fps=30,format=yuv420p",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-shortest",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def concat(paths: list[Path], out: Path) -> Path:
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "list.txt"
        lines = []
        for p in paths:
            # ffmpeg concat needs forward slashes / escaped
            lines.append(f"file '{p.as_posix()}'")
        lst.write_text("\n".join(lines), encoding="utf-8")
        cmd = [
            FFMPEG,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(lst),
            "-c",
            "copy",
            str(out),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
    return out


def burn_subs(video: Path, srt: Path, out: Path) -> Path:
    # Escape Windows path for subtitles filter
    sub = str(srt).replace("\\", "/").replace(":", "\\:")
    cmd = [
        FFMPEG,
        "-y",
        "-i",
        str(video),
        "-vf",
        f"subtitles='{sub}':force_style='FontName=Arial,FontSize=20,PrimaryColour=&H00DCE4F0&,OutlineColour=&H00101820&,BorderStyle=3,Outline=1,Shadow=0'",
        "-c:a",
        "copy",
        str(out),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return out
    except subprocess.CalledProcessError:
        shutil.copy2(video, out)
        return out


def main() -> int:
    CLIPS.mkdir(parents=True, exist_ok=True)
    work = DELIV / "video_assets" / "_work"
    work.mkdir(parents=True, exist_ok=True)

    # Copy generated cinematic assets
    mapping = {
        "interactiq_opening.mp4": "01_opening.mp4",
        "interactiq_problem.mp4": "02_problem.mp4",
        "interactiq_architecture_mood.mp4": "03_arch_mood.mp4",
        "interactiq_closing.mp4": "09_closing_broll.mp4",
    }
    for src_name, dst_name in mapping.items():
        src = ASSETS / src_name
        if src.exists():
            shutil.copy2(src, CLIPS / dst_name)

    cards = DELIV / "video_assets" / "thumbnails"
    title_card(cards / "title.png", "INTERACTIQ", "Offline Classroom Talk-Time Analytics", "Making Classroom Interaction Measurable")
    title_card(cards / "results.png", "Phase 11 Evaluation", "Recordings A · B · C", "Verified against results/phase11")
    title_card(cards / "privacy.png", "134 Tests Passed", "CPU-only · Offline after cache", "Word-level timestamps preserved")
    title_card(cards / "end.png", "INTERACTIQ", "Making Classroom Interaction Measurable", "AI Ready School · BEA-473")

    segs: list[Path] = []

    def add_norm(src: Path, name: str, tmax: float | None = None) -> None:
        if not src.exists():
            return
        segs.append(normalize_clip(src, work / name, tmax))

    add_norm(CLIPS / "01_opening.mp4", "s01.mp4", 10)
    segs.append(still_to_mp4(cards / "title.png", work / "s01b.mp4", 6))
    add_norm(CLIPS / "02_problem.mp4", "s02.mp4", 8)
    # product / architecture
    for i, (img, dur) in enumerate(
        [
            (DELIV / "screenshots" / "terminal" / "01_cli_help.png", 7),
            (DELIV / "screenshots" / "terminal" / "02_cli_version.png", 4),
            (DELIV / "screenshots" / "architecture" / "01_package_tree.png", 6),
            (DELIV / "screenshots" / "architecture" / "04_input_audio.png", 5),
            (DELIV / "diagrams" / "system_architecture.png", 7),
            (DELIV / "diagrams" / "end_to_end_workflow.png", 8),
            (DELIV / "diagrams" / "diarization_pipeline.png", 7),
            (DELIV / "diagrams" / "asr_alignment_flow.png", 6),
            (DELIV / "diagrams" / "analytics_pipeline.png", 6),
            (DELIV / "diagrams" / "repository_map.png", 5),
        ],
        start=3,
    ):
        if img.exists():
            segs.append(still_to_mp4(img, work / f"s{i:02d}.mp4", dur))
    add_norm(CLIPS / "03_arch_mood.mp4", "s_mood.mp4", 8)
    # code — show all captured modules
    code_imgs = sorted((DELIV / "screenshots" / "source_code").glob("*.png"))
    for i, img in enumerate(code_imgs):
        segs.append(still_to_mp4(img, work / f"code_{i}.mp4", 5.5))
    # demo / results
    for img, dur, name in [
        (DELIV / "screenshots" / "outputs" / "18_result_yt_rec_a.png", 6, "ra"),
        (DELIV / "screenshots" / "outputs" / "18_result_yt_rec_b.png", 7, "rb"),
        (DELIV / "screenshots" / "outputs" / "18_result_yt_rec_c.png", 6, "rc"),
        (DELIV / "screenshots" / "outputs" / "19_report_md.png", 6, "rep"),
        (DELIV / "screenshots" / "outputs" / "20_eval_b.png", 6, "evb"),
        (DELIV / "screenshots" / "terminal" / "03_pytest_134.png", 7, "pytest"),
        (cards / "results.png", 7, "resc"),
        (cards / "privacy.png", 7, "priv"),
    ]:
        if img.exists():
            segs.append(still_to_mp4(img, work / f"{name}.mp4", dur))
    add_norm(CLIPS / "09_closing_broll.mp4", "s_close.mp4", 6)
    segs.append(still_to_mp4(cards / "end.png", work / "send.mp4", 8))

    # optional higgsfield clip
    for h in CLIPS.glob("*higgs*"):
        add_norm(h, "higgs.mp4", 5)
        break

    rough = work / "rough.mp4"
    concat(segs, rough)
    subtitled = work / "subtitled.mp4"
    burn_subs(rough, DELIV / "video_assets" / "captions.srt", subtitled)

    final = DELIV / "InteractIQ_Project_Showcase.mp4"
    narr = DELIV / "video_assets" / "narration.wav"
    if narr.exists():
        # Mix narration under picture; trim/pad to video length
        cmd = [
            FFMPEG,
            "-y",
            "-i",
            str(subtitled),
            "-i",
            str(narr),
            "-filter_complex",
            "[1:a]volume=1.0,apad[a];[0:a]volume=0.15[b];[a][b]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(final),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
        except subprocess.CalledProcessError:
            shutil.copy2(subtitled, final)
    else:
        shutil.copy2(subtitled, final)

    # duration probe
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(final)],
        capture_output=True,
        text=True,
    )
    print("FINAL", final)
    print("DURATION_S", (probe.stdout or "").strip())
    print("SEGMENTS", len(segs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
