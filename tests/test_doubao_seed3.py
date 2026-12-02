import base64
import io
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from doubao_seed3 import CLOSED, narration_sections, stream_session


class FakeSocket:
    def __init__(self, events):
        self.events = iter(events)
        self.sent = []

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        return json.dumps(next(self.events))


class ContinuousNarrationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.profile = json.loads((ROOT / "configs" / "voice.json").read_text(encoding="utf-8"))
        self.sections = narration_sections(
            "## 开场\n故事开始了。\n\n## 第一章｜出城\n[sad]他回头看了一眼。\n\n结语\n终于讲完了。"
        )

    async def test_default_profile_sends_all_sections_in_one_batch(self):
        self.assertEqual(self.sections, [
            "故事开始了。", "第一章｜出城\n[sad]他回头看了一眼。", "结语\n终于讲完了。",
        ])
        socket = FakeSocket([
            {"event": "ready"},
            {"event": "audio", "audio": base64.b64encode(b"first").decode()},
            {"event": "audio", "audio": base64.b64encode(b"second").decode()},
            {"event": "final", "reason": CLOSED},
        ])
        output = io.BytesIO()
        await stream_session(socket, self.sections, self.profile, "session-1", output)
        self.assertEqual(output.getvalue(), b"firstsecond")
        self.assertEqual([m["event"] for m in socket.sent], ["init", "text", "text", "text", "close"])
        init = socket.sent[0]
        self.assertEqual(init["session_id"], "session-1")
        self.assertEqual(init["model_id"], "doubao-seed-tts-3.0")
        self.assertEqual(init["voice_settings"]["speed"], 1.12)
        self.assertTrue(init["voice_settings"]["instructions"])
        self.assertEqual("".join(m["content"] for m in socket.sent[1:-1]), "\n\n".join(self.sections))

    async def test_incomplete_stream_is_rejected(self):
        socket = FakeSocket([
            {"event": "ready"},
            {"event": "final", "reason": "TTS_STREAM_FINAL_REASON_FLUSHED"},
        ])
        with self.assertRaisesRegex(ValueError, "nonempty continuous audio stream"):
            await stream_session(socket, self.sections, self.profile, "session-1", io.BytesIO())
