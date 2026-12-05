"""Words as the numbers a CLIP text model takes, with nothing but the standard library.

CLIP's text models read byte-pair tokens: a word is cut into the pieces its
`merges.txt` joins, most common join first, and each piece has a number in
`vocab.json`. Both files are published with every such model. This is that
tokenizer for the short names a detector is given ("traffic cone", "a red
toolbox"), the same answer as the reference one gives for them.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

START = "<|startoftext|>"
END = "<|endoftext|>"

#: A word, a digit, a run of marks, or one of English's clipped endings.
_PIECES = re.compile(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|(?:[^\s\w]|_)+")


def _byte_names() -> dict[int, str]:
    """The character each byte is written as in the vocabulary: itself when it prints, else one set aside."""
    printable = [*range(ord("!"), ord("~") + 1), *range(0xA1, 0xAD), *range(0xAE, 0x100)]
    names = {byte: chr(byte) for byte in printable}
    spare = 0
    for byte in range(256):
        if byte not in names:
            names[byte] = chr(256 + spare)
            spare += 1
    return names


class Tokenizer:
    """One model's byte-pair vocabulary."""

    def __init__(self, vocab: str | Path, merges: str | Path) -> None:
        self._numbers: dict[str, int] = json.loads(Path(vocab).read_text(encoding="utf-8"))
        lines = Path(merges).read_text(encoding="utf-8").splitlines()
        pairs = [tuple(line.split()) for line in lines if line and not line.startswith("#version")]
        self._rank = {pair: rank for rank, pair in enumerate(pairs) if len(pair) == 2}
        self._bytes = _byte_names()
        for token in (START, END):
            if token not in self._numbers:
                raise ValueError(f"{vocab} is not a CLIP vocabulary: it has no {token}")
        self.start, self.end = self._numbers[START], self._numbers[END]
        self._word = lru_cache(maxsize=4096)(self._cut)

    def _cut(self, word: str) -> tuple[str, ...]:
        """A word as the pieces the merges leave it in, the last marked as a word's end."""
        symbols = [self._bytes[byte] for byte in word.encode("utf-8")]
        symbols[-1] += "</w>"
        while len(symbols) > 1:
            ranked = [(self._rank.get((a, b)), k) for k, (a, b) in enumerate(zip(symbols, symbols[1:]))]
            best = min((rank for rank, _ in ranked if rank is not None), default=None)
            if best is None:
                break
            first = next(pair for pair, (rank, k) in zip(zip(symbols, symbols[1:]), ranked) if rank == best)
            joined, k = [], 0
            while k < len(symbols):
                if k + 1 < len(symbols) and (symbols[k], symbols[k + 1]) == first:
                    joined.append(symbols[k] + symbols[k + 1])
                    k += 2
                else:
                    joined.append(symbols[k])
                    k += 1
            symbols = joined
        return tuple(symbols)

    def encode(self, text: str) -> list[int]:
        """`text` as numbers, between the start and the end marks. A piece the vocabulary lacks is the end mark."""
        text = " ".join(unicodedata.normalize("NFC", text).split()).lower()
        numbers = [self.start]
        for word in _PIECES.findall(text):
            numbers.extend(self._numbers.get(piece, self.end) for piece in self._word(word))
        return [*numbers, self.end]
