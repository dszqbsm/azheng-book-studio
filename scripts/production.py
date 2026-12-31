"""Additional studio commands for creative planning, visual review and delivery."""
from pathlib import Path
import json

from core import read, status, digest, is_literary
from voice_backend import backend as voice_backend, select as select_voice


def mismatches(root, files):
    return [name for name,key in files.items() if not (root/name).is_file() or digest(root/name)!=key]


COMMANDS = (
    "dashboard","direction","voice-backend","voice-plan","caption-align","caption-register","caption-audit","caption-apply","image-bind","image-audit",
    "image-confirm","opening-review","draft-audit","install-draft","video-qc","publish-kit","performance","collect-data",
)


def dashboard(p):
    """Use live artifacts, not a manually updated progress counter."""
    from art_review import inventory, ready_for_draft
    from publishing import validate_package
    from opening import STAGES, opening_policy
    policy = opening_policy(p)
    static = policy.get("mode") == "static"
    items = status(p, skip=STAGES if static else ())["artifacts"]
    state = read(p/"STORY_PROJECT.json") if (p/"STORY_PROJECT.json").exists() else {}
    stale = {k:v.get("changed",[]) for k,v in items.items() if not v["valid"]}
    if policy.get("mode") == "dynamic" and "opening_plan" in items and "creative_pack.json" not in items["opening_plan"]["inputs"]:
        stale.setdefault("opening_plan", []).append("creative_pack.json")
    if static and "draft" in items and "opening/video.json" in items["draft"]["inputs"]:
        stale.setdefault("draft", []).append("opening mode")
    if "draft" in items and (p/"direction.json").exists() and "direction.json" not in items["draft"]["inputs"]:
        stale.setdefault("draft",[]).append("direction.json")
    # Surface upstream changes even when derived files have not been regenerated yet.
    for name, deps in (("audio",["script"]),("captions",["audio"]),("chapter_timeline",["creative_pack","audio"]),
                       ("storyboard",["captions","audio"]),("opening_plan",["storyboard"]),
                       ("opening_video",["opening_plan"]),("draft",["storyboard","chapter_timeline","audio"])):
        if name in items:
            for dep in deps:
                if dep in stale:
                    stale.setdefault(name,[]).append(dep)
    stages = {k:("stale" if k in stale else "ready") for k in items}
    stages.setdefault("creative_pack","present" if (p/"creative_pack.json").is_file() else "missing")
    result = {"title":read(p/"book.json").get("title"),"stages":stages,"changed":stale}
    result["voice_backend"] = voice_backend(p)
    for name,file in (("captions","subtitles/captions.json"), ("chapter_timeline","subtitles/chapter_timeline.json")):
        if (p/file).exists():
            stages.setdefault(name,"present")
            result[name]=len(read(p/file)["cues" if name=="captions" else "chapters"])
    if (p/"audio/final.json").is_file():
        result["duration"]=read(p/"audio/final.json")["duration"]
    if (p/"storyboard.json").is_file():
        try:
            work=inventory(p)
            result["images"]={k:work[k] for k in ("total","counts","paused","pilot_pending","issues",
                                                   "comparison","user_confirmed")}
            result["images"]["next_shots"]=work["next_shots"][:8]
            if ready_for_draft(work) and not work["issues"]:
                stages["images"]="ready"
            elif work["paused"]:
                stages["images"]="paused"
            elif work["board_sha256"]:
                stages["images"]="awaiting_user" if work["comparison"] else "compare"
            else:
                stages["images"]="generating" if work["next_shots"] and not work["issues"] else "review"
        except (ValueError,OSError) as error:
            stages["images"]="review"
            result["image_error"]=str(error)
    if not static and (p/"opening/video.json").is_file():
        result["opening_end"]=read(p/"opening/video.json")["end"]
    if "draft" in items:
        result["draft"]=items["draft"]["file"]
    package=state.get("publishing_package")
    latest=p/"publishing/latest-kit.json"
    if latest.exists():
        kit=read(latest)
        package=kit["package"]
        result["kit"]=kit["archive"]
    if package:
        try:
            _,_,_,files=validate_package(p/package)
            stages["package"]="validated"
            result["package"]=package
            if latest.exists():
                archive=Path(kit["archive"])
                changed=mismatches(p,kit.get("inputs",{})) + mismatches(Path(kit["folder"]),kit.get("files",{}))
                if (changed or not archive.is_file() or digest(archive)!=kit["sha256"]
                        or any(kit["covers"].get(k)!=digest(v) for k,v in files.items())
                        or kit["manifest_sha256"]!=digest(p/package)):
                    stages["package"]="stale"
                    stale["package"]=changed or ["release archive or sources"]
            elif state.get("publication_review"):
                expected=read(p/state["publication_review"]).get("covers_verified",{})
                if any(expected.get(k)!=digest(v) for k,v in files.items()):
                    stages["package"]="stale"
                    stale["package"]=["covers"]
        except (ValueError,OSError,KeyError) as e:
            stages["package"]="stale"
            stale["package"]=[str(e)]
    if package and "chapter_timeline" in stale:
        stages["package"]="stale"
        stale.setdefault("package",[]).append("chapter_timeline")
    if ("draft" in items and "opening_video" in stale and
            any(f.replace("\\","/")=="opening/video.json" for f in items["draft"]["inputs"])):
        stages["draft"]="stale"
        stale.setdefault("draft",[]).append("opening_video")
    if "draft" in items and stages.get("images")!="ready":
        stages["draft"]="stale"
        stale.setdefault("draft",[]).append("images")
    image_step = {"generating": "queue", "compare": "image-audit",
                  "awaiting_user": "image-confirm"}.get(stages.get("images"), "image-audit / queue")
    steps = [("script","script"),("creative_pack","check-creative"),("audio","voice-plan"),
             ("captions","asr / caption-align / caption-register"),("chapter_timeline","chapter-timeline"),
             ("storyboard","storyboard"),("images",image_step)]
    need_opening = not static and (policy or read(p/"book.json").get("dynamic_opening") or "opening_plan" in items)
    if need_opening:
        steps.extend([("opening_plan","opening-plan"),("opening_video","opening-review / opening-video")])
    literary = is_literary(p)
    steps.append(("draft", "draft"))
    steps.append(("package", "publish-kit" if literary else "cover-review / publish-kit"))
    pending = next((cmd for stage,cmd in steps if stages.get(stage) not in
                    ("ready","present","validated")), None)
    if pending == "image-confirm":
        result["checkpoint"] = "交用户检查全部分镜图，附上已有的近似画面对照，确认后执行 image-confirm"
        pending = ("opening-plan" if need_opening
                   and stages.get("opening_plan") != "ready" else result["checkpoint"])
    if literary:
        if (not static and pending in ("opening-plan", "opening-review / opening-video", "draft")
                and stages.get("images") == "ready" and not result["images"]["user_confirmed"]
                and stages.get("storyboard") == "ready" and stages.get("opening_video") != "ready"
                and state.get("images_checked_by_user") != items["storyboard"]["sha256"]):
            result["checkpoint"] = "全部分镜图供用户检查，需要的 Gemini 素材包一并交接"
            if pending != "opening-plan":
                pending = result["checkpoint"]
        if not pending and not latest.exists():
            pending = "publish-kit"
        if stages.get("draft") == "ready":
            installed = state.get("installed_draft")
            if installed and Path(state.get("draft") or "") == Path(items["draft"]["file"]):
                result["installed_draft"] = installed
            elif not pending:
                pending = "核对现有安装记录，未安装时执行 draft-audit / install-draft"
    result["next_step"] = pending or ("交付剪映草稿和发布包" if literary else "review exported video / performance")
    return result


def run(c,p,args):
    src=args.input.resolve() if args.input else None
    dst=args.output.resolve() if args.output else None
    if c == "collect-data":
        if not src or not dst:
            raise ValueError("collect-data DATA_ROOT --input BATCH.json --output NEW_FOLDER")
        from douyin_collection import collect
        return collect(p, src, dst)
    if c in ("caption-align","caption-register","caption-apply","image-bind","image-confirm","opening-review","video-qc","publish-kit") and not src:
        raise ValueError(f"{c} requires --input")
    if c in ("install-draft","publish-kit") and not dst:
        raise ValueError(f"{c} requires --output pointing to a new folder")
    if c not in ("install-draft","publish-kit") and dst and (dst.exists() or dst.suffix.lower()!=".json"):
        raise ValueError("Choose a new JSON report path")
    if c=="dashboard":
        result=dashboard(p)
    elif c=="direction":
        from direction import report
        result=report(p)
    elif c=="voice-backend":
        result=select_voice(p, args.backend)
    elif c=="voice-plan":
        from reading_review import voice_plan
        result=voice_plan(p,src or getattr(args,"voice_history",None),
                          vertical=None if args.layout is None else args.layout=="vertical",
                          backend=getattr(args,"backend",None))
    elif c=="caption-align":
        from reading_review import align_script
        result=align_script(p,src)
    elif c=="caption-register":
        from reading_review import register_captions
        result=register_captions(p,src)
    elif c=="caption-apply":
        from reading_review import apply_splits
        result=apply_splits(p,src)
    elif c=="caption-audit":
        from reading_review import caption_audit
        result=caption_audit(p,src)
    elif c=="image-bind":
        from art_review import bind
        result=bind(p,read(src)["files"])
    elif c=="image-audit":
        from art_review import audit
        result=audit(p,read(src) if src else None)
    elif c=="image-confirm":
        from art_review import confirm
        result=confirm(p,src)
    elif c=="opening-review":
        from delivery import opening_review
        result=opening_review(p,src)
    elif c=="draft-audit":
        from delivery import audit_draft
        result=audit_draft(p,src)
    elif c=="install-draft":
        from delivery import install
        return install(p,dst)
    elif c=="video-qc":
        from delivery import check_video
        result=check_video(p,src)
    elif c=="publish-kit":
        from release_kit import kit
        return kit(p,src,dst)
    elif c=="performance":
        from release_kit import performance
        result=performance(p,src)
    else:
        raise ValueError("Unknown production command")
    if dst:
        dst.parent.mkdir(exist_ok=True,parents=True)
        with dst.open("x",encoding="utf8") as out:
            json.dump(result,out,ensure_ascii=False,indent=2,allow_nan=False)
        return {"report":str(dst)}
    return result
