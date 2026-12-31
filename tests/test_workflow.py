import json
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from core import save, read, digest, init, record, images, storyboard, status
from direction import PATHS, apply_camera, camera_plan, report, settings, timeline
from art_review import inventory, queue, review_update, bind, CHECKS
from reading_review import caption_audit, apply_splits, aligned_letters, voice_plan, register_captions
from mix_voice import render_mix, cue_layers
from production import dashboard
from release_kit import performance, offline_page
from delivery import audit_pan_focus, opening_review, install, check_video


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)/"book"
        init(self.p,"测试")
        (self.p/"script.md").write_text("测试",encoding="utf8")
        self.ids = {"script_sha256":digest(self.p/"script.md"),"audio_sha256":"test"}
        save(self.p/"audio/final.json",dict(duration=24,**{"sha256":"test"}))
        record(self.p,"audio",self.p/"audio/final.json",{"script.md":self.ids["script_sha256"]})

    def board(self):
        rows = [{"id":f"s{i}","start":i*3,"end":i*3+3,"event":"动作"+str(i),
                 "type":"conflict","image":None,"prompt":"镜头"+str(i)} for i in range(8)]
        rows[1].update(planned_reference_shots=["s0"],event="两人搀扶",role_ids=["A","B"])
        rows[2]["shot_size"]="外景"
        rows[3]["shot_size"]="面部近景"
        save(self.p/"storyboard.json",dict(shots=rows,duration=24,**self.ids))
        record(self.p,"storyboard",self.p/"storyboard.json",{})
        return rows

    def test_literary_review_after_all_shots_and_once_per_version(self):
        from studio import concise_result
        self.board()
        save(self.p/"creative_pack.json", {"book":{"collection":"文学人间"}})
        for stage in ("script","captions","chapter_timeline","opening_plan"):
            record(self.p,stage,self.p/"script.md",{})
        work = inventory(self.p)
        self.assertNotIn("checkpoint", dashboard(self.p))
        self.assertNotIn("shots", concise_result("image-audit",work))
        self.assertEqual(concise_result("queue", queue(self.p))["worklist"], "images/worklist.json")
        work["counts"]={"approved":work["total"]}
        with patch("art_review.inventory", return_value=work):
            step=dashboard(self.p)
            self.assertEqual(step["next_step"],step["checkpoint"])
            save(self.p/"STORY_PROJECT.json",{"images_checked_by_user":digest(self.p/"storyboard.json")})
            self.assertEqual(dashboard(self.p)["next_step"],"opening-review / opening-video")
            save(self.p/"STORY_PROJECT.json",{})
            save(self.p/"creative_pack.json",{"book":{"collection":"正史权谋"}})
            self.assertNotIn("checkpoint",dashboard(self.p))

    def test_camera_respects_timing_and_never_reveals_edge(self):
        shots=self.board()
        shots[2].update(end=10,start=4)
        plan=camera_plan(shots,{"shots":{"s3":{"focus":"left"}}},3)
        self.assertNotIn("s0",plan)
        self.assertEqual(plan["s3"],"focus_left")
        self.assertEqual(plan["s7"],"ending")
        self.assertGreaterEqual(len(set(plan.values())),4)
        for name,points in PATHS.items():
            for scale,x in points:
                self.assertGreater(scale-abs(x),1)
            keys=[]
            d=SimpleNamespace(KeyframeProperty=SimpleNamespace(uniform_scale="s",position_x="x",position_y="y",alpha="a"))
            segment=SimpleNamespace(add_keyframe=lambda *k:keys.append(k))
            apply_camera(d,segment,name,4_000_000)
            self.assertTrue(all(0<=key[1]<4_000_000 for key in keys))
            positions=[k for k in keys if k[0] in ("x","y")]
            if name in ("pan_left","pan_right","focus_left","focus_right"):
                self.assertEqual(positions,[("x",0,points[0][1]),("y",0,0.0),
                                            ("x",3_999_999,points[-1][1]),("y",3_999_999,0.0)])
            else:
                self.assertEqual(positions,[])
            if name=="ending":
                self.assertEqual(keys[-4][2],keys[-3][2])
                self.assertEqual(keys[-2][2],1)
                self.assertLess(keys[-1][2],1)
        with self.assertRaises(ValueError):
            camera_plan(shots,{"shots":{"typo":{"motion":"hold"}}})

    def test_audit_pan_focus_rejects_unpaired_or_drifting_keys(self):
        def segment():
            def track(prop, start, end):
                return {"property_type": "KFType" + prop, "keyframe_list": [
                    {"curveType": "Line", "time_offset": time, "values": [value]}
                    for time, value in [(0, start), (999999, end)]
                ]}
            return {"target_timerange": {"duration": 1000000},
                    "clip": {"transform": {"x": 0, "y": 0}},
                    "common_keyframes": [track("PositionX", 0, -.043),
                                         track("PositionY", .0375, .0375),
                                         track("ScaleX", 1.025, 1.105)]}

        def check(seg):
            audit_pan_focus("s0198", "focus_right", seg, .0375)

        check(segment())
        for defect in ("missing_y", "missing_zero", "wrong_time", "flip_y", "double_offset", "wrong_direction"):
            with self.subTest(defect=defect):
                seg = segment()
                x, y, _ = seg["common_keyframes"]
                if defect == "missing_y":
                    seg["common_keyframes"].remove(y)
                elif defect == "missing_zero":
                    x["keyframe_list"].pop(0)
                elif defect == "wrong_time":
                    y["keyframe_list"][1]["time_offset"] -= 1
                elif defect == "flip_y":
                    y["keyframe_list"][1]["values"] = [-.0375]
                elif defect == "double_offset":
                    seg["clip"]["transform"]["y"] = .0375
                else:
                    x["keyframe_list"][1]["values"] = [.043]
                with self.assertRaisesRegex(ValueError, "s0198"):
                    check(seg)

    def test_frame_themes_and_overrides(self):
        self.assertEqual(settings(self.p)[1]["window"],"#372418")
        save(self.p/"direction.json",{"theme":"jade"})
        self.assertEqual(settings(self.p)[1]["window"],"#173532")
        self.assertEqual(camera_plan(self.board(),{"shots":{"s7":{"motion":"hold"}}})["s7"],"hold")
        save(self.p/"direction.json",{"theme":"typo"})
        with self.assertRaises(ValueError):
            settings(self.p)

    def test_insert_replaces_only_uncovered_frames(self):
        rows=self.board()
        plan={"inserts":{"s1":"clips/body.mp4"}}
        scenes=timeline(rows,plan,4_000_000,30)
        self.assertEqual(scenes[0][1:],(4_000_000,6_000_000,"video"))
        self.assertEqual(scenes[-1][2],24_000_000)
        with self.assertRaisesRegex(ValueError,"covered"):
            timeline(rows,plan,6_000_000,30)

    def test_directed_cut_tracks_source(self):
        file=self.p/"subtitles/plan.json"
        cues=[{"start":0,"end":3,"text":"甲","cut_after":True,"shot_size":"近景","event":"停笔"},
              {"start":3,"end":24,"text":"乙","event":"纸张飘落"}]
        save(file,dict(cues=cues,**self.ids))
        result=storyboard(self.p,file,"ink")
        self.assertEqual(result["shots"][0]["end"],3)
        self.assertIn("停笔",result["shots"][0]["prompt"])
        self.assertEqual(result["shots"][0]["narration"],"甲")
        save(file,{})
        self.assertFalse(status(self.p)["artifacts"]["storyboard"]["valid"])

    def test_pilot_bind_approve_pause_and_replace(self):
        self.board()
        work=inventory(self.p)
        self.assertEqual(len(work["pilot"]),6)
        self.assertEqual(work["shots"]["s1"]["blocked_by"],["s0"])
        self.assertNotIn("s1",work["next_shots"])
        Image.new("RGB",(192,108),"red").save(self.p/"images/a.png")
        bind(self.p,{"s0":"images/a.png"})
        key=digest(self.p/"images/a.png")
        with self.assertRaisesRegex(ValueError,"checks"):
            review_update(self.p,{"reviews":{"s0":{"state":"approved","sha256":key}}})
        row={"state":"approved","sha256":key,"checks":{k:"pass" for k in CHECKS}}
        review_update(self.p,{"reviews":{"s0":row}})
        job=next(j for j in queue(self.p) if j["id"]=="s1")
        self.assertEqual(job["references"],["images/a.png"])
        review_update(self.p,{"paused":True})
        self.assertEqual(queue(self.p),[])
        review_update(self.p,{"paused":False,"reviews":{"s0":{"state":"redo","reason":"手","sha256":key}}})
        self.assertEqual(queue(self.p)[0]["reason"],"手")
        Image.new("RGB",(192,108),"blue").save(self.p/"images/b.png")
        bind(self.p,{"s0":"images/b.png"})
        self.assertEqual(inventory(self.p)["shots"]["s0"]["replaced"],["images/a.png"])
        with self.assertRaisesRegex(ValueError,"current image"):
            review_update(self.p,{"reviews":{"s0":row}})

    def test_duplicate_path_and_same_bytes_rejected(self):
        rows=self.board()
        Image.new("RGB",(192,108),"blue").save(self.p/"images/a.png")
        shutil.copy2(self.p/"images/a.png",self.p/"images/b.png")
        for filename in ["a.png","b.png"]:
            rows[0]["image"]="images/a.png"
            rows[1]["image"]="images/"+filename
            rows[1]["event"]=rows[0]["event"]
            save(self.p/"storyboard.json",dict(shots=rows,duration=24))
            with self.assertRaisesRegex(ValueError,"Duplicate image"):
                images(self.p)
            issues=inventory(self.p,compare=True)["issues"]
            self.assertEqual({r[0] for r in issues},{"duplicate","similar_image","similar_event"})

    def test_cycle_and_stale_dashboard(self):
        rows=self.board()
        rows[0]["planned_reference_shots"]=["s1"]
        save(self.p/"storyboard.json",dict(shots=rows,duration=24))
        with self.assertRaisesRegex(ValueError,"cyclic"):
            inventory(self.p)
        self.assertEqual(dashboard(self.p)["stages"]["storyboard"],"stale")

    def test_reviewed_caption_references_and_srt(self):
        raw=dict(chunks=[dict(tokens=list("甲乙并丁"),timestamps=[0,.45,1.18,2.1])],**self.ids)
        src=self.p/"subtitles/asr.json"
        save(src,raw)
        save(self.p/"creative_pack.json",{})
        plan=self.p/"subtitles/decision.json"
        review=dict(evidence="subtitles/asr.json",asr_sha256=digest(src),reviewed=True)
        save(plan,review)
        with patch("reading_review.read_creative_pack",return_value=({}, {}, ["甲乙，丙丁。"])):
            with self.assertRaisesRegex(ValueError,"Unresolved"):
                register_captions(self.p,plan)
            self.assertFalse((self.p/"subtitles/captions.json").exists())
            review["fixes"]={"2":{"chunk":0,"token_index":2,"reason":"同音字"}}
            save(plan,review)
            out=register_captions(self.p,plan)
        self.assertTrue(status(self.p)["artifacts"]["captions"]["valid"])
        self.assertIn("00:00:01,180",(self.p/out["srt"]).read_text(encoding="utf-8-sig"))
        self.assertEqual(read(self.p/"subtitles/captions.json")["cues"][1],
                         dict(start=1.18,end=24,text="丙丁"))

    def test_caption_splits_are_evidence_only(self):
        phrase="把“外人看着圆满体面”“家里风平浪静从不吵架”“孩子绝对听话懂事”当成了家庭幸福的最高标准"
        normalized="".join(c for c in phrase if c.isalnum())
        file=self.p/"subtitles/captions.json"
        save(file,dict(cues=[dict(text=phrase,start=0,end=10)],**self.ids))
        src=self.p/"subtitles/evidence.json"
        save(src,dict(chunks=[dict(tokens=list(normalized),timestamps=[.24*i for i in range(len(normalized))])],**self.ids))
        self.assertEqual(caption_audit(self.p)["proposed"],0)
        audit=caption_audit(self.p,src)
        self.assertEqual(audit["proposed"],1)
        chosen=self.p/"selected.json"
        save(chosen,dict(evidence="subtitles/evidence.json",cues_sha256=digest(file),
                         evidence_sha256=digest(src),accept=[1]))
        save(self.p/"STORY_PROJECT.json",{"title":"保留"})
        result=apply_splits(self.p,chosen)
        state=read(self.p/"STORY_PROJECT.json")
        self.assertEqual(state["title"],"保留")
        self.assertEqual(state["srt"],result["srt"])
        self.assertEqual(state["caption_count"],result["captions"])
        self.assertTrue((self.p/result["srt"]).is_file())
        rows=read(file)["cues"]
        self.assertEqual("".join(r["text"] for r in rows),phrase)
        self.assertEqual(rows[-1]["end"],10)
        self.assertTrue(all(a["end"]==b["start"] for a,b in zip(rows,rows[1:])))
        with self.assertRaisesRegex(ValueError,"stale"):
            apply_splits(self.p,chosen)

    def test_unaligned_token_is_never_interpolated(self):
        raw=dict(chunks=[dict(tokens=["甲乙","丁"],timestamps=[.1,1])],**self.ids)
        matched,diff=aligned_letters(self.p,raw,"甲乙丙丁")
        self.assertEqual(set(matched),{0,3})
        self.assertEqual(diff[0]["expected"],"丙")
        with self.assertRaisesRegex(ValueError,"bound"):
            aligned_letters(self.p,{**raw,"audio_sha256":"wrong"},"甲")

    def test_voice_duration_boundaries_use_unrounded_estimate(self):
        self.assertEqual(read(self.p/"book.json")["minutes"], 22)
        for count, expected in ((6299, "too_short"), (6300, "ok"), (6499, "ok"),
                                (6500, "ok"), (6700, "ok"), (6863, "ok"), (7200, "ok"),
                                (7400, "ok"), (7401, "ok"), (7875, "ok"), (7876, "too_long")):
            with self.subTest(count=count), patch("reading_review.read_creative_pack",
                    return_value=({"book":{}}, {}, ["甲"*count+"。123！"])):
                result = voice_plan(self.p)
                self.assertEqual(result["speed"], 1.0)
                self.assertEqual(result["target_minutes"], 22)
                self.assertEqual(result["hanzi_per_minute"], 315)
                self.assertEqual(result["guardrail_minutes"], [20,25])
                self.assertEqual(result["recommended_hanzi"], [6500,7400])
                self.assertEqual(result["hanzi_status"], "below" if count<6500 else "above" if count>7400 else "ok")
                self.assertEqual(result["duration_status"], expected)
                self.assertAlmostEqual(result["estimated_minutes"], count/315, places=4)

    def test_voice_plan_uses_layout_and_reports_actual_duration_separately(self):
        from production import run
        args = SimpleNamespace(input=None, output=None, layout=None)
        with patch("reading_review.read_creative_pack",
                   return_value=({"book":{"target_minutes":28}}, {}, ["甲"*6863])) as pack:
            for layout in (None, "horizontal", "vertical"):
                args.layout = layout
                run("voice-plan", self.p, args)
                pack.assert_called_with(self.p, require_screen_copy=layout=="vertical")
            for seconds, state in ((1199.999, "too_short"), (1200, "ok"),
                                   (1500, "ok"), (1500.001, "too_long")):
                save(self.p/"audio/final.json", {"duration":seconds})
                plan = voice_plan(self.p)
                self.assertEqual(plan["duration_status"], "ok")
                self.assertEqual(plan["actual_duration_status"], state)
                self.assertIn("旧工程", plan["target_minutes_warning"])
            self.assertNotIn("actual_minutes", voice_plan(self.p, review_audio=False))

    def test_voice_plan_keeps_init_target_if_handoff_omits_minutes(self):
        save(self.p/"book.json", {"minutes":24})
        with patch("reading_review.read_creative_pack", return_value=({"book":{}}, {}, ["甲"*6863])):
            self.assertEqual(voice_plan(self.p)["target_minutes"], 24)

    def test_review_uses_configured_budget_and_accepts_legacy_plan(self):
        from writing import review
        plan = dict(proposals=[{}, {}, {}], mode="A", mode_selection_rationale="故事",
                    chapters=[dict(chapter_id="01", title="开篇", question="谁", interpretation="动作",
                                   transition_question="为何", emotion_role="悬念", fact_notes="已核",
                                   evidence=["a"], target_hanzi=6930)])
        save(self.p/"research/sources.json", {"a":{"status":"verified"}})
        save(self.p/"writing-plan.json", plan)
        for count in (6299, 6300, 6863, 7400, 7875, 7876):
            (self.p/"chapters/01.md").write_text("甲"*count, encoding="utf8")
            r = review(self.p)
            expected = ["script_under_duration_budget"] if count<6300 else ["script_over_duration_budget"] if count>7875 else []
            self.assertEqual(r["issues"], expected)
            self.assertEqual(r["target_hanzi"], 6930)
            self.assertEqual(r["estimated_minutes"], count / 315)
        plan["minutes"] = 25
        for old_budget in (7500, 9125):
            plan["chapters"][0]["target_hanzi"] = old_budget
            save(self.p/"writing-plan.json", plan)
            self.assertNotIn("budget_total", review(self.p)["issues"])

    def test_static_dashboard_ignores_old_opening_files(self):
        self.board()
        save(self.p/"creative_pack.json", {"book":{"collection":"文学人间"}, "opening_video":{"mode":"static"}})
        for stage in ("script","captions","chapter_timeline","opening_plan","opening_video"):
            record(self.p,stage,self.p/"script.md",{})
        (self.p/"opening").mkdir()
        (self.p/"opening/video.json").write_text("obsolete", encoding="utf8")
        work = inventory(self.p)
        work["counts"] = {"approved":work["total"]}
        with patch("art_review.inventory", return_value=work):
            step = dashboard(self.p)
        self.assertEqual(step["next_step"], "draft")
        self.assertNotIn("opening_end", step)
        self.assertFalse({"opening_plan","opening_video"}.intersection(step["stages"]))

    def test_voice_history_matches_profile(self):
        history=self.p/"rates.json"
        profile=read(Path(__file__).resolve().parents[1]/"configs/voice.json")
        row=dict(voice_id=profile["voice_id"],speed=profile["voice_settings"]["speed"],hanzi=348,seconds=60)
        save(history,[row,{**row,"speed":1.12,"hanzi":365}])
        with patch("reading_review.read_creative_pack",return_value=({"book":{}},{},["甲乙"])):
            self.assertEqual(voice_plan(self.p,history)["hanzi_per_minute"],348)
            save(self.p/"voice_history.json", [row,{**row,"hanzi":372},{**row,"speed":.7,"hanzi":10}])
            self.assertEqual(voice_plan(self.p)["hanzi_per_minute"],360)
            save(self.p/"voice_history.json", [{**row,"speed":1.12,"hanzi":365}])
            self.assertEqual(voice_plan(self.p)["hanzi_per_minute"],315)

    def test_score_guards(self):
        file=self.p/"score.json"
        score=report(self.p)["score"]
        self.assertEqual(score["track"],"养心安神曲（古琴）")
        self.assertEqual(score["cue_kinds"],["effect"])
        self.assertEqual((score["narration_gain_db"],score["music_gain_db"]),(3,-32))
        for kind in ("music","duck"):
            save(file,{"cues":[dict(kind=kind,start=0,end=.7,gain_db=-24)]})
            with self.assertRaisesRegex(ValueError,"only effect"):
                cue_layers(file,[],48000)
        save(file,{"cues":[dict(kind="effect",start=0,end=.7,gain_db=-24,file="unlicensed.wav")]})
        with self.assertRaisesRegex(ValueError,"license"):
            cue_layers(file,[],48000)
        save(file,{"cues":[dict(kind="effect",start=0,end=5,gain_db=-12)]})
        with self.assertRaisesRegex(ValueError,"range"):
            cue_layers(file,[],48000)

    def test_effect_keeps_music_and_sample_count(self):
        def silence(name,rate,channels):
            with wave.open(str(self.p/name),"wb") as file:
                file.setparams((channels,2,rate,0,"NONE",""))
                file.writeframes(b"\0\0"*channels*rate*2)
        silence("voice.wav",24000,1)
        import math, struct
        with wave.open(str(self.p/"music.wav"),"wb") as f:
            f.setparams((2,2,48000,0,"NONE",""))
            f.writeframes(b"".join(struct.pack("<hh",round(9000*math.sin(i*.08)),
                                              round(9000*math.sin(i*.09))) for i in range(96000)))
        with wave.open(str(self.p/"effect.wav"),"wb") as f:
            f.setparams((1,2,24000,0,"NONE",""))
            f.writeframes(b"".join(struct.pack("<h",round(14000*math.sin(i*.04))) for i in range(24000)))
        save(self.p/"score.json",{"cues":[
             dict(kind="effect",start=.3,end=1.3,gain_db=-18,file="effect.wav",rights="test tone")]})
        render_mix(self.p/"voice.wav",self.p/"music.wav",self.p/"base.wav")
        with patch.dict("mix_voice.SCORE",reference_sha256=digest(self.p/"music.wav")):
            result=render_mix(self.p/"voice.wav",self.p/"music.wav",self.p/"out.wav",score=self.p/"score.json")
        self.assertTrue(result["music_reference_match"])
        with wave.open(str(self.p/"base.wav")) as f:
            clean=f.readframes(96000)
        with wave.open(str(self.p/"out.wav")) as f:
            self.assertEqual(f.getnframes(),96000)
            mixed=f.readframes(96000)
        a,b=14400*4,62400*4
        self.assertTrue(any(clean[:a]))
        self.assertEqual(clean[:a],mixed[:a])
        self.assertNotEqual(clean[a:b],mixed[a:b])
        self.assertEqual(clean[b:],mixed[b:])

    def test_metrics_snapshots_idempotent_and_html_escaped(self):
        save(self.p/"creative_pack.json",{"titles":{"douyin":"小城"}})
        file=self.p/"obs.json"
        row=dict(platform="douyin",release="v01",window="24h",cover="v02",opening="v01",
                 topic="小城",observed_at="2026-01-01",retention_3s=81.4)
        save(file,row)
        performance(self.p,file)
        self.assertEqual(len(performance(self.p,file)[0]["snapshots"]),1)
        save(file,{**row,"cover_ctr":101})
        with self.assertRaises(ValueError):
            performance(self.p,file)
        self.assertIn("&lt;b&gt;",offline_page("示例",[("抖音","<b>")],{}))

    def test_performance_retains_separate_72h_and_96h_snapshots(self):
        save(self.p/"creative_pack.json", {"titles":{"douyin":"苏秦合纵"}})
        file = self.p/"metrics.json"
        for period, views, day in (("24h", 2027, 2), ("72h", 2300, 4), ("96h", 2500, 5)):
            save(file, dict(platform="douyin", release="v01", window=period, cover="v02",
                            opening="v01", topic="苏秦", observed_at=f"2026-01-{day:02}",
                            views=views))
            performance(self.p, file)
        rows = performance(self.p)
        self.assertEqual({r["window"]: [s["views"] for s in r["snapshots"]] for r in rows},
                         {"24h":[2027], "72h":[2300], "96h":[2500]})

    def test_render_qc_flags_black_silence_and_missing_chapter(self):
        import subprocess
        from core import tool
        movie=self.p/"test.mp4"
        subprocess.run([tool("ffmpeg"),"-v","error","-filter_complex",
                        "color=black:s=160x90:r=30:d=4[v];anullsrc=r=48000:cl=stereo:d=4[a]",
                        "-map","[v]","-map","[a]","-t","4","-c:v","mpeg4",
                        "-c:a","aac",str(movie)],check=True)
        save(self.p/"subtitles/chapter_timeline.json",dict(chapters=[
            {"title":"开场","start":0},{"title":"尾声","start":15}],**self.ids))
        report=check_video(self.p,movie)
        self.assertEqual(len(report["chapter_review"]),1)
        self.assertTrue(any("尾声" in flag for flag in report["flags"]))
        self.assertTrue(any("black_start" in evt for evt in report["events"]))
        self.assertTrue(any("silence_start" in evt for evt in report["events"]))

    def test_directed_shots_never_pass_without_approval(self):
        file=self.p/"subtitles/plan.json"
        save(file,dict(cues=[{"start":0,"end":24,"text":"甲","cut_after":True}],**self.ids))
        data=storyboard(self.p,file,"ink")
        Image.new("RGB",(192,108),"blue").save(self.p/"images/a.png")
        data["shots"][0]["image"]="images/a.png"
        save(self.p/"storyboard.json",data)
        with self.assertRaisesRegex(ValueError,"Visual review"):
            images(self.p)

    def test_opening_review_and_install_safety(self):
        save(self.p/"opening/plan.json",{"clips":[{}]})
        src=self.p/"clips.json"
        save(src,{"clips":[]})
        with self.assertRaisesRegex(ValueError,"one reviewed"):
            opening_review(self.p,src)
        with self.assertRaisesRegex(ValueError,"new draft folder"):
            install(self.p,self.p/"audio")
