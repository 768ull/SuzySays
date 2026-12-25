#!/usr/bin/env python3
"""Build synchronized normal and disobedience Suzy Says TV compilations."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from io import BytesIO

from PIL import Image

FPS = 25
WIDTH, HEIGHT = 1280, 960

# These groups mirror the TV narration events in Map_Code / Suzy_Progressions.
# The original Map_Code opening starts with TVScreen animation "Insert" and
# the dvd_insert sound before the ss_title / Opening narration.
DVD_INTRO = [
    ("dvd_insert", ["Insert"]),
]

# The successful command branches (green, blue and play-for-real) form the
# normal compilation; the explicit command_fail / oops_yellow branch forms
# the disobedience compilation.
INTRO = [
    ("ss_title", ["Opening"]),
    ("ss_sunflower_backtothemat", ["Static", "Insert", "StartGlitch", "SuzySaysss"]),
    ("ss_hi_1", ["Hi_1"]),
    ("ss_hi_2", ["Hi_2", "Hi_3", "Hi_4", "Hi_5", "Hi_6"]),
    ("ss_tutorial", ["HowTo1", "HowTo2", "HowTo3", "HowTo4", "HowTo5", "HowTo6"]),
    ("ss_jumponred", ["Command", "Wait", "Play1", "Play2"]),
]
NORMAL_BRANCH = [
    ("ss_jumpongreen", ["Win", "Play1", "Play2"]),
    ("ss_jumponblue", ["Win", "Play1", "Play2"]),
    ("ss_playforreal", ["Win", "Play1", "Play2"]),
]
DISOBEDIENCE_BRANCH = [
    ("ss_oops_yellow", ["Fail", "Oops1", "Oops2", "Crashout", "Error"]),
]
STORY = [
    ("ss_sunflower_goon", ["Wow", "GlitchA"]),
    ("ss_wow_sogood", ["Wow"]),
    ("ss_rubberduck", ["Visitor1", "Visitor2"]),
    ("ss_darkoutthere", ["GlitchB", "GlitchC"]),
    ("ss_drawingonthefridge", ["Look1", "Look2"]),
    ("ss_specialfriend", ["None"]),
    ("ss_visitor", ["Visitor1", "Visitor2", "Visitor3"]),
    ("ss_comebacktome", ["Visitor3"]),
    ("ss_ourfun", ["Look1", "Look2"]),
    ("ss_hide", ["HS1"]),
    ("ss_hideandseek", ["Bedroom", "HS1", "HS2", "HS3"]),
    ("ss_4candles", ["Candles1", "Candles2"]),
    ("ss_symbols", ["Symbols"]),
    ("ss_stop", ["SSStop", "Blank"]),
]


def run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{result.stderr[-6000:]}")


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
         "-show_entries", "format=duration", "-of", "json", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if result.returncode:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    duration = float(data.get("format", {}).get("duration") or 0)
    return {"duration": duration, "has_audio": any(s.get("codec_type") == "audio" for s in streams)}


def load_tv_object(apk_zip: zipfile.ZipFile) -> list:
    raw = json.loads(apk_zip.read("assets/www/data.json").decode("utf-8"))
    project = raw["project"]
    obj = next(
        item for item in project[3]
        if isinstance(item, list) and item and item[0] == "TVScreen"
    )
    if len(obj) <= 7 or not obj[7]:
        raise RuntimeError("TVScreen has no animation catalog.")
    return obj


def extract_audio(apk_zip: zipfile.ZipFile, audio_dir: Path) -> dict[str, Path]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for name in apk_zip.namelist():
        lower = name.casefold()
        if not (lower.startswith("assets/www/media/ss_") or Path(name).stem.casefold() == "dvd_insert") or not lower.endswith(".webm"):
            continue
        stem = Path(name).stem
        target = audio_dir / Path(name).name
        target.write_bytes(apk_zip.read(name))
        media = probe(target)
        if media["has_audio"] and media["duration"] > 0:
            result[stem] = target
    return result


def crop_frame(apk_zip: zipfile.ZipFile, meta: list, atlas_cache: dict, cache_dir: Path) -> Path:
    image_name = str(meta[0]).replace("\\", "/")
    archive_path = "assets/www/" + image_name.lstrip("/")
    if archive_path not in atlas_cache:
        atlas_cache[archive_path] = Image.open(BytesIO(apk_zip.read(archive_path))).convert("RGBA")
    atlas = atlas_cache[archive_path]
    x, y, w, h = map(int, meta[2:6])
    rotated = bool(meta[6]) if len(meta) > 6 else False
    if rotated:
        rect = (x, y, x + h, y + w)
        if rect[2] > atlas.width or rect[3] > atlas.height:
            raise ValueError(f"Rotated sprite frame exceeds atlas: {archive_path} {rect}")
        image = atlas.crop(rect).rotate(90, expand=True)
    else:
        rect = (x, y, x + w, y + h)
        if rect[2] > atlas.width or rect[3] > atlas.height:
            raise ValueError(f"Sprite frame exceeds atlas: {archive_path} {rect}")
        image = atlas.crop(rect)
    if image.size != (w, h):
        raise ValueError(f"Unexpected sprite dimensions: got {image.size}, expected {(w, h)}")
    bg = Image.new("RGBA", image.size, (0, 0, 0, 255))
    bg.alpha_composite(image)
    target = cache_dir / f"frame_{len(list(cache_dir.glob('frame_*.png'))):06d}.png"
    bg.convert("RGB").save(target, optimize=True)
    return target


def weighted_frames(animation: list, fps: int = FPS) -> list[int]:
    frames = animation[7]
    speed = float(animation[1] or 0)
    effective_fps = speed if speed > 0 else fps
    result = []
    for i, frame in enumerate(frames):
        # Construct stores a per-frame duration multiplier at frame[7].
        multiplier = 1.0
        if len(frame) > 7 and isinstance(frame[7], (int, float)) and frame[7] > 0:
            multiplier = float(frame[7])
        count = max(1, round(fps * multiplier / effective_fps))
        result.extend([i] * count)
    return result


def animation_frames(animation: list, count: int) -> list[int]:
    """Honor Construct's repeat-to frame and per-frame duration metadata."""
    frame_count = len(animation[7])
    if not frame_count:
        raise RuntimeError(f"Animation {animation[0]} has no frames.")
    full = weighted_frames(animation)
    if not bool(animation[2]):
        sequence = full
        if len(sequence) >= count:
            return sequence[:count]
        return sequence + [sequence[-1]] * (count - len(sequence))

    repeat_to = max(0, min(int(animation[4] or 0), frame_count))
    prefix = weighted_frames(animation[:7] + [animation[7][:repeat_to]]) if repeat_to else []
    tail = weighted_frames(animation[:7] + [animation[7][repeat_to:]]) if repeat_to < frame_count else []
    if not tail:
        tail = full
        prefix = []
    sequence = list(prefix)
    if len(sequence) >= count:
        return sequence[:count]
    needed = count - len(sequence)
    copies = (needed + len(tail) - 1) // len(tail)
    sequence.extend((tail * copies)[:needed])
    return sequence


def prepare_animation_images(apk_zip: zipfile.ZipFile, animations: dict, names: set[str],
                             cache_dir: Path) -> dict[str, list[Path]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    atlas_cache = {}
    image_map = {}
    for name in sorted(names):
        if name not in animations:
            raise RuntimeError(f"Required TVScreen animation is missing: {name}")
        image_map[name] = [
            crop_frame(apk_zip, meta, atlas_cache, cache_dir)
            for meta in animations[name][7]
        ]
    return image_map


def build_chapter(audio_path: Path, animation_names: list[str], animations: dict,
                  image_map: dict[str, list[Path]], output: Path, work: Path) -> dict:
    audio_info = probe(audio_path)
    duration = audio_info["duration"]
    total_frames = max(1, round(duration * FPS))
    frame_dir = work / f"frames_{output.stem}"
    frame_dir.mkdir(parents=True, exist_ok=True)

    # Allocate the spoken chapter across its animations in proportion to
    # their authored playback lengths. Long sequences such as Opening are
    # not shortened because several transition animations share the line.
    weights = []
    for name in animation_names:
        anim = animations[name]
        speed = float(anim[1] or FPS)
        frame_units = sum(
            float(frame[7]) if len(frame) > 7 and isinstance(frame[7], (int, float)) and frame[7] > 0 else 1.0
            for frame in anim[7]
        )
        weights.append(max(0.25, frame_units / max(speed, 1.0)))
    weight_total = sum(weights)
    frame_targets = [int(total_frames * weight / weight_total) for weight in weights]
    remainder = total_frames - sum(frame_targets)
    for i in range(remainder):
        frame_targets[i % len(frame_targets)] += 1

    written = 0
    for name, frame_target in zip(animation_names, frame_targets):
        indices = animation_frames(animations[name], frame_target)
        sources = image_map[name]
        for index in indices:
            target = frame_dir / f"frame_{written:06d}.png"
            shutil.copyfile(sources[index], target)
            written += 1

    silent_video = work / f"{output.stem}_video.mp4"
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(FPS), "-i", str(frame_dir / "frame_%06d.png"),
        "-frames:v", str(written),
        "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos,setsar=1,format=yuv420p",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-r", str(FPS), "-video_track_timescale", str(FPS * 1000),
        str(silent_video),
    ])
    output.parent.mkdir(parents=True, exist_ok=True)
    # Rebase audio timestamps, resample packet timing, and pad only the tail
    # if the source WebM has a tiny timestamp gap. This keeps narration aligned
    # to the matching TV scene without accumulating drift between chapters.
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(silent_video), "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-af", "aresample=async=1:first_pts=0,apad",
        "-t", f"{duration:.6f}",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
        "-movflags", "+faststart", str(output),
    ])
    shutil.rmtree(frame_dir)
    silent_video.unlink(missing_ok=True)
    return {
        "audio": audio_path.name,
        "duration_seconds": round(duration, 3),
        "animation_sequence": animation_names,
        "video_frames": written,
        "output_segment": output.name,
    }


def build_version(label: str, chapters: list[tuple[str, list[str]]], audio: dict,
                  animations: dict, image_map: dict, out_dir: Path, work: Path) -> dict:
    segment_dir = work / f"segments_{label}"
    segment_dir.mkdir(parents=True, exist_ok=True)
    concat_entries = []
    manifest = []
    timeline = 0.0

    for index, (stem, animation_names) in enumerate(chapters, start=1):
        if stem not in audio:
            raise RuntimeError(f"Original narration audio is missing from the APK: {stem}.webm")
        segment = segment_dir / f"chapter_{index:03d}.mp4"
        item = build_chapter(audio[stem], animation_names, animations,
                             image_map, segment, work)
        item.update({
            "sequence": index,
            "start_seconds": round(timeline, 3),
            "end_seconds": round(timeline + item["duration_seconds"], 3),
        })
        timeline += item["duration_seconds"]
        manifest.append(item)
        concat_entries.append(f"file '{segment.resolve().as_posix()}'\n")

    concat_file = work / f"concat_{label}.txt"
    concat_file.write_text("".join(concat_entries), encoding="utf-8")
    output = out_dir / f"SuzySays-TV-{label}.mp4"
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy", "-movflags", "+faststart", str(output),
    ])
    summary = {
        "version": label,
        "duration_seconds": round(probe(output)["duration"], 3),
        "output_size_bytes": output.stat().st_size,
        "resolution": f"{WIDTH}x{HEIGHT}",
        "fps": FPS,
        "audio": "Original Suzy Says WebM voice clips, transcoded to AAC and aligned at each chapter start.",
        "frame_timing": "Uses Construct per-frame duration multipliers and animation repeat-to positions.",
        "chapters": manifest,
        "output_file": output.name,
    }
    (out_dir / f"SuzySays-TV-{label}-manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not args.apk.is_file():
        raise FileNotFoundError(args.apk)
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise RuntimeError(f"Required executable not found: {executable}")

    args.out.mkdir(parents=True, exist_ok=True)
    work = args.out / "work_synced"
    work.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(args.apk) as apk_zip:
        tv_object = load_tv_object(apk_zip)
        catalog = tv_object[7]
        animations = {item[0]: item for item in catalog}
        audio = extract_audio(apk_zip, work / "audio")
        required = DVD_INTRO + INTRO + NORMAL_BRANCH + DISOBEDIENCE_BRANCH + STORY
        required_names = {name for _, names in required for name in names}
        image_map = prepare_animation_images(
            apk_zip, animations, required_names, work / "animation_frames"
        )

    normal = build_version(
        "Normal", DVD_INTRO + INTRO + NORMAL_BRANCH + STORY,
        audio, animations, image_map, args.out, work
    )
    disobedience = build_version(
        "Desobediencia", DVD_INTRO + INTRO + DISOBEDIENCE_BRANCH + STORY,
        audio, animations, image_map, args.out, work
    )
    (args.out / "video_build_summary.json").write_text(
        json.dumps({"normal": normal, "desobediencia": disobedience},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "normal": normal["output_file"],
        "normal_duration": normal["duration_seconds"],
        "desobediencia": disobedience["output_file"],
        "desobediencia_duration": disobedience["duration_seconds"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
