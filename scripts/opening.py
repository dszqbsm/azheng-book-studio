"""Package an agent-selected opening scene and register its edited picture master."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import uuid
import wave

from core import digest, images, is_literary, read, record, save, status, tool
from subtitles import clean_cues

PLAN = "opening/plan.json"
VIDEO = "opening/video.json"
CAPTIONS = "subtitles/captions.json"
STAGES = {"opening_plan", "opening_video"}


def next_step(p):
    if not (p / "project_state.json").is_file():
        return "opening-plan"
    artifacts = status(p)["artifacts"]
    if not artifacts.get("opening_plan", {}).get("valid"):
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
    spec = read(source)
    board = images(p)
    audio = read(p / "audio/final.json")
    captions = clean_cues(read(p / CAPTIONS))
    inputs = {key: digest(p / key) for key in ("script.md", "audio/final.json", CAPTIONS, "storyboard.json")}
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
    if type(index) is not int or not 1 <= index < len(cues):
        raise ValueError("Select the last opening cue (1-based), leaving the rest of the narration")
    end = cues[index - 1]["end"]
    if end >= min(board["duration"], audio["duration"]):
        raise ValueError("Opening must end before the main story")
    resume = next(s["id"] for s in board["shots"] if s["end"] > end)
    reason = spec.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Explain why the action ends before the next line")
    clips = spec.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError("Missing opening clips")

    start = 0
    plan = []
    for number, clip in enumerate(clips, 1):
        stop = clip.get("end", end)
        if (type(stop) not in (int, float) or not math.isfinite(stop)
                or not start < stop <= end or stop - start > 10.000001):
            raise ValueError(f"Invalid clip {number} cut; plan up to 10 seconds per generation")
        beats = _lines(clip.get("beats"), "beats")
        if len(beats) != 10:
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
    literary = is_literary(p)
    entry = artifacts.get("opening_plan", {})
    if literary and entry.get("valid") and entry["inputs"] == inputs:
        old = read(p / PLAN)
        if old.get("archive_sha256") and all(old.get(k) == v for k,v in data.items()):
            bundle = _inside(p, old["bundle"])
            archive = bundle.with_suffix(".zip")
            if bundle.is_dir() and archive.is_file() and digest(archive) == old["archive_sha256"]:
                return dict(end=end, resume_shot=resume, bundle=str(bundle), zip=str(archive),
                            next_step=next_step(p), reused=True)

    bundle = _inside(p, "opening/gemini_" + uuid.uuid4().hex[:10])
    bundle.mkdir(parents=True)
    guide = [f"开场 0–{end:g} 秒，随后接 {resume}。{reason}",
             "按文件夹分次生成。每次只上传本组图片，并粘贴本组提示词。按实际动作剪辑，保留原配音。"]
    for number, clip in enumerate(plan, 1):
        folder = bundle / f"{number:02d}"
        folder.mkdir()
        for i, key in enumerate(clip["frames"], 1):
            shutil.copyfile(p / key, folder / f"{i:02d}{Path(key).suffix.lower()}")
        prompt = [
            "生成一条 10 秒、16:9 横屏视频。按下文画面内容识别各镜参考图，按秒连续表演。",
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
    return dict(end=end, resume_shot=resume, bundle=str(bundle), zip=archive, next_step="opening-video")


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
    entry = status(p)["artifacts"].get("opening_plan")
    if not entry or not entry["valid"]:
        raise ValueError("Run opening-plan against the current images and narration first")
    end = read(p / PLAN)["end"]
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
