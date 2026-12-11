#!/usr/bin/env python3
"""Assemble InteractIQ premium ~2:20 product film with ElevenLabs VO + music ducking."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DELIV = ROOT / "deliverables"
ASSETS = DELIV / "assets"
CURSOR_ASSETS = Path(r"C:\Users\gamin\.cursor\projects\d-aiready9-11\assets")
FFMPEG = r"C:\Users\gamin\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin\ffmpeg.exe"
FFPROBE = str(Path(FFMPEG).with_name("ffprobe.exe"))
WORK = ASSETS / "_premium_work"
CLIPS = ASSETS / "generated_clips"
OUT = DELIV / "InteractIQ_Premium_Product_Film.mp4"


def duration(path: Path) -> float:
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(path)],
        capture_output=True,
        text=True,
    )
    return float((r.stdout or "0").strip() or 0)


def font(size: int, bold: bool = False):
    p = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
    return ImageFont.truetype(p, size)


def card(path: Path, lines: list[str], accent: tuple[int, int, int] = (64, 180, 255)) -> Path:
    img = Image.new("RGB", (1920, 1080), (6, 8, 14))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1920, 4], fill=accent)
    y = 420 - 40 * (len(lines) - 1)
    for i, line in enumerate(lines):
        size = 64 if i == 0 else 34
        col = (245, 248, 252) if i == 0 else accent
        d.text((960, y), line, fill=col, font=font(size, bold=(i == 0)), anchor="mm")
        y += 70 if i == 0 else 50
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=95)
    return path


def run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        err = (p.stderr or b"").decode("utf-8", errors="replace")[-2000:]
        raise RuntimeError(f"ffmpeg failed:\n{err}")


def still_vid(img: Path, out: Path, seconds: float) -> Path:
    vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x06080e,format=yuv420p,fps=30"
    run(
        [
            FFMPEG,
            "-y",
            "-loop",
            "1",
            "-i",
            str(img),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t",
            f"{seconds:.3f}",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-shortest",
            "-vf",
            vf,
            str(out),
        ]
    )
    return out


def clip_vid(src: Path, out: Path, seconds: float) -> Path:
    run(
        [
            FFMPEG,
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(src),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t",
            f"{seconds:.3f}",
            "-vf",
            "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x06080e,fps=30,format=yuv420p",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-shortest",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            str(out),
        ]
    )
    return out


def concat(paths: list[Path], out: Path) -> Path:
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "list.txt"
        lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in paths), encoding="utf-8")
        run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


def concat_audio(paths: list[Path], out: Path) -> Path:
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "alist.txt"
        lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in paths), encoding="utf-8")
        run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    CLIPS.mkdir(parents=True, exist_ok=True)
    thumbs = ASSETS / "thumbnails"
    thumbs.mkdir(parents=True, exist_ok=True)

    # Copy cinematic sources
    for name in [
        "premium_s1_classroom_wide.mp4",
        "premium_s1_teacher.mp4",
        "premium_s1_students.mp4",
        "premium_s3_pipeline.mp4",
        "interactiq_opening.mp4",
        "interactiq_architecture_mood.mp4",
        "interactiq_closing.mp4",
        "interactiq_problem.mp4",
    ]:
        src = CURSOR_ASSETS / name
        if src.exists():
            shutil.copy2(src, CLIPS / name)
    for src in (DELIV / "video_assets" / "generated_clips").glob("*.mp4"):
        shutil.copy2(src, CLIPS / src.name)

    narr = sorted((ASSETS / "narration").glob("scene*.mp3"))
    if len(narr) < 7:
        raise SystemExit(f"expected 7 narration scenes, found {len(narr)}")
    durs = [duration(p) for p in narr]
    print("narration_durs", [round(x, 2) for x in durs], "total", round(sum(durs), 2))

    # Title cards
    card(thumbs / "hook.png", ["EVERY CLASSROOM", "HAS A STORY."])
    card(thumbs / "reveal.png", ["INTERACTIQ", "Offline Classroom Talk-Time Analytics"])
    card(thumbs / "pipeline.png", ["INTELLIGENCE PIPELINE", "Speech → Speakers → Insights"])
    card(thumbs / "results.png", ["PHASE 11 VALIDATION", "A · B · C  |  134 tests passed"])
    card(thumbs / "privacy.png", ["OFFLINE. CPU. LOCAL.", "No cloud speech APIs at analysis time"])
    card(thumbs / "end.png", ["INTERACTIQ", "Making Classroom Interaction Measurable.", "AI Ready School  ·  BEA-473"])
    card(thumbs / "metrics_a.png", ["RECORDING A", "DER-like 0.146   ·   Speakers 1/1", "Teacher talk error 62 s"])
    card(thumbs / "metrics_b.png", ["RECORDING B", "Student talk recovered 24.4 s", "DER-like 0.287   ·   Speakers 2"])
    card(thumbs / "metrics_c.png", ["RECORDING C", "Teacher talk error 35.8 s", "DER-like 0.300   ·   Speakers 2/2"])

    shots = ASSETS / "screenshots"
    code = list((shots / "source_code").glob("*.png")) if (shots / "source_code").exists() else []
    if not code:
        code = list((DELIV / "screenshots" / "source_code").glob("*.png"))
    outs = list((shots / "outputs").glob("*.png")) if (shots / "outputs").exists() else list((DELIV / "screenshots" / "outputs").glob("*.png"))
    terms = list((shots / "terminal").glob("*.png")) if (shots / "terminal").exists() else list((DELIV / "screenshots" / "terminal").glob("*.png"))
    diags = list((DELIV / "diagrams").glob("*.png"))

    def pick(paths: list[Path], i: int) -> Path | None:
        return paths[i % len(paths)] if paths else None

    segs: list[Path] = []

    def add_clip(src_name: str, sec: float, tag: str) -> None:
        src = CLIPS / src_name
        if not src.exists():
            # fallback to any cinematic
            cands = list(CLIPS.glob("*.mp4"))
            src = cands[0] if cands else None
        if src and src.exists():
            segs.append(clip_vid(src, WORK / f"{tag}.mp4", sec))
        else:
            segs.append(still_vid(thumbs / "reveal.png", WORK / f"{tag}.mp4", sec))

    def add_still(img: Path | None, sec: float, tag: str, fallback: Path) -> None:
        segs.append(still_vid(img if img and img.exists() else fallback, WORK / f"{tag}.mp4", sec))

    # Scene 1 ~12.56
    t = durs[0]
    add_clip("premium_s1_classroom_wide.mp4", t * 0.45, "s1a")
    add_clip("premium_s1_teacher.mp4", t * 0.25, "s1b")
    add_clip("premium_s1_students.mp4", t * 0.20, "s1c")
    add_still(thumbs / "hook.png", t * 0.10, "s1d", thumbs / "hook.png")

    # Scene 2 ~12.56
    t = durs[1]
    add_clip("interactiq_problem.mp4", t * 0.35, "s2a")
    add_clip("interactiq_architecture_mood.mp4", t * 0.30, "s2b")
    add_still(thumbs / "reveal.png", t * 0.35, "s2c", thumbs / "reveal.png")

    # Scene 3 ~24.48
    t = durs[2]
    add_clip("premium_s3_pipeline.mp4", t * 0.35, "s3a")
    add_still(pick(diags, 0), t * 0.20, "s3b", thumbs / "pipeline.png")
    add_still(pick(diags, 1), t * 0.15, "s3c", thumbs / "pipeline.png")
    add_still(pick(diags, 2), t * 0.15, "s3d", thumbs / "pipeline.png")
    add_still(thumbs / "pipeline.png", t * 0.15, "s3e", thumbs / "pipeline.png")

    # Scene 4 ~15.44
    t = durs[3]
    n = max(1, min(5, len(code) or 1))
    each = t / (n + 1)
    for i in range(n):
        add_still(pick(code, i), each, f"s4c{i}", thumbs / "pipeline.png")
    add_still(pick(terms, 0), each, "s4t", thumbs / "pipeline.png")

    # Scene 5 ~19.12
    t = durs[4]
    add_still(pick(terms, 0), t * 0.20, "s5a", thumbs / "reveal.png")
    for i in range(min(3, max(1, len(outs)))):
        add_still(pick(outs, i), t * 0.20, f"s5o{i}", thumbs / "reveal.png")
    add_still(pick(outs, 3) if len(outs) > 3 else pick(outs, 0), t * 0.20, "s5r", thumbs / "reveal.png")

    # Scene 6 ~16.16
    t = durs[5]
    add_still(thumbs / "metrics_a.png", t / 4, "s6a", thumbs / "results.png")
    add_still(thumbs / "metrics_b.png", t / 4, "s6b", thumbs / "results.png")
    add_still(thumbs / "metrics_c.png", t / 4, "s6c", thumbs / "results.png")
    add_still(pick(terms, 2) if len(terms) > 2 else thumbs / "results.png", t / 4, "s6d", thumbs / "results.png")

    # Scene 7 ~18.08
    t = durs[6]
    laptop = CLIPS / "higgsfield_laptop_reveal.mp4"
    if laptop.exists():
        add_clip("higgsfield_laptop_reveal.mp4", t * 0.40, "s7a")
    else:
        add_clip("interactiq_closing.mp4", t * 0.40, "s7a")
    add_still(thumbs / "privacy.png", t * 0.25, "s7b", thumbs / "privacy.png")
    add_still(thumbs / "end.png", t * 0.35, "s7c", thumbs / "end.png")

    picture = WORK / "picture.mp4"
    concat(segs, picture)

    vo = WORK / "vo_full.mp3"
    concat_audio(narr, vo)

    # Mix: VO front, music ducked, impact at start
    bed = ASSETS / "music" / "bed_scifi_pulse.mp3"
    impact = ASSETS / "music" / "impact_riser.mp3"
    mixed = WORK / "mixed_audio.m4a"
    # Build filter: impact + bed looped/trimmed to picture length, sidechain-ish duck via volume
    pic_dur = duration(picture)
    fc = (
        f"[1:a]volume=1.15,aformat=sample_rates=48000:channel_layouts=stereo[vo];"
        f"[2:a]volume=0.18,afade=t=in:st=0:d=1.5,afade=t=out:st={max(0, pic_dur-3):.2f}:d=3,aloop=loop=-1:size=2e+09,atrim=0:{pic_dur:.2f},aformat=sample_rates=48000:channel_layouts=stereo[bed];"
    )
    inputs = [FFMPEG, "-y", "-i", str(picture), "-i", str(vo)]
    if bed.exists():
        inputs += ["-i", str(bed)]
    else:
        # silent bed
        inputs += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]
    if impact.exists():
        inputs += ["-i", str(impact)]
        fc += (
            f"[3:a]volume=0.55,atrim=0:4,afade=t=out:st=2.5:d=1.5,aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={pic_dur:.2f}[imp];"
            f"[bed][imp]amix=inputs=2:duration=first:dropout_transition=0[bg];"
            f"[bg][vo]amix=inputs=2:duration=first:dropout_transition=2:weights=0.35 1.0[aout]"
        )
        maps = ["-map", "0:v", "-map", "[aout]"]
    else:
        fc += f"[bed][vo]amix=inputs=2:duration=first:dropout_transition=2:weights=0.35 1.0[aout]"
        maps = ["-map", "0:v", "-map", "[aout]"]

    run(
        inputs
        + [
            "-filter_complex",
            fc,
            *maps,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(OUT),
        ]
    )

    # Captions
    srt = ASSETS / "captions" / "premium_film.srt"
    srt.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "Every classroom is filled with conversations.",
        "Introducing InteractIQ — offline classroom intelligence.",
        "Speech detection. Timestamps. Speaker embeddings. Analytics.",
        "Built in Python as a carefully engineered offline pipeline.",
        "Structured insights — more than a transcript.",
        "Phase 11: improved student speech recovery across evaluations.",
        "Offline. CPU-based. Making classroom interaction measurable.",
    ]
    t0 = 0.0
    blocks = []
    for i, (line, d) in enumerate(zip(lines, durs), start=1):
        t1 = t0 + d
        def ts(x: float) -> str:
            h = int(x // 3600)
            m = int((x % 3600) // 60)
            s = int(x % 60)
            ms = int((x - int(x)) * 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

        blocks.append(f"{i}\n{ts(t0)} --> {ts(t1)}\n{line}\n")
        t0 = t1
    srt.write_text("\n".join(blocks), encoding="utf-8")

    # Storyboard / prompts meta
    (ASSETS / "storyboard_premium.md").write_text(
        "# InteractIQ Premium Film Storyboard\n\nDuration target 2:00–2:30.\nVoice: Emma (ElevenLabs professional commercial).\nMusic: Epidemic Sound sci-fi pulse bed + cinematic impact.\nClips: Grok Imagine + Higgsfield Seedance laptop reveal.\n",
        encoding="utf-8",
    )
    (ASSETS / "higgsfield_prompts.json").write_text(
        json.dumps(
            {
                "laptop_reveal": "Premium technology commercial: matte black laptop on obsidian desk...",
                "note": "Text overlays burned in edit, not generated into footage.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print("OUT", OUT, "DURATION", round(duration(OUT), 2), "SEGS", len(segs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
