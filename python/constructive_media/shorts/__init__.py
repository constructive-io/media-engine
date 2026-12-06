"""Short films cut from a long recording: picked, framed, captioned, made loud enough, in one go.

    media shorts talk.mp4 out/ --count 3                     # 9:16, for TikTok, Reels and Shorts
    media shorts talk.mp4 out/ --aspect original --longest 90

The fast way, and the cheap one: no model is asked anything. The script of the recording (what
`media transcript` writes, made once and kept beside the shorts) says who said what and when, and
the picks come from what can be counted in it:

- a stretch of whole sentences, between `shortest` and `longest` seconds, that is not a run of silence: read
  across the script's lines, which a transcriber often splits mid-sentence, and cut on the words heard when the
  recording's words file is beside it; never opening on a reply ("Yeah.") or an answer to a question just asked;
- nothing said off the record ("we don't talk about this publicly", `constructive_media.offrecord`);
- talk going back and forth between people, and questions asked;
- an opening that starts a thought ("The first version shipped in...") rather than continues one ("And so...");
- words that carry a claim: numbers, firsts, "never", "actually", "the problem";
- talk at a lively pace.

Each short is one stretch, cut with one pass of ffmpeg: framed for its size (a 9:16 frame is set
on the faces found in three frames of the stretch, held still; with none, the middle), captioned
(each line in pieces of a few words, timed by their length, drawn as pictures by Pillow, since an
ffmpeg built without libass draws no text), and made as loud as a phone expects (-14 LUFS).

What is written in `folder`:

    short-01-postgres-was-built-for.mp4   ...   each short
    short-01-postgres-was-built-for.jpg   ...   a still from it
    short-01-postgres-was-built-for.conv  ...   its script: edit it and make it again with
                                                `media shorts render` (see shorts/edit.py)
    shorts.json                                 every short: where it came from, its title, why it was picked
    index.md                                    the same, to read
    script.conv                                 the recording's script, when it was made here

Better picks (a model reading the conversation), a frame that follows whoever is talking, and
captions a word at a time come from `media highlights`, `media reframe` and `media captions`.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from . import shots
from .. import scratch

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "original": None}
#: How loud a short is made, in LUFS: what phones and the apps on them expect.
LOUD = -14.0
#: Words that start a line by carrying on from the last one, so make a weak opening.
CARRIED = {"and", "so", "but", "or", "because", "then", "um", "uh", "yeah", "well", "like", "also", "which", "that"}
#: Words that tend to carry a claim.
STRONG = {"never", "always", "first", "best", "worst", "biggest", "secret", "mistake", "problem", "actually", "why",
          "how", "wrong", "surprise", "surprising", "crazy", "remember", "story", "built", "invented", "nobody",
          "everyone", "only", "fail", "failed", "bug", "bugs", "fast", "faster", "million", "billion"}
#: The most words a caption shows at once.
CAPTION_WORDS = 5
#: Words that are only a filler, as a word-for-word transcript (`media transcript --verbatim`) writes them down.
FILLERS = {"um", "uh", "umm", "uhm", "erm", "er", "ah", "hmm", "mm", "eh"}
#: What a stretch loses for its fillers: this much for each one in a hundred words, at most FILLED_MOST.
FILLED, FILLED_MOST = 0.25, 1.5


class ShortsError(RuntimeError):
    """Shorts could not be made from a recording."""


def lines_of(script: str | Path) -> list[dict[str, Any]]:
    """The placed lines of a script, in time order: who, start, end, text."""
    from ..audio.adr import placed_lines

    return sorted(placed_lines(script), key=lambda line: line["start"])


#: Words that answer rather than say something: a stretch does not open on a sentence of nothing else.
REPLIES = {"yeah", "yes", "yep", "yup", "no", "nope", "okay", "ok", "right", "sure", "exactly", "totally", "true",
           "absolutely", "definitely", "indeed", "alright", "mm", "mhm", "hmm", "uh", "um", "oh", "ah", "wow", "nice",
           "cool", "great", "awesome", "so", "well", "and", "but", "huh", "really", "correct", "interesting"}
#: Words that point back to what was just said: a short question with one in it does not open a stretch.
BACK = {"that", "this", "it", "those", "these", "then", "so", "there", "really"}
#: What comes this soon after a question, in seconds, is its answer: a stretch opens on the question instead.
ANSWER_WITHIN = 3.0
#: A sentence this short, or one opening on a reply, just after a question answers it.
ANSWER_WORDS = 4
#: A line that ends with no full stop still ends its sentence when the next is this long after it, in seconds,
#: or half as long and starting with a capital.
LINE_PAUSE = 2.0
#: With the words heard, room kept before a stretch's first word and after its last, at most, in seconds.
LEAD, TAIL = 0.1, 0.3
#: How long after the words that flag it something off the record may run on, at most, in seconds.
OFF_RECORD_LONGEST = 90.0


def sentences(lines: Sequence[dict[str, Any]], heard: Sequence[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The sentences of a script's lines, in order, whatever the lines' edges: a line the transcriber split in the
    middle of a sentence, or one holding the end of one sentence and the start of the next, is read as said.

    Each word is timed by the words heard (`captions.words_of`, matched to the line's as `media shorts render`
    does) when there are some, else by its share of the line's letters. Each sentence is `{start, end, text, who,
    words}`, `words` being `(line, start, end, word)`; `who` says most of it."""
    from .edit import timed

    heard = sorted(heard or (), key=lambda w: w["start"])
    starts = [w["start"] for w in heard]
    units: list[tuple[int, float, float, str]] = []
    from bisect import bisect_left, bisect_right

    for n, line in enumerate(lines):
        words = line["text"].split()
        if not words:
            continue
        near = heard[bisect_left(starts, line["start"] - 30.0):bisect_right(starts, line["end"] + 1.0)]
        for word, (a, b) in zip(words, timed(words, line["start"], line["end"], near)):
            units.append((n, a, b, word))
    found, current = [], []
    for k, unit in enumerate(units):
        current.append(unit)
        following = units[k + 1] if k + 1 < len(units) else None
        if following is None or _ends(unit, following, lines):
            found.append(_sentence(current, lines))
            current = []
    return found


def _ends(unit: tuple[int, float, float, str], following: tuple[int, float, float, str],
          lines: Sequence[dict[str, Any]]) -> bool:
    """Whether a sentence ends at a word, given the word after it."""
    from ..transcription import _ends_sentence

    if _ends_sentence(unit[3], following[3]):
        return True
    if following[0] == unit[0]:
        return False
    # The last word of a line: a full stop ends the sentence, whatever the next line starts with.
    if unit[3].rstrip().rstrip("\"'”’)").endswith((".", "!", "?", "…")):
        return True
    if unit[3].rstrip().endswith((",", ";", ":", "-")):
        return False
    # The last word of a line with no full stop: a sentence goes on into the next line unless there is a pause.
    pause = following[1] - unit[2]
    return pause >= LINE_PAUSE or (pause >= LINE_PAUSE / 2 and following[3][:1].isupper())


def _sentence(units: Sequence[tuple[int, float, float, str]], lines: Sequence[dict[str, Any]]) -> dict[str, Any]:
    said: dict[str, int] = {}
    for n, *_ in units:
        said[lines[n]["who"]] = said.get(lines[n]["who"], 0) + 1
    return {"start": units[0][1], "end": max(u[2] for u in units), "text": " ".join(u[3] for u in units),
            "who": max(said, key=lambda who: said[who]), "words": list(units)}


def _bare_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'"))


def opens(found: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether a stretch may open on sentence `at`: one that starts with a capital, is more than a reply ("Yeah.",
    "Billions, yeah.") or a question that points back ("When was that?"), and does not answer a question asked
    just before it ("Yeah, twice." after "Did it ship on time?")."""
    text = found[at]["text"].lstrip("\"'“‘(- ")
    if not text or not (text[0].isupper() or text[0].isdigit()):
        return False
    words = _bare_words(text)
    if not words or (len(words) <= 3 and any(w in REPLIES for w in words)):
        return False
    # A short question that points back ("When was that?", "Really?") follows on from what was just said.
    if len(words) <= 3 and text.rstrip().endswith("?") and any(w in BACK for w in words):
        return False
    if len(words) > ANSWER_WORDS and words[0] not in REPLIES:
        return True
    # Back past any bare replies ("Yeah." "Yeah, twice."), to see whether a question was asked just before.
    k = at - 1
    while k >= 0 and found[k + 1]["start"] - found[k]["end"] < ANSWER_WITHIN:
        if found[k]["text"].rstrip().rstrip("\"'”’)").endswith("?"):
            return False
        said = _bare_words(found[k]["text"])
        if len(said) > ANSWER_WORDS and said[0] not in REPLIES:
            break
        k -= 1
    return True


def off_record(found: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stretches said as not for everyone (`constructive_media.offrecord`): from the sentence the words are said
    in (and the one before, when the same person said it), on through what that person says after, past a word or
    two from anyone else, until someone else says more or there is a pause; and at least to the next sentence."""
    from .. import offrecord

    out = []
    for k, sentence in enumerate(found):
        said = offrecord.found(sentence["text"])
        if not said:
            continue
        first = k
        if k and found[k - 1]["who"] == sentence["who"] and sentence["start"] - found[k - 1]["end"] < LINE_PAUSE:
            first = k - 1
        last = min(k + 1, len(found) - 1)
        for m in range(k + 1, len(found)):
            later = found[m]
            if later["start"] - found[m - 1]["end"] > LINE_PAUSE or later["start"] - sentence["end"] > OFF_RECORD_LONGEST:
                break
            if later["who"] != sentence["who"] and len(_bare_words(later["text"])) > ANSWER_WORDS:
                break
            if later["who"] == sentence["who"]:
                last = max(last, m)
        out.append({"start": round(found[first]["start"], 2),
                    "end": round(max(s["end"] for s in found[first:last + 1]), 2),
                    "phrase": said[0].phrase, "said": said[0].text, "text": sentence["text"]})
    return out


def off_record_notes(script: str | Path) -> list[str]:
    """A warning for each line of a script that says what follows is not for everyone ("off the record", "we
    don't talk about this publicly": `constructive_media.offrecord`), for `media shorts render`, which makes the
    short all the same: a person decides."""
    from .. import offrecord

    try:
        lines = lines_of(script)
    except Exception:  # noqa: BLE001 - a script that does not read is told of by the render itself
        return []
    return [f"warning: {line['who']} at {_clock(line['start'])} says \"{said.text}\": what follows may be off the "
            "record" for line in lines for said in offrecord.found(line["text"])]


def money_notes(script: str | Path) -> list[str]:
    """A warning for each line of a script that talks of a company's money (a raise, a round, burn, runway, a
    valuation, investors, a sum: `constructive_media.money`), for `media shorts render`, which makes the short all
    the same: whether it is for this audience is a person's to say. What a slide shows is `screen_notes`'."""
    from .. import money

    try:
        lines = lines_of(script)
    except Exception:  # noqa: BLE001 - a script that does not read is told of by the render itself
        return []
    out = []
    for line in lines:
        said = money.found(line["text"])
        if said:
            words = ", ".join(f'"{s.text}"' for s in said)
            kinds = ", ".join(dict.fromkeys(s.kind for s in said))
            out.append(f"warning: {line['who']} at {_clock(line['start'])} says {words}: money ({kinds}); is the "
                       "short for this audience?")
    return out


def screen_notes(script: str | Path, *, video: str | Path | None = None, reader: Any = None,
                 settings: Settings | None = None) -> list[str]:
    """A warning for each line of a script whose picture shows a company's money on screen (a slide's "$40
    billion", a raise, a valuation: `constructive_media.money`), for `media shorts render`, which makes the short all
    the same. One frame is read from the middle of each line (`reading.frames`), and kept, so this is cheap.

    Nothing is fetched to read them: a reader whose model is not here yet (the built-in one before `media read`
    has run once) reads nothing, and the short gets one note saying so, as it does when there is no reader or the
    reader fails. It is never an error: the words said are still checked by `money_notes`."""
    from .. import money
    from ..reading import frames
    from . import edit

    try:
        made = edit.plan(script, video=video, words=False)
    except Exception:  # noqa: BLE001 - a script that does not read is told of by the render itself
        return []
    moments: dict[Path, list[tuple[dict[str, Any], float]]] = {}
    for clip in made["clips"]:
        seen = (clip.get("seen") or {}).get("recording")
        file, offset = (seen.file, seen.offset) if seen is not None else (clip.get("recording"), 0.0)
        if file is None:
            continue
        moments.setdefault(Path(file), []).append((clip, (clip["a"] + clip["b"]) / 2 - offset))
    out: list[str] = []
    if not any(file.is_file() for file in moments):
        return out
    try:
        if reader is None:
            from ..reading import reader as chosen

            reader = chosen(settings=settings)
        ready = getattr(reader, "ready", None)
        if ready is not None and not ready():
            return ["the slides were not read: the reader's model is not here yet (`media read` any picture once "
                    "fetches it): look at them for money before the short is shared"]
        shown: list[tuple[dict[str, Any], str]] = []
        for file, asked in moments.items():
            if not file.is_file():
                continue
            for (clip, _), got in zip(asked, frames.on_screen(file, [at for _, at in asked], reader=reader,
                                                              settings=settings)):
                if got is not None:
                    shown.append((clip, " ".join(got.text.split())))
    except Exception as error:  # noqa: BLE001 - slides that cannot be read are said, never fatal
        return [f"the slides were not read ({str(error)[:160]}): look at them for money before the short is shared"]
    last: tuple[str, ...] = ()
    for clip, text in sorted(shown, key=lambda pair: pair[0]["line"]):
        said = money.found(text)
        words = tuple(dict.fromkeys(s.text for s in said))
        if not said or words == last:
            last = words
            continue
        last = words
        kinds = ", ".join(dict.fromkeys(s.kind for s in said))
        out.append(f"warning: line {clip['line']} ({clip['who']}) shows " + ", ".join(f'"{w}"' for w in words)
                   + f" on screen: money ({kinds}); is the short for this audience?")
    return out


def windows(lines: Sequence[dict[str, Any]], shortest: float, longest: float,
            heard: Sequence[dict[str, Any]] | None = None) -> list[list[dict[str, Any]]]:
    """Every run of whole sentences that lasts from `shortest` to `longest` seconds and may open where it does
    (`opens`), as the pieces of lines it holds."""
    found = sentences(lines, heard)
    return [_pieces(found, first, last, lines) for first, last in _runs(found, shortest, longest)]


def _runs(found: Sequence[dict[str, Any]], shortest: float, longest: float) -> list[tuple[int, int]]:
    out = []
    for first in range(len(found)):
        if not opens(found, first):
            continue
        latest = -math.inf           # a take's time starts before zero when a recording began before its first
        for last in range(first, len(found)):
            # The end is the latest any of its sentences ends: lines spoken over each other can end out of order.
            latest = max(latest, found[last]["end"])
            span = latest - found[first]["start"]
            if span > longest:
                break
            if span >= shortest:
                out.append((first, last))
    return out


def _pieces(found: Sequence[dict[str, Any]], first: int, last: int,
            lines: Sequence[dict[str, Any]], also: Sequence[int] = ()) -> list[dict[str, Any]]:
    """The sentences `first` to `last` (and those in `also`) as pieces of the lines they were said in, in time
    order: who, start, end, text."""
    out: list[dict[str, Any]] = []
    for k in sorted({*range(first, last + 1), *also}):
        sentence = found[k]
        for n, a, b, word in sentence["words"]:
            if out and out[-1]["line"] == n:
                out[-1]["end"] = max(out[-1]["end"], b)
                out[-1]["text"] += " " + word
            else:
                out.append({"who": lines[n]["who"], "start": a, "end": b, "text": word, "line": n})
    for piece in out:
        piece["start"], piece["end"] = round(piece["start"], 3), round(piece["end"], 3)
        del piece["line"]
    return sorted(out, key=lambda piece: piece["start"])


def score(window: Sequence[dict[str, Any]], *, aim: float) -> tuple[float, list[str]]:
    """How likely a stretch is to stand on its own and hold a viewer, from what can be counted, and why."""
    text = " ".join(line["text"] for line in window)
    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    span = max(line["end"] for line in window) - window[0]["start"]
    said, why = 0.0, []
    turns = sum(1 for a, b in zip(window, window[1:]) if a["who"] != b["who"])
    if turns:
        said += 0.6 * min(turns, 4)
        why.append(f"{turns} change{'s' if turns != 1 else ''} of speaker")
    asked = text.count("?")
    if asked:
        said += 0.4 * min(asked, 3)
        why.append(f"{asked} question{'s' if asked != 1 else ''}")
    opening = re.findall(r"[A-Za-z']+", window[0]["text"].lower())[:1]
    if opening and opening[0] not in CARRIED:
        said += 0.6
        why.append("opens a thought")
    else:
        said -= 0.4
    strong = sorted({w for w in words if w in STRONG} | {w for w in words if any(c.isdigit() for c in w)})
    if strong:
        said += 0.25 * min(len(strong), 6)
        why.append("claims: " + ", ".join(strong[:6]))
    pace = len(words) / span if span else 0.0
    if 2.2 <= pace <= 3.8:
        said += 0.5
        why.append(f"lively ({pace:.1f} words a second)")
    gaps = sum(1 for a, b in zip(window, window[1:]) if b["start"] - a["end"] > 2.0)
    said -= 1.0 * gaps
    filled = sum(1 for w in words if w in FILLERS)
    if filled and words:
        # Seen only in a word-for-word transcript: a stretch said haltingly plays badly, even with them taken out.
        said -= min(FILLED * 100 * filled / len(words), FILLED_MOST)
        why.append(f"{filled} filler{'s' if filled != 1 else ''} (um, uh)")
    if any(line["who"].upper().startswith("UNKNOWN") for line in window):
        said -= 0.5
    said -= abs(span - aim) / aim
    # The last thing said, in time: lines spoken over each other end out of order.
    ending = max(window, key=lambda line: line["end"])["text"].rstrip().rstrip("\"'”’)")
    if ending.endswith((".", "!")) and not ending.endswith(".."):
        said += 0.3
        why.append("ends on a full stop")
    elif ending.endswith("?"):
        said -= 0.3      # a question left hanging
    return round(said, 3), why


def pick(lines: Sequence[dict[str, Any]], count: int, *, shortest: float, longest: float,
         heard: Sequence[dict[str, Any]] | None = None, left_out: list[dict[str, Any]] | None = None,
         secret: Sequence[dict[str, Any]] | None = None,
         favour: Callable[[Sequence[tuple[float, float]]], tuple[float, list[str]]] | None = None
         ) -> list[dict[str, Any]]:
    """The `count` best stretches of whole sentences that do not overlap, best first. `heard` are the recording's
    words with when each was said (`captions.words_of`), to find the sentences' edges by; without them each line's
    time is spread over its letters. No stretch holds anything said off the record (`off_record`); the best
    stretch left out for it, each time, is added to `left_out`, with why. `secret` are the stretches said off the
    record, when they were found in more of the script than `lines` (`within` keeps a stretch of it, and the
    words that flag one may be said before it starts). `favour` is what the source's notes add to a stretch's
    count, and why (`steer.Steer.favour`)."""
    aim = (shortest + longest) / 2
    found = sentences(lines, heard)
    secret = off_record(found) if secret is None else list(secret)
    runs = [(first, last, _pieces(found, first, last, lines)) for first, last in _runs(found, shortest, longest)]

    def counted(window: Sequence[dict[str, Any]], first: int, last: int) -> tuple[float, list[str]]:
        said, why = score(window, aim=aim)
        if favour is not None:
            more, told = favour([(found[first]["start"], max(s["end"] for s in found[first:last + 1]))])
            said, why = round(said + more, 3), why + told
        return said, why

    ranked = sorted(((counted(window, first, last), first, last, window) for first, last, window in runs),
                    key=lambda s: -s[0][0])
    chosen: list[dict[str, Any]] = []
    told: set[int] = set()
    for (said, why), first, last, window in ranked:
        start, end = found[first]["start"], max(s["end"] for s in found[first:last + 1])
        if any(start < c["end"] and c["start"] < end for c in chosen):
            continue
        hidden = [n for n, s in enumerate(secret) if start < s["end"] and s["start"] < end]
        if hidden:
            for n in hidden:
                if n not in told and left_out is not None:
                    left_out.append({"start": round(start, 2), "end": round(end, 2), "score": said,
                                     "title": _title(window[0]["text"]),
                                     "why": f"off the record: \"{secret[n]['said']}\" at {_clock(secret[n]['start'])} "
                                            f"(left out {_clock(secret[n]['start'])}-{_clock(secret[n]['end'])})"})
                told.add(n)
            continue
        if heard:
            start, end = _room(found, first, last, start, end)
        # Everything said inside the stretch, someone speaking over it too, not only its own sentences.
        inside = [k for k in range(max(0, first - 20), min(len(found), last + 21))
                  if k < first or k > last
                  if found[k]["start"] >= start - 1e-6 and found[k]["end"] <= end + 1e-6]
        pieces = _pieces(found, first, last, lines, inside)
        chosen.append({"start": round(start, 3), "end": round(end, 3), "score": said, "why": why,
                       "speakers": sorted({line["who"] for line in pieces}), "lines": pieces,
                       "title": _title(window[0]["text"])})
        if len(chosen) == count:
            break
    return chosen


def _room(found: Sequence[dict[str, Any]], first: int, last: int, start: float, end: float) -> tuple[float, float]:
    """A stretch timed by the words heard, with a moment of room either side (LEAD, TAIL), never into a word."""
    before = [s["words"][-1][2] for s in found[max(0, first - 3):first] if s["words"][-1][2] <= start]
    after = [s["words"][0][1] for s in found[last + 1:last + 4] if s["words"][0][1] >= end]
    # A recording starts at zero; a take's time may start before it, and room is never taken from before a file's.
    floor = 0.0 if start >= 0 else -math.inf
    return max(start - LEAD, max(before, default=floor), floor), min(end + TAIL, min(after, default=end + TAIL))


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def _title(text: str) -> str:
    """The first sentence of a stretch, or its first words when that runs long."""
    sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].rstrip(".!?")
    words = sentence.split()
    return " ".join(words[:9]) + ("..." if len(words) > 9 else "")


def make(
    video: str | Path, folder: str | Path, *, script: str | Path | None = None, count: int = 3, aspect: str = "9:16",
    shortest: float = 25.0, longest: float = 60.0, captions: bool = True, font: str | Path | None = None,
    loud: float = LOUD, finder: Any = None, speaker: bool = True, settings: Settings | None = None,
    progress: Callable[[str], None] | None = None, words: Any = None, editor: Any = None,
    spans: str | None = None, start: float | None = None, end: float | None = None, opening: bool = True,
    look: str | Path | None = None, grade: bool = True, again: bool = False, render: bool = True,
) -> dict[str, Any]:
    """Make `count` shorts from `video` into `folder`, and say what was made. With `speaker`, following
    whoever is talking (`constructive_media.reframe`) is one of the framings tried. `words` are the recording's
    words with when each was said, to cut on the edges of sentences by: a list (`captions.words_of`), a words
    file, or False for none; by default the words file beside the recording (`edit.words_file`), when there is
    one. Without them, each line's time is spread over its letters.

    `editor` is a text model (`text.Writer`) that chooses each short's sentences (`editor`); with none, or when
    it cannot be used, the picks are counted. `spans` are shorts chosen by number in its place
    (`editor.spans_said`). `start` and `end` keep the picks to that stretch of the recording, in seconds. With
    `opening`, each short opens on its strongest sentence and cuts back (`editor.opened`); an editor is shown what
    is on screen at each sentence when the slides can be read (`editor.screen_of`).

    Each short's title names only what is said in it (`titles`). With `grade`, a recording shot flat in a log profile
    (`flat`) is written with `[grade log]`; `look` is a look file each short's script uses (`[look FILE]`). A
    recording heard before is not heard again for its script (`transcription.hearings`), unless `again`. Without
    `render`, each short's script is written and no video is made: `media shorts render` makes it later."""
    source, out = Path(video).expanduser(), Path(folder).expanduser()
    if not source.is_file():
        raise ShortsError(f"{source}: no such video")
    if aspect not in ASPECTS:
        raise ShortsError(f"the size is {', '.join(ASPECTS)}, not {aspect}")
    if count <= 0 or shortest <= 0 or longest < shortest:
        raise ShortsError("count is above 0, and the longest is no shorter than the shortest")
    shown = ffmpeg.probe(source)
    if shown is None or shown.medium != "video" or not shown.width:
        raise ShortsError(f"{source} holds no picture")
    out.mkdir(parents=True, exist_ok=True)
    if script is None:
        script = out / "script.conv"
        if not script.is_file() or again:
            from ..conv import written

            if progress:
                progress("writing the recording's script (once; it is kept as script.conv)")
            written.write(source, script, settings=settings, again=again)
    characters = _characters(script)
    heard, kept = _words(source, words)
    every = lines_of(script)
    # What was said off the record is found in the whole script: what flags it may be said before the stretch.
    secret = off_record(sentences(every, heard))
    # What the recording's notes say: stretches never to use, and how liked each is (`steer`).
    from . import steer as steering

    noted = steering.for_file(source, settings=settings)
    secret += noted.avoided()
    lines, heard = within(every, heard, start, end)
    left_out: list[dict[str, Any]] = []
    from . import editor as editing

    picks, how = editing.choose(lines, count, shortest=shortest, longest=longest, heard=heard, left_out=left_out,
                                by=editor, spans=spans, progress=progress, secret=secret, opening=opening,
                                screen=lambda shown: editing.screen_of(shown, source, settings=settings),
                                favour=noted.favour if noted else None)
    for note in how["notes"]:
        if progress:
            progress(note)
    if not picks:
        raise ShortsError(f"no stretch of whole sentences lasts {shortest:g} to {longest:g} s in {Path(script).name}"
                          + (" and holds nothing said off the record" if left_out else ""))
    checked_titles(picks, how["notes"], progress)
    marks, graded = graded_marks({source.name: (source, [((c["start"] + c["end"]) / 2) for c in picks[:4]])}
                                 if grade else {}, progress)
    if look is not None and not Path(look).expanduser().is_file():
        raise ShortsError(f"{look}: no such look file")
    shown_w, shown_h = _shown_size(source, shown)
    size = ASPECTS[aspect] or (shown_w // 2 * 2, shown_h // 2 * 2)
    finder = finder if finder is not None or aspect == "original" else _finder(settings)
    made = []
    for number, chosen in enumerate(picks, start=1):
        name = f"short-{number:02d}-" + (re.sub(r"[^a-z0-9]+", "-", chosen["title"].lower()).strip("-")[:40] or "clip")
        if progress:
            progress(f"{name}: {chosen['start']:.1f}-{chosen['end']:.1f} s, {', '.join(chosen['why'][:3])}")
        target = out / f"{name}.mp4"
        from . import edit

        note = f"picked for: {'; '.join(chosen['why'][:4])}"
        stitched = len(chosen.get("spans") or ()) > 1
        steer = noted.fresh()
        if steer:
            steer.kept_out(lines[0]["start"], lines[-1]["end"])
            steer.picked(steering.spans_of(chosen))
        steered = False
        planned = _shots(source, shown, chosen, aspect, finder, settings, speaker) \
            if finder is not None and not stitched else None
        if stitched:
            # Stitched from spans: made from its script, `[cut]` between them, framed shot by shot as it is made.
            framing = "middle" if aspect == "original" or finder is None else "face"
            written = edit.write(out / f"{name}.conv", video=source, chosen=chosen, characters=characters,
                                 aspect=aspect, size=size, loud=loud, captions=captions, framing=framing, note=note,
                                 font=font, marks=marks, look=look, notes=graded)
            steered = bool(steer.apply(written, picture=steering.sizes(source))) if steer else False
            if render:
                edit.render(written, target, finder=finder, captions=captions, settings=settings)
            crop = {"how": f"from its script, {len(chosen['spans'])} spans cut together", "grades": []}
        elif planned is not None:
            # Shot by shot: the script says each shot's framing, and the short is made from the script.
            if progress:
                progress(f"{name}: framed shot by shot: {shots.told(planned, chosen['start'])}")
            width, height = _shown_size(source, shown)
            written = edit.write(out / f"{name}.conv", video=source, chosen=chosen, characters=characters,
                                 aspect=aspect, size=size, loud=loud, captions=captions, framing="shots", note=note,
                                 font=font, shots=planned, picture=(width, height),
                                 window=edit._window(width, height, size), heard=_words_beside(source),
                                 marks=marks, look=look, notes=graded)
            steered = bool(steer.apply(written, picture=steering.sizes(source))) if steer else False
            if render:
                edit.render(written, target, finder=finder, captions=captions, settings=settings)
            crop = {"how": f"shot by shot ({shots.told(planned, chosen['start'])})", "grades": [],
                    "shots": [s.told() for s in planned]}
        else:
            crop = _crop(source, shown, chosen, aspect, finder, sheet=out / f"{name}.framings.png",
                         speaker=speaker, settings=settings)
            written = edit.write(out / f"{name}.conv", video=source, chosen=chosen, characters=characters,
                                 aspect=aspect, size=size, loud=loud, captions=captions, framing=crop["framing"],
                                 note=note, font=font, marks=marks, look=look, notes=graded)
            steered = bool(steer.apply(written, picture=steering.sizes(source))) if steer else False
            if not render:
                pass
            elif marks or look is not None or steered:
                # Graded, or in a look: made from its script, as the script says.
                edit.render(written, target, finder=finder, captions=captions, settings=settings)
            else:
                with scratch.folder("shorts", settings=settings) as work:
                    overlay = _captions(chosen, size, Path(work), font) if captions else None
                    _cut(source, target, chosen, crop, size, overlay, loud)
                _noted_cut(source, target, written, chosen, aspect, settings)
        still = out / f"{name}.jpg"
        if render:
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss",
                       f"{min(1.0, (chosen['end'] - chosen['start']) / 2):.3f}", "-i", target,
                       "-frames:v", "1", "-q:v", "3", still)
        made.append({"file": str(target) if render else None, "still": str(still) if render else None, "title": chosen["title"], "start": chosen["start"],
                     "end": chosen["end"], "seconds": chosen.get("seconds", round(chosen["end"] - chosen["start"], 2)),
                     "score": chosen["score"], "why": chosen["why"], "speakers": chosen["speakers"],
                     "framed": crop["how"], "framings": crop["grades"], "shots": crop.get("shots", []),
                     "script": str(written), **_spans_told(chosen),
                     "text": " ".join(line["text"] for line in chosen["lines"])})
    told = {"video": str(source), "script": str(script), "folder": str(out), "aspect": aspect, "size": list(size),
            "picked_by": how["picked_by"], "editor": {k: v for k, v in how.items() if k != "picked_by"},
            "edges": "sentences, by the words heard" + (f" ({kept})" if kept else "")
            if heard else "sentences, each line's time spread over its letters", "shorts": made,
            "off_record": _overlapping(secret, lines), "left_out": left_out}
    (out / "shorts.json").write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "index.md").write_text(_index(told), encoding="utf-8")
    return told


def _noted_cut(source: Path, target: Path, script: Path, chosen: dict[str, Any], aspect: str,
               settings: Settings | None) -> None:
    """The notes of a short cut in one piece, straight from its recording (`_cut`): the stretch it is of."""
    from . import noted

    try:
        trace = noted.Trace()
        stretch = (float(chosen["start"]), float(chosen["end"]))
        for role in ("picture", "sound"):
            trace.add(source, role, (0.0, stretch[1] - stretch[0]), stretch)
        noted.write(target, noted.origin(trace, script=script, recipe={"aspect": aspect}),
                    seconds=stretch[1] - stretch[0], settings=settings)
    except Exception:  # noqa: BLE001 - a short is made whether or not its notes can be written
        pass


def checked_titles(picks: Sequence[dict[str, Any]], notes: list[str],
                   progress: Callable[[str], None] | None = None) -> None:
    """Each short's title held to what is said in it (`titles.checked`): one that names a number, an amount or a name
    nobody says there is replaced by its opening words, and a note says so, in `notes` and in its script."""
    from . import titles

    for chosen in picks:
        said = " ".join(line["text"] for line in chosen["lines"])
        opening = (chosen.get("spans") or [chosen])[0]["lines"][0]["text"]
        chosen["title"], note = titles.checked(chosen.get("title"), said, lambda: _title(opening))
        if note:
            notes.append(note)
            chosen["told"] = [*chosen.get("told", []), note]
            if progress:
                progress(note)


def graded_marks(cameras: dict[str, tuple[Path, Sequence[float]]],
                 progress: Callable[[str], None] | None = None) -> tuple[list[str], list[str]]:
    """The `[grade]` marks for shorts seen through `cameras` (each by name: its file, and moments in it to look at),
    and a note for each saying why (`flat`)."""
    from . import flat

    if not cameras:
        return [], []
    if progress:
        progress(f"looking at {', '.join(cameras)} for footage shot flat (a log profile)")
    measured = {name: flat.measure(file, moments) for name, (file, moments) in cameras.items()}
    marks, notes = flat.grades(measured)
    return marks, [f"grade: {note}" for note in notes]


def within(lines: Sequence[dict[str, Any]], heard: Sequence[dict[str, Any]] | None, start: float | None = None,
           end: float | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]] | None]:
    """A script's lines, and the words heard, kept to those said from `start` to `end` (seconds; either may be
    None, for the recording's start or end)."""
    if start is None and end is None:
        return list(lines), (list(heard) if heard is not None else None)
    first, last = (start if start is not None else -math.inf) - 0.01, (end if end is not None else math.inf) + 0.01
    if last <= first:
        raise ShortsError("the end of the stretch to pick from comes after its start")
    kept = [line for line in lines if line["start"] >= first and line["end"] <= last]
    if not kept:
        raise ShortsError(f"nothing is said from {_clock(max(first, 0))} to {_clock(last)}" if end is not None
                          else f"nothing is said after {_clock(max(first, 0))}")
    return kept, ([w for w in heard if w["start"] >= first and w["end"] <= last] if heard is not None else None)


def _overlapping(secret: Sequence[dict[str, Any]], lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stretches said off the record that reach into the lines picked from."""
    if not lines:
        return []
    first, last = min(l["start"] for l in lines), max(l["end"] for l in lines)
    return [o for o in secret if o["start"] < last and first < o["end"]]


def _spans_told(chosen: dict[str, Any]) -> dict[str, Any]:
    """What shorts.json says of a short an editor chose: who chose it, and its spans in the order seen."""
    if not chosen.get("by"):
        return {}
    return {"by": chosen["by"], "spans": [{"start": s["start"], "end": s["end"], "sentences": [s["first"], s["last"]]}
                                         for s in chosen["spans"]], "edited": chosen.get("told", []),
            **({"opening": chosen["opening"]} if chosen.get("opening") else {})}


def _words(source: Path, words: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    """The recording's words, with when each was said, and the file they came from: given, from a words file, or
    from the one beside the recording; none with False, or when there is no file."""
    from .. import captions as said
    from .edit import words_file

    if words is False:
        return None, None
    if isinstance(words, (list, tuple)):
        return list(words), None
    held = Path(words).expanduser() if words is not None else words_file(source)
    if words is None and not held.is_file():
        return None, None
    try:
        return said.load_words(held), held.name
    except said.CaptionError as error:
        raise ShortsError(str(error)) from None


def _characters(script: str | Path) -> dict[str, Any]:
    """The characters a recording's script declares, as written there."""
    from ..conv import parse

    try:
        return parse(Path(script).expanduser().read_text(encoding="utf-8"), source=str(script), strict=False)["characters"]
    except Exception:
        return {}


def _finder(settings: Settings | None) -> Any:
    try:
        from .. import faces

        return faces.finder(settings=settings)
    except Exception:
        return None


def _shots(source: Path, shown: Any, chosen: dict[str, Any], aspect: str, finder: Any,
           settings: Settings | None, speaker: bool = True) -> list[shots.Shot] | None:
    """The stretch framed shot by shot (`shots`), when that is what it wants: when the recording cuts inside
    it, or its one shot has no face to frame on or one too small. None when one framing for the whole stretch
    does (a single shot of faces big enough: then the framings below are graded), or for the whole picture."""
    if aspect == "original":
        return None
    width, height = _shown_size(source, shown)
    from . import edit

    window = edit._window(width, height, ASPECTS[aspect])
    try:
        planned = shots.frame(source, chosen["start"], chosen["end"] - chosen["start"], picture=(width, height),
                              window=window, finder=finder, settings=settings, talker=speaker, glance=True)
    except Exception:   # noqa: BLE001 - framing shot by shot is a refinement: without it, the framings below
        return None
    if not planned or (len(planned) == 1 and planned[0].how == "face"):
        return None
    return planned


def _words_beside(source: Path) -> list[dict[str, Any]] | None:
    """The recording's words, from the words file beside it, when there is one: to split a line between them."""
    from . import edit
    from .. import captions as said

    try:
        kept = edit.words_file(source)
        return said.load_words(kept) if kept.is_file() else None
    except Exception:   # noqa: BLE001 - without them a line's time is spread over its letters
        return None


#: How often frames are pulled to find the faces in a stretch, in seconds.
LOOK_EVERY = 0.5
#: How far a face may drift from the middle of the frame, as a share of the frame's width, before it moves.
DEAD_ZONE = 0.15
#: What each move of the frame costs a framing's grade.
MOVE_COST = 0.04
FRAMINGS = ("middle", "face", "group", "fit")


def _looked(source: Path, chosen: dict[str, Any], finder: Any, work: Path) -> list[tuple[float, list[Any], Path]]:
    """The faces in frames pulled every LOOK_EVERY seconds of a stretch: (time from its start, faces, frame)."""
    span = chosen["end"] - chosen["start"]
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{chosen['start']:.3f}",
               "-t", f"{span:.3f}", "-i", source, "-vf", f"fps={1 / LOOK_EVERY:g},scale=640:-2", "-q:v", "4",
               work / "%04d.jpg")
    frames = sorted(work.glob("*.jpg"))
    try:
        found = finder.find(frames) if finder is not None and frames else [[] for _ in frames]
    except Exception:
        found = [[] for _ in frames]
    return [(k * LOOK_EVERY, faces, frame) for k, (faces, frame) in enumerate(zip(found, frames))]


#: How much two pulled frames may differ (mean of 0 to 255) before it is taken as a cut in the recording.
CUT = 28.0


def cuts(looked: Sequence[tuple[float, list[Any], Path]]) -> set[int]:
    """The frames looked at that come just after a cut in the recording: where a frame may move for free."""
    from PIL import Image, ImageChops, ImageStat

    found, before = set(), None
    for k, (_, _, frame) in enumerate(looked):
        small = Image.open(frame).convert("L").resize((64, 36))
        if before is not None and ImageStat.Stat(ImageChops.difference(small, before)).mean[0] > CUT:
            found.add(k)
        before = small
    return found


def _target(faces: Sequence[Any], how: str, share: float) -> float | None:
    """Where a framing wants the middle of its frame, as a share of the width, or None for nowhere."""
    if not faces:
        return None
    if how == "group":
        left, right = min(f.x for f in faces), max(f.x + f.w for f in faces)
        if right - left <= share * 0.9:
            return (left + right) / 2
    biggest = max(faces, key=lambda f: f.area)
    return biggest.x + biggest.w / 2


def _path(looked: Sequence[tuple[float, list[Any], Path]], how: str, share: float,
          cut_at: set[int] = frozenset(), settle: int = 2) -> list[float]:
    """A framing's middle at each frame looked at, as an operator holds a camera: it stays with whoever it is on,
    moves only when they have been out of the middle for two looks running, and changes who it is on only at a
    cut in the recording, or when they are gone, or when someone much bigger is there."""
    base = "group" if how.startswith("group") else how
    if how == "middle":
        return [0.5] * len(looked)
    first = next((_target(faces, base, share) for _, faces, _ in looked if faces), None)
    at = 0.5 if first is None else min(max(first, share / 2), 1 - share / 2)
    middles, away = [], 0
    for k, (_, faces, _) in enumerate(looked):
        if faces:
            middle = lambda f: f.x + f.w / 2  # noqa: E731
            here = min(faces, key=lambda f: abs(middle(f) - at))
            biggest = max(faces, key=lambda f: f.area)
            want = _target(faces, base, share) if k in cut_at or base == "group" else middle(here)
            if base != "group" and k not in cut_at and abs(middle(here) - at) > share / 2:
                want = middle(biggest)          # whoever it was on is gone
            elif base != "group" and biggest.area > 1.5 * here.area and k not in cut_at:
                want = middle(biggest)
            if abs(want - at) > DEAD_ZONE * share:
                away += 1
                if away >= settle or k in cut_at:
                    at, away = want, 0
            else:
                away = 0
        at = min(max(at, share / 2), 1 - share / 2)
        middles.append(at)
    return middles


def _inside(face: Any, left: float, share: float, top: float = 0.0, tall: float = 1.0) -> float:
    """How much of a face is inside a frame, from 0 to 1, across and down."""
    across = max(0.0, min(face.x + face.w, left + share) - max(face.x, left)) / face.w if face.w else 0.0
    down = max(0.0, min(face.y + face.h, top + tall) - max(face.y, top)) / face.h if face.h else 0.0
    return across * down


def _grade_frame(faces: Sequence[Any], left: float, share: float, top: float = 0.0, tall: float = 1.0) -> float:
    """How well a frame from `left` to `left + share` (and `top` to `top + tall`) holds the faces: whole faces
    count, cut ones count against."""
    if not faces:
        return 0.0
    grade = 0.0
    for face in faces:
        inside = _inside(face, left, share, top, tall)
        grade += 1.0 if inside >= 0.95 else (-0.7 if inside > 0.2 else 0.0)
    biggest = max(faces, key=lambda f: f.area)
    return grade / len(faces) + (0.5 if _inside(biggest, left, share, top, tall) >= 0.95 else 0.0)


#: What a frame fitted whole inside the frame, over a blur, is worth beside a well-framed face: a fallback.
FITTED = 0.35


def framings(looked: Sequence[tuple[float, list[Any], Path]], share: float, top: float = 0.0,
             tall: float = 1.0, settle: int = 2) -> list[dict[str, Any]]:
    """Each way of framing the stretch, graded on every frame looked at, best first. A move at a cut in the
    recording is free; any other costs MOVE_COST. A face out of the middle for `settle` looks running is
    moved to."""
    graded = []
    empty = [not faces for _, faces, _ in looked]
    cut_at = cuts(looked)
    for how in FRAMINGS:
        if how == "fit":
            frames = [FITTED if faces else 0.0 for _, faces, _ in looked]
            middles = [0.5] * len(looked)
            fitted = [True] * len(looked)
        else:
            middles = _path(looked, how, share, cut_at, settle)
            # Every framing shows the whole picture where no one has been for a second or more.
            fitted = [_empty_run(empty, k) for k in range(len(looked))]
            frames = [FITTED if fitted[k] and faces else (0.0 if fitted[k] else _grade_frame(faces, m - share / 2, share, top, tall))
                      for k, ((_, faces, _), m) in enumerate(zip(looked, middles))]
        moves = sum(1 for k, (a, b) in enumerate(zip(middles, middles[1:]), start=1)
                    if abs(a - b) > 1e-6 and k not in cut_at)
        grade = (sum(frames) / len(frames) if frames else 0.0) - MOVE_COST * moves
        graded.append({"framing": how, "grade": round(grade, 3), "moves": moves, "middles": middles,
                       "fitted": fitted, "with_face": round(sum(1 for f in frames if f > 0) / max(len(frames), 1), 2)})
    # Alike in grade, following a face is preferred: it is what the eye wants from a vertical frame.
    return sorted(graded, key=lambda g: (-g["grade"], FRAMINGS.index(g["framing"]) if g["framing"] != "face" else -1))


def _empty_run(empty: Sequence[bool], k: int, length: int = 2) -> bool:
    """Whether frame k is in a run of at least `length` frames with no face."""
    if not empty[k]:
        return False
    run_start = k
    while run_start > 0 and empty[run_start - 1]:
        run_start -= 1
    run_end = k
    while run_end + 1 < len(empty) and empty[run_end + 1]:
        run_end += 1
    return run_end - run_start + 1 >= length


def _crop(source: Path, shown: Any, chosen: dict[str, Any], aspect: str, finder: Any,
          sheet: Path | None = None, speaker: bool = False, settings: Settings | None = None) -> dict[str, Any]:
    """How a stretch is framed: each framing tried on frames pulled from it, graded, and the best taken."""
    width, height = _shown_size(source, shown)
    if aspect == "original":
        return {"w": width // 2 * 2, "h": height // 2 * 2, "y": 0, "segments": [(0.0, None, 0)], "fit": [],
                "how": "the whole picture", "grades": [], "framing": "middle"}
    want_w, want_h = ASPECTS[aspect]
    crop_h = height // 2 * 2
    crop_w = min(width, int(round(crop_h * want_w / want_h))) // 2 * 2
    if crop_w == width:
        crop_h = min(height, int(round(width * want_h / want_w))) // 2 * 2
    share, tall = crop_w / width, crop_h / height
    with scratch.folder("shorts-look", settings=settings) as work:
        looked = _looked(source, chosen, finder, Path(work))
        # When the frame is shorter than the picture (a tall picture made square, say), it sits on the faces'
        # height, with room above them, rather than in the middle.
        top = (1 - tall) / 2
        if tall < 0.999:
            heights = [max(faces, key=lambda f: f.area) for _, faces, _ in looked if faces]
            if heights:
                eyes = statistics.median(f.y + f.h * 0.4 for f in heights)
                top = min(max(eyes - tall * 0.38, 0.0), 1 - tall)
        graded = framings(looked, share, top, tall) if looked else []
        followed = (_speaker(source, chosen, aspect, finder, settings, looked, width, height, crop_w, top, tall)
                    if speaker and looked and (width, height) == (int(shown.width), int(shown.height)) else None)
        if followed is not None:
            graded = _with_speaker(graded, followed)
        best = graded[0] if graded else {"framing": "middle", "middles": [0.5], "fitted": [False], "grade": 0.0,
                                          "with_face": 0.0, "moves": 0}
        if sheet is not None and looked and graded:
            _sheet(looked, graded[:4], share, sheet, top, tall)
    segments, fit = [], []
    for k, (middle, fitted) in enumerate(zip(best["middles"], best["fitted"])):
        at = k * LOOK_EVERY
        x = int(round(min(max(middle * width - crop_w / 2, 0), width - crop_w))) // 2 * 2
        if not segments or segments[-1][2] != x:
            segments.append([at, None, x])
        if fitted:
            if fit and abs(fit[-1][1] - at) < 1e-6:
                fit[-1][1] = at + LOOK_EVERY
            else:
                fit.append([at, at + LOOK_EVERY])
    for a, b in zip(segments, segments[1:]):
        a[1] = b[0]
    how = (f"{best['framing']} (graded {best['grade']:.2f}, a face in {round(100 * best['with_face'])}% of "
           f"frames, {best['moves']} move{'s' if best['moves'] != 1 else ''})")
    told = {"w": crop_w, "h": crop_h, "y": int(round(top * height)) // 2 * 2 if tall < 0.999 else 0,
            "segments": [tuple(s) for s in segments], "fit": [tuple(f) for f in fit], "how": how,
            "framing": best["framing"],
            "grades": [{k: g[k] for k in ("framing", "grade", "with_face", "moves")} for g in graded]}
    if best["framing"] == "speaker":
        told.update(lefts=best["lefts"], fps=best["fps"], how=how + "; " + best["note"])
    return told


#: How much lower than the best other framing following the speaker may grade and still be taken: it frames
#: the person talking, which the face counts alone do not see.
SPEAKER_SLACK = 0.15


def _speaker(source: Path, chosen: dict[str, Any], aspect: str, finder: Any, settings: Settings | None,
             looked: Sequence[tuple[float, list[Any], Path]], width: int, height: int, crop_w: int,
             top: float, tall: float) -> dict[str, Any] | None:
    """Following whoever is talking, planned by `reframe` from the stretch's lines, graded like the others on
    the same frames; None when it cannot be planned here."""
    from .. import reframe

    if aspect not in reframe.ASPECTS:
        return None
    said = [{"start": line["start"], "end": line["end"], "speaker": line["who"]} for line in chosen["lines"]]
    try:
        planned = reframe.plan(source, aspect=aspect, start=chosen["start"], end=chosen["end"], follow="speaker",
                               words=said, finder=finder, settings=settings)
    except (reframe.ReframeError, OSError, ValueError):
        return None
    window_w, fps, lefts = planned["window"][0], planned["fps"], planned["lefts"]
    if not lefts:
        return None
    share = crop_w / width
    # The crop is centred where reframe's window is, kept inside the picture.
    xs = [int(round(min(max(x + window_w / 2 - crop_w / 2, 0), width - crop_w))) // 2 * 2 for x in lefts]
    middles = [(xs[min(len(xs) - 1, int(round(at * fps)))] + crop_w / 2) / width for at, _, _ in looked]
    # As with the other framings: the whole picture where no one has been for a second or more.
    empty = [not faces for _, faces, _ in looked]
    fitted = [_empty_run(empty, k) for k in range(len(looked))]
    frames = [FITTED if fitted[k] and faces else (0.0 if fitted[k] else _grade_frame(faces, m - share / 2, share, top, tall))
              for k, ((_, faces, _), m) in enumerate(zip(looked, middles))]
    # A pan eased over several looks is one move, and a move at a cut in the recording is free, as for the others.
    cut_at, moves, moving = cuts(looked), 0, False
    for k, (a, b) in enumerate(zip(middles, middles[1:]), start=1):
        changed = abs(a - b) > 1e-6
        if changed and not moving and k not in cut_at:
            moves += 1
        moving = changed
    grade = sum(frames) / len(frames) - MOVE_COST * moves
    return {"framing": "speaker", "grade": round(grade, 3), "moves": moves, "middles": middles, "fitted": fitted,
            "with_face": round(sum(1 for f in frames if f > 0) / max(len(frames), 1), 2),
            "lefts": xs, "fps": fps, "note": planned["note"]}


def _with_speaker(graded: list[dict[str, Any]], followed: dict[str, Any]) -> list[dict[str, Any]]:
    """The framings with following the speaker among them: first when it grades within SPEAKER_SLACK of the
    best, otherwise in its place by grade."""
    if not graded or followed["grade"] >= graded[0]["grade"] - SPEAKER_SLACK:
        return [followed, *graded]
    return sorted([*graded, followed], key=lambda g: -g["grade"])


def _shown_size(source: Path, shown: Any) -> tuple[int, int]:
    """The picture's size as it is shown: a phone's video stored sideways with a turn of 90 degrees is tall."""
    width, height = int(shown.width), int(shown.height)
    try:
        told = json.loads(ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-select_streams", "v:0",
                                     "-show_streams", source).stdout)
        stream = (told.get("streams") or [{}])[0]
        turn = stream.get("tags", {}).get("rotate")
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                turn = side["rotation"]
        if turn is not None and int(float(turn)) % 180 != 0:
            return height, width
    except Exception:
        pass
    return width, height


def _sheet(looked: Sequence[tuple[float, list[Any], Path]], graded: Sequence[dict[str, Any]], share: float,
           target: Path, top: float = 0.0, tall: float = 1.0) -> None:
    """A contact sheet: each framing, on the same few frames, with its grade."""
    from PIL import Image, ImageDraw

    picks = sorted({0, len(looked) // 3, 2 * len(looked) // 3, len(looked) - 1})
    first = Image.open(looked[0][2])
    fw, fh = first.size
    cw = int(fw * share)
    cell_w = max(cw, fh * 9 // 16)
    rows = []
    for g in graded:
        row = Image.new("RGB", (cell_w * len(picks), fh + 28), (20, 20, 24))
        for col, k in enumerate(picks):
            frame = Image.open(looked[k][2]).convert("RGB")
            if g["fitted"][k]:
                scale = cell_w / fw
                small = frame.resize((cell_w, int(fh * scale)))
                cell = frame.resize((cell_w, fh)).resize((cell_w // 8, fh // 8)).resize((cell_w, fh))
                cell.paste(small, (0, (fh - small.height) // 2))
            else:
                left = int(min(max(g["middles"][k] * fw - cw / 2, 0), fw - cw))
                upper = int(top * fh) if tall < 0.999 else 0
                lower = upper + int(tall * fh) if tall < 0.999 else fh
                cell = frame.crop((left, upper, left + cw, lower)).resize((cell_w, fh))
            row.paste(cell, (col * cell_w, 28))
        ImageDraw.Draw(row).text((6, 6), f"{g['framing']}: grade {g['grade']:.2f}, a face in "
                                        f"{round(100 * g['with_face'])}% of frames, {g['moves']} moves",
                                 fill=(240, 240, 240))
        rows.append(row)
    sheet = Image.new("RGB", (rows[0].width, sum(r.height for r in rows)), (0, 0, 0))
    y = 0
    for row in rows:
        sheet.paste(row, (0, y))
        y += row.height
    sheet.save(target)


def pieces(chosen: dict[str, Any], most: int = CAPTION_WORDS) -> list[tuple[float, float, str]]:
    """Each line of a stretch in pieces of a few words, each timed by its share of the line's letters, from 0."""
    out = []
    origin = chosen["start"]
    for line in chosen["lines"]:
        words = line["text"].split()
        if not words:
            continue
        groups = [words[i:i + most] for i in range(0, len(words), most)]
        letters = sum(len(w) + 1 for w in words)
        at = line["start"] - origin
        span = line["end"] - line["start"]
        for group in groups:
            share = sum(len(w) + 1 for w in group) / letters
            out.append((round(at, 3), round(at + span * share, 3), " ".join(group)))
            at += span * share
    return out


def _font(font: str | Path | None, size: int) -> Any:
    from PIL import ImageFont

    tried = [str(font)] if font else []
    tried += ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/System/Library/Fonts/Helvetica.ttc"]
    for path in tried:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _captions(chosen: dict[str, Any], size: tuple[int, int], work: Path, font: str | Path | None) -> Path:
    """The captions of a stretch as a list of pictures and how long each shows, for ffmpeg's concat."""
    return caption_track(pieces(chosen), chosen["end"] - chosen["start"], size, work, font)


def caption_track(timed: Sequence[tuple[Any, ...]], span: float, size: tuple[int, int], work: Path,
                  font: str | Path | None, *, px: int | None = None, colour: tuple[int, int, int] = (255, 255, 255),
                  highlight: tuple[int, int, int] | None = None, at: float | None = None, upper: bool = False,
                  under: Any = None, over: Sequence[tuple[float, float, Any]] = ()) -> Path:
    """Captions (start, end, words; seconds from 0) as pictures and how long each shows, for ffmpeg's concat.
    With `highlight`, the longest word of each is drawn in that colour; `at` is where their middle is, as a share
    of the height. `under` and `over` are as `overlay_track` takes them."""
    shown = caption_drawers(timed, size, font, px=px, colour=colour, highlight=highlight, at=at, upper=upper)
    return overlay_track(shown, span, size, work, under=under, over=over)


def caption_drawers(timed: Sequence[tuple[Any, ...]], size: tuple[int, int], font: str | Path | None, *,
                    px: int | None = None, colour: tuple[int, int, int] = (255, 255, 255),
                    highlight: tuple[int, int, int] | None = None, at: float | None = None,
                    upper: bool = False) -> list[tuple[float, float, Callable[[], Any]]]:
    """Captions (start, end, words) as `overlay_track` shows them: each with how it is drawn, when first needed."""
    from PIL import Image, ImageDraw

    width, height = size
    face = _font(font, int(px) if px else max(28, int(width * 0.078)))
    middle = at if at is not None else (0.68 if height > width else 0.80)

    def drawer(words: str, middle: float = middle) -> Callable[[], Any]:
        def drawn() -> Any:
            picture = Image.new("RGBA", size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(picture)
            text = _wrapped(draw, words, face, int(width * 0.86))
            box = draw.multiline_textbbox((0, 0), text, font=face, align="center", stroke_width=7)
            top = height * middle - (box[3] - box[1]) / 2
            bright = max(words.split(), key=len) if highlight else None
            step = (box[3] - box[1]) / max(len(text.splitlines()), 1)
            for row, line in enumerate(text.splitlines()):
                x = (width - draw.textlength(line, font=face)) / 2
                for word in line.split(" "):
                    draw.text((x, top + row * step), word, font=face,
                              fill=(*(highlight if word == bright else colour), 255),
                              stroke_width=7, stroke_fill=(0, 0, 0, 255))
                    x += draw.textlength(word + " ", font=face)
            return picture
        return drawn

    # A piece may say where its own middle is (a fourth value), as beside a picture shown whole.
    return [(start, end, drawer(words.upper() if upper else words, *where[:1])) for start, end, words, *where in timed]


def overlay_track(shown: Sequence[tuple[float, float, Callable[[], Any]]], span: float, size: tuple[int, int],
                  work: Path, *, under: Any = None, over: Sequence[tuple[float, float, Any]] = (),
                  shaded: Sequence[tuple[float, float]] | None = None) -> Path:
    """Pictures to lay over a video, as a list for ffmpeg's concat of each picture and how long it shows.

    `shown` (start, end, draw; seconds from 0) are shown one at a time: each from its own start, and one that is
    still showing when the next starts (lines spoken over each other) gives way to it there. `draw()` makes its
    picture, the size of the video, when it is first needed. `under` (a picture) is beneath them from 0 to `span`,
    or only through `shaded` (start, end) when that is given; `over` (start, end, picture) are on top of them while
    they last."""
    from PIL import Image

    placed, reached = [], 0.0
    shown = sorted(shown, key=lambda piece: piece[0])
    for number, (start, end, drawn) in enumerate(shown):
        following = shown[number + 1][0] if number + 1 < len(shown) else span
        start, end = max(start, 0.0, reached), min(end, span, max(following, start))
        if end <= start:
            continue
        placed.append((start, end, drawn))
        reached = end
    on_top = [(max(a, 0.0), min(b, span), p) for a, b, p in over if min(b, span) > max(a, 0.0)]
    beneath = None if shaded is None else [(max(a, 0.0), min(b, span)) for a, b in shaded if min(b, span) > max(a, 0.0)]
    times = sorted({0.0, span, *(t for a, b, _ in placed for t in (a, b)), *(t for a, b, _ in on_top for t in (a, b)),
                    *(t for a, b in beneath or () for t in (a, b))})
    made: dict[tuple[int | None, tuple[int, ...], bool], Path] = {}
    listed: list[list[Any]] = []
    for a, b in zip(times, times[1:]):
        if b - a <= 1e-6 or a >= span:
            continue
        middle = (a + b) / 2
        showing = next((n for n, (s, e, _) in enumerate(placed) if s <= middle < e), None)
        above = tuple(n for n, (s, e, _) in enumerate(on_top) if s <= middle < e)
        dark = under is not None and (beneath is None or any(s <= middle < e for s, e in beneath))
        key = (showing, above, dark)
        if key not in made:
            picture = under.copy() if dark else Image.new("RGBA", size, (0, 0, 0, 0))
            drawn = placed[showing][2]() if showing is not None else None
            if drawn is not None:
                picture = Image.alpha_composite(picture, drawn)
            for n in above:
                picture = Image.alpha_composite(picture, on_top[n][2])
            made[key] = work / ("blank.png" if key == (None, (), False) else f"c{len(made):04d}.png")
            picture.save(made[key])
        if listed and listed[-1][0] == made[key]:
            listed[-1][1] += b - a
        else:
            listed.append([made[key], b - a])
    if not listed:
        blank = work / "blank.png"
        (under.copy() if under is not None else Image.new("RGBA", size, (0, 0, 0, 0))).save(blank)
        listed.append([blank, max(span, 0.001)])
    plan = work / "captions.txt"
    text = "".join(f"file '{p}'\nduration {d:.3f}\n" for p, d in listed)
    plan.write_text(text + f"file '{listed[-1][0]}'\n", encoding="utf-8")   # concat holds the last only when listed twice
    return plan


def _wrapped(draw: Any, words: str, face: Any, room: int) -> str:
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=face) > room:
            lines.append(line)
            line = word
        else:
            line = trial
    return "\n".join([*lines, line])


def _cut(source: Path, target: Path, chosen: dict[str, Any], crop: dict[str, Any], size: tuple[int, int],
         overlay: Path | None, loud: float) -> None:
    span = chosen["end"] - chosen["start"]
    if crop.get("lefts"):
        # Following the speaker: the left edge frame by frame, sent to the crop as the frames go by.
        moves, before = [], None
        for frame, left in enumerate(crop["lefts"]):
            if left != before:
                moves.append(f"{frame / crop['fps']:.4f} crop@follow x {left};")
                before = left
        held = scratch.make("shorts-follow") / "moves.txt"
        held.write_text("\n".join(moves) + "\n", encoding="utf-8")
        from ..reframe import _escaped

        cropped = (f"sendcmd=f='{_escaped(held)}',crop@follow=w={crop['w']}:h={crop['h']}:x={crop['lefts'][0]}:"
                   f"y={crop['y']},scale={size[0]}:{size[1]},setsar=1")
    else:
        # Where the frame's left edge is, stretch by stretch, as one expression of the time.
        x = str(crop["segments"][-1][2])
        for start, _, left in reversed(crop["segments"][:-1]):
            x = f"if(lt(t\\,{crop['segments'][crop['segments'].index((start, _, left)) + 1][0]:.3f})\\,{left}\\,{x})"
        cropped = f"crop={crop['w']}:{crop['h']}:'{x}':{crop['y']},scale={size[0]}:{size[1]},setsar=1"
    graph = f"[0:v]split=2[a][b];[a]{cropped}[framed]"
    if crop["fit"]:
        # Where no one is there, the whole picture, fitted inside the frame over a blur of itself.
        when = "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in crop["fit"])
        graph += (f";[b]split=2[c][d];[c]scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase,"
                  f"crop={size[0]}:{size[1]},boxblur=24:2[blur];"
                  f"[d]scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease[whole];"
                  f"[blur][whole]overlay=(W-w)/2:(H-h)/2[fitted];[framed][fitted]overlay=0:0:enable='{when}'[pic]")
    else:
        graph += ";[b]nullsink;[framed]null[pic]"
    inputs = ["-ss", f"{chosen['start']:.3f}", "-t", f"{span:.3f}", "-i", source]
    if overlay is not None:
        inputs += ["-f", "concat", "-safe", "0", "-i", overlay]
        graph += ";[1:v]format=rgba[c1];[pic][c1]overlay=0:0:shortest=1[out]"
    else:
        graph += ";[pic]null[out]"
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                   "-map", "[out]", "-map", "0:a:0?", "-af", f"loudnorm=I={loud:g}:TP=-1.0:LRA=11",
                   "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{span:.3f}", "-movflags", "+faststart",
                   target)
    finally:
        if crop.get("lefts"):
            scratch.release(held.parent)


def _index(told: dict[str, Any]) -> str:
    out = [f"# Shorts from {Path(told['video']).name}", "",
           f"{len(told['shorts'])} shorts at {told['aspect']} ({told['size'][0]}x{told['size'][1]}), picked by "
           f"{told['picked_by']}.", ""]
    out += [f"- {note}" for note in (told.get("editor") or {}).get("notes", [])]
    if (told.get("editor") or {}).get("notes"):
        out.append("")
    minutes = _clock
    for number, short in enumerate(told["shorts"], start=1):
        spans = short.get("spans") or [short]
        out += [f"## {number}. {short['title']}", "",
                f"- **File:** `{Path(short['file'] or short['script']).name}` ({short['seconds']:.0f} s, from "
                + ", cut to ".join(f"{minutes(s['start'])} to {minutes(s['end'])}" for s in spans) + ")"
                + (f"; chosen by {short['by']}" if short.get("by") else ""),
                f"- **Why:** {'; '.join(short['why'])}",
                f"- **Speakers:** {', '.join(short['speakers'])}; framed {short['framed']}", "",
                f"> {short['text']}", ""]
    if told.get("left_out"):
        out += ["## Left out", "", "Stretches that would have been picked, and why they were not:", ""]
        out += [f"- {minutes(d['start'])} to {minutes(d['end'])}, \"{d['title']}\": {d['why']}" for d in told["left_out"]]
        out.append("")
    if told.get("off_record"):
        out += ["## Off the record", "", "Said as not for everyone; no short holds these (see `constructive_media.offrecord`):",
                ""]
        out += [f"- {minutes(o['start'])} to {minutes(o['end'])}: \"{o['said']}\", in \"{o['text']}\"" for o in told["off_record"]]
        out.append("")
    return "\n".join(out)
