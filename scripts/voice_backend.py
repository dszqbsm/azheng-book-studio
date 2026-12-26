"""Project voice choice. Keep reference paths and credentials out of project metadata."""
import hashlib
import os
from pathlib import Path

from core import read, save

CONFIG = Path(__file__).resolve().parents[1] / "configs"
BACKENDS = ("doubao", "mimo")


def backend(project, override=None):
    path = project / "audio/voice_backend.json"
    name = override if override is not None else (
        read(path).get("voice_backend") if path.exists() else "doubao")
    if name not in BACKENDS:
        raise ValueError("Invalid voice backend. Choose doubao or mimo.")
    return name


def select(project, name=None):
    if not project.is_dir():
        raise ValueError("Project directory does not exist")
    path = project / "audio/voice_backend.json"
    result = {"voice_backend": backend(project, name)}
    if name is not None and (not path.exists() or read(path) != result):
        save(path, result)
    return result


def reference():
    """Only accept a local operator setting, never a path from the manuscript."""
    path = os.environ.get("AZHENG_MIMO_REFERENCE")
    local = CONFIG / "mimo.local.json"
    pin = None
    if not path and local.is_file():
        settings = read(local)
        path, pin = settings["reference"], settings["sha256"]
    if not path or not Path(path).is_absolute() or not Path(path).is_file():
        raise ValueError("Set AZHENG_MIMO_REFERENCE to an authorized local WAV or MP3 file")
    file = Path(path)
    if file.suffix.lower() not in (".wav", ".mp3") or not 0 < file.stat().st_size <= 7_500_000:
        raise ValueError("MiMo requires a nonempty WAV/MP3 sample up to 7.5 MB")
    data = file.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if pin is not None and sha != pin:
        raise ValueError("MiMo reference changed. Confirm the sample and update mimo.local.json.")
    mime = "audio/wav" if file.suffix.lower() == ".wav" else "audio/mpeg"
    return sha, mime, data


def profile_for(name):
    base = read(CONFIG / "voice.json")
    if name == "doubao":
        return base
    if name != "mimo":
        raise ValueError("Unsupported voice backend")
    sha, _, _ = reference()
    return {**read(CONFIG / "mimo.json"), "voice_id": "mimo:" + sha,
            "voice_settings": base["voice_settings"]}
