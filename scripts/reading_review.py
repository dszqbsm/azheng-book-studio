"""Pronunciation planning and evidence-based subtitle review, registration and splitting."""
import math
import re
import statistics
from difflib import SequenceMatcher
from pathlib import Path

from PIL import ImageFont
from core import read, digest, defaults, hanzi_budget, validate_target_minutes
from direction import CONFIG
from publishing import read_creative_pack
from subtitles import clean_cues, validate_short_cues
from voice_backend import backend as voice_backend, profile_for


def captions(p):
    doc = read(p/"subtitles/captions.json")
    audio = read(p/"audio/final.json")
    if (doc.get("audio_sha256") != audio["sha256"] or doc.get("script_sha256") != digest(p/"script.md")):
        raise ValueError("Subtitle version mismatch")
    cues = clean_cues(doc)["cues"]
    if not cues or cues[-1]["end"] > audio["duration"] + 1/30:
        raise ValueError("Subtitle coverage outside audio")
    validate_short_cues(cues)
    return cues


def voice_plan(p, history=None, *, vertical=None, review_audio=True, backend=None):
    config = defaults()
    if vertical is None:
        vertical = config.get("default_layout", "horizontal") == "vertical"
    pack, _, sections = read_creative_pack(p, require_screen_copy=vertical)
    text = "".join(sections)
    count = len(re.findall(r"[\u4e00-\u9fff]", text))
    name = voice_backend(p, backend)
    profile = profile_for(name)
    voice, speed = profile["voice_id"], profile["voice_settings"]["speed"]
    guard = config["duration_guardrails"]
    lower, upper = guard["min_minutes"], guard["max_minutes"]
    if history is None and (p/"voice_history.json").is_file():
        history = p/"voice_history.json"
    samples = []
    for row in (read(history) if history else []):
        if row["voice_id"] == voice and row["speed"] == speed:
            rate = row["hanzi"] * 60 / row["seconds"] if row["seconds"] > 0 else 0
            if not math.isfinite(rate) or rate <= 0:
                raise ValueError("Invalid voice history sample")
            samples.append(rate)
    cpm = statistics.median(samples) if samples else config["hanzi_per_minute"]
    minutes = count / cpm

    def duration_status(value):
        return "too_short" if value < lower else "too_long" if value > upper else "ok"

    state = read(p/"STORY_PROJECT.json") if (p/"STORY_PROJECT.json").exists() else {}
    cues = captions(p) if review_audio and (p/"subtitles/captions.json").exists() else []
    names = pack.get("narration_notes", {}).get("pronunciation_hints", [])
    checks = []
    for hint in names:
        term = re.split(r"[（(:：\s]", hint, 1)[0]
        checks.append({"hint": hint, "occurrences": text.count(term),
                       "listen": [[c["start"], c["end"]] for c in cues if term in c["text"]]})
    duration = read(p/"audio/final.json")["duration"] if review_audio and (p/"audio/final.json").is_file() else None
    target = pack["book"].get("target_minutes")
    if target is None:
        book = read(p/"book.json") if (p/"book.json").is_file() else {}
        target = book.get("minutes", guard["default_minutes"])
    result = {"voice_backend": name, "voice_id": voice, "model_id": profile["model_id"], "speed": speed,
              **hanzi_budget(count, config),
              "hanzi": count, "matched_samples": len(samples), "hanzi_per_minute": round(cpm, 2),
              "estimated_seconds": round(minutes*60, 2), "estimated_minutes": round(minutes, 4),
              "guardrail_minutes": [lower, upper], "duration_status": duration_status(minutes),
              "target_minutes": target,
              "duration_policy": state.get("duration_policy", "guarded"), "pronunciation": checks}
    notice = validate_target_minutes(target)
    if notice:
        result["target_minutes_warning"] = notice
    if duration is not None:
        result["actual_minutes"] = round(duration/60, 4)
        result["actual_duration_status"] = duration_status(duration/60)
    metadata = state.get("voice_metadata")
    if duration and metadata and (p/metadata).resolve().is_relative_to(p.resolve()) and (p/metadata).is_file():
        info = read(p/metadata)
        profile = info["profile"]
        if (info.get("voice_backend","doubao") == name and profile["voice_id"] == voice
                and info.get("script_sha256") == digest(p/"script.md") and not info.get("repair")
                and abs(info.get("duration",0) - duration) <= .1):
            result["actual_sample"] = dict(voice_id=profile["voice_id"], speed=profile["voice_settings"]["speed"],
                                           hanzi=count, seconds=duration)
    return result


def normalize(text):
    return "".join(c for c in text if c.isalnum())


def aligned_letters(p, raw, source):
    """Expose only exact ASR matches at distinct token starts. Never interpolate times."""
    audio = read(p/"audio/final.json")
    if raw.get("audio_sha256") != audio["sha256"] or raw.get("script_sha256") != digest(p/"script.md"):
        raise ValueError("ASR evidence is not bound to this narration and script")
    letters, evidence = [], {}
    previous = -1
    chunks = raw.get("chunks")
    if not isinstance(chunks,list) or not chunks:
        raise ValueError("Expected ASR chunks with token timestamps")
    for ci, chunk in enumerate(chunks):
        if not isinstance(chunk,dict) or not all(isinstance(chunk.get(k),list) for k in ("tokens","timestamps")):
            raise ValueError(f"Missing token timestamps in chunk {ci}. Review the original Coli output.")
        offset = chunk.get("offset", 0)
        if len(chunk["tokens"]) != len(chunk["timestamps"]):
            raise ValueError(f"Mismatch between tokens and times in chunk {ci}")
        for ti, (token, relative) in enumerate(zip(chunk["tokens"], chunk["timestamps"])):
            t = round(offset + relative, 6)
            if not math.isfinite(t):
                raise ValueError("Non-finite ASR timestamp")
            if t < chunk.get("central_start", 0) or t >= chunk.get("central_end", audio["duration"]):
                continue
            if not 0 <= t < audio["duration"] or t < previous:
                raise ValueError("Invalid ASR token order")
            word = normalize(token)
            if word and t > previous:
                evidence[len(letters)] = {"chunk": ci, "token_index": ti, "token": token, "time": t}
            letters.extend(word)
            previous = t
    recognized = "".join(letters)
    if not recognized:
        raise ValueError("Empty ASR evidence")
    matched, differences = {}, []
    for tag, i, j, a, b in SequenceMatcher(None, source, recognized, autojunk=False).get_opcodes():
        if tag == "equal":
            for n in range(a, b):
                if n in evidence:
                    matched[i+n-a] = evidence[n]
        else:
            differences.append({"offset": i, "expected": source[i:j], "heard_by_asr": recognized[a:b]})
    return matched, differences


def split_candidates(text, base, start, end, aligned, cfg, terms, measure, width):
    # Split at grammatical boundaries only. One uncertain clause leaves the cue for review.
    if len(text) <= cfg["max_chars"] and measure(text) <= width:
        return []
    protected = set()
    for match in re.finditer(r'“[^”]+”|「[^」]+」|《[^》]+》|[0-9０-９]+[年月日岁分秒]?|[A-Za-z]+', text):
        protected.update(range(match.start()+1, match.end()))
    for name in terms:
        for match in re.finditer(re.escape(name), text):
            protected.update(range(match.start()+1, match.end()))
    cuts = []
    for i in range(2, len(text)-1):
        if i in protected or text[i-1] in "却也便又" or not (text[i-1] in "”」》" or text[i] in "“「《"
                or text.startswith(("却","还","就","才","又","也","而","根本","更","因为","已经","当成",
                                    "从来","为什么","突然","重新","最终","都","以及","结果","原来","只好"), i)):
            continue
        proof = aligned.get(base + len(normalize(text[:i])))
        if proof and start < proof["time"] < end:
            cuts.append((i, proof))
    # Lowest cost complete partition. Retain the original start and end.
    paths = {0: (0, [], start)}
    for right, proof in cuts + [(len(text), {"time": end})]:
        choices = []
        for left, (score, parts, t) in paths.items():
            line = text[left:right]
            dt = proof["time"] - t
            if (len(line) > cfg["max_chars"] or measure(line) > width or
                    dt < cfg["min_seconds"] or len(normalize(line))/dt > cfg["max_cps"]):
                continue
            segment = {"start": t, "end": proof["time"], "text": line}
            if right != len(text):
                segment["end_evidence"] = proof
            choices.append((score + 1 + (1-len(line)/cfg["max_chars"])**2, parts+[segment], proof["time"]))
        if choices:
            paths[right] = min(choices, key=lambda x:x[0])
    return paths.get(len(text), (None, []))[1]


def caption_audit(p, evidence=None):
    cfg = read(CONFIG)["reading"]
    cues = captions(p)
    source = "".join(normalize(c["text"]) for c in cues)
    aligned, differences = aligned_letters(p, read(evidence), source) if evidence else ({}, [])
    terms = []
    if (p/"creative_pack.json").is_file():
        pack, _, sections = read_creative_pack(p)
        if normalize("".join(sections)) != source:
            raise ValueError("Displayed text differs from approved narration. Review ASR alignment.")
        terms = [re.split(r"[（(:：\s]", h, 1)[0] for h in pack.get("narration_notes", {}).get("pronunciation_hints", [])]
    bible = p/"research/visual-bible.json"
    if bible.exists():
        terms += [role["name"].split("·")[0] for role in read(bible).get("roles", []) if role.get("name")]
    font_file = Path("C:/Windows/Fonts/msyhbd.ttc")
    font = ImageFont.truetype(str(font_file), cfg["estimated_font_px"]) if font_file.exists() else None
    width = cfg["screen_width_px"] * cfg["max_line_ratio"]
    def measure(text):
        return font.getlength(text) if font else len(text) * cfg["estimated_font_px"]
    rows, offset = [], 0
    for i, cue in enumerate(cues, 1):
        line, start, end = cue["text"], cue["start"], cue["end"]
        dt = end - start
        rate = len(normalize(line)) / dt
        issues = [k for k,v in (("long",len(line)>cfg["max_chars"]), ("flash",dt+1e-6<cfg["min_seconds"]),
                                 ("fast",rate>cfg["max_cps"]), ("wrap", measure(line)>width)) if v]
        if issues:
            proposals = split_candidates(line, offset, start, end, aligned, cfg, terms, measure, width)
            rows.append({"cue": i, **cue, "cps": round(rate, 2), "estimated_width_px": round(measure(line)),
                         "issues": issues, "proposed": proposals})
        offset += len(normalize(line))
    return {"total": len(cues), "limits": cfg, "counts": {tag:sum(tag in r["issues"] for r in rows)
            for tag in ("long","flash","fast","wrap")}, "proposed":sum(bool(r["proposed"]) for r in rows),
            "cues_sha256":digest(p/"subtitles/captions.json"), "evidence_sha256":digest(evidence) if evidence else None,
            "review":rows, "asr_differences":differences}


def align_script(p, input_file):
    """Suggest required cue starts, retaining unresolved positions for listening."""
    from subtitles import caption_boundaries, clean_ending

    _, _, sections = read_creative_pack(p)
    source = "\n".join(sections)
    raw = read(input_file)
    evidence, differences = aligned_letters(p, raw, normalize(source))
    cuts, remove = caption_boundaries(source)
    offsets = sorted({0, len(source), *(i for i,_ in cuts)})
    rows, offset = [], 0
    for start, stop in zip(offsets, offsets[1:]):
        text = clean_ending("".join(source[i] for i in range(start,stop) if i not in remove).strip())
        if not normalize(text):
            continue
        proof = evidence.get(offset)
        rows.append({"text":text, "start":0.0 if not rows else proof["time"] if proof else None,
                     "proof":proof, "offset":offset})
        offset += len(normalize(text))
    if "".join(normalize(r["text"]) for r in rows) != normalize(source):
        raise ValueError("Review normalization of approved text")
    duration = read(p/"audio/final.json")["duration"]
    for i,row in enumerate(rows):
        row["end"] = rows[i+1]["start"] if i+1<len(rows) else duration
    return {"audio_sha256":raw["audio_sha256"],"script_sha256":raw["script_sha256"],
            "asr_sha256":digest(input_file),"candidates":rows,"differences":differences,
            "unresolved":[i+1 for i,r in enumerate(rows) if r["start"] is None]}


def register_captions(p, plan_file):
    """Rebuild candidates and use only reviewed source-token references for corrections."""
    from core import status
    plan = read(plan_file)
    src = (p/plan["evidence"]).resolve()
    if not src.is_relative_to(p.resolve()) or digest(src)!=plan["asr_sha256"]:
        raise ValueError("Review the current ASR evidence inside this project")
    if plan.get("reviewed") is not True:
        raise ValueError("Review ASR differences and unresolved cues first")
    if not status(p)["artifacts"]["audio"]["valid"]:
        raise ValueError("Stale final audio")
    raw = read(src)
    rows = align_script(p,src)["candidates"]
    for cue, fix in plan.get("fixes",{}).items():
        i = int(cue)-1
        ci,ti = fix["chunk"], fix["token_index"]
        if (not 1 <= i < len(rows) or type(ci) is not int or type(ti) is not int
                or not 0 <= ci < len(raw["chunks"]) or not str(fix.get("reason") or "").strip()):
            raise ValueError("Invalid reviewed reference for cue " + cue)
        chunk = raw["chunks"][ci]
        if not 0 <= ti < len(chunk["tokens"]) or not normalize(chunk["tokens"][ti]):
            raise ValueError("Expected a spoken token for cue " + cue)
        t = round(chunk.get("offset",0) + chunk["timestamps"][ti],6)
        if not chunk.get("central_start",0) <= t < chunk.get("central_end",math.inf):
            raise ValueError("Select a token inside the central chunk")
        rows[i]["start"] = t
    if not rows or any(r["start"] is None for r in rows):
        raise ValueError("Unresolved cue starts require reviewed ASR token references")
    duration = read(p/"audio/final.json")["duration"]
    cues = [{"text":r["text"],"start":r["start"],
             "end":rows[i+1]["start"] if i+1<len(rows) else duration} for i,r in enumerate(rows)]
    deps = [p/"script.md",p/"creative_pack.json",p/"audio/final.json",src,plan_file.resolve()]
    if not plan_file.resolve().is_relative_to(p.resolve()) or any(
            f.resolve()==(p/"subtitles/captions.json").resolve() for f in deps):
        raise ValueError("Store review and evidence separately inside this project")
    inputs = {f.relative_to(p).as_posix():digest(f) for f in deps}
    ids = {key:raw[key] for key in ("audio_sha256","script_sha256")}
    return write_captions(p,ids,cues,inputs)


def apply_splits(p, plan_file):
    """Apply selected, recomputed split candidates, never user-supplied timestamps."""
    from core import status
    plan = read(plan_file)
    file = p/"subtitles/captions.json"
    source = (p/plan["evidence"]).resolve()
    if not source.is_relative_to(p.resolve()) or plan["cues_sha256"]!=digest(file):
        raise ValueError("Unverified source or stale subtitle version")
    if plan["evidence_sha256"]!=digest(source):
        raise ValueError("Changed ASR evidence")
    artifact = status(p)["artifacts"].get("captions")
    if artifact and not artifact["valid"]:
        raise ValueError("Stale caption inputs")
    audit = caption_audit(p,source)
    candidates = {r["cue"]:r["proposed"] for r in audit["review"] if r["proposed"]}
    selected = set(plan["accept"])
    if not selected or not selected.issubset(candidates):
        raise ValueError("Select cue IDs with real split evidence")
    doc = read(file)
    result = []
    for i,cue in enumerate(clean_cues(doc)["cues"],1):
        if i not in selected:
            result.append(cue)
        else:
            for part in candidates[i]:
                result.append({k:part[k] for k in ("start","end","text")})
    validate_short_cues(result)
    if "".join(c["text"] for c in result)!="".join(c["text"] for c in captions(p)):
        raise ValueError("Changed display text")
    inputs = {k:v for k,v in (artifact or {}).get("inputs",{}).items() if not k.endswith(".srt")}
    for dep in (p/"script.md",p/"audio/final.json",source):
        inputs[dep.relative_to(p).as_posix()] = digest(dep)
    return {**write_captions(p,doc,result,inputs), "accepted":sorted(selected)}


def write_captions(p, doc, result, inputs):
    import uuid
    from core import record, save
    from draft import caption_range
    file = p/"subtitles/captions.json"
    result = clean_cues({"cues":result})["cues"]
    validate_short_cues(result)
    for cue in result:
        caption_range(cue,30)

    def stamp(t):
        secs, ms = divmod(round(t*1000),1000)
        return f"{secs//3600:02}:{secs//60%60:02}:{secs%60:02},{ms:03}"
    srt = p/"subtitles"/("reviewed_"+uuid.uuid4().hex[:10]+".srt")
    with srt.open("x",encoding="utf-8-sig") as out:
        for n,c in enumerate(result,1):
            out.write(f"{n}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n\n")
    inputs[srt.relative_to(p).as_posix()] = digest(srt)
    save(file,{**doc,"cues":result})
    record(p,"captions",file,inputs)
    state = p/"STORY_PROJECT.json"
    if state.is_file():
        save(state,{**read(state), "captions":"subtitles/captions.json",
                    "srt":srt.relative_to(p).as_posix(), "caption_count":len(result)})
    return {"captions":len(result),"srt":srt.relative_to(p).as_posix()}
