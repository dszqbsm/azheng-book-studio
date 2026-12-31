"""Select only the evidence needed to relate a work to a local edit."""
import json
import re
from bisect import bisect_right
from pathlib import Path

from core import read
from douyin_exports import child, compact, seconds


def encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2, default=str) + "\n").encode()


def local_paths(root, request_dir, index, spec):
    existing = index.get(spec["id"], {})
    folder = existing.get("folder")
    archive = child(root / "作品档案", folder) if folder else None
    project = None
    if spec.get("project"):
        project = (request_dir / spec["project"]).resolve()
    elif existing.get("project"):
        project = (root.parent / existing["project"]).resolve()
    return archive, project


def srt_cues(text):
    def at(stamp):
        hh, mm, ss = stamp.replace(",", ".").split(":")
        return 3600 * int(hh) + 60 * int(mm) + float(ss)
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        lines = block.splitlines()
        if len(lines) >= 3:
            start, end = lines[1].split(" --> ")
            yield {"start": at(start), "end": at(end), "text": " ".join(lines[2:])}


def primary_track(project, state):
    if not project:
        return []
    name = state.get("draft_folder") or state.get("draft")
    if isinstance(name, str):
        path = child(project, name)
        if path.is_dir():
            path /= "draft_content.json"
    else:
        candidates = list((project / "draft").glob("*/draft_content.json"))
        if len(candidates) != 1:
            return []
        path = candidates[0]
    if not path.is_file() or path.name != "draft_content.json":
        return []
    doc = read(path)
    kinds = {v["id"]: v.get("type") for v in doc["materials"]["videos"]}
    track = next((t for t in doc["tracks"] if t["type"] == "video"), {})
    segments = []
    for i, segment in enumerate(track.get("segments", []), 1):
        timing = segment["target_timerange"]
        kind = kinds.get(segment["material_id"])
        segments.append({"序号": i, "开始秒": timing["start"]/1e6,
                         "结束秒": (timing["start"] + timing["duration"])/1e6,
                         "画面": {"video": "动态视频", "photo": "分镜图"}.get(kind, kind)})
    return segments


def align(samples, cues, segments):
    times = [float(c["start"]) for c in cues]
    beginnings = [s["开始秒"] for s in segments]
    rows = []
    for sample in samples:
        t = seconds(sample["时间"])
        i = bisect_right(beginnings, t) - 1
        shot = segments[i] if i >= 0 and t < segments[i]["结束秒"] else {}
        lo = max(0, bisect_right(times, t-3) - 1)
        context = "，".join(c["text"] for c in cues[lo:bisect_right(times, t+2)] if float(c["end"]) > t-3)
        row = {**sample, "秒数": t, "主轨序号": shot.get("序号"), "画面": shot.get("画面"), "字幕": context}
        if sample.get("留存") and sample.get("同类作品"):
            a, b = [str(sample[field]) for field in ("留存", "同类作品")]
            if re.fullmatch(r"\d+(\.\d+)?%", a) and re.fullmatch(r"\d+(\.\d+)?%", b):
                row["相差百分点"] = round(float(a[:-1]) - float(b[:-1]), 2)
        rows.append(row)
    return rows


def work_archive(archive, project, record, samples, warnings):
    files = {}
    if project and not (project / "STORY_PROJECT.json").is_file():
        warnings.append("未找到本期项目记录")
        project = None
    state = read(project / "STORY_PROJECT.json") if project else {}
    package = {}
    if project:
        name = state.get("publishing_package")
        paths = [child(project, name)] if name else list((project / "publishing").glob("package*.json"))
        if len(paths) == 1 and paths[0].is_file():
            package = read(paths[0])

    def take(name, old, source=None, suffix=None):
        if archive and (archive / old).is_file():
            f = child(archive, old)
        elif project and isinstance(source, str) and child(project, source).is_file():
            f = child(project, source)
        else:
            return
        if f.suffix.lower() != (suffix or Path(name).suffix.lower()):
            raise ValueError(f"档案格式错误 {name}")
        files[name] = f.read_bytes()

    take("script.md", "逐字稿_本地成片候选.md", state.get("script", "script.md"))
    take("creative_pack.json", "creative_pack.json", state.get("creative_pack", "creative_pack.json"))
    take("字幕.json", "短句字幕_本地成片候选.json", state.get("captions", "subtitles/captions.json"))
    take("字幕.srt", "短句字幕_本地成片候选.srt", state.get("srt"))
    take("章节.json", "章节时间轴.json", state.get("chapter_timeline", "subtitles/chapter_timeline.json"))
    take("四平台发布文案.txt", "四平台发布文案.txt")
    for aspect in ("3:4", "4:3"):
        label = aspect.replace(":", "x")
        cover = (package.get("covers") or state.get("covers") or {}).get(aspect)
        take(f"封面_{label}.png", f"封面_本地候选_{label}.png", cover)
    for name in ("script.md", "creative_pack.json", "字幕.json", "字幕.srt", "章节.json", "封面_3x4.png", "封面_4x3.png"):
        if name not in files:
            warnings.append("档案缺少 " + name)
    creative = json.loads(files.get("creative_pack.json", b"{}"))
    cues = json.loads(files.get("字幕.json", b"{}")).get("cues", [])
    if not cues and "字幕.srt" in files:
        cues = list(srt_cues(files["字幕.srt"].decode("utf-8-sig")))
    if cues:
        files["开头字幕_前60秒.md"] = "\n".join(
            f"- {c['start']:.2f}–{c['end']:.2f}　{c['text']}" for c in cues if c["start"] < 60
        ).encode()
    if project:
        for name in ("script.md", "creative_pack.json"):
            if name in files and (project / name).is_file() and files[name] != (project / name).read_bytes():
                warnings.append(f"当前工程 {name} 与留档不同，不关联当前分镜和草稿")
                project = None
                break
    if project:
        board = child(project, state.get("storyboard") or "storyboard.json")
        if board.is_file() and board.suffix == ".json":
            obj = read(board)
            shots = obj.get("shots", []) if isinstance(obj, dict) else obj
            files["完整分镜表.json"] = encode([{k: s[k] for k in
                ("id", "start", "end", "chapter_title", "scene", "event", "narration") if k in s} for s in shots])
    segments = primary_track(project, state)
    if not segments:
        warnings.append("未取得唯一可核的剪映主画面轨")
    opening = [s for s in segments if s["开始秒"] < 90]
    files["前90秒镜头.json"] = encode(opening)
    info = {"作品": record["作品"], "作品ID": record["作品ID"], "发布时间": record["发布时间"],
            "本地书目": creative.get("book"), "本地标题": creative.get("titles", {}).get("douyin"),
            "线上文案": record.get("列表导出", {}).get("作品名称"), "本地章节": json.loads(files.get("章节.json", b"{}")).get("chapters", [])}
    if cues:
        info["字幕结束秒"] = float(cues[-1]["end"])
        if samples and abs(info["字幕结束秒"] - seconds(samples[-1]["时间"])) > 2:
            warnings.append("留存末点与字幕时长相差超过 2 秒，暂停字幕和画面关联")
            cues, segments = [], []
    if info["线上文案"] and info["本地标题"]:
        from publishing import publication_tags
        title, tags = info["本地标题"], creative.get("tags", [])
        release_tags = publication_tags(tags)
        info["交接标签"] = tags
        info["发布包标签"] = release_tags
        candidates = {
            "极简": [title, *release_tags],
            "原标签极简": [title, *tags],
            "历史含简介": [title, creative.get("description", ""), *tags],
        }
        online = compact(info["线上文案"])
        match = next((name for name, parts in candidates.items() if compact("".join(parts)) == online), None)
        info["匹配口径"] = match
        info["发布文案核对"] = "一致" if match else "有差异"
    if info["本地章节"]:
        starts = {int(c["start"]) for c in info["本地章节"]}
        info["后台另有章起点"] = [r["时间"] for r in record.get("章节点击率", []) if seconds(r["时间"]) not in starts]
    files["发布核对.json"] = encode(info)
    return files, info, opening, align(samples, cues, segments)
