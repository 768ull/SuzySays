#!/usr/bin/env python3
"""Build a long MP4 from the television-scene media packaged in SuzySays base.apk.

Video clips are kept at their original duration. If the APK contains only still
scene frames, the script makes a slow slideshow so every matching scene asset
is represented. Asset order follows embedded numeric sequence names first and
natural path order otherwise; the manifest records every selected source.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
TV_HINTS = (
    "tv", "television", "television", "screen", "scene", "cutscene",
    "episode", "suzy", "show", "program", "tape", "recording",
    "cartoon", "broadcast", "channel", "frame",
)
IGNORE_HINTS = (
    "launcher", "icon", "button", "logo", "banner", "font", "splash",
    "thumbnail", "preview", "cursor", "achievement", "avatar",
)


def natural_key(value: str):
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", value)]


def run(command: list[str]) -> None:
    completed = subprocess.run(command, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    if completed.returncode:
        tail = completed.stderr[-5000:]
        raise RuntimeError(f"Command failed ({completed.returncode}): "
                           f"{' '.join(command)}\n{tail}")


def extract_media(apk: Path, staging: Path):
    found = []
    inventory = []
    staging.mkdir(parents=True, exist_ok=True)

    def collect_zip(zf: zipfile.ZipFile, origin: str, depth: int = 0):
        for info in zf.infolist():
            if info.is_dir():
                continue
            ext = Path(info.filename).suffix.casefold()
            if ext not in VIDEO_EXTS | IMAGE_EXTS:
                if ext == ".zip" and depth < 2 and info.file_size < 700_000_000:
                    try:
                        raw = zf.read(info)
                        nested_path = staging / f"nested_{len(inventory):04d}.zip"
                        nested_path.write_bytes(raw)
                        with zipfile.ZipFile(nested_path) as nested:
                            collect_zip(nested, f"{origin}!{info.filename}", depth + 1)
                    except (zipfile.BadZipFile, RuntimeError):
                        pass
                continue

            inventory.append({
                "origin": origin,
                "path": info.filename,
                "size": info.file_size,
                "extension": ext,
            })
            if ext not in VIDEO_EXTS and ext not in IMAGE_EXTS:
                continue
            target = staging / f"{len(found):05d}_{Path(info.filename).name}"
            target.write_bytes(zf.read(info))
            found.append({
                "origin": origin,
                "path": info.filename,
                "extension": ext,
                "local_path": str(target),
                "size": info.file_size,
            })

    with zipfile.ZipFile(apk) as apk_zip:
        collect_zip(apk_zip, "base.apk")

    # Some projects store media inside secondary ZIP files in the APK.
    for nested_path in sorted(staging.glob("nested_*.zip")):
        try:
            with zipfile.ZipFile(nested_path) as nested:
                collect_zip(nested, nested_path.name, 1)
        except zipfile.BadZipFile:
            continue

    return found, inventory


def select_scene_media(found):
    videos = [x for x in found if x["extension"] in VIDEO_EXTS]
    if videos:
        # Video assets are the strongest evidence of actual rendered scenes.
        chosen = videos
        media_mode = "original_video_clips"
    else:
        images = [x for x in found if x["extension"] in IMAGE_EXTS]
        grouped = defaultdict(list)
        for item in images:
            grouped[str(PurePosixPath(item["path"]).parent)].append(item)

        chosen = []
        for item in images:
            label = (item["origin"] + "/" + item["path"]).casefold()
            filename = Path(item["path"]).stem.casefold()
            has_tv_hint = any(hint in label for hint in TV_HINTS)
            has_ignore_hint = any(hint in filename for hint in IGNORE_HINTS)
            same_folder = grouped[str(PurePosixPath(item["path"]).parent)]
            numbered_folder = (
                len(same_folder) >= 3
                and bool(re.search(r"\d+", Path(item["path"]).stem))
            )
            if (has_tv_hint or numbered_folder) and not has_ignore_hint:
                chosen.append(item)
        media_mode = "still_frame_slideshow"

    chosen.sort(key=lambda x: natural_key(x["path"]))
    return chosen, media_mode


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if result.returncode:
        return 0.0
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def build_video(chosen, mode: str, output: Path, work: Path):
    segments = work / "segments"
    segments.mkdir(parents=True, exist_ok=True)
    manifest_items = []

    for index, item in enumerate(chosen, start=1):
        source = Path(item["local_path"])
        segment = segments / f"scene_{index:04d}.mp4"
        if mode == "original_video_clips":
            run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(source),
                "-map", "0:v:0", "-map", "0:a?",
                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
                       "pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black,"
                       "fps=30,setsar=1,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                "-movflags", "+faststart", str(segment),
            ])
            duration = probe_duration(source)
        else:
            hold_seconds = 5
            run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-loop", "1", "-framerate", "24", "-i", str(source),
                "-t", str(hold_seconds),
                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
                       "pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black,"
                       "setsar=1,format=yuv420p",
                "-r", "24", "-an", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "22",
                "-movflags", "+faststart", str(segment),
            ])
            duration = float(hold_seconds)

        manifest_items.append({
            "sequence": index,
            "source_archive": item["origin"],
            "source_path": item["path"],
            "source_size_bytes": item["size"],
            "duration_seconds": round(duration, 3),
            "segment": segment.name,
        })

    concat_file = work / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{(segments / f'scene_{i:04d}.mp4').as_posix()}'\n"
                for i in range(1, len(chosen) + 1)),
        encoding="utf-8",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy", "-movflags", "+faststart", str(output),
    ])
    return manifest_items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    if not args.apk.is_file():
        raise FileNotFoundError(f"APK not found: {args.apk}")
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise RuntimeError(f"Required tool is missing: {executable}")

    work = args.out / "work"
    staging = work / "extracted_media"
    work.mkdir(parents=True, exist_ok=True)
    found, inventory = extract_media(args.apk, staging)
    counts = Counter(x["extension"] for x in inventory)
    chosen, mode = select_scene_media(found)

    inventory_report = {
        "apk": args.apk.name,
        "apk_size_bytes": args.apk.stat().st_size,
        "media_counts_by_extension": dict(sorted(counts.items())),
        "all_media_assets": [
            {k: v for k, v in x.items() if k != "local_path"}
            for x in found
        ],
        "selected_scene_media_count": len(chosen),
        "selection_mode": mode if chosen else None,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "media_inventory.json").write_text(
        json.dumps(inventory_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not chosen:
        raise RuntimeError(
            "No extractable television-scene video or identifiable frame "
            "sequence was found in base.apk. media_inventory.json was written "
            "so the APK's media contents can be inspected; no fabricated MP4 "
            "was created."
        )

    output = args.out / "SuzySays-TV-Scenes.mp4"
    items = build_video(chosen, mode, output, work)
    total_duration = sum(x["duration_seconds"] for x in items)
    manifest = {
        "title": "Suzy Says — cenas da televisão",
        "source_apk": args.apk.name,
        "source_apk_size_bytes": args.apk.stat().st_size,
        "selection_mode": mode,
        "ordering": (
            "Natural order by asset path/embedded numbers. If the APK's "
            "sequence is not encoded in media filenames, this is a best-effort "
            "asset order, not a proven runtime playback order."
        ),
        "scene_count": len(items),
        "total_duration_seconds": round(total_duration, 3),
        "output_file": output.name,
        "scenes": items,
    }
    (args.out / "scene_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(output),
        "scene_count": len(items),
        "duration_seconds": round(total_duration, 3),
        "size_bytes": output.stat().st_size,
        "mode": mode,
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise
