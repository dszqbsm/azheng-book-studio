"""Render the delivery mix from the time-aligned narration and a stereo music file."""

import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import wave

from core import delivery_staging, digest, read, tool


OUTPUT_RATE = 48000
SCORE = read(Path(__file__).resolve().parents[1] / "configs/direction.json")["score"]
NARRATION_GAIN_DB = SCORE["narration_gain_db"]
MUSIC_GAIN_DB = SCORE["music_gain_db"]


def run(*command):
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=600)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"{Path(command[0]).name} failed")
    return result


def wave_info(path):
    with wave.open(str(path), "rb") as source:
        return source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes()


def write_music_loop(source, target, overlap):
    with wave.open(str(source), "rb") as music:
        intro = music.readframes(overlap)
        body = music.readframes(music.getnframes() - 2 * overlap)
        tail = music.readframes(overlap)
    join = bytearray(len(intro))
    earlier = struct.iter_unpack("<hh", tail)
    later = struct.iter_unpack("<hh", intro)
    for frame, ((left, right), (next_left, next_right)) in enumerate(zip(earlier, later)):
        progress = frame / (overlap - 1)
        struct.pack_into("<hh", join, 4 * frame,
                         round((1 - progress) * left + progress * next_left),
                         round((1 - progress) * right + progress * next_right))
    with wave.open(str(target), "wb") as loop:
        loop.setnchannels(2)
        loop.setsampwidth(2)
        loop.setframerate(OUTPUT_RATE)
        loop.writeframes(body)
        loop.writeframes(join)


def cue_layers(plan_file, inputs, frames):
    """Mix only timed effects. The same stereo music bed spans the narration."""
    import math

    if plan_file is None:
        return "", [], []
    plan_file = Path(plan_file)
    plan = read(plan_file)
    duration = frames / OUTPUT_RATE
    parts, labels, sources = [], [], []
    for i, cue in enumerate(plan["cues"]):
        if cue.get("kind") != "effect":
            raise ValueError(f"Score cue {i}: only effect cues are supported. "
                             "Remove music and duck cues from the working copy.")
        start, stop = cue["start"], cue["end"]
        fade = cue.get("fade", min(.35, (stop-start)/3))
        gain = cue["gain_db"]
        if (not all(type(v) in (int,float) and math.isfinite(v) for v in (start,stop,fade,gain))
                or not 0 <= start < stop <= duration or not 0 < fade <= (stop-start)/2):
            raise ValueError(f"Invalid cue range at {i}")
        if not -96 <= gain <= -12:
            raise ValueError("Use an effect with -96 to -12 dB attenuation")
        if not str(cue.get("rights") or "").strip():
            raise ValueError("Record the source or license of each sound clip")
        path = (plan_file.parent / cue["file"]).resolve()
        if not path.is_file():
            raise ValueError(f"Local sound file not found: {path.name}")
        offset = cue.get("offset", 0)
        actual = float(run(tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                           "-of", "default=nw=1:nk=1", str(path)).stdout)
        length = stop-start
        if not math.isfinite(offset) or offset < 0 or offset+length > actual+.001:
            raise ValueError(f"Sound cue exceeds {path.name}")
        n = 1 + inputs.count("-i")
        inputs.extend(["-i", str(path)])
        sources.append({"file": str(path), "sha256": digest(path), "rights": cue["rights"]})
        labels.append(f"[cue{i}]")
        parts.append(f"[{n}:a:0]aresample={OUTPUT_RATE},atrim=start={offset}:duration={length},"
                     f"asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,volume={gain}dB,"
                     f"afade=t=in:d={fade},afade=t=out:st={length-fade}:d={fade},"
                     f"adelay={round(start*OUTPUT_RATE)}S:all=1[cue{i}];")
    return "".join(parts), labels, sources


def render_mix(narration, music, output, *, score=None):
    narration, music, output = map(Path, (narration, music, output))
    if output.suffix.lower() != ".wav" or output.exists():
        raise ValueError("Use a new WAV path for the delivery mix")
    channels, width, rate, frames = wave_info(narration)
    if (channels, width, rate) != (1, 2, 24000) or not frames:
        raise ValueError("Narration must be a nonempty 24 kHz, 16-bit mono WAV")
    ffmpeg, ffprobe = tool("ffmpeg"), tool("ffprobe")
    probe = json.loads(run(ffprobe, "-v", "error", "-select_streams", "a:0",
                           "-show_entries", "stream=channels", "-of", "json", str(music)).stdout)
    if not probe["streams"] or probe["streams"][0]["channels"] != 2:
        raise ValueError("Background music must have two channels")

    output_frames = frames * (OUTPUT_RATE // rate)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="voice_mix_", dir=output.parent) as temp_dir, \
            delivery_staging(output.parent) as delivery:
        temp = Path(temp_dir)
        music_pcm = temp / "music.wav"
        run(ffmpeg, "-v", "error", "-xerror", "-i", str(music), "-map", "0:a:0", "-ar",
            str(OUTPUT_RATE), "-c:a", "pcm_s16le", str(music_pcm))
        music_frames = wave_info(music_pcm)[3]
        if music_frames < OUTPUT_RATE:
            raise ValueError("Background music must be at least one second long")
        music_inputs = ["-i", str(music_pcm)]
        music_bus = "[1:a]"
        music_prefix = ""
        overlap = 0
        if music_frames < output_frames:
            overlap = min(2 * OUTPUT_RATE, music_frames // 4)
            loop = temp / "seamless_loop.wav"
            write_music_loop(music_pcm, loop, overlap)
            if wave_info(loop)[3] != music_frames - overlap:
                raise ValueError("The music loop has an unexpected duration")
            music_inputs += ["-stream_loop", "-1", "-t", str(output_frames / OUTPUT_RATE), "-i", str(loop)]
            music_bus = "[bed]"
            music_prefix = (
                f"[1:a]atrim=end_sample={overlap},asetpts=PTS-STARTPTS[intro];"
                f"[2:a]atrim=end_sample={output_frames-overlap},asetpts=PTS-STARTPTS[loops];"
                "[intro][loops]concat=n=2:v=0:a=1[bed];"
            )

        fade_in = min(12000, output_frames // 4)
        fade_out = min(38400, output_frames // 4)
        effects, labels, sources = cue_layers(score, music_inputs, output_frames)
        filters = (
            f"[0:a]aresample={OUTPUT_RATE},volume={NARRATION_GAIN_DB}dB,"
            "pan=stereo|c0=0.7071067812*c0|c1=0.7071067812*c0[voice];"
            + music_prefix
            + f"{music_bus}atrim=end_sample={output_frames},volume={MUSIC_GAIN_DB}dB,"
            f"afade=t=in:ns={fade_in},afade=t=out:ss={output_frames-fade_out}:ns={fade_out}[music];"
            + effects + "[voice][music]" + "".join(labels)
            + f"amix=inputs={2+len(labels)}:duration=first:normalize=0[out]"
        )
        staged = delivery / "delivery.wav"
        run(ffmpeg, "-v", "error", "-xerror", "-i", str(narration), *music_inputs,
            "-filter_complex", filters, "-map", "[out]", "-c:a", "pcm_s16le", str(staged))
        if wave_info(staged) != (2, 2, OUTPUT_RATE, output_frames):
            raise ValueError("Delivery mix must be stereo and match the narration duration")
        levels = run(ffmpeg, "-hide_banner", "-nostats", "-xerror", "-i", str(staged),
                     "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-").stderr
        summary = levels.rsplit("Summary:", 1)[-1]
        peak = float(re.search(r"Peak:\s+(-?[\d.]+|\-inf) dBFS", summary).group(1))
        if peak >= 0:
            raise ValueError("Delivery mix clips; verify the narration levels before delivery")
        staged.rename(output)

    music_hash = digest(music)
    return {
        "file": str(output), "sha256": digest(output),
        "narration": str(narration), "narration_sha256": digest(narration),
        "music": str(music), "music_sha256": music_hash,
        "music_reference_match": music_hash == SCORE["reference_sha256"],
        "duration": output_frames / OUTPUT_RATE, "channels": 2, "sample_rate": OUTPUT_RATE,
        "narration_gain_db": NARRATION_GAIN_DB, "music_gain_db": MUSIC_GAIN_DB,
        "music_crossfade_seconds": overlap / OUTPUT_RATE,
        "score_sha256": digest(score) if score else None, "sound_sources": sources,
        "true_peak_dbtp": peak if peak != float("-inf") else None,
    }
