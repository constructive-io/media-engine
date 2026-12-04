"""A second hearing: the words two hearings of one stretch disagree on.

    first = again.heard("talk.mp4", start=240, end=300)                        # or a words file kept before
    second = again.heard("talk.mp4", transcriber=again.another(model="large-v3"), start=240, end=300)
    for place in again.compare(first, second):
        print(place["start"], place["first"], "|", place["second"])

A recogniser is surest of the words it hears every time. Where it is not, a
second hearing by a bigger model, or of a cleaner copy of the sound (a voice
taken out from under the music, a stem cleaned of the room), writes something
else, and that is where a word is in doubt: a name, a number, a word swallowed.
Those places are listed with their times, to be listened to and settled by a
person; neither hearing is taken as right.

The two are compared word by word as `audio.check` compares a line with what
was heard in it: in lower case, without punctuation, numbers as words, so
"90%" and "ninety percent" agree.
"""

from __future__ import annotations

import contextlib
import difflib
import os
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import adapters, ffmpeg
from ..settings import MODEL_PREFIX, Settings
from . import Transcriber, TranscriptionError

#: Disagreements closer than this, in seconds, are one place to listen to.
JOINED_S = 0.6


def another(adapter: str | None = None, *, model: str | None = None,
            settings: Settings | None = None) -> Transcriber:
    """A transcriber of its own, not the one the engine shares: `adapter` (the configured one unless named)
    with `model` in place of the model it is configured with."""
    settings = settings or Settings.from_env()
    chosen = adapters.registry().describe("transcription", adapter, settings=settings)
    if model is None:
        return chosen.factory()
    with _model(model):
        return chosen.factory()


@contextlib.contextmanager
def _model(model: str) -> Iterator[None]:
    """The transcription model setting changed while an adapter is built, which reads it as it is made."""
    key = f"{MODEL_PREFIX}TRANSCRIPTION"
    was = os.environ.get(key)
    os.environ[key] = model
    try:
        yield
    finally:
        if was is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = was


def heard(recording: str | Path, *, transcriber: Transcriber | None = None, start: float | None = None,
          end: float | None = None, language: str = "en", glossary: Any = None) -> list[dict[str, Any]]:
    """The words heard in `recording`, or in the stretch of it from `start` to `end`, timed from its start."""
    from ..captions import words_of

    source = Path(recording)
    if start is None and end is None:
        return words_of(source, transcriber=transcriber, language=language, glossary=glossary)
    begin = float(start or 0.0)
    with tempfile.TemporaryDirectory(prefix="again-") as scratch:
        piece = Path(scratch) / "stretch.wav"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{begin:.3f}",
                   *(["-t", f"{float(end) - begin:.3f}"] if end is not None else []), "-i", source,
                   "-vn", "-ac", "1", "-ar", "16000", piece)
        found = words_of(piece, transcriber=transcriber, language=language, glossary=glossary)
    return [dict(word, start=round(word["start"] + begin, 3), end=round(word["end"] + begin, 3)) for word in found]


def within(words: Sequence[Mapping[str, Any]], start: float | None, end: float | None) -> list[dict[str, Any]]:
    """The words that start in the stretch from `start` to `end`."""
    return [dict(word) for word in words
            if (start is None or float(word["start"]) >= start - 1e-6) and (end is None or float(word["start"]) < end)]


def compare(first: Sequence[Mapping[str, Any]], second: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Every place the two hearings disagree, in order: when (`start`, `end`), and what each wrote there.

    Words are lined up after being put as `audio.check` compares them, so a
    difference in spelling, case, punctuation or the way a number is written
    is no disagreement. Places closer together than `JOINED_S` are one.
    """
    from ..audio.check import words as compared

    def tokens(words: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[int]]:
        said, owner = [], []
        for place, word in enumerate(words):
            for token in compared(str(word["text"])):
                said.append(token)
                owner.append(place)
        return said, owner

    ones, one_of = tokens(first)
    twos, two_of = tokens(second)
    matcher = difflib.SequenceMatcher(None, ones, twos, autojunk=False)
    places: list[dict[str, Any]] = []
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        if kind == "equal":
            continue
        mine = _span(first, one_of, i1, i2)
        theirs = _span(second, two_of, j1, j2)
        timed = [*mine, *theirs] or _beside(first, one_of, i1) or _beside(second, two_of, j1)
        place = {
            "start": round(min(float(word["start"]) for word in timed), 3),
            "end": round(max(float(word["end"]) for word in timed), 3),
            "first": " ".join(str(word["text"]) for word in mine),
            "second": " ".join(str(word["text"]) for word in theirs),
        }
        if places and place["start"] - places[-1]["end"] < JOINED_S:
            places[-1] = _joined(places[-1], place, first, second)
        else:
            places.append(place)
    return places


def _span(words: Sequence[Mapping[str, Any]], owner: list[int], low: int, high: int) -> list[Mapping[str, Any]]:
    """The whole words the tokens from `low` to `high` came from."""
    if low >= high:
        return []
    return list(words[owner[low]:owner[high - 1] + 1])


def _beside(words: Sequence[Mapping[str, Any]], owner: list[int], at: int) -> list[Mapping[str, Any]]:
    """The word at or just before a place, to time a place that has none of its own."""
    if not owner:
        return []
    return [words[owner[min(at, len(owner) - 1)]]]


def _joined(before: dict[str, Any], after: dict[str, Any], first: Sequence[Mapping[str, Any]],
            second: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Two places near enough to be listened to as one, with what each hearing wrote across both."""
    start, end = before["start"], max(before["end"], after["end"])

    def across(words: Sequence[Mapping[str, Any]]) -> str:
        return " ".join(str(word["text"]) for word in words
                        if start - 1e-6 <= (float(word["start"]) + float(word["end"])) / 2 <= end + 1e-6)

    return {"start": start, "end": end, "first": across(first), "second": across(second)}


def check_range(start: float | None, end: float | None) -> None:
    if start is not None and start < 0:
        raise TranscriptionError(f"--from {start:g}: a time is seconds from the start")
    if start is not None and end is not None and end <= start:
        raise TranscriptionError(f"--to {end:g} comes before --from {start:g}")
