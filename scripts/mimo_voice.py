"""MiMo VoiceClone: short requests, recoverable local takes, pitch-preserving pacing."""
import base64
import hashlib
import http.client
import io
import json
import math
import os
import re
import struct
import subprocess
import wave

from core import digest, read, save
from voice_backend import reference

MODEL = "mimo-v2.5-tts-voiceclone"
RATE = 24000


def api_key():
    key = os.environ.get("AZHENG_MIMO_API_KEY") or os.environ.get("MIMO_API_KEY", "")
    if not key and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        # Reuse the Windows user's encrypted key from the local MiMo pilot.
        path = Path(os.environ["LOCALAPPDATA"]) / "WenxueRenjian/MiMo/voicedesign.dpapi"
        if path.is_file():
            cmd = ("$ErrorActionPreference='Stop';"
                   "$s=ConvertTo-SecureString ([Console]::In.ReadToEnd().Trim());"
                   "[Console]::Out.Write([Net.NetworkCredential]::new('', $s).Password)")
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            # Windows PowerShell must resolve its own security module even under pwsh 7.
            env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
            result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", cmd],
                                    input=path.read_bytes(), capture_output=True, timeout=15, env=env)
            if result.returncode:
                raise ValueError("Cannot unlock MiMo credential. Use the original Windows account or MIMO_API_KEY.")
            key = result.stdout.decode("ascii", errors="ignore")
    if not re.fullmatch(r"sk-[a-zA-Z0-9_.-]+", key.strip()):
        raise ValueError("Missing or invalid MiMo standard API key. Set MIMO_API_KEY.")
    return key.strip()


def split_text(section, limit):
    """Prefer paragraph or sentence boundaries; never change the spoken wording."""
    if not 32 <= limit <= 500:
        raise ValueError("Invalid MiMo chunk size")
    text = section.strip()
    while len(text) > limit:
        cut = limit
        for pattern in (r"\n+", r"[。！？!?…]+[”’」』）】]*", r"[；，：、,;:]"):
            ends = [m.end() for m in re.finditer(pattern, text[:limit]) if m.end() >= limit // 2]
            if ends:
                cut = ends[-1]
                break
        yield text[:cut].strip()
        text = text[cut:].strip()
    if text:
        yield text


def request_audio(body, key):
    # Never forward the token or reference to a redirect target.
    conn = http.client.HTTPSConnection("api.xiaomimimo.com", timeout=210)
    try:
        conn.request("POST", "/v1/chat/completions", body,
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"MiMo HTTP {response.status}")
        try:
            choice = json.loads(response.read())["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError()
            return base64.b64decode(choice["message"]["audio"]["data"], validate=True)
        except (ValueError, TypeError, KeyError, IndexError):
            raise ValueError("MiMo response missing or incomplete") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("MiMo connection failed. Verify request status before resuming.") from None
    finally:
        conn.close()


def pcm(data):
    try:
        with wave.open(io.BytesIO(data)) as src:
            if src.getparams()[:3] != (1, 2, RATE):
                raise ValueError("Expected MiMo mono 24 kHz 16-bit WAV")
            frames = src.readframes(src.getnframes())
            if len(frames) != src.getnframes()*2 or not any(frames):
                raise ValueError("Empty, silent or truncated MiMo audio")
            return frames
    except (wave.Error, EOFError):
        raise ValueError("Invalid MiMo WAV") from None


def take(path, body, key):
    """The input hash names a take. A completed one also needs a matching output hash."""
    stamp = path.with_suffix(".json")
    if path.exists() or stamp.exists():
        if not path.is_file() or not stamp.is_file() or digest(path) != read(stamp)["sha256"]:
            raise ValueError("Inconsistent MiMo cache. Inspect " + path.name)
        return pcm(path.read_bytes())
    data = request_audio(body, key)
    frames = pcm(data)
    with path.open("xb") as f:
        f.write(data)
    save(stamp, {"sha256": hashlib.sha256(data).hexdigest()})
    return frames


def prepare_take(raw):
    """Match the pilot's active speech level and shorten only long, quiet gaps."""
    window = RATE // 100
    block = struct.Struct(f"<{window}h")
    energy, peak, start, keep = [], 0, 0, []
    quiet = 0
    for pos in range(0, len(raw) - block.size + 1, block.size):
        samples = block.unpack_from(raw, pos)
        peak = max(peak, max(samples), -min(samples))
        power = sum(s*s for s in samples) / window
        if power > 450**2:
            energy.append(power)
        if power < 100**2:
            quiet += 1
        else:
            if quiet > 50:
                # Keep 200 ms on each side of the cut, well inside silence.
                keep.append(raw[start:pos - (quiet-20)*block.size])
                start = pos - 20*block.size
            quiet = 0
    if not energy:
        raise ValueError("No audible speech in MiMo output")
    keep.append(raw[start:])
    rms = math.sqrt(sum(energy)/len(energy))
    gain = min(0.85*32768/peak, 2.0, 32768*10**(-23/20)/rms)
    return b"".join(keep), gain


def paced(frames, tempo, gain, ffmpeg):
    fmt = ["-f", "s16le", "-ar", str(RATE), "-ac", "1"]
    cmd = [ffmpeg, "-v", "error", "-xerror", *fmt, "-i", "pipe:0",
           "-af", f"volume={gain:.6f},atempo={tempo:.6f}", *fmt, "pipe:1"]
    result = subprocess.run(cmd, input=frames, capture_output=True, timeout=120, check=True)
    if not any(result.stdout) or len(result.stdout) % 2:
        raise ValueError("Empty or invalid MiMo master segment")
    return result.stdout


def synthesize(project, sections, profile, hints, cpm, ffmpeg, output, repair):
    sha, mime, sample = reference()
    if (profile["voice_id"] != "mimo:" + sha or profile["model_id"] != MODEL
            or profile["sample_rate"] != RATE):
        raise ValueError("MiMo sample or model configuration mismatch")
    if not (0.5 <= profile["min_tempo"] <= 1 <= profile["max_tempo"] <= 2 and cpm > 0):
        raise ValueError("Invalid MiMo tempo settings")
    key = api_key()
    voice = f"data:{mime};base64," + base64.b64encode(sample).decode("ascii")
    style = "。".join(profile["voice_settings"]["instructions"]) + "沿用参考音频的音色、明快语速和音高，咬字清晰自然。"
    cache = project / "audio/mimo" / (output.stem if repair else "takes")
    cache.mkdir(parents=True, exist_ok=True)
    parts = []
    with wave.open(str(output), "wb") as dest:
        dest.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for number, section in enumerate(sections, 1):
            for text in split_text(section, profile["chunk_chars"]):
                matched = [h for h in hints if re.split(r"[（(:：\s]", h, 1)[0] in text]
                prompt = style + ("读音提示：" + "、".join(matched) if matched else "")
                messages = [{"role": "user", "content": prompt}, {"role": "assistant", "content": text}]
                body = json.dumps({"model": MODEL, "messages": messages, "stream": False,
                                   "audio": {"format": "wav", "voice": voice}},
                                  ensure_ascii=False).encode()
                path = cache / (hashlib.sha256(body).hexdigest() + ".wav")
                try:
                    raw = take(path, body, key)
                except ValueError as exc:
                    raise ValueError(f"MiMo segment {len(parts)+1}: {exc}") from None
                count = len(re.findall(r"[\u4e00-\u9fff]", text))
                duration = len(raw)/(2*RATE)
                target = count * 60 / cpm
                # Guard against gross truncation. Short utterances have variable trailing pauses.
                if count >= 30 and not 0.45*target <= duration <= 2.5*target:
                    raise ValueError(f"Check MiMo segment duration: {path.name}")
                trimmed, gain = prepare_take(raw)
                ratio = len(trimmed)/(2*RATE*target) if count >= 30 else 1
                tempo = max(profile["min_tempo"], min(profile["max_tempo"], ratio))
                frames = paced(trimmed, tempo, gain, ffmpeg)
                parts.append({"section": number, "text": text, "file": path.relative_to(project).as_posix(),
                              "raw_seconds": duration, "tempo": round(tempo, 6), "gain": round(gain, 6),
                              "start_frame": dest.tell(), "frames": len(frames)//2})
                dest.writeframesraw(frames)
        if not parts:
            raise ValueError("No MiMo narration to synthesize")
        duration = dest.tell()/RATE
    return duration, {"segments": parts, "target_hanzi_per_minute": cpm}
