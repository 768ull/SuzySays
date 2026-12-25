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
from io import BytesIO
from PIL import Image, ImageDraw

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




def build_tv_animation_video(apk: Path, output: Path, work: Path,
                             catalog_path: Path):
    """Rebuild every TVScreen animation from Construct 3 sprite-atlas frames.

    The animation declaration order and each animation's frame order are taken
    directly from data.json. Rotated atlas entries are restored counter-clockwise
    (the upright orientation validated by the crop-check preview). Looping
    animations are played six times to produce a long compilation.
    """
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not catalog:
        raise RuntimeError("TVScreen animation catalog is empty.")

    frame_root = work / "tv_frames"
    segment_root = work / "tv_segments"
    frame_root.mkdir(parents=True, exist_ok=True)
    segment_root.mkdir(parents=True, exist_ok=True)
    atlas_cache = {}
    manifest_items = []
    concat_entries = []
    total_source_frames = 0
    total_playback_frames = 0
    total_duration = 0.0
    fps_out = 25
    width_out, height_out = 1280, 960

    with zipfile.ZipFile(apk) as apk_zip:
        archive_names = set(apk_zip.namelist())

        for animation in sorted(catalog, key=lambda item: item["index"]):
            name = animation["name"]
            frames = animation["frames"]
            if not frames:
                continue

            safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", name)
            animation_dir = frame_root / f"{animation['index']:02d}_{safe_name}"
            animation_dir.mkdir(parents=True, exist_ok=True)

            for frame_index, meta in enumerate(frames):
                image_name = meta["image"].replace("\\", "/")
                archive_path = "assets/www/" + image_name.lstrip("/")
                if archive_path not in archive_names:
                    raise FileNotFoundError(
                        f"TV frame atlas is missing from APK: {archive_path}"
                    )
                if image_name not in atlas_cache:
                    atlas_cache[image_name] = Image.open(
                        BytesIO(apk_zip.read(archive_path))
                    ).convert("RGBA")
                atlas = atlas_cache[image_name]

                x = int(meta["x"])
                y = int(meta["y"])
                w = int(meta["width"])
                h = int(meta["height"])
                rotated = bool(meta.get("rotation_flag", False))

                if rotated:
                    # Construct's packed atlas stores the sprite rotated 90°.
                    # Rotate the extracted pixels CCW to restore upright artwork.
                    box = (x, y, x + h, y + w)
                    if box[2] > atlas.width or box[3] > atlas.height:
                        raise ValueError(
                            f"Rotated frame exceeds atlas bounds: "
                            f"{name} frame {frame_index}"
                        )
                    crop = atlas.crop(box).rotate(90, expand=True)
                else:
                    box = (x, y, x + w, y + h)
                    if box[2] > atlas.width or box[3] > atlas.height:
                        raise ValueError(
                            f"Frame exceeds atlas bounds: {name} frame {frame_index}"
                        )
                    crop = atlas.crop(box)

                if crop.size != (w, h):
                    raise ValueError(
                        f"Unexpected frame size in {name} #{frame_index}: "
                        f"{crop.size}, expected {(w, h)}"
                    )

                # Composite transparent pixels over black, like a TV image.
                background = Image.new("RGBA", crop.size, (0, 0, 0, 255))
                background.alpha_composite(crop)
                frame_path = animation_dir / f"frame_{frame_index:05d}.png"
                background.convert("RGB").save(frame_path, optimize=True)

            speed = float(animation.get("speed_fps") or 0)
            is_loop = bool(animation.get("loop"))
            repeats = 6 if is_loop else 1
            hold_seconds = 2.0 if speed <= 0 else None
            source_fps = max(1, int(round(speed))) if speed > 0 else fps_out

            segment_path = segment_root / f"animation_{animation['index']:02d}.mp4"
            if speed <= 0:
                first_frame = animation_dir / "frame_00000.png"
                command = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-loop", "1", "-framerate", str(fps_out),
                    "-i", str(first_frame), "-t", str(hold_seconds),
                    "-vf", f"scale={width_out}:{height_out}:flags=lanczos,"
                           f"fps={fps_out},setsar=1,format=yuv420p",
                    "-r", str(fps_out), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-video_track_timescale", "25000",
                    "-movflags", "+faststart", str(segment_path),
                ]
                one_pass_duration = hold_seconds
            else:
                command = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-framerate", str(source_fps),
                    "-i", str(animation_dir / "frame_%05d.png"),
                    "-vf", f"scale={width_out}:{height_out}:flags=lanczos,"
                           f"fps={fps_out},setsar=1,format=yuv420p",
                    "-r", str(fps_out), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-video_track_timescale", "25000",
                    "-movflags", "+faststart", str(segment_path),
                ]
                one_pass_duration = len(frames) / source_fps

            run(command)

            duration = one_pass_duration * repeats
            total_source_frames += len(frames)
            total_playback_frames += len(frames) * repeats
            total_duration += duration

            for _ in range(repeats):
                concat_entries.append(
                    f"file '{segment_path.resolve().as_posix()}'\n"
                )

            manifest_items.append({
                "sequence": len(manifest_items) + 1,
                "animation_index_in_game": animation["index"],
                "animation_name": name,
                "source_frame_count": len(frames),
                "playback_repeats": repeats,
                "animation_speed_fps": speed,
                "loop_enabled_in_game": is_loop,
                "source_atlas_files": sorted({
                    frame["image"] for frame in frames
                }),
                "restored_rotated_frames": sum(
                    1 for frame in frames if frame.get("rotation_flag")
                ),
                "duration_seconds": round(duration, 3),
                "segment": segment_path.name,
            })

    if not manifest_items:
        raise RuntimeError("No frames were extracted from the TVScreen object.")

    concat_file = work / "tv_concat.txt"
    concat_file.write_text("".join(concat_entries), encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-an", "-c:v", "copy", "-movflags", "+faststart", str(output),
    ])

    actual_duration = probe_duration(output)
    summary = {
        "animation_count": len(manifest_items),
        "source_frame_count": total_source_frames,
        "playback_frame_count_before_fps_conversion": total_playback_frames,
        "output_fps": fps_out,
        "output_resolution": f"{width_out}x{height_out}",
        "repeat_policy": "Six playback passes for game-loop animations; one pass for non-loop animations.",
        "ordering": "TVScreen animation declaration order and per-animation frame order from assets/www/data.json.",
        "rotation": "Packed rotated sprites restored counter-clockwise (upright).",
        "estimated_duration_seconds": round(total_duration, 3),
        "actual_output_duration_seconds": round(actual_duration, 3),
        "output_size_bytes": output.stat().st_size,
    }
    return manifest_items, summary

def create_tvscreen_diagnostics(apk: Path, output_dir: Path):
    """Export code references and a contact sheet of the TV animation atlases."""
    output_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(apk) as apk_zip:
        names = apk_zip.namelist()
        data_path = "assets/www/data.json"
        raw = apk_zip.read(data_path).decode("utf-8", errors="ignore") if data_path in names else ""
        if raw:
            (output_dir / "data.json").write_text(raw, encoding="utf-8")
        text_path = "assets/www/suzysaystext.json"
        if text_path in names:
            (output_dir / "suzysaystext.json").write_bytes(apk_zip.read(text_path))
        image_names = sorted(
            n for n in names
            if n.casefold().startswith("assets/www/images/tvscreen-sheet")
            and n.casefold().endswith(".webp")
        )
        image_bytes = [(n, apk_zip.read(n)) for n in image_names]

    contexts = []
    seen_positions = set()
    for match in re.finditer("tvscreen", raw, re.IGNORECASE):
        pos = match.start()
        if any(abs(pos - old_pos) < 350 for old_pos in seen_positions):
            continue
        seen_positions.add(pos)
        contexts.append(raw[max(0, pos - 600):min(len(raw), pos + 1800)])
        if len(contexts) >= 40:
            break

    matching_nodes = []
    if raw:
        try:
            document = json.loads(raw)
            def walk(node, path="$"):
                if len(matching_nodes) >= 100:
                    return
                if isinstance(node, dict):
                    for key, value in node.items():
                        child_path = f"{path}.{key}"
                        key_match = "tvscreen" in str(key).casefold()
                        value_match = isinstance(value, str) and "tvscreen" in value.casefold()
                        if key_match or value_match:
                            try:
                                preview = json.dumps(value, ensure_ascii=False)[:2500]
                            except TypeError:
                                preview = str(value)[:2500]
                            matching_nodes.append({
                                "path": child_path,
                                "key": str(key),
                                "value_preview": preview,
                            })
                        walk(value, child_path)
                elif isinstance(node, list):
                    for index, value in enumerate(node):
                        walk(value, f"{path}[{index}]")
            walk(document)
            root_keys = list(document.keys()) if isinstance(document, dict) else []
        except (json.JSONDecodeError, RecursionError):
            root_keys = []
    else:
        root_keys = []


    # Export the complete Construct 3 TVScreen object: animation names,
    # playback speeds, looping flags, and exact atlas rectangles.
    tv_object = None
    tv_anim_catalog = []
    if raw:
        token = '["TVScreen",'
        pos = raw.find(token)
        if pos >= 0:
            start = pos
            depth = 0
            in_string = False
            escaped = False
            end = None
            for cursor in range(start, len(raw)):
                char = raw[cursor]
                if in_string:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        in_string = False
                    continue
                if char == '"':
                    in_string = True
                elif char == "[":
                    depth += 1
                elif char == "]":
                    depth -= 1
                    if depth == 0:
                        end = cursor + 1
                        break
            if end:
                try:
                    tv_object = json.loads(raw[start:end])
                    animations = tv_object[7] if len(tv_object) > 7 else []
                    for anim_index, animation in enumerate(animations or []):
                        if not isinstance(animation, list) or len(animation) < 8:
                            continue
                        frames = animation[7] or []
                        tv_anim_catalog.append({
                            "index": anim_index,
                            "name": animation[0],
                            "speed_fps": animation[1],
                            "loop": animation[2],
                            "repeat_count": animation[3],
                            "repeat_to": animation[4],
                            "ping_pong": animation[5],
                            "animation_id": animation[6],
                            "frame_count": len(frames),
                            "frames": [
                                {
                                    "image": frame[0],
                                    "x": frame[2],
                                    "y": frame[3],
                                    "width": frame[4],
                                    "height": frame[5],
                                    "rotation_flag": bool(frame[6]) if len(frame) > 6 else False,
                                }
                                for frame in frames
                                if isinstance(frame, list) and len(frame) >= 6
                            ],
                        })
                except (json.JSONDecodeError, TypeError, IndexError):
                    tv_object = None
                    tv_anim_catalog = []

    if tv_object is not None:
        (output_dir / "tvscreen_object.json").write_text(
            json.dumps(tv_object, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    (output_dir / "tvscreen_animation_catalog.json").write_text(
        json.dumps(tv_anim_catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    preview_path = output_dir / "tvscreen-sheet-preview.jpg"
    thumb_w, thumb_h = 300, 190
    cell_w, cell_h = 320, 230
    columns = 3
    rows = max(1, (len(image_bytes) + columns - 1) // columns)
    canvas = Image.new("RGB", (columns * cell_w, rows * cell_h), (24, 24, 24))
    draw = ImageDraw.Draw(canvas)
    image_report = []
    for index, (name, payload) in enumerate(image_bytes):
        try:
            with Image.open(BytesIO(payload)) as source:
                dimensions = list(source.size)
                frame = source.convert("RGBA")
                frame.thumbnail((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                image_report.append({
                    "path": name,
                    "dimensions": dimensions,
                    "size_bytes": len(payload),
                })
                x = (index % columns) * cell_w
                y = (index // columns) * cell_h
                image_x = x + (cell_w - frame.width) // 2
                image_y = y + 4
                canvas.paste(frame, (image_x, image_y), frame)
                draw.text((x + 8, y + 198), Path(name).name, fill=(255, 255, 255))
        except Exception as error:
            image_report.append({
                "path": name,
                "size_bytes": len(payload),
                "error": str(error),
            })
    canvas.save(preview_path, quality=88)


    # Verify the packed-frame orientation by showing both possible rotations.
    if tv_anim_catalog:
        atlas_map = {name.replace("assets/www/", ""): payload
                     for name, payload in image_bytes}
        sample_frames = []
        wanted = {"Opening", "Hi_1", "HowTo1", "SuzySaysss", "Command",
                  "Oops1", "Visitor1", "HS1", "Candles1", "Symbols", "Bedroom"}
        for animation in tv_anim_catalog:
            if animation["name"] not in wanted or not animation["frames"]:
                continue
            sample_frames.append((animation["name"], animation["frames"][0]))
        sample_w, sample_h = 190, 150
        cell_w, cell_h = 400, 190
        columns = 2
        rows = max(1, len(sample_frames))
        rotation_canvas = Image.new("RGB", (columns * cell_w, rows * cell_h),
                                    (24, 24, 24))
        rotation_draw = ImageDraw.Draw(rotation_canvas)
        for row, (animation_name, frame_meta) in enumerate(sample_frames):
            atlas_payload = atlas_map.get(frame_meta["image"])
            if not atlas_payload:
                continue
            with Image.open(BytesIO(atlas_payload)) as atlas:
                x, y = int(frame_meta["x"]), int(frame_meta["y"])
                w, h = int(frame_meta["width"]), int(frame_meta["height"])
                rotated_flag = bool(frame_meta.get("rotation_flag"))
                if rotated_flag and x + h <= atlas.width and y + w <= atlas.height:
                    rect = (x, y, x + h, y + w)
                    raw_crop = atlas.crop(rect)
                    variants = [
                        raw_crop.rotate(90, expand=True),
                        raw_crop.rotate(-90, expand=True),
                    ]
                else:
                    rect = (x, y, x + w, y + h)
                    raw_crop = atlas.crop(rect)
                    variants = [raw_crop, raw_crop]
                for col, variant in enumerate(variants):
                    thumb = variant.convert("RGBA")
                    thumb.thumbnail((sample_w, sample_h), Image.Resampling.LANCZOS)
                    px = col * cell_w + (sample_w - thumb.width) // 2
                    py = row * cell_h + 4
                    rotation_canvas.paste(thumb, (px, py), thumb)
                    rotation_draw.text((col * cell_w + 8, row * cell_h + 160),
                                       f"{animation_name} / "
                                       f"{'CCW' if col == 0 else 'CW'}",
                                       fill=(255, 255, 255))
        rotation_canvas.save(output_dir / "tvscreen-frame-rotation-check.jpg",
                             quality=90)

    report = {
        "data_json_present": bool(raw),
        "data_json_bytes": len(raw.encode("utf-8")),
        "data_json_root_keys": root_keys,
        "tvscreen_occurrence_contexts": contexts,
        "tvscreen_related_json_nodes": matching_nodes,
        "tvscreen_images": image_report,
        "preview": preview_path.name,
    }
    (output_dir / "tvscreen_analysis.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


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
        "all_media_assets": inventory,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    tvscreen_report = create_tvscreen_diagnostics(args.apk, args.out)
    (args.out / "media_inventory.json").write_text(
        json.dumps(inventory_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # The source APK stores TV scenes as Construct 3 sprite animations,
    # not as standalone video files. Rebuild every animation from its atlas.
    output = args.out / "SuzySays-TV-Scenes.mp4"
    catalog_path = args.out / "tvscreen_animation_catalog.json"
    items, build_summary = build_tv_animation_video(
        args.apk, output, work, catalog_path
    )
    manifest = {
        "title": "Suzy Says — compilação de todas as cenas da televisão",
        "source_apk": args.apk.name,
        "source_apk_size_bytes": args.apk.stat().st_size,
        "scene_count": build_summary["animation_count"],
        "source_frame_count": build_summary["source_frame_count"],
        "total_playback_frame_count": build_summary["playback_frame_count_before_fps_conversion"],
        "total_duration_seconds": build_summary["actual_output_duration_seconds"],
        "ordering_source": build_summary["ordering"],
        "repeat_policy": build_summary["repeat_policy"],
        "rotation": build_summary["rotation"],
        "output_resolution": build_summary["output_resolution"],
        "output_fps": build_summary["output_fps"],
        "output_file": output.name,
        "scenes": items,
    }
    (args.out / "scene_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.out / "video_build_summary.json").write_text(
        json.dumps(build_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(output),
        "scene_count": build_summary["animation_count"],
        "source_frame_count": build_summary["source_frame_count"],
        "duration_seconds": build_summary["actual_output_duration_seconds"],
        "size_bytes": output.stat().st_size,
        "ordering_source": build_summary["ordering"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise
