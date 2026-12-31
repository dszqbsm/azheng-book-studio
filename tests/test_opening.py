import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from core import digest, init, read, save, status
from draft import export
from opening import PLAN, next_step, prepare, register, _validate_video


class OpeningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = self.p = Path(temp.name) / "book"
        init(p, "试片")
        (p / "script.md").write_text("他推开门。孩子跑了出去。这是他第一次出门。", encoding="utf-8")
        (p / "audio/source.wav").write_bytes(b"mix")
        hashes = dict(script_sha256=digest(p / "script.md"), audio_sha256=digest(p / "audio/source.wav"))
        save(p / "audio/final.json", dict(file="audio/source.wav", sha256=hashes["audio_sha256"], duration=32))
        cues = [dict(start=0, end=8, text="他推开门"), dict(start=8, end=19.38, text="孩子跑了出去"),
                dict(start=19.38, end=32, text="这是他第一次出门")]
        save(p / "subtitles/captions.json", dict(**hashes, cues=cues))
        shots = []
        for i, (start, end) in enumerate([(0, 10), (10, 22), (22, 32)], 1):
            name = f"images/s{i}.png"
            Image.new("RGB", (160, 90), (i, 1, 2)).save(p / name)
            shots.append(dict(id=f"s{i}", start=start, end=end, image=name))
        save(p / "storyboard.json", dict(**hashes, duration=32, shots=shots))
        self.spec = dict(end_cue=2, reason="跑出门后转为背景解说", clips=[
            dict(end=9.38, frames=["images/s1.png"], beats=["门被推开"] * 10),
            dict(frames=["images/s2.png"], beats=["孩子向外跑"] * 10),
        ])
        self.source = p / "edit.mp4"
        self.source.write_bytes(b"mock")
        self.plan = p / "spec.json"

    def prepare(self):
        save(self.plan, self.spec)
        return prepare(self.p, self.plan)

    def test_new_book_and_bundle(self):
        Image.new("RGB", (1671, 941)).save(self.p / "images/s1.png")
        self.assertTrue(read(self.p / "book.json")["dynamic_opening"])
        self.assertEqual(next_step(self.p), "opening-plan")
        with self.assertRaisesRegex(ValueError, "opening-plan"):
            export(self.p, layout="horizontal")
        result = self.prepare()
        self.assertEqual((result["end"], result["resume_shot"]), (19.38, "s2"))
        self.assertEqual(read(self.p / PLAN)["next_line"], "这是他第一次出门")
        with ZipFile(result["zip"]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(sum(not item.is_dir() for item in archive.infolist()), 5)
            self.assertTrue(any(path.endswith("02/01.png") for path in archive.namelist()))
        self.assertEqual(next_step(self.p), "opening-video")
        with self.assertRaisesRegex(ValueError, "opening-video"):
            export(self.p, layout="horizontal")
        self.spec["end_cue"] = 1
        self.spec["clips"] = self.spec["clips"][1:]
        self.assertEqual(self.prepare()["end"], 8)
        self.assertTrue(Path(result["zip"]).exists())

    def test_upstream_anchor_crosses_cues_and_cannot_be_overridden(self):
        opening = dict(mode="dynamic", end_anchor="推开门。孩子跑了出去！", scene_intent="孩子跑出门接静帧")
        save(self.p / "creative_pack.json", dict(opening_video=opening))
        self.spec.pop("end_cue")
        result = self.prepare()
        self.assertEqual((result["end_cue"], result["end"]), (2, 19.38))
        self.assertEqual(read(self.p / PLAN)["opening_video"], opening)
        for wrong in (1, 3, 2.0, None):
            self.spec["end_cue"] = wrong
            with self.assertRaisesRegex(ValueError, "end_cue=2.*19.38"):
                self.prepare()
        self.spec["end_cue"] = 2
        self.prepare()
        opening["end_anchor"] = "他推开门"
        save(self.p / "creative_pack.json", dict(opening_video=opening))
        self.assertEqual(next_step(self.p), "opening-plan")
        with self.assertRaisesRegex(ValueError, "end_cue=1"):
            self.prepare()

    def test_missing_or_repeated_caption_anchor(self):
        save(self.p / "creative_pack.json", dict(opening_video=dict(
            mode="dynamic", end_anchor="孩子跑了出去", scene_intent="孩子跑出门")))
        file = self.p / "subtitles/captions.json"
        doc = read(file)
        for text, error in (("孩子跑回来了", "not found"), ("孩子跑了出去孩子跑了出去", "repeated")):
            doc["cues"][1]["text"] = text
            save(file, doc)
            with self.assertRaisesRegex(ValueError, error):
                self.prepare()

    def test_static_skips_even_existing_opening(self):
        self.prepare()
        save(self.p / "creative_pack.json", {"opening_video": {"mode":"static"}})
        self.assertEqual(next_step(self.p), "draft")
        with self.assertRaisesRegex(ValueError, "draft --static-opening"):
            self.prepare()
        with self.assertRaisesRegex(ValueError, "draft --static-opening"):
            register(self.p, self.source)

    @patch("opening.tool", side_effect=lambda name: name)
    @patch("opening.subprocess.run")
    def test_three_group_opening_from_cue_to_registered_master(self, run, _tool):
        file = self.p / "subtitles/captions.json"
        doc = read(file)
        self.spec["clips"][0]["end"] = 10
        self.spec["clips"].append(dict(frames=["images/s3.png"], beats=["门外脚步渐远"] * 10))
        # Include the measured 苏秦 and 孙膑 cuts, plus both ends of the v2.4 range.
        cuts = [(18, 22), (18.60, 24.83), (19, 28), (19.56, 28.94), (20, 30), (20, 30.001)]
        for upstream in (False, True):
            if upstream:
                opening = dict(end_anchor="孩子跑了出去", scene_intent="孩子跑出门")
                save(self.p / "creative_pack.json", dict(opening_video=opening))
                self.spec.pop("end_cue")
            for second, end in cuts:
                with self.subTest(upstream=upstream, end=end):
                    self.spec["clips"][1]["end"] = second
                    doc["cues"][1]["end"] = doc["cues"][2]["start"] = end
                    save(file, doc)
                    if end > 30:
                        with self.assertRaisesRegex(ValueError, "不得超过 30"):
                            self.prepare()
                        continue
                    result = self.prepare()
                    self.assertEqual((result["end_cue"], result["end"], result["resume_shot"]), (2, end, "s3"))
                    plan = read(self.p / PLAN)
                    self.assertEqual([(c["start"], c["end"]) for c in plan["clips"]],
                                     [(0, 10), (10, second), (second, end)])
                    if upstream:
                        self.assertEqual(plan["opening_video"], dict(opening, mode="dynamic"))
                        self.assertEqual(read(self.p / "creative_pack.json")["opening_video"], opening)
                    with ZipFile(result["zip"]) as archive:
                        prompts = [n for n in archive.namelist() if n.endswith("/提示词.txt")]
                        self.assertEqual(len(prompts), 3)
                        self.assertTrue(all("16:9" in archive.read(n).decode("utf-8") for n in prompts))
                    # ffprobe reports the nearest 30 fps frame, not the exact subtitle time.
                    stream = dict(codec_type="video", width=1920, height=1080,
                                  duration=f"{round(end * 30) / 30:.6f}")
                    run.return_value.stdout = json.dumps(dict(streams=[stream]))
                    self.assertEqual(register(self.p, self.source)["end"], end)
                    self.assertEqual(next_step(self.p), "draft")

    def test_too_many_groups_still_rejected(self):
        self.spec["clips"] *= 2
        with self.assertRaisesRegex(ValueError, "最多使用 3 组"):
            self.prepare()

    def test_bad_cuts_beats_images_and_versions(self):
        for i in (0, 3, 1.5):
            self.spec["end_cue"] = i
            with self.assertRaisesRegex(ValueError, "cue"):
                self.prepare()
        self.spec["end_cue"] = 2
        self.spec["clips"][0]["end"] = 8
        with self.assertRaisesRegex(ValueError, "10 seconds"):
            self.prepare()
        clip = self.spec["clips"][0]
        clip["end"] = 9.38
        clip["beats"].pop()
        with self.assertRaisesRegex(ValueError, "ten"):
            self.prepare()
        clip["beats"].append("门开了")
        clip["frames"] = ["../other.png"]
        with self.assertRaisesRegex(ValueError, "inside"):
            self.prepare()
        (self.p / "script.md").write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "version"):
            self.prepare()

    @patch("opening._validate_video")
    def test_literary_reuses_current_package_without_invalidating_edit(self, probe):
        save(self.p / "creative_pack.json", {"book":{"collection":"文学人间"}})
        first = self.prepare()
        register(self.p, self.source)
        again = self.prepare()
        self.assertEqual(again["zip"], first["zip"])
        self.assertEqual(again["next_step"], "draft")
        Path(first["zip"]).write_bytes(b"invalid")
        changed = self.prepare()
        self.assertNotEqual(first["zip"], changed["zip"])
        self.spec["clips"][0]["beats"][0] = "抬头"
        self.assertNotEqual(self.prepare()["zip"], changed["zip"])

    @patch("opening._validate_video")
    def test_edit_is_versioned_and_invalidates_on_replan_or_media_change(self, probe):
        with self.assertRaisesRegex(ValueError, "opening-plan"):
            register(self.p, self.source)
        self.prepare()
        sfx = self.p / "fx.wav"
        with wave.open(str(sfx), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", "none"))
            w.writeframes(bytes(8000))
        with self.assertRaisesRegex(ValueError, "ambience"):
            register(self.p, self.source, sfx)
        edited = register(self.p, self.source)
        probe.assert_called_with(self.source.resolve(), 19.38)
        self.assertEqual(next_step(self.p), "draft")
        self.prepare()
        self.assertFalse(status(self.p)["artifacts"]["opening_video"]["valid"])
        updated = register(self.p, self.source)
        self.assertNotEqual(updated["video"], edited["video"])
        (self.p / updated["video"]).write_bytes(b"changed")
        self.assertEqual(next_step(self.p), "opening-video")
        (self.p / "images/s1.png").write_bytes(b"changed")
        self.assertEqual(next_step(self.p), "opening-plan")

    @patch("opening.tool", side_effect=lambda name: name)
    @patch("opening.subprocess.run")
    def test_reject_preview_audio_wrong_size_and_static_tail(self, run, _tool):
        stream = dict(codec_type="video", width=1280, height=720, duration="19.380")
        for streams in ([stream, {"codec_type": "audio"}], [dict(stream, width=720)],
                        [dict(stream, duration="22.38")], [dict(stream, duration="nan")]):
            run.return_value.stdout = json.dumps(dict(streams=streams))
            with self.assertRaises(ValueError):
                _validate_video(self.source, 19.38)
        run.return_value.stdout = json.dumps(dict(streams=[stream]))
        _validate_video(self.source, 19.38)
        self.assertEqual(run.call_args.args[0][0], "ffmpeg")
