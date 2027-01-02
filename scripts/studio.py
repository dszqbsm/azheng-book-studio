import argparse,hashlib,json,os,asyncio,uuid,subprocess,re
from pathlib import Path
from core import *
from production import COMMANDS, run as production_run
from voice_backend import BACKENDS as VOICE_BACKENDS, backend as voice_backend, profile_for

IMAGE_BACKENDS = ("codex", "devpool")
VOICE_TAGS = re.compile(r'\[(?:sad|happy|angry|neutral|surprised|fearful|disgusted)\]', re.IGNORECASE)


def image_backend(project, selection):
    if not project.is_dir():
        raise ValueError("Project directory does not exist")
    path = project / "images" / "backend.json"
    current = read(path).get("image_backend") if path.exists() else None
    if selection is None:
        if current is not None and current not in IMAGE_BACKENDS:
            raise ValueError("Invalid image backend in images/backend.json")
        return {"image_backend": current}
    result = {"image_backend": selection}
    if current != selection:
        save(path, result)
    return result


def voice_api_key():
 key = os.environ.get("AZHENG_DOUBAO_API_KEY", "").strip()
 if key:
  return key
 local_scripts = Path(__file__).resolve().parents[2] / ".agents/skills/story-studio/scripts"
 if (local_scripts / "voice_settings.py").is_file():
  import sys
  sys.path.insert(0, str(local_scripts))
  try:
   from voice_settings import read_api_key
   return read_api_key()
  except Exception:
   raise ValueError("Unable to read the local Doubao credential. Check it with voice_settings.py check.") from None
  finally:
   sys.path.pop(0)
 raise ValueError("Missing AZHENG_DOUBAO_API_KEY; never print credentials")


def check_creative(project, source=None):
    from publishing import read_creative_pack

    pack, result, _ = read_creative_pack(project, source)
    target = project / "creative_pack.json"
    if source is not None and source.resolve() != target.resolve():
        if not target.is_file() or read(target) != pack:
            save(target, pack)
        result["creative_pack_sha256"] = digest(target)
    book_path = project / "book.json"
    if book_path.is_file():
        book = read(book_path)
        metadata = {field: pack["book"][key] for key, field in
                    (("title", "title"), ("author", "author"), ("target_minutes", "minutes"))
                    if key in pack["book"]}
        if any(book.get(key) != value for key, value in metadata.items()):
            save(book_path, {**book, **metadata})
    if (project/"project_state.json").is_file():
        record(project,"creative_pack",target,{"script.md": digest(project/"script.md")})
    result["saved_to"] = str(target)
    return result


def comparable_narration(sections):
    return "".join(VOICE_TAGS.sub("", "\n".join(sections)).split())


def generate_voice(project, source, paid_authorized, repair=False, *,
                   allow_duration_override=False, history=None, backend=None):
    from doubao_protocol import validate_audio
    from doubao_seed3 import narration_sections, synthesize, validate_narration_opening
    from publishing import read_creative_pack

    if not paid_authorized:
        raise ValueError("Paid synthesis disabled; confirm narration text and parameters before --paid-authorized")
    if source is None or not source.is_file():
        raise ValueError("Provide an existing narration file with --input")
    name = voice_backend(project, backend)
    pack, approval, approved_sections = read_creative_pack(project)
    speak_headings = approval["speak_chapter_headings"]
    raw = source.read_bytes()
    text = raw.decode("utf-8-sig")
    validate_narration_opening(narration_sections(VOICE_TAGS.sub("", text)))
    sections = narration_sections(text, speak_chapter_headings=speak_headings)
    expected, actual = comparable_narration(approved_sections), comparable_narration(sections)
    if repair:
        if not actual or actual not in expected:
            raise ValueError("Repair narration must be a contiguous excerpt of the approved script")
    elif not actual or actual != expected:
        raise ValueError("Narration differs from the approved script; use the approved full text or --repair for a local repair")
    if name == "mimo":
        sections = [clean for s in sections if (clean := VOICE_TAGS.sub("", s).strip())]
    profile = profile_for(name)
    if not repair or name == "mimo":
        from reading_review import voice_plan
        plan = voice_plan(project, history, vertical=False, review_audio=False, backend=name)
        if not repair and plan["duration_status"] != "ok" and not allow_duration_override:
            low, high = plan["guardrail_minutes"]
            min_chars, max_chars = plan["recommended_hanzi"]
            raise ValueError(
                f"送配正文共 {plan['hanzi']} 个纯汉字，预估 {plan['estimated_minutes']} 分钟，"
                f"超出 {low}–{high} 分钟范围。建议退回上游调整到 {min_chars:,}–{max_chars:,} 字并重新估时。"
                "特殊期次经用户确认后可加 --allow-duration-override。"
            )
    ffmpeg = tool("ffmpeg")
    out = project / "audio" / (uuid.uuid4().hex + (".wav" if name == "mimo" else ".mp3"))
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial")
    metadata_path = out.with_suffix(".json")
    try:
        if name == "mimo":
            import mimo_voice
            hints = pack.get("narration_notes", {}).get("pronunciation_hints", [])
            duration, details = mimo_voice.synthesize(project, sections, profile, hints,
                                                       plan["hanzi_per_minute"], ffmpeg, partial, repair)
        else:
            ffprobe = tool("ffprobe")
            key = voice_api_key()
            session_id = asyncio.run(synthesize(sections, profile, key, partial))
            duration = validate_audio(partial, ffprobe, ffmpeg)
            details = {"session_id": session_id}
        sent_text = "\n\n".join(sections)
        save(metadata_path, {
            "text_sha256": hashlib.sha256(raw).hexdigest(),
            "script_sha256": approval["script_sha256"],
            "creative_pack_sha256": approval["creative_pack_sha256"],
            "sent_text": sent_text,
            "sent_text_sha256": hashlib.sha256(sent_text.encode("utf-8")).hexdigest(),
            "audio_sha256": digest(partial),
            "profile": profile,
            "speak_chapter_headings": speak_headings,
            "repair": repair,
            "duration": duration,
            "voice_backend": name,
            **details,
            "section_count": len(sections),
        })
        partial.replace(out)
    except Exception:
        metadata_path.unlink(missing_ok=True)
        raise
    finally:
        partial.unlink(missing_ok=True)
    return str(out)


DELIVERY_RULE = "仅推进已授权工序。未明确要求，不制作分镜试听台本、样片或额外导出。"


def concise_result(command, result):
    """Keep full working data on disk and surface actionable results in the CLI."""
    if command in ("image-bind", "queue"):
        return {"pending_jobs": len(result), "worklist": "images/worklist.json",
                "next_shots": [job["id"] for job in result[:8]]}
    if not isinstance(result, dict) or "report" in result:
        return result
    if command == "dashboard":
        return {**result, "delivery_rule": DELIVERY_RULE}
    if command in ("storyboard", "images"):
        summary = {"shots": len(result["shots"]), "storyboard": "storyboard.json",
                   "duration": result["duration"]}
        if command == "images":
            summary.update(folder="images", next_step=result["next_step"])
        else:
            summary["delivery_rule"] = DELIVERY_RULE
        return summary
    if command == "image-audit":
        return {k: v for k, v in result.items() if k not in ("shots", "checks", "next_shots", "issues")} | {
            "issues": result["issues"][:8], "issue_count": len(result["issues"]),
            "next_shots": result["next_shots"][:8], "worklist": "images/worklist.json"}
    if command == "asr":
        return {k: v for k, v in result.items() if k != "chunks"} | {"chunk_count": len(result["chunks"])}
    if command == "direction":
        return {k: v for k, v in result.items() if k != "motions"}
    if command == "caption-audit":
        return {"total": result["total"], "counts": result["counts"], "proposed": result["proposed"],
                "review_count": len(result["review"]), "differences": len(result["asr_differences"]),
                "details": "--full"}
    return result


def main():
 ap=argparse.ArgumentParser(description="阿正讲书工坊 v2.4 · 命令示例见 modules/production/GUIDE.md")
 ap.add_argument("command",choices=["init","status","script","check-creative","chapter-timeline","audio","merge-audio","mix-voice","storyboard","queue","images","image-backend","opening-plan","opening-video","draft","doctor","voice","asr","runtime-label",*COMMANDS]);ap.add_argument("project",type=Path);ap.add_argument("--input",type=Path);ap.add_argument("--title",default="新书");ap.add_argument("--minutes",type=int,default=defaults()["duration_guardrails"]["default_minutes"]);ap.add_argument("--style",default="historical-realism");ap.add_argument("--paid-authorized",action="store_true");ap.add_argument("--seconds",type=float)
 ap.add_argument("--ambience",type=Path,help="Optional isolated effects WAV for opening-video")
 ap.add_argument("--static-opening",action="store_true",help="Explicitly export a still-only draft this time")
 ap.add_argument("--allow-duration-override", action="store_true", help="User confirmed an exceptional full narration outside the duration limits")
 ap.add_argument("--voice-history", type=Path, help="Verified voice samples for the paid preflight or voice-plan")
 ap.add_argument("--repair", action="store_true", help="Synthesize a contiguous excerpt of the approved narration for a local repair")
 ap.add_argument("--full", action="store_true", help="Print full working data instead of the summary")
 ap.add_argument("--layout", choices=("horizontal","vertical"),
                 help="原生 16:9 横屏（默认 horizontal，1920×1080），旧版竖屏用 vertical")
 ap.add_argument("--allow-sleep-tag",action="store_true",help="仅本次命令允许一个助眠标签做单变量测试")
 ap.add_argument("--backend", choices=IMAGE_BACKENDS+VOICE_BACKENDS, help="Image provider or voice provider (doubao/mimo)")
 ap.add_argument("--score",type=Path,help="可选环境音效表，仅接受 effect，底乐全程固定")
 ap.add_argument("--music", type=Path, help="《养心安神曲（古琴）》本地立体声原文件")
 ap.add_argument("--output", type=Path, help="New delivery WAV, JSON report or release/draft folder")
 args=ap.parse_args();p=args.project.resolve();c=args.command
 if args.score is not None and c!="mix-voice":
  ap.error("--score requires mix-voice")
 if args.static_opening and c!="draft":
  ap.error("--static-opening is only valid with draft")
 if args.ambience and c!="opening-video":
  ap.error("--ambience is only valid with opening-video")
 if c in ("opening-plan","opening-video") and not args.input:
  ap.error(c+" requires --input")
 if args.backend is not None:
  if c=="image-backend":
   if args.backend not in IMAGE_BACKENDS: ap.error("Use codex or devpool for images")
  elif c in ("voice-backend","voice-plan","voice"):
   if args.backend not in VOICE_BACKENDS: ap.error("Use doubao or mimo for voice")
  else:
   ap.error("--backend requires image-backend, voice-backend, voice-plan or voice")
 if args.allow_duration_override and c != "voice":
  ap.error("--allow-duration-override is only valid with voice")
 if args.voice_history and (c not in ("voice", "voice-plan") or (c == "voice-plan" and args.input)):
  ap.error("Use --voice-history with voice or voice-plan. For voice-plan choose just one history file.")
 if args.repair and c != "voice":
  ap.error("--repair is only valid with voice")
 if args.layout is not None and c not in ("draft","voice-plan"):
  ap.error("--layout is only valid with draft or voice-plan")
 if c in ("draft","voice-plan") and args.layout is None:
  args.layout=defaults().get("default_layout","horizontal")
 from publishing import sleep_tag_experiment
 with sleep_tag_experiment(args.allow_sleep_tag):
  execute(c,p,args,ap)


def execute(c,p,args,ap):
 if c in COMMANDS: result=production_run(c,p,args)
 elif c=="init": result=init(p,args.title,args.minutes)
 elif c=="status": result=status(p)
 elif c=="runtime-label":
  from runtime_label import runtime_label
  seconds=args.seconds if args.seconds is not None else read(p/"audio/final.json")["duration"]
  result=runtime_label(seconds)
 elif c=="script": result=ingest(p,args.input)
 elif c=="check-creative": result=check_creative(p,args.input)
 elif c=="chapter-timeline":
  from chapter_timeline import build_chapter_timeline
  result=build_chapter_timeline(p,args.input)
  if (p/"project_state.json").is_file():
   inputs=[p/"script.md",p/"creative_pack.json",p/"audio/final.json",args.input.resolve()]
   record(p,"chapter_timeline",p/"subtitles/chapter_timeline.json",
          {f.relative_to(p).as_posix():digest(f) for f in inputs})
 elif c=="audio": result=audio(p,args.input)
 elif c=="merge-audio":
  from merge_audio import merge_audio
  result=merge_audio(p,args.input)
 elif c=="mix-voice":
  from mix_voice import render_mix
  if any(path is None for path in (args.input,args.music,args.output)):
   ap.error("mix-voice requires --input, --music and --output")
  if not args.output.resolve().is_relative_to(p/"audio"):
   ap.error("mix-voice output must be in the project audio directory")
  result=render_mix(args.input,args.music,args.output,score=args.score)
  if not result["music_reference_match"]:
   result["music_review"]="音源与参考文件的摘要不同，请在登记前核对是否为《养心安神曲（古琴）》的立体声版本。"
 elif c=="storyboard": result=storyboard(p,args.input,args.style)
 elif c=="images":
  from opening import next_step
  result={**images(p),"next_step":next_step(p)}
 elif c=="opening-plan":
  from opening import prepare
  result=prepare(p,args.input)
 elif c=="opening-video":
  from opening import register
  result=register(p,args.input,args.ambience)
 elif c=="image-backend": result=image_backend(p,args.backend)
 elif c=="queue":
  from art_review import queue
  result=queue(p)
 elif c=="draft":
  from draft import export
  result=export(p,chapter_timeline=args.input.resolve() if args.input else None,layout=args.layout,static_opening=args.static_opening)
 elif c=="doctor":
  import importlib.util
  result={n:bool(shutil.which(n)) for n in ["ffmpeg","ffprobe","coli"]};result.update({n:bool(importlib.util.find_spec(n)) for n in ["PIL","pyJianYingDraft","websockets"]})
 elif c=="voice":
  result=generate_voice(p,args.input,args.paid_authorized,repair=args.repair,
                        allow_duration_override=args.allow_duration_override,history=args.voice_history,backend=args.backend)
 elif c=="asr":
  a=read(p/"audio/final.json");cmd=[tool("coli"),"asr","-j","--model","sensevoice","--language","zh",str(p/a["file"])];proc=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",check=True)
  raw=json.loads(proc.stdout)
  name="raw_"+uuid.uuid4().hex
  save(p/"subtitles"/(name+".json"),raw)
  chunks=raw.get("chunks",[raw]) if isinstance(raw,dict) else raw
  result={"raw":name+".json","audio_sha256":a["sha256"],"script_sha256":digest(p/"script.md"),"chunks":chunks}
  save(p/"subtitles"/(name+"_evidence.json"),result)
 if not args.full and (c in ("dashboard","storyboard","images","image-audit","image-bind","queue") or
                       (c in ("asr","direction","caption-audit") and is_literary(p))):
  result=concise_result(c,result)
 print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
 try: main()
 except Exception as e:
  print(json.dumps({"ok":False,"error":str(e) if isinstance(e,(ValueError,FileNotFoundError,FileExistsError,KeyError)) else type(e).__name__},ensure_ascii=False));raise SystemExit(2)
