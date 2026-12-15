from array import array
import math
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import wave


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mix_voice import render_mix


def write_tones(path, seconds, frequencies):
    rate = 24000
    samples = array("h", (
        round(3000 * math.sin(2 * math.pi * frequency * index / rate))
        for index in range(seconds * rate)
        for frequency in frequencies
    ))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(len(frequencies))
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(samples.tobytes())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is unavailable")
class DeliveryMixTest(unittest.TestCase):
    def test_loops_stereo_music_without_changing_narration_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice, music, delivery = (root / name for name in ("voice.wav", "music.wav", "delivery.wav"))
            write_tones(voice, 4, (260,))
            write_tones(music, 2, (360, 480))
            result = render_mix(voice, music, delivery)
            self.assertFalse(result["music_reference_match"])
            self.assertEqual((result["narration_gain_db"], result["music_gain_db"]), (3, -32))
            self.assertEqual(result["duration"], 4)
            self.assertGreater(result["music_crossfade_seconds"], 0)
            with wave.open(str(delivery), "rb") as mix:
                self.assertEqual((mix.getnchannels(), mix.getframerate(), mix.getnframes()), (2, 48000, 192000))
                mix.setpos(3 * 48000)
                tail = array("h", mix.readframes(1000))
            self.assertNotEqual(tail[::2], tail[1::2])
