import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chapter_timeline import build_chapter_timeline
from core import digest, init, read, record, save
from draft import export
from vertical_chapters import fit_label

SCREEN_COPY = {
    "top_line1": "《茶馆》里王利发的一辈子",
    "top_line2": "改了生意，怎么还守不住？",
    "bottom_tagline": "阿正读人间 · 文学人间",
}


class _FakeTimerange:
    def __init__(self, start, duration):
        self.start = start
        self.duration = duration


class _FakeSegment:
    def __init__(self, material, timerange, **kwargs):
        self.material = material
        self.timerange = timerange
        self.settings = kwargs
        self.keyframes = []

    def add_keyframe(self, *args):
        self.keyframes.append(args)

    def export_material(self):
        return {"force_apply_line_max_width": False}


class _FakeScript:
    def __init__(self, draft_dir, width, height, fps):
        self.draft_dir = Path(draft_dir)
        self.canvas = (width, height, fps)
        self.tracks = {}
        self.content = {"id": "template"}
        (self.draft_dir / "draft_meta_info.json").write_text("{}", encoding="utf-8")

    def append_track(self, spec):
        self.tracks[spec] = []

    def add_segment(self, seg, track_name):
        self.tracks[track_name].append(seg)

    def save(self):
        (self.draft_dir / "draft_content.json").write_text(json.dumps(self.content), encoding="utf-8")


class DraftLayoutTests(unittest.TestCase):
    def setUp(self):
        captured = self.captured = {}
        fake = types.ModuleType("pyJianYingDraft")
        fake.TrackType = types.SimpleNamespace(video="video", audio="audio", text="text")
        fake.TrackSpec = lambda track_type, name: name
        fake.Timerange = _FakeTimerange
        fake.VideoMaterial = lambda path: types.SimpleNamespace(path=path, duration=4_000_000)
        fake.AudioMaterial = lambda path: types.SimpleNamespace(path=path, duration=10_000_000)
        fake.VideoSegment = _FakeSegment
        fake.AudioSegment = _FakeSegment
        fake.TextSegment = _FakeSegment
        fake.TextStyle = lambda **kw: kw
        fake.TextBorder = lambda **kw: kw
        fake.TextShadow = lambda **kw: kw
        fake.ClipSettings = lambda **kw: kw
        fake.KeyframeProperty = types.SimpleNamespace(uniform_scale="scale", position_x="pos_x", position_y="pos_y")

        class FakeDraftFolder:
            def __init__(self, root):
                self.root = Path(root)

            def create_draft(self, name, width, height, fps, maintrack_adsorb=False):
                folder = self.root / name
                folder.mkdir(parents=True)
                captured["script"] = _FakeScript(folder, width, height, fps)
                return captured["script"]

        fake.DraftFolder = FakeDraftFolder
        engine = patch.dict(sys.modules, {"pyJianYingDraft": fake})
        engine.start()
        self.addCleanup(engine.stop)

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = self.project = Path(temp.name) / "ep"
        init(p, "茶馆", 22)
        # Existing layout fixtures represent pre-opening projects.
        book = json.loads((p / "book.json").read_text(encoding="utf-8"))
        book.pop("dynamic_opening", None)
        save(p / "book.json", book)
        (p / "script.md").write_text("老掌柜打开茶馆的门。\n店里的桌椅还在原处。", encoding="utf-8")
        record(p, "script", p / "script.md", {})
        (p / "audio/mock.wav").write_bytes(b"MOCK")
        audio = {"file": "audio/mock.wav", "sha256": digest(p / "audio/mock.wav"), "duration": 10.0}
        self.hashes = {"audio_sha256": audio["sha256"], "script_sha256": digest(p / "script.md")}
        save(p / "audio/final.json", audio)
        record(p, "audio", p / "audio/final.json", {"script.md": self.hashes["script_sha256"]})
        shots = []
        for index, start, end, motion in (
            (1, 0.0, 5.0, "slow_push_in"),
            (2, 5.0, 10.0, "slow_pull_out"),
        ):
            image = f"images/s{index:04}.png"
            Image.new("RGB", (192, 108), (30 * index, 60, 80)).save(p / image)
            shots.append({"id": f"s{index:04}", "start": start, "end": end, "image": image,
                          "motion": motion, "status": "done"})
        save(p / "storyboard.json", {"schema": 1, **self.hashes, "duration": 10.0,
                                    "image_aspect_ratio": "16:9", "shots": shots})
        record(p, "storyboard", p / "storyboard.json", {
            "script.md": self.hashes["script_sha256"], "audio/final.json": digest(p / "audio/final.json"),
        })
        # The last subtitle ends well before the seal, cursor and frame.
        save(p / "subtitles/captions.json", {
            **self.hashes, "cues": [{"start": 0.0, "end": 4.0, "text": "老掌柜打开茶馆的门"}],
        })

    def write_creative_pack(self, screen_copy=None, opening_video=None):
        p = self.project
        pack = {
            "schema": 1,
            "book": {"title": "茶馆", "collection": "文学人间"},
            "titles": {"xiaohongshu": "《茶馆》王利发守得住吗", "douyin": "《茶馆》生意怎么做不下去了",
                       "weixin_channels": "《茶馆》守不住的生意", "kuaishou": "茶馆里的王利发"},
            "description": "王利发一次次想办法守住茶馆。",
            "tags": ["#读书", "#精读名著", "#茶馆", "#人情世故", "#经典重读"],
            "cover": {"display_title": "茶馆", "subtitle": "开门继续做生意", "scene_intent": "王利发推开店门"},
            "chapters": [
                {"display_title": "开场", "anchor_sentence": "老掌柜打开茶馆的门"},
                {"display_title": "店里", "anchor_sentence": "店里的桌椅还在原处"},
            ],
            "pinned_comment": "接着听《围城》，看另一种身不由己。",
        }
        if opening_video is not None:
            pack["opening_video"] = opening_video
        if screen_copy is not None:
            pack["screen_copy"] = screen_copy
        save(p / "creative_pack.json", pack)
        evidence = p / "subtitles/reviewed_tokens.json"
        save(evidence, {**self.hashes, "tokens": [
            {"text": row["anchor_sentence"], "time": time}
            for row, time in zip(pack["chapters"], (0.1, 5.25))
        ]})
        build_chapter_timeline(p, evidence)

    def test_brand_seal_spans_full_video_not_last_subtitle(self):
        export(self.project)
        draft = self.captured["script"]
        self.assertEqual(draft.canvas, (1920, 1080, 30))
        self.assertNotIn("Vertical frame", draft.tracks)
        self.assertEqual(draft.tracks["Brand seal"][0].timerange.duration, 10_000_000)
        subtitle = draft.tracks["Subtitles"][0]
        self.assertEqual(subtitle.settings["clip_settings"], {"transform_y": -900 / 1080})
        self.assertEqual(subtitle.settings["style"]["size"], 6.5)
        self.assertEqual(subtitle.settings["border"]["width"], 14)
        self.assertEqual(subtitle.settings["shadow"]["alpha"], 0.42)
        second = Path(export(self.project, layout="horizontal"))
        first_id = json.loads((draft.draft_dir / "draft_meta_info.json").read_text(encoding="utf-8"))["draft_id"]
        second_id = json.loads((second / "draft_content.json").read_text(encoding="utf-8"))["id"]
        self.assertNotEqual(first_id, second_id)

    def test_vertical_chapter_text_fits_before_shortening(self):
        font = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 24)
        title = "结语：清濯缨浊濯足"
        for text, width, short, expected in (
            ("开场", 52, None, ("开场",)),
            ("开场", 20, None, ("开", "场")),
            ("筒子楼里的婚姻账单", 154, None, ("筒子楼里的", "婚姻账单")),
            ("三面镜子与职场规则", 156, None, ("三面镜子", "与职场规则")),
            (title, 240, "结语", (title,)),
            ("结语：得与失", 73, None, ("结语：", "得与失")),
            (title, 73, None, ("清濯缨", "浊濯足")),
            ("第十二章：得与失", 45, None, ("得", "与失")),
            ("这场选择留给全家的代价", 73, "全家的代价", ("全家的", "代价")),
        ):
            with self.subTest(title=text, width=width):
                lines, face = fit_label(text, width, font, short)
                self.assertEqual(lines, expected)
                self.assertTrue(all(face.getlength(line) <= width - 6 for line in lines))
        with self.assertWarnsRegex(UserWarning, "vertical_chapter_labels"):
            lines, face = fit_label("格外漫长又无法直接省掉前缀的章节标题", 73, font)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))
        self.assertTrue(all(face.getlength(line) <= 67 for line in lines))

    def test_short_labels_are_vertical_only_and_keep_the_original_timeline(self):
        self.write_creative_pack(SCREEN_COPY)
        p = self.project
        source = p / "creative_pack.json"
        pack = json.loads(source.read_text(encoding="utf-8"))
        title = "留在店里的最后一位老掌柜"
        pack["chapters"][1]["display_title"] = title
        save(source, pack)
        evidence = p / "subtitles/reviewed_tokens.json"
        tokens = json.loads(evidence.read_text(encoding="utf-8"))
        tokens["tokens"][1]["time"] = 9.33
        save(evidence, tokens)
        build_chapter_timeline(p, evidence)
        timeline = p / "subtitles/chapter_timeline.json"
        before = digest(source), digest(timeline)
        book = json.loads((p / "book.json").read_text(encoding="utf-8"))
        save(p / "book.json", {**book, "vertical_chapter_labels": {title: "最后的掌柜"}})
        from vertical_chapters import draw_label
        with patch("vertical_chapters.draw_label", wraps=draw_label) as draw:
            for layout in ("vertical", "horizontal"):
                draw.reset_mock()
                export(p, layout=layout)
                if layout == "vertical":
                    self.assertEqual([call.args[1][0] for call in draw.call_args_list],
                                     [("开场",), ("最后的", "掌柜")] * 2)
                else:
                    draw.assert_not_called()
                track = self.captured["script"].tracks["Chapter bar"]
                self.assertEqual(track[1].timerange.start, round(280 * 1_000_000 / 30))
        self.assertEqual((digest(source), digest(timeline)), before)

    def test_vertical_requires_screen_copy_before_generating_a_draft(self):
        with self.assertRaisesRegex(ValueError, "screen_copy"):
            export(self.project, layout="vertical")
        self.write_creative_pack()
        with self.assertRaisesRegex(ValueError, "screen_copy"):
            export(self.project, layout="vertical")
        self.assertFalse(any((self.project / "draft").iterdir()))
        export(self.project)
        self.assertEqual(self.captured["script"].canvas, (1920, 1080, 30))
        self.assertNotIn("Vertical frame", self.captured["script"].tracks)

    def test_cli_native_default_and_explicit_portrait(self):
        from studio import main
        from contextlib import redirect_stdout
        from io import StringIO
        self.write_creative_pack(SCREEN_COPY, opening_video={"mode":"static"})
        for args, canvas in (([], (1920, 1080, 30)), (["--layout","vertical"], (1080, 1920, 30))):
            with patch.object(sys, "argv", ["studio.py","draft",str(self.project),*args]), redirect_stdout(StringIO()):
                main()
            self.assertEqual(self.captured["script"].canvas, canvas)
            self.assertEqual("Vertical frame" in self.captured["script"].tracks, bool(args))

    def test_upstream_static_overrides_book_and_skips_dynamic_assets(self):
        p = self.project
        self.write_creative_pack(SCREEN_COPY, opening_video={"mode":"static"})
        save(p/"book.json", dict(read(p/"book.json"), dynamic_opening=True))
        export(p)
        tracks = self.captured["script"].tracks
        self.assertNotIn("Opening ambience", tracks)
        self.assertTrue(tracks["Images"][0].material.path.endswith(".png"))

    def test_dynamic_opening_trims_only_covered_picture_time(self):
        from opening import prepare, register
        import wave
        p = self.project
        self.write_creative_pack(SCREEN_COPY)
        spec = p / "spec.json"
        save(spec, dict(end_cue=1, reason="开门后转入解说", clips=[
            dict(frames=["images/s0001.png"], beats=["掌柜推门"] * 10),
        ]))
        captions = p / "subtitles/captions.json"
        for end in (4.0, 5.0, 5.34):
            save(captions, {**self.hashes, "cues": [
                dict(start=0, end=end, text="老掌柜打开茶馆的门"),
                dict(start=end, end=10, text="店里的桌椅还在原处"),
            ]})
            prepare(p, spec)
            (p / "edit.mp4").write_bytes(b"video")
            with wave.open(str(p / "sfx.wav"), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", "none"))
                w.writeframes(bytes(round(end * 16000)))
            with patch("opening._validate_video"):
                register(p, p / "edit.mp4", p / "sfx.wav")
            export(p, layout="vertical" if end == 5.34 else "horizontal")
            tracks = self.captured["script"].tracks
            story = tracks["Images"]
            self.assertEqual(len(story), 3 if end < 5 else 2)
            self.assertTrue(story[0].material.path.endswith(".mp4"))
            self.assertEqual(story[0].settings["volume"], 0)
            self.assertEqual(story[0].keyframes, [])
            self.assertEqual(story[0].timerange.duration, tracks["Subtitles"][1].timerange.start)
            self.assertEqual(story[0].timerange.duration, tracks["Opening ambience"][0].timerange.duration)
            self.assertEqual(len(tracks["Narration"]), 1)
            for prev, curr in zip(story, story[1:]):
                self.assertEqual(prev.timerange.start + prev.timerange.duration, curr.timerange.start)
                self.assertEqual(len(curr.keyframes), 2)
            self.assertEqual(story[-1].timerange.start + story[-1].timerange.duration, 10_000_000)
        export(p, layout="horizontal", static_opening=True)
        self.assertNotIn("Opening ambience", self.captured["script"].tracks)
        self.assertTrue(self.captured["script"].tracks["Images"][0].material.path.endswith(".png"))

    def test_legacy_test_copy_reuses_chapter_timeline_and_cannot_override_a_pack(self):
        path = self.project / "subtitles/chapter_timeline.json"
        save(path, {**self.hashes, "chapters": [
            {"start": 0, "title": "开场"},
            {"start": 5.25, "title": "店里"},
        ]})
        captions = self.project / "subtitles/captions.json"
        historical_text = "老掌柜进门，桌椅还在。"
        save(captions, {**self.hashes, "cues": [{"start": 0, "end": 4, "text": historical_text}]})
        reference = self.project / "historical_draft_info.json"
        proof = {
            "fps": 30,
            "tracks": [{"name": "Subtitles", "segments": [
                {"material_id": "caption1", "target_timerange": {"start": 0, "duration": 4_000_000}},
            ]}],
            "materials": {"texts": [{"id": "caption1", "content": json.dumps({"text": historical_text})}]},
        }
        before = (digest(path), digest(captions))
        with self.assertRaisesRegex(ValueError, "crosses a required boundary"):
            export(self.project, layout="vertical", legacy_screen_copy=SCREEN_COPY)
        save(reference, proof)
        from vertical_badge import render_badge

        with patch("vertical_frame.render_badge", wraps=render_badge) as badge:
            export(self.project, layout="vertical", legacy_screen_copy=SCREEN_COPY,
                   legacy_caption_reference=reference, legacy_collection="文学人间")
            self.assertEqual(badge.call_args.args[3], "文学人间")
        self.assertEqual((digest(path), digest(captions)), before)
        self.assertEqual(len(self.captured["script"].tracks["Chapter bar"]), 2)
        self.assertEqual(self.captured["script"].tracks["Subtitles"][0].material, historical_text)
        self.assertFalse((self.project / "creative_pack.json").exists())
        proof["tracks"][0]["segments"][0]["target_timerange"]["duration"] -= 33333
        save(reference, proof)
        with self.assertRaisesRegex(ValueError, "subtitle 1 differs"):
            export(self.project, layout="vertical", legacy_screen_copy=SCREEN_COPY, legacy_caption_reference=reference)
        self.write_creative_pack()
        with self.assertRaisesRegex(ValueError, "legacy projects"):
            export(self.project, layout="vertical", legacy_screen_copy=SCREEN_COPY)

    def test_vertical_pan_and_focus_keep_window_height_at_both_ends(self):
        self.write_creative_pack(SCREEN_COPY)
        save(self.project / "direction.json", {"shots": {
            "s0001": {"motion": "pan_right"}, "s0002": {"motion": "focus_left"},
        }})
        export(self.project, layout="vertical")
        segments = self.captured["script"].tracks["Images"]
        self.assertEqual(len(segments), 2)
        for seg, offsets in zip(segments, ((.052, -.052), (0, .043))):
            self.assertIsNone(seg.settings["clip_settings"])
            self.assertEqual([(t, x) for k, t, x in seg.keyframes if k == "pos_x"],
                             [(0, offsets[0]), (4_999_999, offsets[1])])
            ys = [(t, y) for k, t, y in seg.keyframes if k == "pos_y"]
            self.assertEqual([t for t, _ in ys], [0, 4_999_999])
            for _, y in ys:
                self.assertAlmostEqual((1 - y) * 1920 / 2, 924)

    def test_explicit_vertical_has_exact_window_and_safely_placed_tracks(self):
        self.write_creative_pack(SCREEN_COPY)
        from vertical_frame import render_badge, render_line, warm_background

        with (patch("vertical_frame.render_line", wraps=render_line) as draw_line,
              patch("vertical_frame.render_badge", wraps=render_badge) as draw_badge):
            export(self.project, layout="vertical")
            self.assertEqual([call.args[0] for call in draw_line.call_args_list],
                             [SCREEN_COPY["top_line1"], SCREEN_COPY["top_line2"]])
            self.assertEqual(draw_badge.call_args.args[0], SCREEN_COPY["bottom_tagline"])
            self.assertEqual(draw_badge.call_args.args[3], "文学人间")
        draft = self.captured["script"]
        self.assertEqual(draft.canvas, (1080, 1920, 30))
        tracks = draft.tracks
        self.assertLess(list(tracks).index("Images"), list(tracks).index("Vertical frame"))
        for track in ("Chapter bar", "Chapter progress", "Brand seal", "Subtitles"):
            self.assertLess(list(tracks).index("Vertical frame"), list(tracks).index(track))
        for segment, scales in zip(tracks["Images"], ((1.05, 1.15), (1.15, 1.05))):
            self.assertAlmostEqual(segment.settings["clip_settings"]["transform_y"], 1 - 2 * 924 / 1920)
            self.assertEqual([key[-1] for key in segment.keyframes], list(scales))

        frame = tracks["Vertical frame"][0]
        self.assertEqual((frame.timerange.start, frame.timerange.duration), (0, 10_000_000))
        with Image.open(frame.material.path) as image:
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.size, (1080, 1920))
            alpha = image.getchannel("A")
            self.assertEqual(alpha.crop((0, 0, 1080, 620)).getextrema(), (255, 255))
            self.assertEqual(alpha.crop((0, 620, 1080, 1228)).getextrema(), (0, 0))
            self.assertEqual(alpha.crop((0, 1228, 1080, 1920)).getextrema(), (255, 255))
            for row in (239, 1570, 1919):
                self.assertTrue(all(low == high for low, high in image.crop((0, row, 1080, row + 1)).getextrema()))
            self.assertEqual(image.getpixel((0, 559)), image.getpixel((0, 1288)))
            gold = (167, 133, 84, 255)
            for top in (560, 1228):
                self.assertEqual(image.crop((0, top, 1080, top + 4)).getcolors(), [(1080 * 4, gold)])
            for row in (559, 564, 619, 1232):
                self.assertNotEqual(image.getpixel((0, row)), gold)
            self.assertEqual(image.getpixel((0, 1919)), (9, 6, 5, 255))
            preset = json.loads((ROOT / "configs/defaults.json").read_text(encoding="utf-8"))["vertical"]
            gradient = warm_background(1080, 1920, 620, 1228, preset["background"])
            box = (0, 1375, 1080, 1495)
            ink = ImageChops.difference(image.crop(box).convert("RGB"), gradient.crop(box).convert("RGB"))
            left, top, right, bottom = ink.getbbox()
            self.assertAlmostEqual((left + right) / 2, 540, delta=2)
            self.assertAlmostEqual((top + bottom) / 2 + box[1], 1445, delta=3)
        with Image.open(tracks["Chapter bar"][0].material.path) as image:
            self.assertEqual(image.getchannel("A").getbbox(), (0, 564, 1080, 620))
        cursor = tracks["Chapter progress"][0]
        self.assertEqual(cursor.timerange.duration, 10_000_000)
        with Image.open(cursor.material.path) as image:
            _, top, _, bottom = image.getchannel("A").getbbox()
            self.assertGreaterEqual(top, 564)
            self.assertEqual(bottom, 620)
        seal = tracks["Brand seal"][0]
        self.assertEqual(seal.timerange.duration, 10_000_000)
        with Image.open(seal.material.path) as image:
            x, y, _, bottom = image.getchannel("A").getbbox()
            self.assertEqual((x, y, bottom - y), (20, 638, 70))
        subtitle = tracks["Subtitles"][0]
        style = subtitle.settings["style"]
        placement = subtitle.settings["clip_settings"]
        center_x = (1 + placement.get("transform_x", 0)) * 1080 / 2
        center_y = (1 - placement["transform_y"]) * 1920 / 2
        self.assertAlmostEqual(placement["transform_y"], -700 / 1920)
        self.assertAlmostEqual(center_y, 1310)
        self.assertEqual(style["size"], 8.5)
        self.assertTrue(style["bold"] and style["auto_wrapping"])
        self.assertEqual(style["color"], (1.0, 0.99, 0.97))
        self.assertEqual(style["max_line_width"], 0.72)
        self.assertEqual(subtitle.settings["border"], {"alpha": 0.9, "color": (0.059, 0.039, 0.027), "width": 14})
        self.assertEqual(subtitle.settings["shadow"]["diffuse"], 24)
        self.assertEqual(subtitle.settings["shadow"]["distance"], 3)
        self.assertTrue(subtitle.export_material()["force_apply_line_max_width"])
        margin = (1 - style["max_line_width"]) * 1080 / 2
        self.assertAlmostEqual(center_x, 540)
        self.assertAlmostEqual(margin, 151.2)

    def test_badge_uses_configured_or_collection_png_and_accepts_a_brush_asset(self):
        from vertical_badge import render_badge

        assets = self.project / "assets"
        (assets / "badges").mkdir(parents=True)
        collection_badge = Image.new("RGBA", (210, 112))
        ImageDraw.Draw(collection_badge).rectangle((10, 8, 199, 103), fill="#274018")
        collection_badge.save(assets / "badges/文学人间.png")
        wide = Image.new("RGBA", (1600, 96))
        ImageDraw.Draw(wide).rectangle((20, 2, 1579, 93), fill="#6A071E")
        wide.save(assets / "custom.png")
        style = {"max_width": 600, "max_height": 120}
        result = render_badge("栏目", style, assets, "文学人间")
        self.assertEqual(result.height, 120)
        self.assertEqual(result.getpixel((20, 20)), (39, 64, 24, 255))
        result = render_badge("栏目", {**style, "asset": "assets/custom.png"}, assets, "文学人间")
        self.assertEqual(result.width, 600)
        self.assertLess(result.height, 120)
        self.assertEqual(result.getpixel((10, 10)), (106, 7, 30, 255))

        brush = Image.new("RGBA", (300, 50))
        ImageDraw.Draw(brush).rectangle((5, 10, 294, 40), fill="#274018")
        brush.save(assets / "brush-stroke.png")
        result = render_badge(SCREEN_COPY["bottom_tagline"], style, assets)
        colors = {color for _, color in result.getcolors(result.width * result.height)}
        self.assertIn((39, 64, 24, 255), colors)

    def test_repository_badges_match_collections_and_fit_the_portrait_safe_area(self):
        from vertical_badge import render_badge

        assets = ROOT / "assets"
        style = json.loads((ROOT / "configs/defaults.json").read_text(encoding="utf-8"))["vertical"]["badge"]
        collections = json.loads((ROOT / "configs/publishing.json").read_text(encoding="utf-8"))["collections"]
        for collection in collections:
            with self.subTest(collection=collection):
                with Image.open(assets / "badges" / f"{collection}.png") as png:
                    self.assertEqual(png.mode, "RGBA")
                    alpha = png.getchannel("A")
                    left, top, right, bottom = alpha.getbbox()
                    self.assertTrue(all(4 <= margin <= 8 for margin in
                                        (left, top, png.width - right, png.height - bottom)))
                    trimmed = png.crop(alpha.getbbox())
                    expected = ImageOps.contain(trimmed, (600, 120), Image.Resampling.LANCZOS)
                actual = render_badge("栏目", style, assets, collection)
                self.assertEqual((actual.size, actual.tobytes()), (expected.size, expected.tobytes()))
                self.assertEqual(actual.width, 600)
                self.assertLessEqual(actual.height, 120)


if __name__ == "__main__":
    unittest.main()
