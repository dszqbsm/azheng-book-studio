"""Resolve the approved opening boundary and register its edited picture master."""
from bisect import bisect_left
from itertools import accumulate
import json
import math
from pathlib import Path
import shutil
import subprocess
import uuid
import wave

from core import digest, images, is_literary, read, record, save, status, tool
from publishing import normalize_anchor_text, opening_anchor_end, validate_opening_video
from subtitles import clean_cues

PLAN = "opening/plan.json"
VIDEO = "opening/video.json"
CAPTIONS = "subtitles/captions.json"
STAGES = {"opening_plan", "opening_video"}
MAX_GROUPS = 3
GROUP_SECONDS = 10
MAX_OPENING_SECONDS = MAX_GROUPS * GROUP_SECONDS


def opening_policy(p):
    """A missing block keeps the legacy manual cue. Mode defaults in the validator."""
    path = p / "creative_pack.json"
    pack = read(path) if path.is_file() else {}
    if "opening_video" not in pack:
        return {}
    return validate_opening_video(pack["opening_video"])


def require_dynamic(policy):
    if policy.get("mode") == "static":
        raise ValueError("上游已指定纯静帧开场，请使用 draft --static-opening")


def check_duration(end):
    if type(end) not in (float, int) or not 0 < end <= MAX_OPENING_SECONDS:
        raise ValueError(f"动态开场 end_cue 结束于 {end} 秒，必须大于 0 秒且不得超过 "
                         f"{MAX_OPENING_SECONDS} 秒，请退回上游调整结束句")


def resolve_end_cue(policy, cues):
    """Use the cue containing the last normalized character, even across cards."""
    parts = [normalize_anchor_text(c["text"]) for c in cues]
    end = opening_anchor_end("".join(parts), policy["end_anchor"], CAPTIONS)
    return bisect_left(list(accumulate(map(len, parts))), end) + 1


def next_step(p):
    policy = opening_policy(p)
    if policy.get("mode") == "static":
        return "draft"
    if not (p / "project_state.json").is_file():
        return "opening-plan"
    artifacts = status(p)["artifacts"]
    entry = artifacts.get("opening_plan", {})
    if not entry.get("valid") or (policy and "creative_pack.json" not in entry["inputs"]):
        return "opening-plan"
    return "draft" if artifacts.get("opening_video", {}).get("valid") else "opening-video"


def _inside(p, name):
    path = (p / name).resolve()
    if not path.is_relative_to(p):
        raise ValueError("Opening assets must stay inside the project")
    return path


def _lines(items, name):
    if not isinstance(items, list) or not items or any(
        not isinstance(s, str) or not s.strip() or len(s.splitlines()) != 1 for s in items
    ):
        raise ValueError(f"Expected nonempty single-line strings in {name}")
    return items


def prepare(project, source):
    """Resolve a semantic cut to the last approved caption and stage local uploads."""
    from PIL import Image

    p = Path(project).resolve()
    policy = opening_policy(p)
    require_dynamic(policy)
    spec = read(source)
    # Include the opening materials with the single full-set handoff.
    board = images(p, for_opening_plan=True)
    audio = read(p / "audio/final.json")
    captions = clean_cues(read(p / CAPTIONS))
    inputs = {key: digest(p / key) for key in ("script.md", "audio/final.json", CAPTIONS, "storyboard.json")}
    if policy:
        from doubao_seed3 import narration_sections
        body = narration_sections((p / "script.md").read_text(encoding="utf-8-sig"))
        validate_opening_video(policy, normalize_anchor_text("".join(body)))
        inputs["creative_pack.json"] = digest(p / "creative_pack.json")
    for doc in (board, captions):
        if doc.get("script_sha256") != inputs["script.md"] or doc.get("audio_sha256") != audio["sha256"]:
            raise ValueError("Opening script/audio version mismatch")
    if board.get("captions_sha256", inputs[CAPTIONS]) != inputs[CAPTIONS]:
        raise ValueError("Storyboard captions have changed")
    artifacts = status(p)["artifacts"]
    if any(not meta["valid"] for stage, meta in artifacts.items()
           if stage in {"script", "audio", "captions", "storyboard"}):
        raise ValueError("Stale opening inputs; check studio.py status")

    cues = captions["cues"]
    index = spec.get("end_cue")
    if policy:
        expected_end_cue = resolve_end_cue(policy, cues)
        if "end_cue" in spec and (type(index) is not int or index != expected_end_cue):
            seconds = cues[expected_end_cue - 1]["end"]
            raise ValueError(f"必须对齐上游 opening_video.end_anchor 对应的 end_cue={expected_end_cue}"
                             f"（{seconds:g} 秒），禁止擅自延长或缩短")
        index = expected_end_cue
    if type(index) is not int or not 1 <= index <= len(cues):
        raise ValueError("Select the last opening cue (1-based), leaving the rest of the narration")
    end = cues[index - 1]["end"]
    check_duration(end)
    if index == len(cues) or end >= min(board["duration"], audio["duration"]):
        raise ValueError("Opening cue must end before the main story")
    resume = next(s["id"] for s in board["shots"] if s["end"] > end)
    reason = spec.get("reason", policy.get("scene_intent"))
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Explain why the action ends before the next line")
    clips = spec.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError("Missing opening clips")

    if len(clips) > MAX_GROUPS:
        raise ValueError(f"动态开场最多使用 {MAX_GROUPS} 组 {GROUP_SECONDS} 秒素材")
    start = 0
    plan = []
    for number, clip in enumerate(clips, 1):
        stop = clip.get("end", end)
        if (type(stop) not in (int, float) or not math.isfinite(stop)
                or not start < stop <= end or stop - start > GROUP_SECONDS + 1e-6):
            raise ValueError(f"Invalid clip {number} cut; plan up to {GROUP_SECONDS} seconds per generation")
        beats = _lines(clip.get("beats"), "beats")
        if len(beats) != GROUP_SECONDS:
            raise ValueError("Write ten one-second beats, including any edit handles")
        refs = []
        for name in _lines(clip.get("frames"), "frames"):
            path = _inside(p, name)
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                raise ValueError("Expected a keyframe image")
            with Image.open(path) as im:
                im.load()
                # Generated references can round the horizontal dimension by two pixels.
                if min(im.size) < 64 or abs(im.width * 9 - im.height * 16) > 2 * 9:
                    raise ValueError(f"Expected 16:9 opening keyframe: {name}")
            key = path.relative_to(p).as_posix()
            inputs[key] = digest(path)
            refs.append(key)
        plan.append(dict(start=start, end=stop, frames=refs, beats=beats))
        start = stop
    if start != end:
        raise ValueError("Planned clips must cover the entire selected opening")

    data = dict(schema=1, end_cue=index, end=end, reason=reason, resume_shot=resume,
                last_line=cues[index-1]["text"], next_line=cues[index]["text"], clips=plan)
    if policy:
        data["opening_video"] = policy
    literary = is_literary(p)
    entry = artifacts.get("opening_plan", {})
    if literary and entry.get("valid") and entry["inputs"] == inputs:
        old = read(p / PLAN)
        if old.get("archive_sha256") and all(old.get(k) == v for k,v in data.items()):
            bundle = _inside(p, old["bundle"])
            archive = bundle.with_suffix(".zip")
            if bundle.is_dir() and archive.is_file() and digest(archive) == old["archive_sha256"]:
                return dict(end=end, end_cue=index, resume_shot=resume, bundle=str(bundle), zip=str(archive),
                            next_step=next_step(p), reused=True)

    bundle = _inside(p, "opening/gemini_" + uuid.uuid4().hex[:10])
    bundle.mkdir(parents=True)
    guide = [f"开场 0–{end:g} 秒，随后接 {resume}。{reason}",
             "按文件夹分次生成。每次只上传本组图片，并粘贴本组提示词。按实际动作剪辑，保留原配音。"]
    if policy:
        guide.extend([f"结束句锚点　{policy['end_anchor']}", f"动作与衔接　{policy['scene_intent']}"])
    for number, clip in enumerate(plan, 1):
        folder = bundle / f"{number:02d}"
        folder.mkdir()
        for i, key in enumerate(clip["frames"], 1):
            shutil.copyfile(p / key, folder / f"{i:02d}{Path(key).suffix.lower()}")
        prompt = [
            f"生成一条 {GROUP_SECONDS} 秒、16:9 横屏视频。按下文画面内容识别各镜参考图，按秒连续表演。",
            "仅在指定切点硬切。保持人物面貌、衣着、道具与动作方向一致，不倒放，不跨镜变形。",
            "沿用参考图的年代、画风和光线。只留环境声，无对白、旁白、配乐、字幕或标识。",
            *(f"{i}–{i+1} 秒　{beat}" for i, beat in enumerate(clip["beats"])),
        ]
        (folder / "提示词.txt").write_text("\n".join(prompt) + "\n", encoding="utf-8")
        text = " / ".join(c["text"] for c in cues[:index]
                          if c["start"] < clip["end"] and c["end"] > clip["start"])
        guide.append(f"{number:02d}　{clip['start']:g}–{clip['end']:g} 秒　{text}")
    guide.append(f"恢复静帧时的下一句　{cues[index]['text']}")
    (bundle / "剪辑对位.txt").write_text("\n".join(guide), encoding="utf-8")
    archive = shutil.make_archive(str(bundle), "zip", bundle.parent, bundle.name)
    data["bundle"] = bundle.relative_to(p).as_posix()
    if literary:
        data["archive_sha256"] = digest(archive)
    save(p / PLAN, data)
    record(p, "opening_plan", p / PLAN, inputs)
    return dict(end=end, end_cue=index, resume_shot=resume, bundle=str(bundle), zip=archive, next_step="opening-video")


def _validate_video(path, end):
    info = subprocess.run([tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(path)],
                          check=True, capture_output=True)
    streams = json.loads(info.stdout)["streams"]
    if len(streams) != 1 or streams[0]["codec_type"] != "video":
        raise ValueError("Use a picture-only master without audio or subtitles")
    video = streams[0]
    if (video.get("disposition", {}).get("attached_pic") or
            video["width"] * 9 != video["height"] * 16 or
            any(item.get("rotation", 0) % 180 for item in video.get("side_data_list", []))):
        raise ValueError("Expected a landscape 16:9 video")
    duration = float(video.get("duration", "nan"))
    if not math.isfinite(duration) or abs(duration - end) > 1 / 30:
        raise ValueError(f"Trim the opening to {end:g}s; exclude the static preview tail")
    subprocess.run([tool("ffmpeg"), "-v", "error", "-xerror", "-i", str(path),
                    "-map", "0:v:0", "-f", "null", "-"], check=True, capture_output=True)


def register(project, source, ambience=None):
    """Accept only the final edit for the current plan, not a Gemini preview."""
    p = Path(project).resolve()
    policy = opening_policy(p)
    require_dynamic(policy)
    entry = status(p)["artifacts"].get("opening_plan")
    if not entry or not entry["valid"] or (policy and "creative_pack.json" not in entry["inputs"]):
        raise ValueError("Run opening-plan against the current images and narration first")
    end = read(p / PLAN)["end"]
    check_duration(end)
    source = Path(source).resolve()
    if source.suffix.lower() != ".mp4" or not source.is_file():
        raise ValueError("Expected an edited MP4 file")
    _validate_video(source, end)
    if ambience:
        with wave.open(str(ambience), "rb") as wav:
            if (abs(wav.getnframes() / wav.getframerate() - end) > 1 / 30 or
                    len(wav.readframes(wav.getnframes())) != wav.getnframes() * wav.getnchannels() * wav.getsampwidth()):
                raise ValueError("Opening ambience must be a complete matching PCM WAV")
    inputs = {PLAN: entry["sha256"], **entry["inputs"]}
    folder = _inside(p, "opening/edit_" + uuid.uuid4().hex[:10])
    folder.mkdir()
    data = dict(schema=1, end=end)
    for name, asset in (("video", source), ("ambience", ambience)):
        if asset:
            dest = folder / (name + (".mp4" if name == "video" else ".wav"))
            shutil.copyfile(asset, dest)
            data[name] = dest.relative_to(p).as_posix()
            inputs[data[name]] = digest(dest)
    save(p / VIDEO, data)
    record(p, "opening_video", p / VIDEO, inputs)
    return {**data, "next_step": "draft"}
