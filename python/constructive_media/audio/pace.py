"""How fast words are said: asked for, made so, and measured.

A script asks for a speed against the voice's own pace: `speed: 0.9` on a
character, a line or a few words says them a tenth slower, `1.1` a tenth
faster, and `1` leaves the voice as it is. The nearest one wins.

A voice that can be told how fast to speak is told: its adapter says so with
`paces = True`, and its `say` then takes `speed=`. Any other voice says the
words at its own pace and the take is stretched in time by ffmpeg (`atempo`),
which leaves its pitch where it was. Either way it is done to the take before
it is listened back to, so what is checked, and what times its words, is what
will be heard. One check is made on the take as the voice said it: a stretch
lays a sound over itself to make it longer, which is what a stutter sounds
like to whatever listens for one, so a stutter is listened for before.

A speech model sets its own pace line by line, and a long line is often said
faster than a short one. `sentences` cuts a long line into whole sentences, a
few to a piece, so each piece is said as a line of its own length would be.

`words_a_minute` measures what came out, and `drift` names the lines whose
pace is far from the others', so a script's pace is seen without hearing it.
A line is not far from the others for being asked to be slower or faster:
the speed asked of it is divided out before it is held against them.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..speech import SpeechError, Synthesizer, Voice
from . import pcm

#: The slowest and the fastest a script may ask for, as the `.conv` format has it.
SLOWEST, FASTEST = 0.5, 2.0
#: How a take came by its speed.
BY_THE_VOICE = "voice"
STRETCHED = "stretched"

#: The words a piece is gathered to when a line is said in sentences and nothing says how many.
WORDS = 25
#: A sentence of this many words or fewer is never a piece by itself: so short a take is the hardest to check.
SHORT = 3
#: A line with fewer words than this is too short for its pace to mean much, and is left out of `drift`.
LEAST_WORDS = 8
#: How far from the middle pace of its script, as a part of it, a line is before it is named.
FAR = 0.2
#: A moment this far under a line's loudest, in dB, is not speech: what a line's pace is measured between.
QUIET = -40.0

_WORD = re.compile(r"\w+(?:['’]\w+)*")
#: Where one sentence ends and the next begins: after its full stop and whatever closes it, before a capital.
_END = re.compile(r"(?<=[.!?…])([\"'’”)\]]*)\s+(?=[\"'‘“(\[]*[A-Z0-9])")


def speed(asked: Any) -> float:
    """A speed as a number, 1.0 when none was asked for. A SpeechError when it is not one a line can be said at."""
    if asked is None:
        return 1.0
    try:
        value = float(asked)
    except (TypeError, ValueError):
        value = 0.0
    if isinstance(asked, bool) or not SLOWEST <= value <= FASTEST:
        raise SpeechError(f"a speed is a number from {SLOWEST:g} to {FASTEST:g}, where 1 is the voice's own pace "
                          f"and 0.9 a tenth slower; it is {asked!r}")
    return value


def say(synthesizer: Synthesizer, text: str, target: Path, *, voice: Voice, seed: int | None,
        speed: float = 1.0) -> str | None:
    """Have `synthesizer` say `text`, and return how the take comes by `speed`: None at the voice's own.

    A synthesizer that can be told a speed is told it, and the take is at
    that speed (`BY_THE_VOICE`). Any other is called as it always was, and
    the take is still at the voice's own pace (`STRETCHED`): `stretch` is
    whoever asked's to call, once it has heard what it wants of the take as
    it was said.
    """
    if speed == 1.0:
        synthesizer.say(text, target, voice=voice, seed=seed)
        return None
    if getattr(synthesizer, "paces", False):
        synthesizer.say(text, target, voice=voice, seed=seed, speed=speed)
        return BY_THE_VOICE
    synthesizer.say(text, target, voice=voice, seed=seed)
    return STRETCHED


def stretch(path: str | Path, speed: float) -> Path:
    """Make a recording `speed` times as fast, in place, with its pitch where it was."""
    import numpy as np

    path = Path(path)
    channels, rate = pcm.shape(path)
    done = ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-map", "0:a:0",
                      "-af", f"atempo={speed:.4f}", "-ar", str(rate), "-f", "f32le", "-", binary=True)
    samples = np.frombuffer(done.stdout, dtype="<f4").astype(np.float32)
    return pcm.write(path, samples.reshape(-1, channels) if channels > 1 else samples, rate)


def count(text: str) -> int:
    """How many words there are in `text`."""
    return len(_WORD.findall(text))


def sentences(text: str, words: int = WORDS) -> list[str]:
    """`text` as pieces of whole sentences, each gathered until the next sentence would take it past `words`.

    A sentence longer than that is a piece by itself, and one of three words
    or fewer always goes with a neighbour. Text with one sentence, or none
    that ends, comes back whole.
    """
    found = [one for one in _END.sub(lambda end: f"{end[1]}\n", text.strip()).split("\n") if one.strip()]
    pieces: list[str] = []
    for one in found:
        if pieces and (count(pieces[-1]) <= SHORT or count(pieces[-1]) + count(one) <= words):
            pieces[-1] = f"{pieces[-1]} {one}"
        else:
            pieces.append(one)
    if len(pieces) > 1 and count(pieces[-1]) <= SHORT:
        pieces[-2:] = [f"{pieces[-2]} {pieces[-1]}"]
    return pieces or [text]


def in_sentences(segments: Sequence[dict[str, Any]], words: int | None) -> list[dict[str, Any]]:
    """A line's pieces with each run of words cut into sentences: every piece asks for what its run asked for."""
    if not words:
        return list(segments)
    cut: list[dict[str, Any]] = []
    for piece in segments:
        parts = sentences(piece["text"], words) if piece["type"] == "text" else []
        if len(parts) < 2:
            cut.append(piece)
            continue
        # Only what is said is cut. How the whole run is shown stays with the line it came from.
        cut.extend({**{key: value for key, value in piece.items() if key != "shown"}, "text": part} for part in parts)
    return cut


def spoken(samples: Any, rate: int) -> float:
    """How many seconds of a line there are from its first sound to its last, the quiet at either end left out."""
    import numpy as np

    loud = np.abs(np.asarray(samples, dtype=np.float32))
    loud = loud.max(axis=1) if loud.ndim > 1 else loud
    if not len(loud) or float(loud.max()) <= 0:
        return 0.0
    heard = np.flatnonzero(loud > float(loud.max()) * 10 ** (QUIET / 20.0))
    return float(heard[-1] - heard[0] + 1) / rate


def words_a_minute(text: str, seconds: float) -> int | None:
    """The pace `text` was said at, when it took `seconds` to say. None when there is nothing to measure."""
    said = count(text)
    return round(said * 60.0 / seconds) if said and seconds > 0 else None


def asked(segments: Sequence[dict[str, Any]], line: Any = None) -> float:
    """The speed a line's words were asked to be said at, taken together: 1.0 when nothing asked for another.

    `line` is the speed of the line, and a piece that asks for one of its
    own (`overrides`) is said at that. Each piece takes its words over its
    speed to say, so the whole is the words over the sum of those.
    """
    took = said = 0.0
    for piece in segments:
        if piece["type"] != "text":
            continue
        words = count(piece["text"])
        said += words
        took += words / speed((piece.get("overrides") or {}).get("speed", line))
    return round(said / took, 3) if took else speed(line)


def drift(lines: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The middle pace of a render's lines, and the lines far from it.

    Each line is a record with its `line`, `text` and `wpm`, and the `speed`
    it was asked to be said at when that is not 1. Lines too short for a
    pace to mean much are left out of both. `median` is the middle of the
    paces as they are heard, None when there are fewer than three lines to
    take a middle of.

    A line asked to be slower is slower, and is not far from anything for
    that. So what is compared is the pace the voice set for itself: each
    line's pace with the speed asked of it divided out, against the middle
    of those. A line named has the `speed` asked of it when one was.
    """
    measured = [one for one in lines if one.get("wpm") and count(one.get("text") or "") >= LEAST_WORDS]
    if len(measured) < 3:
        return {"median": None, "far": []}
    own = [one["wpm"] / float(one.get("speed") or 1.0) for one in measured]
    middle = statistics.median(own)
    far = [{"line": one["line"], "wpm": one["wpm"], **({"speed": one["speed"]} if one.get("speed") else {})}
           for one, its in zip(measured, own) if abs(its / middle - 1.0) > FAR]
    return {"median": round(statistics.median(one["wpm"] for one in measured)), "far": far}
