"""Note ids: ULIDs, 26 letters and digits that sort by when they were made (https://github.com/ulid/spec).

Forty-eight bits of milliseconds and eighty random bits, in Crockford's base 32. Two made in the same millisecond
by one process count up from the first, so the ids of one writer still sort in the order it made them.
"""

from __future__ import annotations

import os
import threading
import time

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

_lock = threading.Lock()
_last = (0, 0)


def encode(number: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(ALPHABET[number & 31])
        number >>= 5
    return "".join(reversed(out))


def decode_time(ulid: str) -> int:
    """The milliseconds since 1970 a ULID was made at."""
    number = 0
    for letter in ulid[:10]:
        number = number * 32 + ALPHABET.index(letter)
    return number


def new(at_ms: int | None = None) -> str:
    """A new ULID, now (or at `at_ms` milliseconds since 1970)."""
    global _last
    ms = int(time.time() * 1000) if at_ms is None else int(at_ms)
    with _lock:
        last_ms, last_random = _last
        if ms <= last_ms and at_ms is None:
            ms, random = last_ms, (last_random + 1) & ((1 << 80) - 1)
        else:
            random = int.from_bytes(os.urandom(10), "big")
        if at_ms is None:
            _last = (ms, random)
    return encode(ms, 10) + encode(random, 16)
