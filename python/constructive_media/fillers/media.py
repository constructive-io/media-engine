"""Reading and writing sound and pictures, by running ffmpeg and ffprobe."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

#: The rate everything is listened to at.
LISTEN_RATE = 16000


@dataclass(frozen=True)
class Probe:
    duration: float
    rate: int
    channels: int
    fps: Fraction | None
    width: int | None
    height: int | None

    @property
    def has_video(self) -> bool:
        return self.fps is not None


def run(*args: str | Path, binary: bool = False) -> subprocess.CompletedProcess:
    done = subprocess.run([str(a) for a in args], capture_output=True, text=not binary)
    if done.returncode:
        err = done.stderr if not binary else done.stderr.decode(errors="replace")
        raise RuntimeError(f"{args[0]} failed: {err.strip()[-800:]}")
    return done


def probe(path: str | Path) -> Probe:
    out = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path).stdout)
    audio = next((s for s in out["streams"] if s["codec_type"] == "audio"), None)
    video = next((s for s in out["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if audio is None:
        raise RuntimeError(f"{path}: no sound in it")
    fps = Fraction(video["avg_frame_rate"]) if video and video.get("avg_frame_rate", "0/0") != "0/0" else None
    return Probe(float(out["format"]["duration"]), int(audio["sample_rate"]), int(audio["channels"]), fps,
                 int(video["width"]) if video else None, int(video["height"]) if video else None)


def pcm(path: str | Path, *, rate: int, channels: int) -> np.ndarray:
    """The sound of a file as floats, shape (samples, channels)."""
    raw = run("ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", str(channels), "-ar", str(rate),
              "-f", "f32le", "-", binary=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels).copy()


def listenable(path: str | Path) -> np.ndarray:
    """16 kHz mono, as a model hears it."""
    return pcm(path, rate=LISTEN_RATE, channels=1)[:, 0]


def write_wav(path: str | Path, sound: np.ndarray, rate: int) -> Path:
    """A 32-bit float WAV file."""
    from scipy.io import wavfile

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(path, rate, np.asarray(sound, np.float32))
    return path


def thumbnails(path: str | Path, fps: Fraction, *, width: int = 48, height: int = 36) -> np.ndarray:
    """Every frame, small and grey, shape (frames, height, width), for judging how much a cut jumps."""
    raw = run("ffmpeg", "-v", "error", "-i", path, "-an", "-vf", f"scale={width}:{height},format=gray",
              "-f", "rawvideo", "-", binary=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, height, width).astype(np.float32)
