"""Two passes of Whisper over the same pieces of a recording.

Whisper is a language model as much as a listener: left to itself it writes what a
tidy speaker would have said, and drops the ums. So it listens twice:

- `plain`: no prompt. Its words are trusted; it leaves fillers out.
- `verbatim`: shown a sentence full of fillers first, which makes it write them down.
  It also makes things up more often, so nothing it alone heard is believed until the
  acoustic model bears it out (see `merge`).

A recording is handed over in pieces of at most 28 seconds that end where it is
quietest, so every piece fits one Whisper window, the prompt is shown for every piece,
and nothing written in one piece is fed into the next (which is what sets Whisper
repeating itself).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .media import LISTEN_RATE, run, write_wav
from .words import Word

VERBATIM_PROMPT = "Um, so, uh, I- I was like, you know, uh, we started, um, the company. Hmm, er, okay."
LONGEST_S = 28.0
SHORTEST_S = 18.0

MODELS = {
    "large-v3-turbo": "ggml-large-v3-turbo.bin",
    "large-v3": "ggml-large-v3.bin",
    "medium.en": "ggml-medium.en.bin",
}


@dataclass(frozen=True)
class Piece:
    start: float
    end: float


def model_path(name: str) -> Path:
    if Path(name).is_file():
        return Path(name)
    for folder in (Path.home() / ".constructive-media/models/transcription", Path.home() / ".cache/whisper.cpp"):
        found = folder / MODELS.get(name, name)
        if found.is_file():
            return found
    raise SystemExit(f"no whisper.cpp model called {name!r}: run `media transcribe` once to fetch one, "
                     "or give the path of a ggml model file")


def pieces(sound: np.ndarray, rate: int = LISTEN_RATE) -> list[Piece]:
    """Cut points where it is quietest, so that no piece is longer than one Whisper window."""
    hop = rate // 100
    frames = len(sound) // hop
    level = np.sqrt(np.mean(sound[: frames * hop].reshape(frames, hop) ** 2, axis=1) + 1e-12)
    # A quiet that lasts: the loudest of 200 ms around each point.
    smooth = np.array([level[max(0, i - 10): i + 10].max() for i in range(frames)]) if frames else level
    out, at, total = [], 0.0, len(sound) / rate
    while total - at > LONGEST_S:
        lo, hi = int((at + SHORTEST_S) * 100), int((at + LONGEST_S) * 100)
        cut = (lo + int(np.argmin(smooth[lo:hi]))) / 100
        out.append(Piece(at, cut))
        at = cut
    out.append(Piece(at, total))
    return out


def transcribe(sound: np.ndarray, parts: list[Piece], *, model: str, prompt: str | None,
               threads: int | None = None) -> list[Word]:
    """Every word heard in every piece, in the recording's seconds."""
    return [w for ws in transcribe_each(sound, parts, model=model, prompt=prompt, threads=threads) for w in ws]


def transcribe_each(sound: np.ndarray, parts: list[Piece], *, model: str, prompt: str | None,
                    threads: int | None = None) -> list[list[Word]]:
    """The words heard in each piece, piece by piece, in the recording's seconds. One model load."""
    weights = model_path(model)
    program = shutil.which("whisper-cli") or "whisper-cli"
    with tempfile.TemporaryDirectory(prefix="fillers-asr-") as tmp:
        files = []
        for n, p in enumerate(parts):
            files.append(write_wav(Path(tmp) / f"{n:04d}.wav",
                                   sound[int(p.start * LISTEN_RATE): int(p.end * LISTEN_RATE)], LISTEN_RATE))
        command: list[str] = [program, "-m", str(weights), "-l", "en", "-ml", "1", "-sow", "-oj", "-np",
                              "-t", str(threads or max(1, (os.cpu_count() or 4) - 2))]
        command += ["--prompt", prompt] if prompt else ["-mc", "0"]
        for f in files:
            command += ["-f", str(f)]
        run(*command)
        out: list[list[Word]] = []
        for p, f in zip(parts, files):
            written = json.loads(Path(f"{f}.json").read_text(errors="replace"))
            out.append(_words(written.get("transcription", []), p.start, p.end))
    return out


def _words(segments: list[dict], offset: float, end: float) -> list[Word]:
    words: list[Word] = []
    for seg in segments:
        text = seg.get("text", "").strip()
        if not text or text.startswith(("[", "(")):
            continue
        start = seg["offsets"]["from"] / 1000 + offset
        stop = seg["offsets"]["to"] / 1000 + offset
        if start >= end:
            continue
        # With -sow a piece is a word, but punctuation can arrive alone.
        if words and not any(c.isalnum() for c in text):
            words[-1].text += text
            continue
        words.append(Word(start, max(stop, start + 0.01), text))
    return words
