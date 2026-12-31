from pathlib import Path
import uuid, shutil, json
from core import read, images, status, record, digest, image_ratio_parts
from opening import VIDEO, STAGES, check_duration


def caption_range(cue, fps):
 start=round(round(cue["start"]*fps)*1000000/fps)
 end=round(round(cue["end"]*fps)*1000000/fps)
 if end<=start: raise ValueError("Subtitle shorter than one frame")
 return {"start":start,"duration":end-start}


def verify_legacy_subtitles(reference, cues, fps):
 """Allow a formatting-only preview when every caption matches a prior draft."""
 document=read(reference)
 tracks=[track for track in document["tracks"] if track.get("name")=="Subtitles"]
 if document.get("fps")!=fps or len(tracks)!=1 or len(tracks[0]["segments"])!=len(cues):
  raise ValueError("Legacy draft subtitle count or frame rate does not match")
 texts={item["id"]:item["content"] for item in document["materials"]["texts"]}
 for index,(segment,cue) in enumerate(zip(tracks[0]["segments"],cues),1):
  text=json.loads(texts.get(segment["material_id"],"{}")).get("text")
  if text!=cue["text"] or segment["target_timerange"]!=caption_range(cue,fps):
   raise ValueError(f"Legacy draft subtitle {index} differs from the aligned source")


def export(p,width=None,height=None,fps=None,chapter_timeline=None,*,layout=None,
           legacy_screen_copy=None,legacy_caption_reference=None,legacy_collection=None,
           static_opening=False):
 p=Path(p).resolve()
 config_root=Path(__file__).resolve().parents[1]/"configs"
 defaults=read(config_root/"defaults.json")
 if layout is None:
  layout=defaults.get("default_layout","horizontal")
 if layout not in ("horizontal","vertical"):
  raise ValueError("Draft layout must be horizontal or vertical")
 vertical=defaults["vertical"] if layout=="vertical" else None
 preset=vertical if vertical is not None else defaults
 width=preset["width"] if width is None else width
 height=preset["height"] if height is None else height
 fps=preset["fps"] if fps is None else fps
 if vertical and (width,height,fps)!=(vertical["width"],vertical["height"],vertical["fps"]):
  raise ValueError("Vertical draft dimensions and FPS must match the configured preset")

 state_path=p/"STORY_PROJECT.json"
 approval=None
 collection=None
 has_pack=(p/"creative_pack.json").is_file()
 if (legacy_caption_reference is not None or legacy_collection is not None) and legacy_screen_copy is None:
  raise ValueError("Legacy caption and collection inputs require an explicit legacy screen-copy preview")
 if legacy_screen_copy is not None:
  if not vertical or has_pack:
   raise ValueError("Test screen copy is only for vertical drafts of legacy projects without creative_pack.json")
  from publishing import load_config, validate_screen_copy
  validate_screen_copy(legacy_screen_copy)
  screen_copy=legacy_screen_copy
  if legacy_collection is not None:
   if legacy_collection not in load_config()["collections"]:
    raise ValueError("Unknown legacy preview collection")
   collection=legacy_collection
 elif vertical or has_pack:
  from publishing import CHAPTER_TIMELINE, read_creative_pack, validate_chapter_timeline
  pack,approval,_=read_creative_pack(p,require_screen_copy=vertical is not None)
  if vertical:
   screen_copy=pack["screen_copy"]
   collection=pack["book"]["collection"]
  canonical=(p/CHAPTER_TIMELINE).resolve()
  if chapter_timeline is not None and (p/chapter_timeline).resolve()!=canonical:
   raise ValueError("Publishing and draft must use subtitles/chapter_timeline.json")
  if not canonical.is_file(): raise ValueError("Missing shared timeline; run studio.py chapter-timeline")
  chapter_timeline=canonical

 b=images(p)
 if vertical:
  if "image_aspect_ratio" in b:
   shot_width,shot_height=image_ratio_parts(b["image_aspect_ratio"])
   if shot_width*9!=shot_height*16:
    raise ValueError("Vertical drafts require existing 16:9 storyboard images")
  else:
   from PIL import Image
   for shot in b["shots"]:
    with Image.open(p/shot["image"]) as image:
     if abs(image.width*9-image.height*16)>16:
      raise ValueError("Vertical drafts require existing 16:9 storyboard images")
 policy=(approval or {}).get("opening_video") or {}
 static_opening=static_opening or policy.get("mode")=="static"
 artifacts=status(p,skip=STAGES if static_opening else ())["artifacts"]
 if any(not info["valid"] for stage, info in artifacts.items() if stage!="draft" and stage not in STAGES):
  raise ValueError("Stale upstream artifacts; regenerate affected stages")
 book=read(p/"book.json")
 from direction import PLAN as ART_PLAN, settings, timeline, apply_camera, moves_horizontally, scene_offset_y
 direction, background = settings(p)
 if vertical:
  vertical["background"].update(background)
 opening=None
 if not static_opening and (policy or book.get("dynamic_opening") or STAGES.intersection(artifacts)):
  plan=artifacts.get("opening_plan",{})
  if not plan.get("valid") or (policy and "creative_pack.json" not in plan["inputs"]):
   raise ValueError("Missing or stale dynamic opening; run opening-plan after images")
  if not artifacts.get("opening_video",{}).get("valid"):
   raise ValueError("Awaiting current opening-video; use --static-opening for an explicit still draft")
  opening=read(p/VIDEO)
  check_duration(opening["end"])
 a=read(p/"audio/final.json");name="book_"+uuid.uuid4().hex[:12]
 chapter_data=None
 if chapter_timeline is None and state_path.is_file():
  chapter_timeline=read(state_path).get("chapter_timeline")
 if chapter_timeline is None and (p/"subtitles/chapter_timeline.json").is_file():
  chapter_timeline="subtitles/chapter_timeline.json"
 if chapter_timeline is None and vertical:
  raise ValueError("Vertical drafts require the existing chapter timeline")
 if chapter_timeline is not None:
  from chapter_bar import load_chapters
  chapter_path=(p/chapter_timeline).resolve()
  if not chapter_path.is_relative_to(p):
   raise ValueError("Chapter timeline must be inside the project")
  if approval is not None:
   validate_chapter_timeline(read(chapter_path),a,approval)
  chapter_data=load_chapters(p,chapter_path,a,fps)
 enabled=book.get("subtitles",defaults.get("subtitles",True))
 captions=None
 if enabled:
  from subtitles import clean_cues, validate_short_cues
  caption_path=p/"subtitles/captions.json"
  if not caption_path.exists(): raise ValueError("Missing aligned short-sentence subtitles/captions.json; complete subtitle stage first")
  original_captions=read(caption_path)
  captions=clean_cues(original_captions)
  if captions.get("audio_sha256")!=a["sha256"] or captions.get("script_sha256")!=digest(p/"script.md"): raise ValueError("Subtitle audio/script version mismatch")
  if not captions["cues"] or captions["cues"][-1]["end"]>a["duration"]+1/fps: raise ValueError("Subtitle timing outside narration")
  if legacy_caption_reference is None:
   validate_short_cues(captions["cues"])
  else:
   verify_legacy_subtitles(legacy_caption_reference,original_captions["cues"],fps)
   captions=original_captions
 opening_end=round(round(opening["end"]*fps)*1000000/fps) if opening else 0
 if opening and opening_end<=0:
  raise ValueError("Opening shorter than one frame")
 scenes=timeline(b["shots"],direction,opening_end,fps)
 insert_inputs={}
 for shot,start,end,motion in scenes:
  if motion=="video":
   from opening import _inside, _validate_video
   asset=_inside(p,direction["inserts"][shot["id"]])
   if asset.suffix.lower()!=".mp4":
    raise ValueError("Use a picture-only MP4 for "+shot["id"])
   _validate_video(asset,(end-start)/1000000)
   key=digest(asset)
   if key in insert_inputs.values() or (opening and key==digest(p/opening["video"])):
    raise ValueError("Repeated video insert: "+shot["id"])
   insert_inputs[asset.relative_to(p).as_posix()]=key
 import pyJianYingDraft as d

 root=p/"draft"
 root.mkdir(exist_ok=True)
 script=d.DraftFolder(str(root)).create_draft(name,width,height,fps,maintrack_adsorb=False)
 draft_id=str(uuid.uuid4()).upper()
 script.content.update(id=draft_id,name=name)
 meta_path=root/name/"draft_meta_info.json"
 meta=read(meta_path)
 meta.update(draft_id=draft_id,draft_name=name)
 meta_path.write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")
 materials=root/name/"materials";materials.mkdir()
 def copy(f):
  f=p/f;t=materials/(digest(f)[:16]+f.suffix);shutil.copy2(f,t);return str(t)
 script.append_track(d.TrackSpec(d.TrackType.video,"Images"))
 video_end=0
 scene_y=scene_offset_y(vertical,height)
 scene_settings=d.ClipSettings(transform_y=scene_y) if vertical else None
 if opening:
  def opening_segment(asset,material_type,segment_type,**options):
   material=material_type(copy(opening[asset]))
   return segment_type(material,d.Timerange(0,opening_end),
                       source_timerange=d.Timerange(0,material.duration),**options)
  script.add_segment(opening_segment("video",d.VideoMaterial,d.VideoSegment,
                                     volume=0,clip_settings=scene_settings),"Images")
  video_end=opening_end
 for s,start,shot_end,motion in scenes:
  video_end=shot_end
  duration=shot_end-start
  if motion=="video":
   mat=d.VideoMaterial(copy(direction["inserts"][s["id"]]))
   seg=d.VideoSegment(mat,d.Timerange(start,duration),source_timerange=d.Timerange(0,mat.duration),
                      volume=0,clip_settings=scene_settings)
  else:
   # For animated XY, keep the base transform neutral. The position keys
   # already include the portrait window's vertical offset.
   placement=None if moves_horizontally(motion) else scene_settings
   seg=d.VideoSegment(d.VideoMaterial(copy(s["image"])),d.Timerange(start,duration),volume=0,clip_settings=placement)
   apply_camera(d,seg,motion,duration,scene_y=scene_y)
  script.add_segment(seg,"Images")
 if vertical:
  from vertical_frame import add_vertical_frame
  add_vertical_frame(d,script,materials,vertical,screen_copy,video_end,collection=collection)
 script.append_track(d.TrackSpec(d.TrackType.audio,"Narration"))
 mat=d.AudioMaterial(copy(a["file"]));script.add_segment(d.AudioSegment(mat,d.Timerange(0,mat.duration)),"Narration")
 if opening and opening.get("ambience"):
  script.append_track(d.TrackSpec(d.TrackType.audio,"Opening ambience"))
  script.add_segment(opening_segment("ambience",d.AudioMaterial,d.AudioSegment),"Opening ambience")
 if captions:
  config=read(config_root/"subtitles.json")
  style=config[layout]
  position=d.ClipSettings(transform_y=style["position_y"])
  font=d.TextStyle(size=style["size"],bold=config["bold"],color=tuple(style["color"]),
                   align=1,auto_wrapping=config["auto_wrapping"],max_line_width=style["max_line_width"])
  border_args=config["border"]
  shadow_args=config["shadow"]
  border=d.TextBorder(**{**border_args,"color":tuple(border_args["color"])})
  shadow=d.TextShadow(**{**shadow_args,"color":tuple(shadow_args["color"])})
  subtitle_segment=d.TextSegment
  if vertical:
   class SafeWidthSubtitle(d.TextSegment):
    def export_material(self):
     material=super().export_material()
     material["force_apply_line_max_width"]=True
     return material
   subtitle_segment=SafeWidthSubtitle
  script.append_track(d.TrackSpec(d.TrackType.text,"Subtitles"))
  for cue in captions["cues"]:
   segment=subtitle_segment(cue["text"],d.Timerange(**caption_range(cue,fps)),style=font,
                            clip_settings=position,border=border,shadow=shadow)
   script.add_segment(segment,"Subtitles")
 if chapter_data:
  from chapter_bar import add_chapter_bar
  chapter_position={}
  if vertical:
   bar_height=vertical["chapter_bar_height"]
   chapter_position={"y_offset":vertical["scene_top"]-bar_height,"bar_height":bar_height,
                     "short_titles":book.get("vertical_chapter_labels")}
  add_chapter_bar(d,script,materials,width,height,fps,*chapter_data,**chapter_position)
 from brand_overlay import add_brand_overlay
 seal_asset=config_root.parent/"assets/azheng-seal.png"
 seal_position={}
 if vertical:
  seal=vertical["seal"]
  seal_position={"x":seal["x"],"y":vertical["scene_top"]+seal["offset_y"],"seal_height":seal["height"]}
 add_brand_overlay(d,script,seal_asset,materials,width,height,video_end,bool(chapter_data),**seal_position)
 script.save()
 inputs={"storyboard.json":digest(p/"storyboard.json"),"audio/final.json":digest(p/"audio/final.json"),**{s["image"]:digest(p/s["image"]) for s in b["shots"]}}
 if opening:
  inputs.update(artifacts["opening_video"]["inputs"])
  inputs[VIDEO]=artifacts["opening_video"]["sha256"]
 if captions:
  inputs["subtitles/captions.json"]=digest(caption_path)
 if chapter_data:
  inputs[str(chapter_path.relative_to(p))]=digest(chapter_path)
  if vertical:
   inputs["book.json"]=digest(p/"book.json")
 if approval is not None:
  inputs["creative_pack.json"]=approval["creative_pack_sha256"]
 inputs.update(insert_inputs)
 if (p/"images/review.json").is_file():
  inputs["images/review.json"]=digest(p/"images/review.json")
 if (p/ART_PLAN).is_file():
  inputs[ART_PLAN]=digest(p/ART_PLAN)
 record(p,"draft",root/name/"draft_content.json",inputs)
 return str(root/name)
