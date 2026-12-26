"""Continuous image generation, then one versioned comparison and user handoff."""
from collections import Counter
from difflib import SequenceMatcher
from html import escape
from urllib.parse import quote
import re

from PIL import Image
from core import read, save, digest, validate
from direction import CONFIG

LOG = "images/review.json"
USABLE = {"generated", "approved"}
CHECKS = {
    "hands": "左右手、手指数、握持与遮挡",
    "body": "脸和后脑、肢体数量、腿脚、关节、重心与地面接触",
    "interaction": "手与衣袖或物品的接触、人物比例、视线与透视",
    "continuity": "角色年龄、长相、服装、空间和上镜延续",
    "event": "本镜新增的可见叙事信息",
}


def pilot(shots, count):
    """Prefer a diverse pilot and return it in dependency order."""
    by_id = {s["id"]: s for s in shots}
    order = []
    visiting = set()

    def include(sid):
        if sid in visiting or sid not in by_id:
            raise ValueError(f"Invalid or cyclic shot reference: {sid}")
        if sid in order:
            return
        visiting.add(sid)
        for ref in by_id[sid].get("planned_reference_shots", []):
            include(ref)
        visiting.remove(sid)
        order.append(sid)

    for test in (
        lambda s: bool(s.get("is_reference")),
        lambda s: bool(re.search("拉|抢|抱|跪|搀|递|揪|推|扭打", s.get("event") or s.get("narration", ""))),
        lambda s: len(s.get("role_ids", [])) >= 2,
        lambda s: "近景" in s.get("shot_size", "") or "特写" in s.get("shot_size", ""),
        lambda s: s.get("type") == "atmosphere",
        lambda s: s.get("type") == "conflict",
    ):
        first = next((s for s in shots if s["id"] not in order and test(s)), None)
        if first:
            include(first["id"])
    for shot in shots:
        include(shot["id"])
    return order[:count], order


def fingerprint(file):
    with Image.open(file) as im:
        sample = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        values = sample.tobytes()
    bits = sum((values[y*9+x] > values[y*9+x+1]) << (y*8+x)
               for y in range(8) for x in range(8))
    return bits, sum(values)//72


def load_log(p):
    return read(p/LOG) if (p/LOG).is_file() else {"reviews": {}, "paused": False}


def bound_image(p, shot):
    if not shot.get("image"):
        return None
    path = (p/shot["image"]).resolve()
    if not path.is_relative_to(p.resolve()) or not path.is_file():
        raise ValueError(f'Missing or external image for {shot["id"]}')
    return path


def similarity(p, shots, cfg):
    """Compare all pairs, including non-adjacent shots. Never decide a redraw."""
    signatures, events, issues = {}, {}, []
    for shot in shots:
        sid = shot["id"]
        file = bound_image(p, shot)
        if file:
            bits, light = fingerprint(file)
            for other, (prior, mean) in signatures.items():
                distance = (bits ^ prior).bit_count()
                if distance <= cfg["max_dhash_distance"] and abs(light - mean) < 24:
                    issues.append(["similar_image", other, sid, distance])
            signatures[sid] = (bits, light)
        event = re.sub(r"\W", "", shot.get("event") or shot.get("narration", ""))
        if event:
            for other, previous in events.items():
                matcher = SequenceMatcher(None, previous, event, autojunk=False)
                if matcher.quick_ratio() >= cfg["event_similarity"] and matcher.ratio() >= cfg["event_similarity"]:
                    issues.append(["similar_event", other, sid])
            events[sid] = event
    return issues


def comparison_page(rows, issues):
    """Link only flagged pairs to their local originals. No per-shot thumbnails."""
    pairs = {}
    for reason, left, right, *score in issues:
        label = f"画面近似 · 差值 {score[0]}" if reason == "similar_image" else "事件相似"
        pairs.setdefault((left, right), []).append(label)
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>全片近似画面对照</title><style>body{margin:3% auto;max-width:1280px;'
             'padding:0 3%;background:#15191e;color:#eee;font:16px/1.6 system-ui}'
             'h1{font-size:1.5rem}h2{font-size:1rem;color:#f4c785}section{display:flex;gap:2%}'
             'figure{width:49%;margin:0}img{width:100%;display:block}figcaption{padding:.4em 0}'
             '</style><body><h1>全片近似画面对照</h1>',
             f'<p>共 {len(rows)} 镜，列出 {len(pairs)} 对候选。点击查看原图，按镜号反馈要重画的画面。</p>']
    for ids, reasons in pairs.items():
        parts.append('<h2>' + ' · '.join(reasons) + '</h2><section>')
        for sid in ids:
            href = '../../' + quote(rows[sid]['image'].replace('\\', '/'))
            parts.append(f'<figure><a href="{href}"><img loading="lazy" src="{href}" alt="{escape(sid)}">'
                         f'</a><figcaption>{escape(sid)}</figcaption></figure>')
        parts.append('</section>')
    return ''.join(parts) + '</body></html>'


def comparison_path(version):
    return f"images/comparisons/{version}.json"


def current_comparison(p, version, cfg):
    name = comparison_path(version)
    path = p/name
    if not path.is_file():
        return None
    report = read(path)
    if report["board_sha256"] != version or report["settings"] != cfg:
        return None
    preview = path.with_suffix(".html") if report["issues"] else None
    if preview and not preview.is_file():
        return None
    return {"report": name, "preview": preview.relative_to(p).as_posix() if preview else None,
            "pairs": len({(a,b) for _,a,b,*_ in report["issues"]})}


def audit(p, change=None):
    """Only compare after the complete set has been bound, once per version."""
    if change is not None:
        review_update(p, change)
    work = inventory(p)
    version = work["board_sha256"]
    if version and change is None and not work["paused"]:
        path = p/comparison_path(version)
        cfg = read(CONFIG)["images"]
        if not work["comparison"]:
            findings = similarity(p, read(p/"storyboard.json")["shots"], cfg)
            save(path, {"board_sha256": version, "settings": cfg, "issues": findings})
            if findings:
                path.with_suffix(".html").write_text(comparison_page(work["shots"], findings), encoding="utf8")
            work["comparison"] = current_comparison(p, version, cfg)
        work["issues"].extend(read(path)["issues"])
    queue(p, work)
    return work


def confirm(p, report):
    """Record an explicit user decision for the exact comparison they saw."""
    from core import status
    work = inventory(p)
    comparison = work["comparison"]
    if work["paused"] or not comparison or report.resolve() != (p/comparison["report"]).resolve():
        raise ValueError("Run image-audit and confirm the current complete image set")
    if not status(p)["artifacts"]["storyboard"]["valid"]:
        raise ValueError("Stale storyboard inputs")
    version = work["board_sha256"]
    log = load_log(p)
    if not work["user_confirmed"]:
        log["confirmed_board_sha256"] = version
        save(p/LOG, log)
        work["user_confirmed"] = True
    state_file = p/"STORY_PROJECT.json"
    if state_file.is_file():
        state = read(state_file)
        if state.get("images_checked_by_user") != version:
            save(state_file, {**state, "images_checked_by_user": version})
    queue(p, work)
    return {"images_checked_by_user": version, "total": work["total"]}


def review_update(p, change):
    """Record visual judgements. Never mark a generated file reviewed automatically."""
    if not isinstance(change,dict) or not change or set(change)-{"paused","reviews"}:
        raise ValueError("Provide reviews or a paused flag")
    board = read(p/"storyboard.json")
    shots = {s["id"]: s for s in board["shots"]}
    log = load_log(p)
    if "paused" in change:
        if type(change["paused"]) is not bool:
            raise ValueError("paused must be true or false")
        log["paused"] = change["paused"]
    for sid, row in change.get("reviews", {}).items():
        if sid not in shots or row.get("state") not in ("approved", "redo"):
            raise ValueError(f"Invalid review for {sid}")
        file = bound_image(p, shots[sid])
        if not file or digest(file) != row.get("sha256"):
            raise ValueError(f"Review does not match current image: {sid}")
        if row["state"] == "approved" and not all(
                row.get("checks", {}).get(k) in ("pass", "not_visible") for k in CHECKS):
            raise ValueError(f"Missing visual checks: {sid}")
        if row["state"] == "approved" and row["checks"]["event"] != "pass":
            raise ValueError(f"Review the visible event: {sid}")
        if row["state"] == "redo" and not str(row.get("reason", "")).strip():
            raise ValueError(f"Record the redraw reason: {sid}")
        if row["state"] == "redo":
            log.pop("confirmed_board_sha256", None)
        history = log["reviews"].setdefault(sid, [])
        entry = {**row, "file": shots[sid]["image"]}
        if not history or history[-1] != entry:
            history.append(entry)
    if not (p/LOG).is_file() or read(p/LOG)!=log:
        save(p/LOG, log)


def inventory(p, *, compare=False, verified=None):
    board = read(p/"storyboard.json")
    validate(board)
    shots = board["shots"]
    cfg = read(CONFIG)["images"]
    sample, order = pilot(shots, cfg["pilot_count"])
    log = load_log(p)
    # Prior approved manifests remain usable, but only for byte-identical files.
    state = read(p/"STORY_PROJECT.json") if (p/"STORY_PROJECT.json").is_file() else {}
    manifest = state.get("image_manifest")
    legacy = {}
    if manifest and (p/manifest).resolve().is_relative_to(p.resolve()) and (p/manifest).is_file():
        legacy = read(p/manifest).get("adopted", {})
    rows, hashes = {}, {}
    issues = []
    for shot in shots:
        sid = shot["id"]
        file = bound_image(p, shot)
        key = (verified[sid] if verified is not None else digest(file)) if file else None
        history = log["reviews"].get(sid, [])
        row = history[-1] if history else {}
        decision = "pending"
        if key:
            # A checked file is usable as a reference, but has no visual verdict.
            decision = "generated" if shot.get("image_sha256") == key else "review"
            if row and row.get("sha256") == key:
                decision = row["state"]
            elif (not row and not board.get("visual_review_required") and
                  legacy.get(sid, {}).get("sha256") == key and legacy[sid].get("visual_review") == "accepted"):
                decision = "approved"
            if shot.get("image_sha256") and key != shot["image_sha256"]:
                decision = "review"
                issues.append(["changed", sid])
            if key in hashes:
                issues.append(["duplicate", hashes[key], sid])
            hashes[key] = sid
        rows[sid] = {"state": decision, "sha256": key, "image": shot.get("image"),
                     "replaced": list(dict.fromkeys(r["file"] for r in history if r["sha256"] != key))}
        if decision == "redo":
            rows[sid]["reason"] = row["reason"]
    by_id = {s["id"]: s for s in shots}
    for sid in order:
        refs = by_id[sid].get("planned_reference_shots", [])
        rows[sid]["blocked_by"] = [ref for ref in refs if rows[ref]["state"] not in USABLE]
        rows[sid]["references"] = [rows[ref]["image"] for ref in refs if rows[ref]["state"] in USABLE]
    # Keep the suggested sample for explicit preview requests, never as a barrier.
    jobs = [sid for sid in order if not rows[sid]["blocked_by"] and rows[sid]["state"] in ("pending","redo")]
    ready = not issues and all(r["state"] in USABLE for r in rows.values())
    version = digest(p/"storyboard.json") if ready else None
    comparison = current_comparison(p, version, cfg) if ready else None
    confirmed = bool(version and version == log.get("confirmed_board_sha256"))
    if compare:
        issues.extend(similarity(p, shots, cfg))
    return {"pilot": sample, "pilot_pending": False, "paused": log["paused"],
            "board_sha256": version, "comparison": comparison, "user_confirmed": confirmed,
            "whole_set_review": log.get("review_mode") == "whole_set",
            "counts": dict(Counter(r["state"] for r in rows.values())), "total": len(rows),
            "next_shots": [] if log["paused"] else jobs, "issues": issues, "shots": rows,
            "checks": CHECKS}


def ready_for_draft(work):
    # Preserve archived, fully reviewed projects without requiring another handoff.
    return work["user_confirmed"] or (
        not work["whole_set_review"] and work["counts"].get("approved", 0) == work["total"])


def queue(p, review=None):
    board = read(p/"storyboard.json")
    shots = {s["id"]: s for s in board["shots"]}
    if review is None:
        review = inventory(p)
    jobs = []
    bible = p/"research/visual-bible.json"
    roles = {row["id"]:row for row in read(bible).get("roles", [])} if bible.is_file() else {}
    from direction import settings
    art = settings(p)[0].get("art", {})
    for sid in review["next_shots"]:
        shot = shots[sid]
        jobs.append({"id": sid, "prompt": shot["prompt"], "status": review["shots"][sid]["state"],
                     "missing_roles":[k for k in shot.get("role_ids", []) if k not in roles],
                     "art":art, "roles":[roles[k] for k in shot.get("role_ids", []) if k in roles],
                     "aspect_ratio": board.get("image_aspect_ratio", "16:9"),
                     "references": review["shots"][sid]["references"],
                     "reason": review["shots"][sid].get("reason")})
    # Older releases may bind images/queue.json as immutable provenance.
    worklist = {"jobs": jobs, **review}
    path = p/"images/worklist.json"
    if not path.exists() or read(path) != worklist:
        save(path, worklist)
    inputs = read(p/"project_state.json")["artifacts"].get("storyboard", {}).get("inputs", {})
    if not any(k.replace("\\", "/") == "images/queue.json" for k in inputs):
        path = p/"images/queue.json"
        if not path.exists() or read(path) != jobs:
            save(path, jobs)
    return jobs


def bind(p, files):
    """Adopt new versioned assets without making unreviewed shots eligible for the draft."""
    from core import status, record, image_ratio_parts
    item = status(p)["artifacts"]["storyboard"]
    if not item["valid"]:
        raise ValueError("Storyboard or its inputs have changed; review before binding images")
    board = read(p/"storyboard.json")
    lookup = {s["id"]:s for s in board["shots"]}
    width, height = image_ratio_parts(board.get("image_aspect_ratio","16:9"))
    if not files:
        raise ValueError("No assets to bind")
    log = load_log(p)
    verified = {}
    for sid, name in files.items():
        if sid not in lookup or not isinstance(name,str):
            raise ValueError(f"Unknown image request: {sid}")
        shot = lookup[sid]
        file = bound_image(p,{"id":sid,"image":name})
        if not file or not file.is_relative_to((p/"images").resolve()):
            raise ValueError("Bind an existing image under images/")
        with Image.open(file) as im:
            if min(im.size)<64 or abs(im.width*height-im.height*width)>max(width,height):
                raise ValueError(f"Invalid image dimensions: {sid}")
            im.verify()
        key = digest(file)
        old = shot.get("image")
        rel = file.relative_to(p.resolve()).as_posix()
        if old:
            previous = bound_image(p, shot)
            old_key = digest(previous)
            history = log["reviews"].get(sid, [])
            if previous == file or old_key == key:
                raise ValueError(f"Use a new versioned filename for {sid}")
            if not history or history[-1]["state"] != "redo" or history[-1]["sha256"] != old_key:
                raise ValueError(f"Record the user's redo request for {sid} before replacing it")
            history.append({"state":"replaced","file":old,"sha256":old_key})
        shot.update(image=rel,image_sha256=key,status="generated")
        verified[sid] = key
    hashes=set()
    for shot in board["shots"]:
        asset = bound_image(p,shot)
        if asset:
            key=verified.get(shot["id"]) or digest(asset)
            if key in hashes or (shot.get("image_sha256") and key!=shot["image_sha256"]):
                raise ValueError("Duplicate or altered image: "+shot["id"])
            hashes.add(key)
            verified[shot["id"]] = key
    log["review_mode"] = "whole_set"
    log.pop("confirmed_board_sha256", None)
    if not (p/LOG).is_file() or read(p/LOG) != log:
        save(p/LOG,log)
    save(p/"storyboard.json",board)
    record(p,"storyboard",p/"storyboard.json",item["inputs"])
    return queue(p, inventory(p, verified=verified))
