import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from core import digest, init, record, save


class _FakeTimerange:
    def __init__(self, start, duration):
        self.start = start
        self.duration = duration


class _FakeSegment:
    def __init__(self, material, timerange, **kwargs):
        self.material = material
        self.timerange = timerange
        self.keyframes = []

    def add_keyframe(self, *args, **kwargs):
        self.keyframes.append((args, kwargs))


class _FakeScript:
    def __init__(self, draft_dir):
        self.draft_dir = Path(draft_dir)
        self.tracks = {}

    def append_track(self, spec, name=None):
        track_name = name or spec
        self.tracks.setdefault(track_name, [])

    def add_segment(self, seg, track_name):
        self.tracks.setdefault(track_name, []).append(seg)

    def save(self):
        self.draft_dir.mkdir(parents=True, exist_ok=True)
        (self.draft_dir / "draft_content.json").write_text("{}", encoding="utf-8")


class DraftBrandDurationTest(unittest.TestCase):
    def test_brand_seal_spans_full_video_not_last_subtitle(self):
        captured = {}

        fake_mod = types.ModuleType("pyJianYingDraft")
        fake_mod.TrackType = types.SimpleNamespace(video="video", audio="audio", text="text")
        fake_mod.TrackSpec = lambda t, name: name
        fake_mod.Timerange = _FakeTimerange
        fake_mod.VideoMaterial = lambda path: types.SimpleNamespace(path=path)
        fake_mod.AudioMaterial = lambda path: types.SimpleNamespace(path=path, duration=10_000_000)
        fake_mod.VideoSegment = _FakeSegment
        fake_mod.AudioSegment = _FakeSegment
        fake_mod.TextSegment = lambda text, tr, **kw: _FakeSegment(text, tr, **kw)
        fake_mod.TextStyle = lambda **kw: kw
        fake_mod.ClipSettings = lambda **kw: kw
        fake_mod.KeyframeProperty = types.SimpleNamespace(uniform_scale="scale", position_x="pos_x")

        class _FakeDraftFolder:
            def __init__(self, root):
                self.root = Path(root)

            def create_draft(self, name, width, height, fps, maintrack_adsorb=False):
                d = self.root / name
                d.mkdir(parents=True, exist_ok=True)
                s = _FakeScript(d)
                captured["script"] = s
                return s

        fake_mod.DraftFolder = _FakeDraftFolder

        prev = sys.modules.get("pyJianYingDraft")
        sys.modules["pyJianYingDraft"] = fake_mod
        try:
            import draft as draft_mod
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "ep"
                init(p, "测试书", 20)
                (p / "script.md").write_text("测试正文。", encoding="utf-8")
                record(p, "script", p / "script.md", {})
                (p / "audio/mock.wav").write_bytes(b"MOCK")
                save(p / "audio/final.json", {"file": "audio/mock.wav", "sha256": digest(p / "audio/mock.wav"), "duration": 10.0})
                record(p, "audio", p / "audio/final.json", {"script.md": digest(p / "script.md")})
                Image.new("RGB", (192, 108)).save(p / "images/s0001.png")
                sb = {
                    "schema": 1,
                    "audio_sha256": digest(p / "audio/mock.wav"),
                    "script_sha256": digest(p / "script.md"),
                    "duration": 10.0,
                    "image_aspect_ratio": "16:9",
                    "shots": [{"id": "s0001", "start": 0.0, "end": 10.0, "image": "images/s0001.png", "status": "done"}],
                }
                save(p / "storyboard.json", sb)
                record(p, "storyboard", p / "storyboard.json", {"script.md": digest(p / "script.md"), "audio/final.json": digest(p / "audio/final.json")})
                # Last subtitle ends at 4.0s, well before 10.0s video end
                save(p / "subtitles/captions.json", {
                    "audio_sha256": digest(p / "audio/mock.wav"),
                    "script_sha256": digest(p / "script.md"),
                    "cues": [{"start": 0.0, "end": 4.0, "text": "测试正文"}],
                })

                draft_mod.export(p)
                brand_segs = captured["script"].tracks["Brand seal"]
                self.assertEqual(len(brand_segs), 1)
                self.assertEqual(brand_segs[0].timerange.duration, 10_000_000)
        finally:
            if prev is None:
                sys.modules.pop("pyJianYingDraft", None)
            else:
                sys.modules["pyJianYingDraft"] = prev


if __name__ == "__main__":
    unittest.main()
