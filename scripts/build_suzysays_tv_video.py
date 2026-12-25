#!/usr/bin/env python3
"""Create a long MP4 containing the Suzy Says television program scenes.

The APK is a ZIP container with HTML5 game assets. The builder distinguishes
actual video streams from audio-only .webm sound effects, selects TV-program
clips (not generic game SFX), and uses source-code references when available
to reconstruct the sequence. A JSON manifest documents each selected scene.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
CODE_EXTS = {".js", ".mjs", ".json", ".html", ".htm", ".xml", ".txt"}
TV_NAME_HINTS = ("ss_", "suzysays", "suzy_says", "tv_", "television", "episode")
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
        raise RuntimeError(
            f"Command failed ({completed.returncode}): {' '.join(command)}\n"
            f"{completed.stderr[-5000:]}"
        )


def probe_media(path: Path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height",
         "-show_entries", "format=duration",
         "-of", "json", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if result.returncode:
        return {"has_video": False, "has_audio": False, "duration": 0.0,
                "streams": []}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"has_video": False, "has_audio": False, "duration": 0.0,
                "streams": []}
    streams = data.get("streams", [])
    try:
        duration = float(data.get("format", {}).get("duration", 0.0))
    except (TypeError, ValueError):
        duration = 0.0
    types = {s.get("codec_type") for s in streams}
    return {
        "has_video": "video" in types,
        "has_audio": "audio" in types,
        "duration": duration,
        "streams": streams,
    }


def extract_media(apk: Path, staging: Path):
    found, inventory, code_sources = [], [], []
    staging.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(apk) as apk_zip:
        for info in apk_zip.infolist():
            if info.is_dir():
                continue
            ext = Path(info.filename).suffix.casefold()
            lower_path = info.filename.casefold()

            if (ext in CODE_EXTS and lower_path.startswith("assets/www/")
                    and info.file_size <= 40_000_000):
                try:
                    raw = apk_zip.read(info)
                    code_sources.append({
                        "path": info.filename,
                        "text": raw.decode("utf-8", errors="ignore"),
                    })
                except (KeyError, RuntimeError, OSError):
                    pass

            if ext not in VIDEO_EXTS | IMAGE_EXTS:
                continue

            inventory.append({
                "path": info.filename,
                "size": info.file_size,
                "extension": ext,
            })
            target = staging / f"{len(found):05d}_{Path(info.filename).name}"
            target.write_bytes(apk_zip.read(info))
            found.append({
                "path": info.filename,
                "extension": ext,
                "local_path": str(target),
                "size": info.file_size,
            })

    return found, inventory, code_sources


def code_order(items, code_sources):
    """Use the source file that references the most selected scene filenames."""
    best_source = None
    best_positions = {}
    best_coverage = 0

    for source in sorted(code_sources, key=lambda item: item["path"]):
        positions = {}
        text = source["text"].casefold()
        for item in items:
            basename = Path(item["path"]).name.casefold()
            position = text.find(basename)
            if position >= 0:
                positions[item["path"]] = position
        if len(positions) > best_coverage:
            best_source = source["path"]
            best_positions = positions
            best_coverage = len(positions)

    if best_coverage >= min(2, len(items)):
        ordered = sorted(
            items,
            key=lambda item: (
                0 if item["path"] in best_positions else 1,
                best_positions.get(item["path"], 0),
                natural_key(item["path"]),
            ),
        )
        return ordered, f"references in {best_source}", best_coverage

    ordered = sorted(items, key=lambda item: natural_key(item["path"]))
    return ordered, "natural filename/path order (no complete source list found)", best_coverage


def select_scene_media(found, code_sources):
    video_assets = []
    media_streams = []
    for item in found:
        if item["extension"] not in VIDEO_EXTS:
            continue
        info = probe_media(Path(item["local_path"]))
        media_streams.append({
            "path": item["path"],
            "has_video": info["has_video"],
            "has_audio": info["has_audio"],
            "duration_seconds": round(info["duration"], 3),
            "streams": info["streams"],
        })
        if info["has_video"]:
            item["duration_seconds"] = info["duration"]
            item["has_audio"] = info["has_audio"]
            video_assets.append(item)

    # The TV-show scene clips in this game use the ss_ / Suzy Says naming
    # family. TV background/glitch clips are intentionally not treated as
    # program episodes.
    chosen = [
        item for item in video_assets
        if any(hint in Path(item["path"]).name.casefold()
               for hint in TV_NAME_HINTS)
        and not any(hint in Path(item["path"]).name.casefold()
                    for hint in IGNORE_HINTS)
    ]

    ordered, ordering_source, code_coverage = code_order(chosen, code_sources)
    return ordered, media_streams, ordering_source, code_coverage


def probe_duration(path: Path) -> float:
    return probe_media(path)["duration"]


def build_video(chosen, output: Path, work: Path):
    segments = work / "segments"
    segments.mkdir(parents=True, exist_ok=True)
    manifest_items = []

    for index, item in enumerate(chosen, start=1):
        source = Path(item["local_path"])
        segment = segments / f"scene_{index:04d}.mp4"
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
        manifest_items.append({
            "sequence": index,
            "source_path": item["path"],
            "source_size_bytes": item["size"],
            "duration_seconds": round(duration, 3),
            "contains_audio": item["has_audio"],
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
    work.mkdir(parents=True, exist_ok=True)
    found, inventory, code_sources = extract_media(
        args.apk, work / "extracted_media"
    )
    counts = Counter(x["extension"] for x in inventory)
    chosen, media_streams, order_source, code_coverage = select_scene_media(
        found, code_sources
    )

    inventory_report = {
        "apk": args.apk.name,
        "apk_size_bytes": args.apk.stat().st_size,
        "media_counts_by_extension": dict(sorted(counts.items())),
        "video_stream_count": sum(1 for x in media_streams if x["has_video"]),
        "audio_only_webm_count": sum(
            1 for x in media_streams if x["has_audio"] and not x["has_video"]
        ),
        "code_files_scanned": [x["path"] for x in code_sources],
        "video_stream_inventory": media_streams,
        "selected_tv_scene_media_count": len(chosen),
        "ordering_source": order_source,
        "code_reference_coverage": code_coverage,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "media_inventory.json").write_text(
        json.dumps(inventory_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not chosen:
        raise RuntimeError(
            "No video-stream assets with Suzy Says TV-scene names were found. "
            "The inventory includes media stream types and scanned source files."
        )

    output = args.out / "SuzySays-TV-Scenes.mp4"
    items = build_video(chosen, output, work)
    total_duration = sum(x["duration_seconds"] for x in items)
    manifest = {
        "title": "Suzy Says — cenas do programa exibido na televisão",
        "source_apk": args.apk.name,
        "source_apk_size_bytes": args.apk.stat().st_size,
        "scene_count": len(items),
        "total_duration_seconds": round(total_duration, 3),
        "ordering_source": order_source,
        "code_reference_coverage": code_coverage,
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
        "ordering_source": order_source,
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise
