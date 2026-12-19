"""File-level verification, explicit new-draft installation and review of rendered media."""
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid

from core import read, digest, tool
from direction import PATHS, moves_horizontally, scene_offset_y, settings, timeline
from draft import verify_legacy_subtitles
from reading_review import captions


def audit_pan_focus(sid, motion, seg, scene_y):
    """Check serialized image keys, including the zero X at the start of a focus move."""
    prefix = f"Draft audit: {sid} ({motion})"
    transform = seg.get("clip", {}).get("transform", {})
    if any(transform.get(axis) != 0 for axis in ("x", "y")):
        raise ValueError(f"{prefix}: use neutral static XY and paired position keys")
    points = PATHS[motion]
    end = seg["target_timerange"]["duration"] - 1
    expected = {
        "KFTypePositionX": [x for _, x in points],
        "KFTypePositionY": [scene_y, scene_y],
        "KFTypeScaleX": [scale for scale, _ in points],
    }
    for prop, values in expected.items():
        tracks = [t for t in seg.get("common_keyframes", []) if t.get("property_type") == prop]
        keys = tracks[0].get("keyframe_list", []) if len(tracks) == 1 else []
        if [k.get("time_offset") for k in keys] != [0, end]:
            raise ValueError(f"{prefix}: missing or mistimed {prop} endpoints")
        for key, value in zip(keys, values):
            actual = key.get("values")
            if (key.get("curveType") != "Line" or not isinstance(actual, list) or len(actual) != 1
                    or type(actual[0]) not in (int, float) or not math.isclose(actual[0], value, abs_tol=1e-7)):
                raise ValueError(f"{prefix}: incorrect {prop} at {key['time_offset']}")


def audit_draft(project, folder=None):
    if folder is None:
        item = read(project/"project_state.json")["artifacts"]["draft"]
        folder = (project/item["file"]).parent
    folder = folder.resolve()
    doc = read(folder/"draft_content.json")
    tracks = {t["name"]: t["segments"] for t in doc["tracks"]}
    assets = {m["id"]: Path(m["path"]) for kind in ("videos","audios")
              for m in doc["materials"][kind]}
    fps = doc["fps"]
    total = doc["duration"]
    frame = 1e6/fps
    def require(valid, note):
        if not valid:
            raise ValueError("Draft audit: " + note)

    def match(seg, file):
        require(digest(assets[seg["material_id"]]) == digest(project/file), str(file))

    require(len(tracks)==len(doc["tracks"]), "duplicate track name")
    require("Brand seal" in tracks, "missing seal")
    canvas = doc["canvas_config"]
    vertical = None
    if canvas["height"] > canvas["width"]:
        require("Vertical frame" in tracks, "missing vertical frame")
        vertical = read(Path(__file__).resolve().parents[1]/"configs/defaults.json")["vertical"]
    scene_y = scene_offset_y(vertical, canvas["height"])
    for path in assets.values():
        require(path.resolve().parent == (folder/"materials").resolve()
                and path.is_file() and path.stat().st_size, f"missing or external {path.name}")
    for name in ("Images","Chapter bar","Chapter progress","Vertical frame","Brand seal"):
        if name not in tracks and name != "Images":
            continue
        end = 0
        for segment in tracks[name]:
            span = segment["target_timerange"]
            require(span["start"] == end and span["duration"]>0, name+" gap or overlap")
            end += span["duration"]
        require(end == total, name+" incomplete")
    audio = read(project/"audio/final.json")
    require(0 <= total - round(audio["duration"]*1e6) < frame+1, "total length")
    narration = tracks["Narration"]
    require(len(narration)==1 and narration[0]["target_timerange"]["start"]==0, "narration count or start")
    require(abs(narration[0]["target_timerange"]["duration"]-audio["duration"]*1e6)<frame, "audio length")
    match(narration[0], audio["file"])
    images = tracks["Images"]
    opening_end = 0
    opening_path = project/"opening/video.json"
    first = assets[images[0]["material_id"]]
    from opening import opening_policy
    opening = read(opening_path) if opening_path.is_file() and opening_policy(project).get("mode") != "static" else None
    dynamic = bool(opening and first.suffix.lower()==".mp4" and
                   (project/opening["video"]).is_file() and digest(first)==digest(project/opening["video"]))
    if dynamic:
        match(images[0], opening["video"])
        span = images[0]["target_timerange"]
        opening_end = span["duration"]
        require(abs(opening_end-opening["end"]*1e6) <= frame/2+1, "opening trim")
        if opening.get("ambience"):
            fx = tracks.get("Opening ambience", [])
            require(len(fx)==1 and fx[0]["target_timerange"]==span, "ambience timing")
            match(fx[0], opening["ambience"])
    expected_audio = 1 + int(bool(dynamic and opening.get("ambience")))
    require(sum(len(t["segments"]) for t in doc["tracks"] if t["type"]=="audio")==expected_audio, "extra audio")
    board = read(project/"storyboard.json")
    plan, _ = settings(project)
    scenes = timeline(board["shots"], plan, opening_end, fps)
    require(len(scenes) == len(images)-int(dynamic), "scene count")
    checked_moves = 0
    for (shot, start, end, motion), seg in zip(scenes, images[int(dynamic):]):
        require(seg["target_timerange"]=={"start":start,"duration":end-start}, f"cut {shot['id']}")
        match(seg, plan.get("inserts",{}).get(shot["id"],shot["image"]))
        if motion != "video" and moves_horizontally(motion):
            audit_pan_focus(shot["id"], motion, seg, scene_y)
            checked_moves += 1
    if (project/"subtitles/chapter_timeline.json").is_file():
        chapters = read(project/"subtitles/chapter_timeline.json")["chapters"]
        require("Chapter progress" in tracks, "missing chapter progress")
        require(len(tracks.get("Chapter bar", [])) == len(chapters), "chapter count")
        for chapter, seg in zip(chapters, tracks["Chapter bar"]):
            require(abs(seg["target_timerange"]["start"]-chapter["start"]*1e6)<frame+1, "chapter time")
    if read(project/"book.json").get("subtitles", True):
        verify_legacy_subtitles(folder/"draft_content.json", captions(project), fps)
    return {"folder":str(folder),"files":len(assets), "duration":total/1e6,
            "opening_end":opening_end/1e6,"resume":scenes[0][0]["id"] if scenes else None,
            "tracks":{name:len(rows) for name,rows in tracks.items()},
            "pan_focus_checked":checked_moves,
            "file_review":"通过","in_app_review":"待剪映内检查"}


def install(project, target):
    """Install only into a new local folder. Never edit the editor's library index."""
    from core import status
    target = target.resolve()
    if target.exists() or not target.parent.is_dir():
        raise ValueError("Select a new draft folder under an existing library")
    artifacts = status(project)["artifacts"]
    item = artifacts["draft"]
    if (any(not v["valid"] for k,v in artifacts.items() if not k.startswith("opening_")) or
            ((project/"direction.json").exists() and "direction.json" not in item["inputs"])):
        raise ValueError("Regenerate stale draft before installation")
    if (project/"images/review.json").is_file():
        from core import images
        images(project)
    src = (project/item["file"]).resolve().parent
    if target.is_relative_to(src) or not src.is_relative_to(project.resolve()):
        raise ValueError("Select a new draft folder under an existing library")
    audit_draft(project, src)
    doc, meta = read(src/"draft_content.json"), read(src/"draft_meta_info.json")
    key = str(uuid.uuid4()).upper()
    doc.update(id=key, name=target.name)
    for kind in ("videos","audios"):
        for asset in doc["materials"][kind]:
            asset["path"] = str(target/"materials"/Path(asset["path"]).name)
    now = time.time_ns()//1000
    meta.update(draft_name=target.name, draft_id=key, draft_fold_path=target.as_posix(),
                draft_root_path=target.parent.as_posix(), tm_duration=doc["duration"],
                tm_draft_create=now, tm_draft_modified=now)
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp)/"draft"
        (staged/"materials").mkdir(parents=True)
        for file in (src/"materials").iterdir():
            if not file.is_file() or file.is_symlink():
                raise ValueError(f"Unexpected material: {file.name}")
            copy = staged/"materials"/file.name
            shutil.copy2(file,copy)
            if digest(copy)!=digest(file):
                raise ValueError(f"Failed to copy {file.name}")
        for name, body in (("draft_content.json",doc),("draft_meta_info.json",meta)):
            with (staged/name).open("x",encoding="utf-8") as handle:
                json.dump(body,handle,ensure_ascii=False)
        staged.rename(target)
    return audit_draft(project,target)


def probe(video):
    data = json.loads(subprocess.check_output([tool("ffprobe"),"-v","error","-show_streams",
                         "-show_format","-of","json",str(video)]))
    streams = data["streams"]
    visual = next((t for t in streams if t["codec_type"]=="video"
                   and not t.get("disposition",{}).get("attached_pic")),None)
    sound = [t for t in streams if t["codec_type"]=="audio"]
    if visual is None:
        raise ValueError("Expected video stream")
    length = float(data["format"]["duration"])
    if not math.isfinite(length) or length<=0:
        raise ValueError("Invalid video duration")
    return {"file":video.name, "size":[visual["width"],visual["height"]], "duration":length,
            "video_duration":float(visual.get("duration",length)), "audio_tracks":len(sound),
            "audio_duration":float(sound[0].get("duration",length)) if sound else None,
            "audio_offset":float(sound[0].get("start_time",0))-float(visual.get("start_time",0)) if sound else None}


def check_video(p, file):
    info = probe(file)
    audio = read(p/"audio/final.json")
    flags = []
    chapters = []
    timeline_file = p/"subtitles/chapter_timeline.json"
    if timeline_file.is_file():
        table = read(timeline_file)
        if table.get("audio_sha256")!=audio["sha256"] or table.get("script_sha256")!=digest(p/"script.md"):
            flags.append("章节表与最终配音或文稿版本不符")
        for row in table["chapters"]:
            t = row["start"]
            if t >= info["video_duration"]:
                flags.append(f"章节起点超出导出画面范围 {row['title']}")
            else:
                chapters.append({"title":row["title"],"start":t,
                                 "review":[max(0,t-1),min(info["video_duration"],t+2)]})
    if abs(info["duration"]-audio["duration"]) > .1:
        flags.append("时长与最终音频不一致，重新核对章节与片头片尾")
    if info["audio_tracks"]!=1:
        flags.append("检查音轨数量")
    if info["audio_tracks"] and (abs(info["audio_offset"])>.08 or
            abs(info["audio_duration"]-info["video_duration"])>.1):
        flags.append("音视频起点或时长差异")
    command = [tool("ffmpeg"),"-nostdin","-hide_banner","-nostats","-xerror","-i",str(file),
               "-vf","scale=384:-2,blackdetect=d=0.12:pix_th=0.10,freezedetect=n=-55dB:d=6"]
    if info["audio_tracks"]:
        command += ["-af","silencedetect=noise=-55dB:d=3,ebur128=peak=true:framelog=verbose"]
    log = subprocess.run(command+["-f","null","-"],check=True,capture_output=True,
                         text=True,encoding="utf8",errors="replace").stderr
    events = re.findall(r"(?:black_start:|freeze_start:|silence_start:).*",log)
    peaks = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS",log)
    if peaks and float(peaks[-1])>=0:
        flags.append("峰值达到或超过 0 dBTP")
    if events:
        flags.append("复核黑帧、静止和静音区间，允许剧情停顿")
    return {**info,"sha256":digest(file),"chapter_review":chapters,"flags":flags,"events":events,"peak_dbtp":peaks[-1] if peaks else None,
            "needs_visual_review":["首尾与章节切换","字幕遮脸、越界或错位","实际人声同步","静止和重复镜头"]}


def opening_review(project, manifest):
    from opening import require_dynamic, opening_policy
    require_dynamic(opening_policy(project))
    plan = read(project/"opening/plan.json")
    entries = read(manifest)["clips"]
    if len(entries)!=len(plan["clips"]):
        raise ValueError("Supply one reviewed file for every planned opening group")
    rows = []
    seen = set()
    for i, (row, group) in enumerate(zip(entries,plan["clips"]),1):
        file = (manifest.parent/row["file"]).resolve()
        meta = probe(file)
        key = digest(file)
        if key in seen or row["group"] != i:
            raise ValueError(f"Duplicate or out-of-order opening group {i}")
        seen.add(key)
        a,b = row.get("in",0),row.get("out",meta["video_duration"])
        if not 0<=a<b<=meta["video_duration"]+.001:
            raise ValueError(f"Bad opening trim at group {i}")
        target = group["end"]-group["start"]
        rows.append({**meta,"group":i,"sha256":key,"source_range":[a,b],
                     "target":[group["start"],group["end"]],"speed_for_continuous_take":(b-a)/target,
                     "check_framing":meta["size"][0]*9!=meta["size"][1]*16,
                     "notes":row.get("notes","")})
    return {"clips":rows,"end":plan["end"],"resume":plan["resume_shot"],
            "review":["前 3 秒的冲突与第一处动作","人物、手、重力和跨组视线","逐段黑边、音轨分离、环境声",
                      "按表演选切点，核听原混音与首张静帧的完整下一句"]}
