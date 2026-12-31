import base64
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mimo_voice as mimo
from core import read, save
from studio import main
from voice_backend import profile_for


def cli(*args):
    stdout = io.StringIO()
    with patch.object(sys, "argv", ["studio.py", *map(str, args)]), redirect_stdout(stdout):
        main()
    return json.loads(stdout.getvalue())


def wav(seconds=1, rate=24000):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        f.writeframes((b"\x00\x10" * 30 + b"\x00\xf0" * 30) * round(rate*seconds/60))
    return out.getvalue()


class MiMoTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.project = p = Path(root.name)/"book"
        cli("init", p)
        self.ref = Path(root.name)/"sample.wav"
        self.ref.write_bytes(wav())
        self.enterContext(patch.dict(os.environ, AZHENG_MIMO_REFERENCE=str(self.ref),
                                     AZHENG_MIMO_API_KEY="sk-unittest"))
        self.input = p/"script.md"
        self.input.write_text("## 开场\n甲乙丙丁。\n## 第一章\n说起这个人。\n", encoding="utf8")
        self.args = ["voice", p, "--input", self.input, "--paid-authorized"]
        self.pack = ({"book": {}, "narration_notes": {"pronunciation_hints": ["甲（jiǎ）", "未（wèi）"]}},
                     {"script_sha256": "script", "creative_pack_sha256": "creative",
                      "speak_chapter_headings": False}, ["甲乙丙丁。", "说起这个人。"])
        for mod in ("publishing", "reading_review"):
            self.enterContext(patch(mod+".read_creative_pack", return_value=self.pack))
        self.send = self.enterContext(patch("mimo_voice.request_audio", return_value=wav()))
        self.tool = self.enterContext(patch("studio.tool", return_value="ffmpeg"))
        self.pace = self.enterContext(patch("mimo_voice.paced", side_effect=lambda data,*_:data))
        self.doubao = self.enterContext(patch("studio.voice_api_key",
                                             side_effect=AssertionError("unexpected provider")))

    def test_choice_and_separate_history(self):
        p = self.project
        self.assertEqual(cli("voice-backend", p)["voice_backend"], "doubao")
        cli("voice-backend", p, "--backend", "mimo")
        first = cli("voice-plan", p)
        self.assertEqual(first["voice_backend"], "mimo")
        self.assertEqual(first["model_id"], mimo.MODEL)
        old = cli("voice-plan", p, "--backend", "doubao")
        save(p/"voice_history.json", [
            dict(voice_id=old["voice_id"], speed=1.0, hanzi=310, seconds=60),
            dict(voice_id=old["voice_id"], speed=1.12, hanzi=365, seconds=60),
            dict(voice_id=first["voice_id"], speed=1.0, hanzi=357, seconds=60)])
        self.assertEqual(cli("voice-plan", p)["hanzi_per_minute"], 357)
        self.ref.write_bytes(wav(2))
        self.assertEqual(cli("voice-plan", p)["matched_samples"], 0)
        cli("voice-backend", p, "--backend", "doubao")
        self.assertEqual(cli("voice-plan", p)["hanzi_per_minute"], 310)
        save(p/"audio/voice_backend.json", {"voice_backend": "typo"})
        with self.assertRaisesRegex(ValueError, "Invalid voice backend"):
            cli("voice-plan", p)
        self.send.assert_not_called()

    def test_guards_precede_requests(self):
        args = self.args + ["--backend", "mimo"]
        with self.assertRaisesRegex(ValueError, "Paid synthesis disabled"):
            cli(*self.args[:-1], "--backend", "mimo")
        with self.assertRaisesRegex(ValueError, "allow-duration-override"):
            cli(*args)
        self.input.write_text("擅自改写。", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "approved script"):
            cli(*args, "--allow-duration-override")
        with self.assertRaisesRegex(ValueError, "contiguous"):
            cli(*args, "--repair")
        self.send.assert_not_called()
        self.tool.assert_not_called()

    def test_resume_avoids_repeat_calls_and_repair_gets_new_take(self):
        cli("voice-backend", self.project, "--backend", "mimo")
        args = self.args + ["--allow-duration-override"]
        self.send.side_effect = [wav(), ValueError("interrupted"), wav(), wav()]
        with self.assertRaisesRegex(ValueError, "segment 2"):
            cli(*args)
        self.assertFalse(list((self.project/"audio").glob("*.partial")))
        master = Path(cli(*args))
        self.assertEqual(self.send.call_count, 3)
        with wave.open(str(master)) as f:
            self.assertEqual(f.getparams()[:4], (1, 2, 24000, 48000))
        info = read(master.with_suffix(".json"))
        self.assertEqual(info["voice_backend"], "mimo")
        self.assertEqual(info["sent_text"], "甲乙丙丁。\n\n说起这个人。")
        self.assertEqual(info["segments"][1]["start_frame"], 24000)
        payload = json.loads(self.send.call_args_list[0].args[0])
        self.assertEqual(payload["model"], mimo.MODEL)
        self.assertEqual(payload["audio"]["voice"], "data:audio/wav;base64," + base64.b64encode(wav()).decode())
        self.assertEqual(payload["messages"][1], {"role": "assistant", "content": "甲乙丙丁。"})
        self.assertIn("甲（jiǎ）", payload["messages"][0]["content"])
        self.assertNotIn("未（wèi）", payload["messages"][0]["content"])
        for value in ("sk-unittest", "base64,", "sample.wav"):
            self.assertNotIn(value, json.dumps(info))
        self.input.write_text("甲乙丙丁。", encoding="utf8")
        new = Path(cli(*self.args, "--repair"))
        self.assertTrue(read(new.with_suffix(".json"))["repair"])
        self.assertEqual(self.send.call_count, 4)
        self.assertNotEqual(new, master)
        self.assertTrue(master.is_file())

    def test_trim_long_pauses_only_and_keep_all_voiced_samples(self):
        a = mimo.pcm(wav())
        out, gain = mimo.prepare_take(a + bytes(48000) + a)
        self.assertEqual(out, a + bytes(19200) + a)
        self.assertTrue(0 < gain < 1)
        self.assertEqual(mimo.prepare_take(a + bytes(9600) + a)[0], a + bytes(9600) + a)

    def test_sample_size_key_and_invalid_audio(self):
        self.ref.write_bytes(b"")
        with self.assertRaises(ValueError):
            profile_for("mimo")
        with patch.dict(os.environ, AZHENG_MIMO_API_KEY="tp-bad"):
            with self.assertRaisesRegex(ValueError, "standard API key"):
                mimo.api_key()
        for data in (b"", b"bad", wav()[:-2], wav(rate=16000)):
            with self.assertRaises(ValueError):
                mimo.pcm(data)

    def test_split_long_and_tagged_text(self):
        text = "开场。" * 65 + "\n\n" + "没有标点" * 210 + "终。"
        chunks = list(mimo.split_text(text, 160))
        self.assertEqual("".join(chunks).replace("\n",""), text.replace("\n",""))
        self.assertTrue(all(0 < len(c) <= 160 for c in chunks))
        self.input.write_text("[sad]甲乙丙丁。", encoding="utf8")
        cli(*self.args, "--repair", "--backend", "mimo")
        self.assertEqual(json.loads(self.send.call_args.args[0])["messages"][1]["content"], "甲乙丙丁。")

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires ffmpeg")
    def test_real_ffmpeg_pacing(self):
        self.pace.side_effect = REAL_PACED
        self.send.return_value = wav(7)
        path = self.project/"audio/test.wav"
        duration, detail = mimo.synthesize(self.project, ["甲"*36], profile_for("mimo"), [],
                                           360, "ffmpeg", path, False)
        self.assertAlmostEqual(duration, 6, delta=.05)
        self.assertAlmostEqual(detail["segments"][0]["tempo"], 7/6, places=5)


REAL_PACED = mimo.paced


class TransportTests(unittest.TestCase):
    def test_http_and_invalid_responses(self):
        with patch("http.client.HTTPSConnection") as https:
            post = https.return_value
            for code, body in [(302,b""),(401,b""),(429,b""),(200,b"?"),
                               (200,b'{"choices":[{"finish_reason":"length"}]}')]:
                post.getresponse.return_value = Mock(status=code, read=lambda:body)
                with self.assertRaises(ValueError):
                    mimo.request_audio(b"{}", "sk-no-log")
            encoded = base64.b64encode(wav()).decode()
            data = {"choices":[{"finish_reason":"stop","message":{"audio":{"data":encoded}}}]}
            post.getresponse.return_value = Mock(status=200, read=lambda:json.dumps(data).encode())
            self.assertEqual(mimo.request_audio(b"{}", "sk-no-log"),wav())
            self.assertEqual(post.request.call_args.args[:2],("POST","/v1/chat/completions"))
            self.assertEqual(post.close.call_count,6)
