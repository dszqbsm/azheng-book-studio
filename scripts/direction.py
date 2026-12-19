"""Per-book art direction and bounded, scene-aware camera paths."""
from collections import Counter
from pathlib import Path
import math
import re

from core import read

CONFIG = Path(__file__).resolve().parents[1] / "configs/direction.json"
PLAN = "direction.json"
# (scale, horizontal translation in half-canvas units). The story window never moves.
PATHS = {
    "slow_push_in": ((1.05, 0), (1.15, 0)),
    "slow_pull_out": ((1.15, 0), (1.05, 0)),
    "quiet_push": ((1.025, 0), (1.065, 0)),
    "hold": ((1.025, 0),),
    "pan_left": ((1.09, -.052), (1.09, .052)),
    "pan_right": ((1.09, .052), (1.09, -.052)),
    "focus_left": ((1.025, 0), (1.105, .043)),
    "focus_right": ((1.025, 0), (1.105, -.043)),
    "ending": ((1.085, 0), (1.025, 0)),
}


def settings(project):
    config = read(CONFIG)
    plan_path = Path(project) / PLAN
    plan = read(plan_path) if plan_path.is_file() else {}
    if not isinstance(plan, dict):
        raise ValueError("direction.json must be an object")
    for field in ("art","shots","inserts"):
        if not isinstance(plan.get(field, {}), dict):
            raise ValueError(f"Expected an object for direction.{field}")
    theme = plan.get("theme", config["theme"])
    if theme not in config["palettes"]:
        raise ValueError(f"Unknown frame theme: {theme}")
    return plan, config["palettes"][theme]


def suggest(shot, previous, last):
    """Prefer explicit staging. Fall back to restrained motion when framing is unknown."""
    if shot.get("motion"):
        return shot["motion"]
    size = shot.get("shot_size", "")
    event = shot.get("event") or shot.get("narration", "")
    seconds = shot["end"] - shot["start"]
    focus = shot.get("focus")
    if shot.get("locked"):
        return "hold"
    if last and seconds >= 2:
        return "ending"
    if seconds < 3 or re.search("屏息|僵住|凝固|纹丝不动", event):
        return "hold"
    if focus in ("left", "right"):
        return "focus_" + focus
    if re.search("离去|离开|远去|散去|落幕|独自|背影|空荡", event):
        options = ["slow_pull_out", "hold"]
    elif re.search("近景|特写", size):
        options = ["quiet_push", "hold"]
    elif re.search("远景|全景|广角|外景|双人", size) and seconds >= 5:
        travel = shot.get("travel")
        if travel in ("left", "right"):
            return "pan_" + travel
        side = "left" if "pan_right" in previous[-5:] else "right"
        options = ["pan_" + side, "slow_pull_out", "hold"]
    elif shot.get("type") == "conflict":
        options = ["slow_push_in", "quiet_push", "hold", "slow_pull_out"]
    else:
        options = ["quiet_push", "slow_pull_out", "hold"]
    for name in options:
        if name not in previous[-2:]:
            return name
    return next((name for name in options if name not in previous[-1:]), options[0])


def camera_plan(shots, plan, opening_end=0):
    overrides = plan.get("shots", {})
    unknown = set(overrides) - {s["id"] for s in shots}
    if unknown:
        raise ValueError(f"Unknown direction shot IDs: {sorted(unknown)}")
    inserts = plan.get("inserts", {})
    result, history = {}, []
    for i, shot in enumerate(shots):
        if shot["end"] <= opening_end:
            continue
        sid = shot["id"]
        override = overrides.get(sid, {})
        if not isinstance(override, dict) or set(override) - {"motion", "focus", "travel", "locked"}:
            raise ValueError(f"Invalid camera override for {sid}")
        if sid in inserts:
            result[sid] = "video"
            history.clear()
            continue
        scene = {**shot, **override, "start": max(shot["start"], opening_end)}
        for key in ("focus", "travel"):
            if key in override and override[key] not in ("left", "right", "center"):
                raise ValueError(f"Invalid {key} for {sid}")
        name = suggest(scene, history, i == len(shots)-1)
        if name not in PATHS:
            raise ValueError(f"Unknown motion '{name}' for {sid}")
        result[sid] = name
        history.append(name)
    if set(inserts) - set(result):
        raise ValueError("Unknown or covered story insert")
    return result


def timeline(shots, plan, opening_end, fps):
    """Match the editor's frame rounding in the preview, export and file audit."""
    visible = []
    for index, shot in enumerate(shots):
        start = max(opening_end, round(round(shot["start"]*fps)*1_000_000/fps))
        quantize = math.ceil if index == len(shots)-1 else round
        end = round(quantize(shot["end"]*fps)*1_000_000/fps)
        if end <= opening_end:
            continue
        if end <= start:
            raise ValueError("Shot shorter than a frame: " + shot["id"])
        visible.append((shot, start, end))
    motions = camera_plan(shots, plan, opening_end/1_000_000)
    if set(plan.get("inserts", {})) - {s["id"] for s, _, _ in visible}:
        raise ValueError("Story insert is covered by the opening")
    return [(s, start, end, motions[s["id"]]) for s, start, end in visible]


def moves_horizontally(name):
    return any(offset != 0 for _, offset in PATHS[name])


def scene_offset_y(vertical, height):
    """Center of the story window, in half-canvas units above the canvas center."""
    if not vertical:
        return 0.0
    return 1 - (2 * vertical["scene_top"] + vertical["scene_height"]) / height


def apply_camera(d, segment, name, duration, *, scene_y=0.0):
    points = PATHS[name]
    animate_position = moves_horizontally(name)
    last = duration - 1
    # Let the final still settle without extending the narration or chapter bar.
    stop = last - min(1_200_000, last // 4) if name == "ending" else last
    for (scale, offset), time in zip(points, (0, stop)):
        segment.add_keyframe(d.KeyframeProperty.uniform_scale, time, scale)
        if animate_position:
            # Jianying evaluates position as a pair. An X-only track with a
            # nonzero static Y can alternate between +Y and -Y during export.
            # Write both axes at both times, including a focus move's zero X.
            segment.add_keyframe(d.KeyframeProperty.position_x, time, offset)
            segment.add_keyframe(d.KeyframeProperty.position_y, time, scene_y)
    if name == "ending":
        segment.add_keyframe(d.KeyframeProperty.uniform_scale, last, points[-1][0])
        segment.add_keyframe(d.KeyframeProperty.alpha, stop, 1.0)
        segment.add_keyframe(d.KeyframeProperty.alpha, last, .78)


def report(project):
    plan, colors = settings(project)
    bible = project / "research/visual-bible.json"
    bible = read(bible) if bible.is_file() else {}
    config = read(CONFIG)
    result = {"direction": plan, "background": colors, "themes": list(config["palettes"]),
              "score": config["score"], "roles": bible.get("roles", []),
              "continuity": bible.get("continuity_notes", [])}
    board = project / "storyboard.json"
    if not board.exists():
        return result
    shots = read(board)["shots"]
    from opening import opening_policy
    video = project / "opening/video.json"
    fps = read(CONFIG.parent/"defaults.json")["fps"]
    opening_end = round(round(read(video)["end"]*fps)*1_000_000/fps) if video.exists() and opening_policy(project).get("mode") != "static" else 0
    visible = timeline(shots, plan, opening_end, fps)
    motion = {s["id"]: name for s, _, _, name in visible}
    result["insert_seconds"] = {s["id"]: (end-start)/1_000_000 for s,start,end,name in visible if name=="video"}
    warnings = []
    for i, shot in enumerate(shots):
        if not shot.get("event"):
            warnings.append([shot["id"], "补充可见动作或意象"])
        if i >= 3 and shot.get("shot_size") and all(
                s.get("shot_size") == shot["shot_size"] for s in shots[i-3:i]):
            warnings.append([shot["id"], "连续四镜同景别，检查是否需要反应镜头或空镜"])
        if shot["end"] - shot["start"] >= 12:
            warnings.append([shot["id"], "长镜头，检查画面能否支撑整段口播"])
    result.update(motions=motion, counts=dict(Counter(motion.values())), review=warnings)
    return result
