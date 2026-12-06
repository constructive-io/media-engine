"""The acoustic model: what the sound is, letter by letter, with no language model behind it.

wav2vec2 trained with CTC writes the letters it hears every 20 ms. It has no idea what a
tidy sentence looks like, so it does not tidy: an "um" comes out as AH or UM. Its spelling
is poor, which does not matter here; its timing is good, which is what it is used for.

The default model is facebook/wav2vec2-large-960h-lv60-self, Apache-2.0, about 1.2 GB,
fetched into Hugging Face's cache the first time. Nothing is sent anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .media import LISTEN_RATE

MODEL = "facebook/wav2vec2-large-960h-lv60-self"
FRAME_S = 0.02
CHUNK_S = 30.0
OVERLAP_S = 1.5


@dataclass
class Heard:
    """Log-probabilities of every letter, every 20 ms, and the alphabet they are in."""

    logprobs: np.ndarray  # (frames, letters)
    alphabet: dict[str, int]
    blank: int
    space: int
    #: How surely there is voice in each frame, from 0 (the room) to 1 (somebody speaking).
    voiced: np.ndarray | None = None
    #: The shape of the sound in each frame (log band energies, unit length), for telling an
    #: "uhhh" from the end of the word before it.
    spectra: np.ndarray | None = None

    @property
    def frames(self) -> int:
        return len(self.logprobs)

    def greedy(self) -> list[tuple[str, float, float]]:
        """The model's own best guess at the words, each with its start and end."""
        best = self.logprobs.argmax(1)
        letters = {i: c for c, i in self.alphabet.items()}
        words, current, start, last = [], "", None, None
        for t, i in enumerate(best):
            if i == last:
                continue
            last = i
            if i == self.blank:
                continue
            if i == self.space:
                if current:
                    words.append((current, start * FRAME_S, t * FRAME_S))
                current, start = "", None
                continue
            if start is None:
                start = t
            current += letters.get(int(i), "")
        if current:
            words.append((current, start * FRAME_S, len(best) * FRAME_S))
        return words


_loaded: dict[str, tuple] = {}


def _model(name: str):
    if name not in _loaded:
        import torch
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
        from transformers.utils import logging

        logging.set_verbosity_error()
        try:
            # Kept from before: read from the cache, nothing asked of the network.
            processor = Wav2Vec2Processor.from_pretrained(name, local_files_only=True)
            model = Wav2Vec2ForCTC.from_pretrained(name, local_files_only=True).eval()
        except OSError:
            processor = Wav2Vec2Processor.from_pretrained(name)
            model = Wav2Vec2ForCTC.from_pretrained(name).eval()
        device = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
        _loaded[name] = (processor, model.to(device), device)
    return _loaded[name]


def listen(sound: np.ndarray, *, model: str = MODEL) -> Heard:
    """Letter probabilities for the whole recording, in overlapping chunks stitched at their middles."""
    import torch

    processor, net, device = _model(model)
    vocab = processor.tokenizer.get_vocab()
    total = int(len(sound) / LISTEN_RATE / FRAME_S)
    out = np.full((total, len(vocab)), -30.0, np.float32)
    out[:, processor.tokenizer.pad_token_id] = 0.0
    step = CHUNK_S - 2 * OVERLAP_S
    at = 0.0
    while at < len(sound) / LISTEN_RATE:
        lo = max(0.0, at - OVERLAP_S)
        piece = sound[int(lo * LISTEN_RATE): int((at + step + OVERLAP_S) * LISTEN_RATE)]
        if len(piece) >= LISTEN_RATE // 10:
            piece = (piece - piece.mean()) / np.sqrt(piece.var() + 1e-7)
            with torch.no_grad():
                logits = net(torch.from_numpy(piece[None].astype(np.float32)).to(device)).logits[0]
            lp = torch.log_softmax(logits.float(), -1).cpu().numpy()
            first = int(round(lo / FRAME_S))
            keep_from = int(round(at / FRAME_S)) - first
            keep_to = keep_from + int(round(step / FRAME_S))
            seg = lp[keep_from:keep_to]
            dest = first + keep_from
            n = max(0, min(len(seg), total - dest))
            out[dest: dest + n] = seg[:n]
        at += step
    return Heard(out, vocab, processor.tokenizer.pad_token_id, vocab["|"], voicing(sound, total),
                 spectra(sound, total))


def spectra(sound: np.ndarray, frames: int, bands: int = 32) -> np.ndarray:
    """Log energy in bands spaced evenly on a mel-like scale, 20 ms frames, each row unit length."""
    hop, size = int(LISTEN_RATE * FRAME_S), 512
    padded = np.concatenate([sound, np.zeros(size)])
    idx = np.arange(frames)[:, None] * hop + np.arange(size)[None, :]
    idx = np.minimum(idx, len(padded) - 1)
    mag = np.abs(np.fft.rfft(padded[idx] * np.hanning(size), axis=1)) ** 2
    hz = np.fft.rfftfreq(size, 1 / LISTEN_RATE)
    mel = 2595 * np.log10(1 + hz / 700)
    edges = np.linspace(mel[1], 2595 * np.log10(1 + 4000 / 700), bands + 1)
    which = np.clip(np.searchsorted(edges, mel) - 1, -1, bands)
    out = np.zeros((frames, bands), np.float32)
    for b in range(bands):
        cols = which == b
        if cols.any():
            out[:, b] = np.log(mag[:, cols].sum(1) + 1e-8)
    out -= out.mean(1, keepdims=True)
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-8)


def voicing(sound: np.ndarray, frames: int) -> np.ndarray:
    """How far above the room each 20 ms frame is: 0 at the noise floor, 1 at 12 dB over it."""
    hop = int(LISTEN_RATE * FRAME_S)
    n = min(frames, len(sound) // hop)
    db = 10 * np.log10(np.mean(sound[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-10)
    floor = np.percentile(db, 10) if n else 0.0
    v = np.clip((db - floor - 4.0) / 8.0, 0.0, 1.0)
    return np.concatenate([v, np.zeros(frames - n)])
