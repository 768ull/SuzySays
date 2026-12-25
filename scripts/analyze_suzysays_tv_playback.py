#!/usr/bin/env python3
"""Inspect the original SuzySays Construct project for the exact TV playback logic.

This deliberately records the event-sheet references verbatim. It does not guess
which animation name an unresolved expression ID represents.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path


def probe_audio(apk: zipfile.ZipFile, member: str, work: Path) -> dict:
    target = work / Path(member).name
    target.write_bytes(apk.read(member))
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=codec_type,codec_name,sample_rate,channels,width,height",
            "-show_entries", "format=duration",
            "-of", "json", str(target),
        ],
        capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError(f"ffprobe failed for {member}: {result.stderr}")
    data = json.loads(result.stdout)
    return {
        "duration_seconds": float(data.get("format", {}).get("duration") or 0),
        "streams": data.get("streams", []),
        "sha256": hashlib.sha256(apk.read(member)).hexdigest(),
        "size_bytes": apk.getinfo(member).file_size,
    }


def expression_refs(params) -> list:
    refs = []
    for parameter in params or []:
        if isinstance(parameter, list) and len(parameter) > 1 and parameter[0] == 1:
            refs.append(parameter[1])
    return refs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not args.apk.is_file():
        raise FileNotFoundError(args.apk)
    args.out.mkdir(parents=True, exist_ok=True)
    work = args.out / "audio_probe"
    work.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(args.apk) as apk:
        names = set(apk.namelist())
        data_path = "assets/www/data.json"
        if data_path not in names:
            raise RuntimeError("Original Construct project data.json is missing.")
        project = json.loads(apk.read(data_path).decode("utf-8"))
        project_data = project["project"]
        object_types = project_data[3]
        tv_index, tv_object = next(
            (i, obj) for i, obj in enumerate(object_types) if obj[0] == "TVScreen"
        )

        animations = []
        for animation_index, animation in enumerate(tv_object[7]):
            frames = []
            for frame_index, frame in enumerate(animation[7]):
                frames.append({
                    "frame_index": frame_index,
                    "atlas": frame[0],
                    "x": frame[2],
                    "y": frame[3],
                    "width": frame[4],
                    "height": frame[5],
                    "rotated": bool(frame[6]) if len(frame) > 6 else False,
                    "duration_multiplier": frame[7] if len(frame) > 7 else 1.0,
                    "origin_x": frame[8] if len(frame) > 8 else None,
                    "origin_y": frame[9] if len(frame) > 9 else None,
                    "tag": frame[12] if len(frame) > 12 else None,
                })
            animations.append({
                "index": animation_index,
                "name": animation[0],
                "speed_fps": animation[1],
                "loop": animation[2],
                "repeat_count": animation[3],
                "repeat_to": animation[4],
                "ping_pong": animation[5],
                "animation_uid": animation[6],
                "frames": frames,
            })

        events = []
        for sheet in project_data[6]:
            sheet_name, roots = sheet

            def walk(nodes, path="", groups=None):
                groups = groups or []
                for index, node in enumerate(nodes):
                    if not isinstance(node, list) or len(node) < 8 or not isinstance(node[0], int):
                        continue
                    if node[0] == 3:
                        group_name = (
                            node[1][1]
                            if isinstance(node[1], list) and len(node[1]) > 1
                            else "group"
                        )
                        walk(node[8], path + "/" + group_name, groups + [group_name])
                        continue
                    if node[0] != 0:
                        continue

                    audio_actions = []
                    tv_actions = []
                    other_audio_actions = []
                    for action_index, action in enumerate(node[7] or []):
                        if not isinstance(action, list) or len(action) < 7:
                            continue
                        object_index, action_id = action[0], action[1]
                        parameters = action[6] or []
                        if object_index == 15:
                            filename = next(
                                (
                                    value[1][0]
                                    for value in parameters
                                    if isinstance(value, list)
                                    and len(value) > 1
                                    and value[0] == 2
                                    and isinstance(value[1], list)
                                    and value[1]
                                ),
                                None,
                            )
                            if filename:
                                entry = {
                                    "action_index": action_index,
                                    "action_id": action_id,
                                    "file": filename,
                                    "expression_refs": expression_refs(parameters),
                                    "raw_parameters": parameters,
                                }
                                if filename.startswith("ss_"):
                                    audio_actions.append(entry)
                                elif filename.startswith("tv_") or filename == "tvhum1":
                                    other_audio_actions.append(entry)
                        if object_index == tv_index and action_id == 60:
                            tv_actions.append({
                                "action_index": action_index,
                                "action_id": action_id,
                                "expression_refs": expression_refs(parameters),
                                "raw_parameters": parameters,
                            })

                    if audio_actions or tv_actions or other_audio_actions:
                        events.append({
                            "event_sheet": sheet_name,
                            "group_path": path,
                            "groups": groups,
                            "event_index": index,
                            "event_id": node[5],
                            "conditions": node[6] or [],
                            "ss_audio_actions": audio_actions,
                            "tv_background_or_glitch_audio_actions": other_audio_actions,
                            "tvscreen_set_animation_actions": tv_actions,
                            "subevent_count": len(node[8]) if len(node) > 8 and isinstance(node[8], list) else 0,
                        })
                    walk(node[8] if len(node) > 8 else [], path + f"/{index}:{node[5]}", groups)

            walk(roots)

        audio_inventory = []
        for member in sorted(names):
            if not member.startswith("assets/www/media/") or not member.lower().endswith(".webm"):
                continue
            stem = Path(member).stem
            if not (stem.startswith("ss_") or stem.startswith("tv_") or stem == "tvhum1"):
                continue
            audio_inventory.append({
                "file": member,
                **probe_audio(apk, member, work),
            })

        summary = {
            "source_apk": args.apk.name,
            "source_apk_size_bytes": args.apk.stat().st_size,
            "source_apk_sha256": hashlib.sha256(args.apk.read_bytes()).hexdigest(),
            "construct_project_name": project_data[0],
            "layouts": [layout[0] for layout in project_data[5]],
            "event_sheets": [sheet[0] for sheet in project_data[6]],
            "tvscreen": {
                "object_index": tv_index,
                "object_uid": tv_object[14],
                "animation_count": len(animations),
                "animations": animations,
            },
            "event_sheet_actions_in_original_order": events,
            "original_audio_inventory": audio_inventory,
            "important_methodology": [
                "Audio filenames, action order, event conditions, and TVScreen actions are read directly from the APK.",
                "All TVScreen frames retain their exact source order and atlas rectangle.",
                "Frame duration multipliers, animation speed, loop, repeat count, repeat-to frame, and ping-pong flags are preserved.",
                "Expression references for Set animation are kept verbatim; no animation name is guessed from an expression ID.",
                "The audio inventory includes the actual codec, stream type, sample rate, channel count, duration, size and SHA-256.",
            ],
        }

    (args.out / "tv_playback_analysis.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "tv_animation_count": len(animations),
        "events_with_tv_or_audio_actions": len(events),
        "original_audio_files": len(audio_inventory),
        "report": "tv_playback_analysis.json",
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
