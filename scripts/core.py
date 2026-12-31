import json, hashlib, uuid, shutil, subprocess, re, math
from contextlib import contextmanager
import os
from pathlib import Path

DEFAULT_IMAGE_ASPECT_RATIO = "16:9"
IMAGE_STYLE_DETAILS = {
 "classical-zhiguai": (
  "古典设色志怪，工笔细线勾勒表情、手势和关键物件，淡墨、矿物色与细微绢纹形成手绘质感，"
  "用少量石青、石绿或朱砂突出情节细节；志怪情节通过人物动作、物件或空间变化体现异样，"
  "夜景中表情与动作清楚，服饰、建筑和灯具符合本篇年代"
 ),
}

def digest(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as src:
  for chunk in iter(lambda:src.read(1024*1024),b""): h.update(chunk)
 return h.hexdigest()
def read(p): return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def defaults():
 return read(Path(__file__).resolve().parents[1]/"configs/defaults.json")
def validate_target_minutes(minutes):
 """Return a compatibility notice for an older handoff, otherwise None."""
 limits=defaults()["target_minutes"]
 low,high,legacy=limits["min"],limits["max"],limits["legacy_max"]
 if type(minutes) is not int or not low<=minutes<=legacy:
  raise ValueError(f"book.target_minutes 必须为 {low}–{high} 分钟的整数，旧工程可兼容至 {legacy} 分钟")
 if minutes>high:
  return f"book.target_minutes={minutes} 仅兼容旧工程，新项目目标为 {low}–{high} 分钟。整稿送配仍按实际字速估时。"
 return None

def hanzi_budget(count,config):
 low,high=config["recommended_hanzi"]
 return dict(recommended_hanzi=[low,high],
             hanzi_status="below" if count<low else "above" if count>high else "ok")

def is_literary(p):
 pack=Path(p)/"creative_pack.json"
 return pack.is_file() and read(pack).get("book",{}).get("collection")=="文学人间"

@contextmanager
def delivery_staging(parent):
 """Stage only deliverables. A Windows rename preserves the staging ACL."""
 parent=Path(parent).resolve()
 stage=parent/(".delivery-"+uuid.uuid4().hex)
 # Inherit the destination's normal Windows permissions, even under a worker account.
 stage.mkdir(mode=0o777 if os.name=="nt" else 0o700)
 try:
  yield stage
 finally:
  if stage.resolve().parent!=parent:
   raise ValueError("Unexpected delivery staging path")
  shutil.rmtree(stage)

def save(p,data):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():
  h=p.parent/".history";h.mkdir(exist_ok=True);shutil.copy2(p,h/(p.name+"."+uuid.uuid4().hex))
 temp=p.with_suffix(p.suffix+".tmp");temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8");temp.replace(p)
def init(p,title,minutes=None):
 if minutes is None: minutes=defaults()["duration_guardrails"]["default_minutes"]
 p=Path(p).resolve()
 if p.exists(): raise ValueError("Project already exists")
 notice=validate_target_minutes(minutes)
 if notice: raise ValueError(notice)
 for d in ["chapters","audio","subtitles","images","cover","draft","research","benchmarks"]: (p/d).mkdir(parents=True,exist_ok=True)
 save(p/"book.json",dict(title=title,author="",publisher="",edition="",isbn="",product_url="",recommendation="",topic="",minutes=minutes,mode="A",image_aspect_ratio=DEFAULT_IMAGE_ASPECT_RATIO,dynamic_opening=True))
 save(p/"project_state.json",dict(schema=1,artifacts={}))
 for name in ["outline.md","script.md"]: (p/name).write_text("",encoding="utf-8")
 return str(p)
def record(p,stage,file,inputs):
 p=Path(p);s=read(p/"project_state.json");s["artifacts"][stage]=dict(file=str(Path(file).relative_to(p)),sha256=digest(file),inputs=inputs);save(p/"project_state.json",s)
def status(p, *, skip=()):
 p=Path(p);s=read(p/"project_state.json")
 for stage in skip:
  s["artifacts"].pop(stage,None)
 cache={}
 for a in s["artifacts"].values():
  changed=[]
  for f,h in {a["file"]:a["sha256"],**a["inputs"]}.items():
   file=p/f
   if file not in cache: cache[file]=digest(file) if file.is_file() else None
   if cache[file]!=h: changed.append(f)
  a["valid"]=not changed
  if changed: a["changed"]=changed
 return s
def ingest(p,source):
 from doubao_seed3 import narration_sections
 p=Path(p);text=Path(source).read_text(encoding="utf-8-sig");parts=re.split(r"(?m)^## +",text)
 chapters=[x.strip() for x in parts if x.strip()]
 if not chapters: raise ValueError("Empty script")
 # Before the handoff, use the standard reading without headings. The paid
 # preflight recalculates the count from the approved narration sections.
 count=len(re.findall(r"[\u4e00-\u9fff]","".join(narration_sections(text))))
 config=defaults()
 for i,c in enumerate(chapters,1): save(p/"chapters"/f"{i:03}.json",dict(id=f"{i:03}",text=c))
 target=p/"script.md"
 if target.exists() and target.read_text(encoding="utf-8"): save(p/"chapters"/"previous-script.json",dict(text=target.read_text(encoding="utf-8")))
 target.write_text(text,encoding="utf-8");record(p,"script",target,{})
 sentences=[s.strip() for s in re.split(r"[。！？]",text) if len(s.strip())>10]
 return dict(chapters=len(chapters),hanzi=count,**hanzi_budget(count,config),
             target=read(p/"book.json")["minutes"]*config["hanzi_per_minute"],
             repeated=list({s for s in sentences if sentences.count(s)>1}))
def tool(name):
 v=shutil.which(name)
 if not v: raise ValueError(f"Missing dependency: {name}; configure PATH or use configured media Python")
 return v
def audio(p,source):
 p=Path(p);source=Path(source)
 result=subprocess.run([tool("ffprobe"),"-v","error","-show_format","-show_streams","-of","json",str(source)],capture_output=True,text=True,encoding="utf-8",check=True)
 info=json.loads(result.stdout);duration=float(info["format"]["duration"])
 if not math.isfinite(duration) or duration<=0 or not any(s["codec_type"]=="audio" for s in info["streams"]): raise ValueError("Invalid audio")
 subprocess.run([tool("ffmpeg"),"-v","error","-xerror","-i",str(source),"-f","null","-"],capture_output=True,check=True)
 target=p/"audio"/(digest(source)[:16]+source.suffix);shutil.copy2(source,target) if source.resolve()!=target.resolve() else None
 meta=p/"audio"/"final.json";save(meta,dict(file=str(target.relative_to(p)),sha256=digest(target),duration=duration))
 record(p,"audio",meta,{"script.md":digest(p/"script.md"),str(target.relative_to(p)):digest(target)});return read(meta)
def storyboard(p,cues_path,style):
 p=Path(p);a=read(p/"audio/final.json");c=read(cues_path)
 ratio=read(p/"book.json").get("image_aspect_ratio",DEFAULT_IMAGE_ASPECT_RATIO)
 width,height=image_ratio_parts(ratio)
 composition="横构图" if width>height else "竖构图" if width<height else "方形构图"
 style_details=IMAGE_STYLE_DETAILS.get(style,"时代服饰准确，书房或历史意象")
 if not status(p)["artifacts"]["audio"]["valid"]: raise ValueError("Stale audio")
 if c["audio_sha256"]!=a["sha256"] or c["script_sha256"]!=digest(p/"script.md"): raise ValueError("Version mismatch")
 previous=0
 if not c.get("cues"): raise ValueError("Empty cues")
 for cue in c["cues"]:
  if not all(math.isfinite(cue[k]) for k in ["start","end"]) or cue["start"]<previous or cue["end"]<=cue["start"] or cue["end"]>a["duration"]+0.001: raise ValueError("Invalid cue timing")
  previous=cue["end"]
 shots=[];start=0;group=[]
 directed=any(cue.get("cut_after") for cue in c["cues"])
 for cue in c["cues"]:
  group.append(cue)
  kind=cue.get("type","knowledge");limit={"conflict":8,"history":12,"knowledge":16,"atmosphere":20}[kind]
  if cue.get("cut_after") or (not directed and cue["end"]-start>=limit) or cue is c["cues"][-1]:
   end=cue["end"] if cue is not c["cues"][-1] else a["duration"]
   text="".join(x["text"] for x in group)
   visual=cue.get("event") or text
   shots.append(dict(id=f"s{len(shots)+1:04}",start=start,end=end,narration=text,type=kind,image=None,status="pending",prompt=f"{style}；{ratio} {composition}；{visual}；{style_details}，主体清晰，场景自然延伸到画框四边，画面连续满幅，无字幕预留区、底板、暗带、遮罩或黑边，无文字无水印"))
   for key in ("event","scene","shot_size","focus","travel","motion","role_ids","planned_reference_shots","is_reference","time_context","setting_id"):
    if key in cue: shots[-1][key]=cue[key]
   start=end;group=[]
 data=dict(schema=1,audio_sha256=a["sha256"],script_sha256=digest(p/"script.md"),duration=a["duration"],image_aspect_ratio=ratio,shots=shots)
 if directed:
  data["visual_review_required"]=True
 inputs={"script.md":digest(p/"script.md"),"audio/final.json":digest(p/"audio/final.json")}
 for f in ["subtitles/chapter_timeline.json","research/visual-bible.json"]:
  if (p/f).is_file(): inputs[f]=digest(p/f)
 source=Path(cues_path).resolve()
 if source.is_relative_to(p.resolve()) and source!=(p/"storyboard.json").resolve():
  inputs[source.relative_to(p.resolve()).as_posix()]=digest(source)
 if (p/"subtitles/captions.json").is_file():
  data["captions_sha256"]=digest(p/"subtitles/captions.json")
  inputs["subtitles/captions.json"]=data["captions_sha256"]
 validate(data);save(p/"storyboard.json",data)
 record(p,"storyboard",p/"storyboard.json",inputs)
 return data
def validate(b):
 end=0;ids=set()
 for s in b["shots"]:
  if s["id"] in ids or not all(math.isfinite(s[k]) for k in ["start","end"]) or abs(s["start"]-end)>0.001 or s["end"]<=s["start"]: raise ValueError("Timeline overlap/gap/invalid ID")
  ids.add(s["id"]);end=s["end"]
 if not ids or abs(end-b["duration"])>0.001: raise ValueError("Timeline duration mismatch")
 return True
def image_ratio_parts(ratio):
 if not isinstance(ratio,str) or not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*",ratio):
  raise ValueError("Image aspect ratio must have the form width:height")
 return tuple(map(int,ratio.split(":")))

def images(p, *, for_opening_plan=False):
 from PIL import Image
 p=Path(p);b=read(p/"storyboard.json");validate(b)
 hashes={}
 for s in b["shots"]:
  if not s.get("image"): raise ValueError("Missing image: "+s["id"])
  f=(p/s["image"]).resolve()
  if not f.is_relative_to(p.resolve()): raise ValueError("Image outside project")
  key=digest(f)
  if key in hashes: raise ValueError(f"Duplicate image: {hashes[key]} and {s['id']}")
  if s.get("image_sha256") and key!=s["image_sha256"]: raise ValueError("Image changed: "+s["id"])
  hashes[key]=s["id"]
  with Image.open(f) as im:
   im.verify()
  with Image.open(f) as im:
   if min(im.size)<64: raise ValueError("Image too small")
   if "image_aspect_ratio" in b:
    width,height=image_ratio_parts(b["image_aspect_ratio"])
    if abs(im.width*height-im.height*width)>max(width,height):
     raise ValueError(f"Image aspect ratio mismatch: {s['id']} ({im.width}x{im.height}, expected {b['image_aspect_ratio']})")
 if b.get("visual_review_required") or (p/"images/review.json").is_file():
  from art_review import inventory, ready_for_draft
  report=inventory(p,verified={sid:key for key,sid in hashes.items()})
  if not (ready_for_draft(report)
          or (for_opening_plan and report["comparison"] and not report["paused"])):
   raise ValueError("Visual review incomplete. Run image-audit, then image-confirm after user approval.")
 return b
