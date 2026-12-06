"""The editor: a text model choosing each short's sentences, on this machine unless told otherwise.

    media shorts take:panel-01 out/ --count 3                  # edited by the text model, when one is set
    media shorts take:panel-01 out/ --no-model                 # picked by counting, as with no model set
    media shorts sentences take:panel-01 --from 180 --to 340   # the numbered sentences, for any other editor

Counting (`shorts.pick`) finds stretches of whole sentences that open on something; it cannot tell a hook from a
well-formed reply, put the line that makes a viewer stay first, or leave out the minute of small talk in the
middle of a good answer. An editor does that, and the text slot (`constructive_media.text`) is where one is
reached: a model run on this machine (Ollama, llama.cpp's server, vLLM) when the settings name one there, or a
hosted one only when they name that instead.

The model is given little to do, and can do little harm, as with a story (`edit.story`):

- **It chooses and orders numbered sentences, and nothing else.** A short is one to three spans, each a run of
  sentences named by its first and last number, in the order they are to be seen: the first may come from later
  in the recording than the rest. A number it was not shown is ignored, so it cannot make up a moment or move
  an edge; the edges stay on the words heard.
- **What is said off the record is never shown to it** (`shorts.off_record`), wherever it runs.
- **What it opens on is checked.** A short does not open on a reply or a carried-on thought (`hook`):
  such sentences are dropped from its start. One too long loses sentences from its end; one too short, or one
  that shares a moment with a short already chosen, is not used.
- **Its reasons are kept**: in each short's script as `#` notes with its name, and in shorts.json.
- **The opening is looked at again** (`opened`): a model seldom opens on a strong line said later, as an editor does.
  The model is asked which of the short's own sentences opens it best (OPENING, one small ask a short, OPENING_ASKS
  in a run); without one, the one counted best (`opening_score`) is moved there when it clearly beats the opening
  the short has. The short then cuts back to how the thought began, and is checked again (`made`).
- **What is on screen** at each sentence (a slide) is shown to it from one recording, when it can be read here
  (`screen_of`).
- **It is never needed.** When none is set, or it cannot be reached, or nothing it answers can be used, the
  picks are counted instead, and that is said in one line; a run never fails for want of a model.

Another editor (a program, an agent, a person) edits the same way without the engine calling it:
`media shorts sentences` prints what a model is shown, numbered and timed, and the short it writes is a `.conv`,
made by `media shorts render`.
"""

from __future__ import annotations

import json
import re
import time
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from typing import Any

from ..text import Spent

#: The most characters of numbered sentences sent in one ask: about 4000 tokens, which leaves room in a 16k
#: context for a model that thinks before it answers, and is no more than a small model reads well at once.
BUDGET = 16000
#: The fewest sentences in a piece that is halved when a model thinks too long over it.
FEWEST = 20
#: The most asks in one run; a recording longer than that many asks is read where counting rates it best.
MOST_ASKS = 6
#: The most spans a short is stitched from.
SPANS = 3
#: How many more shorts than wanted an editor is asked for, so that one that cannot be used has a stand-in.
EXTRA = 2
#: How much shorter than the shortest a short the model chose may be, as a share, before it is not used.
SHORT_BY = 0.8
#: The longest a title and a reason may be.
TITLE, WHY = 60, 160
#: How long an editor is given to answer one ask, in seconds: a local model reading a long listing is slow.
ASK_TIMEOUT = 900.0
#: The most small asks the opening pass makes in a run, one for each short chosen, apart from MOST_ASKS.
OPENING_ASKS = 3
#: How much more an opening must score (`opening_score`) than the one a short has before it is moved there by
#: counting, and the least it must score at all.
OPEN_BY, OPEN_AT_LEAST = 1.5, 1.5
#: The most sentences whose slide is read for an editor in one run when it is not kept already: one frame each,
#: about a second each on this machine's processor.
SCREEN_MOST = 40
#: The most letters of what is on screen an editor is shown beside a sentence.
SCREEN_LETTERS = 120
#: Why an ask came to nothing, in a few words, as `how["reasons"]` holds them and a run counts them (`run.not_made`).
TOO_LITTLE = "too little left to ask about"
NO_OPENING = "no sentence left to open on"
TOO_LONG = "every sentence left is too long"
SPENT = "the model spent its tokens thinking"
BLANK = "the model answered nothing"
CHOSE_NONE = "the model chose nothing"
UNREAD = "the model's answer could not be read"
REFUSED = "the model's picks could not be used"
UNREACHED = "the model could not be asked"

PROMPT = """You are a video editor cutting short vertical videos (TikTok, Reels, Shorts) from a recorded \
conversation. Below are the sentences you may use, numbered, each with when it was said, how long it runs and \
who said it.

Make {asked} shorts, the best first. Each short:
- runs {shortest:g} to {longest:g} seconds in all, about {aim:g} is best: add up the lengths of its sentences
- is one to three SPANS; a span is a run of consecutive sentences, given as its first and last number. Use more \
than one span to cut out what does not serve the short (small talk, a reply, a point made twice, a tangent): \
end the span before it and start the next after it
- OPENS ON A HOOK: a bold claim, a surprising number, or a question that makes a viewer stay. Never open on a \
reply ("Yeah.", "Exactly."), a filler ("So, um"), half a sentence, or a sentence that needs what came before. \
Sentences marked (no opening) can never open a short. The opening span may come from later in the recording \
than the spans after it: a strong line said later can come first, then cut back to how it began
- a question and its answer make a good short: open on the question or on the answer's strongest line
- makes sense to someone who saw nothing else, and ends on a whole thought that lands, not one that trails off
- is said cleanly: where the sentences show the ums and uhs, a span thick with them, or with words started over, \
plays badly; prefer the sentences said fluently
- does not use a sentence another short uses
Leave out greetings, thanks, housekeeping and anything that only makes sense in the room.
Answer ONLY with a JSON object:
{{"shorts": [{{"title": "a few words", "spans": [[first, last], [first, last]], "hook": "what it opens on, a few \
words", "why": "why it works, fifteen words at most", "strength": 1 to 10}}]}}

SENTENCES:
{listing}"""


#: Added to PROMPT when the model answered that there was no short where one fits: it is shown one that does.
ONE = """

There is at least one short here: sentences [{first}] to [{last}] run {seconds:g} seconds in all. Do not answer \
with none: give the best short you can, that one or a better one."""


OPENING = """You are a video editor. A short vertical video is cut from the numbered sentences below, played in \
this order: {order}. It now opens on [{current}]: "{opening}"

Which ONE of these sentences should open it, so that a viewer stays? The strongest opening is often said later in \
an answer: a bold claim ("you can't...", "nobody..."), a surprising number, a sharp question. The short then cuts \
back to how the thought began. Weak openings hedge ("I think", "probably"), set the scene, or need what came \
before. Sentences marked (no opening) cannot open it.{suggested}
Answer ONLY with a JSON object: {{"open": number, "why": "why, ten words at most"}}

SENTENCES:
{listing}"""


class EditorError(RuntimeError):
    """An editor could not be asked, or answered nothing that could be used."""


# ---------------------------------------------------------------------------------- what an editor is shown


def hook(found: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether a short may open on sentence `at`: one a stretch may open on (`shorts.opens`) that does not start
    by pointing back at what was just said ("So that's where...", "And then you..."), as "So what we do is..."
    does not."""
    from . import BACK, CARRIED, _bare_words, opens

    if not opens(found, at):
        return False
    words = _bare_words(found[at]["text"])
    return not (words and words[0] in CARRIED and any(w in BACK or w.startswith(("that'", "it'")) for w in words[1:3]))


def numbered(found: Sequence[dict[str, Any]], secret: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """The sentences an editor may use, numbered from 0 in time order: every one of `found` (`shorts.sentences`)
    but those said off the record (`secret`, `shorts.off_record`). Each is `{n, at, start, end, who, text,
    opens}`, `at` being its place in `found` and `opens` whether a short may open on it (`hook`)."""
    out = []
    for at, sentence in enumerate(found):
        if any(sentence["start"] < s["end"] and s["start"] < sentence["end"] for s in secret):
            continue
        out.append({"n": len(out), "at": at, "start": round(sentence["start"], 2), "end": round(sentence["end"], 2),
                    "who": sentence["who"], "text": " ".join(sentence["text"].split()), "opens": hook(found, at)})
    return out


def listed(shown: Sequence[dict[str, Any]], name: Callable[[str], str] = lambda who: who) -> str:
    """Numbered sentences as an editor reads them: `[12] 3:12.3 (4.5 s) HOST: What was said.`, with what is on
    screen (`screen`, a slide's words) where it changes: `(on screen: Every table has a policy)`."""
    from . import _clock

    out, before = [], ""
    for s in shown:
        screen = _short(s.get("screen") or "", SCREEN_LETTERS) if s.get("screen") else ""
        out.append(f"[{s['n']}] {_clock(s['start'])} ({s['end'] - s['start']:.1f} s) {name(s['who'])}: {s['text']}"
                   + ("" if s["opens"] else " (no opening)")
                   + (f" (on screen: {screen})" if screen and screen != before else ""))
        before = screen or before
    return "\n".join(out)


def asked(shown: Sequence[dict[str, Any]], count: int, shortest: float, longest: float,
          name: Callable[[str], str] = lambda who: who, one: tuple[int, int, float] | None = None) -> str:
    """What the model is asked: the numbered sentences, and the shorts wanted of them. With `one`, a run of them
    that is the right length (`fits`), it is told of it: for a model that answered there was none."""
    wanted = f"{count + EXTRA} or fewer" if count + EXTRA > 1 else "one"
    prompt = PROMPT.format(asked=wanted, shortest=shortest, longest=longest, aim=round((shortest + longest) / 2),
                           listing=listed(shown, name))
    return prompt + (ONE.format(first=one[0], last=one[1], seconds=one[2]) if one else "")


def _joined(before: dict[str, Any], end: float, after: dict[str, Any],
            holes: Sequence[tuple[float, float]]) -> bool:
    """Whether a sentence runs on from the one before it (whose run ends at `end`) in one span: nothing lies
    between them that is not shown, by their places (`at`) where they have them, and by `holes`, the stretches
    taken out of what is shown. A pause is no break: a span plays through it."""
    if "at" in before and "at" in after and after["at"] != before["at"] + 1:
        return False
    return not any(a < after["start"] and b > end for a, b in holes)


def fits(shown: Sequence[dict[str, Any]], shortest: float, longest: float,
         holes: Sequence[tuple[float, float]] = ()) -> tuple[int, int, float] | None:
    """A run of these numbered sentences that is a short's length, as its first and last number and its seconds:
    the first that opens on a sentence that may open one and runs on, with nothing between that is not shown
    (`holes`, and places left out), to about halfway between `shortest` and `longest`. Its end is the latest any
    of its sentences ends: lines spoken over each other end out of order. None when no run fits. An example for
    the model, not a pick."""
    for at, first in enumerate(shown):
        if not first["opens"]:
            continue
        last, ends = at, [first["end"]]
        while last + 1 < len(shown) and ends[-1] - first["start"] < (shortest + longest) / 2 \
                and _joined(shown[last], ends[-1], shown[last + 1], holes):
            last += 1
            ends.append(max(ends[-1], shown[last]["end"]))
        if last > at and ends[-1] - first["start"] > longest:
            last -= 1                                   # the sentence that took it past the longest is left off
            ends.pop()
        if shortest <= ends[-1] - first["start"] <= longest:
            return first["n"], shown[last]["n"], round(ends[-1] - first["start"])
    return None


def parts(shown: Sequence[dict[str, Any]], budget: int = BUDGET, overlap: float = 60.0) -> list[list[dict[str, Any]]]:
    """The numbered sentences in pieces of at most `budget` characters, as read, each starting `overlap` seconds
    before the last ended, so a short across the edge of one is whole in the next."""
    sizes = [len(listed([s])) + 1 for s in shown]
    out, first = [], 0
    while first < len(shown):
        last, used = first, 0
        while last < len(shown) and (used + sizes[last] <= budget or last == first):
            used += sizes[last]
            last += 1
        out.append(list(shown[first:last]))
        if last >= len(shown):
            break
        back = last
        while back - 1 > first + 1 and shown[last - 1]["end"] - shown[back - 1]["start"] < overlap:
            back -= 1
        first = max(back, first + 1)
    return out


def cuttable(shown: Sequence[dict[str, Any]], most: int = SPANS, holes: Sequence[tuple[float, float]] = ()) -> float:
    """The most seconds a short of these sentences could run: its `most` longest runs of them (a short is SPANS
    spans at most; one picked by counting is one), each from its first word to its last, the pauses inside it
    counted as a short counts them (`made`). A run ends where something not shown lies before the next sentence:
    one of `holes`, the stretches taken out (what was cut already), or a sentence left out, by their places."""
    runs: list[float] = []
    start = end = before = None
    for s in sorted(shown, key=lambda s: s["start"]):
        if before is not None and _joined(before, end, s, holes):
            end, before = max(end, s["end"]), s
            continue
        if before is not None:
            runs.append(end - start)
        start, end, before = s["start"], s["end"], s
    if before is not None:
        runs.append(end - start)
    return sum(sorted(runs, reverse=True)[:most])


def unaskable(shown: Sequence[dict[str, Any]], shortest: float, longest: float,
              holes: Sequence[tuple[float, float]] = ()) -> tuple[str, str]:
    """Why a model would find no short in these numbered sentences, so it is not asked about them, as a reason
    (TOO_LITTLE, NO_OPENING, TOO_LONG) and a line saying it; two empty strings when it may. A short it chooses is
    not used when it runs under SHORT_BY of `shortest`, opens on a sentence that may not open one, or runs past
    `longest` by a quarter (`made`): sentences whose longest runs add up to less (`cuttable`), that hold no opening,
    or open only on one longer than that, make none. `holes` are the stretches taken out of what is shown, which
    no span plays across. Counting opens on more than a model may (`shorts.opens`), so it may still find one."""
    least = shortest * SHORT_BY
    # A sentence that alone runs past what a short may is in none: what lies either side of it is not one run.
    seconds = cuttable([s for s in shown if s["end"] - s["start"] <= longest * 1.25], holes=holes)
    openers = [s for s in shown if s["opens"]]
    if cuttable(shown, holes=holes) >= least and openers and all(s["end"] - s["start"] > longest * 1.25 for s in openers):
        return TOO_LONG, f"each sentence to open on runs over {longest * 1.25:.0f} s"
    if seconds < least:
        return TOO_LITTLE, (f"{seconds:.1f} s to cut from in {len(shown)} sentence{'s' if len(shown) != 1 else ''}, "
                            f"under the {least:.1f} s the shortest short runs")
    if not openers:
        return NO_OPENING, f"none of its {len(shown)} sentences is one to open on"
    return "", ""


# ---------------------------------------------------------------------------------- what an editor answers


def _line(value: Any, most: int) -> str | None:
    return (" ".join(value.split())[:most].rstrip() or None) if isinstance(value, str) else None


def _number(value: Any) -> int | None:
    try:
        return int(str(value).strip().strip("[]#"))
    except (TypeError, ValueError):
        return None


def _span(value: Any) -> tuple[int, int] | None:
    """A span as an editor writes it: `[3, 7]`, `{"from": 3, "to": 7}`, `"3-7"` or a single number."""
    if isinstance(value, dict):
        first = next((value[k] for k in ("from", "first") if k in value), None)
        value = [first, next((value[k] for k in ("to", "last") if k in value), first)]
    if isinstance(value, str) and re.fullmatch(r"\s*\d+\s*[-–]\s*\d+\s*", value):
        value = re.split(r"[-–]", value)
    if isinstance(value, (list, tuple)) and len(value) in (1, 2):
        first, last = _number(value[0]), _number(value[-1])
    else:
        first = last = _number(value)
    if first is None or last is None:
        return None
    return (first, last) if first <= last else (last, first)


def proposals(reply: str | None) -> list[dict[str, Any]]:
    """An editor's answer as the shorts it proposes, best first: `{title, spans, hook, why, strength}`, spans as
    (first, last) numbers. What cannot be read is left out, not guessed at."""
    from .. import text

    out = []
    for proposed in _shorts(reply):
        spans = [s for s in map(_span, _spans_written(proposed)[:SPANS]) if s is not None]
        if not spans:
            continue
        strength = text.share((_number(proposed.get("strength")) or 0) / 10)
        out.append({"title": _line(proposed.get("title"), TITLE), "spans": spans,
                    "hook": _line(proposed.get("hook"), WHY), "why": _line(proposed.get("why"), WHY),
                    "strength": round(10 * (strength or 0.0), 1)})
    return out


#: What a model calls its list of shorts when it does not call it `shorts`, and a short's spans when not `spans`.
_LISTS = ("shorts", "short", "clips", "videos", "results", "picks")
_SPANS = ("spans", "span", "ranges", "segments", "sentences")


def _spans_written(proposed: dict[str, Any]) -> list[Any]:
    """A proposed short's spans as a list of them, however it wrote them: a list of spans; one span alone, as a
    pair of numbers (`[3, 7]`), as `"3-7"` or as `{"from": 3, "to": 7}`; `first` and `last` on the short; or its
    sentences one by one (`[3, 4, 5, 9, 10]` is 3 to 5, then 9 to 10)."""
    named = next((k for k in _SPANS if k in proposed), None)
    said = proposed[named] if named else None
    if said is None and ("first" in proposed or "from" in proposed):
        said = proposed
    if isinstance(said, (dict, str, int)) and not isinstance(said, bool):
        return [said]
    if not isinstance(said, list):
        return []
    if said and all(isinstance(n, int) and not isinstance(n, bool) for n in said):
        # Two bare numbers are one span's first and last, not two spans of a sentence each; under `sentences`
        # they are two sentences.
        if len(said) == 2 and said[0] < said[1] and named != "sentences":
            return [said]
        # More of them are the sentences themselves: each run of numbers that follow one another is a span.
        runs: list[list[int]] = []
        for n in said:
            if runs and n == runs[-1][1] + 1:
                runs[-1][1] = n
            else:
                runs.append([n, n])
        return runs
    return said


def _shorts(reply: str | None) -> list[dict[str, Any]]:
    """The shorts a reply proposes, as it wrote each, wherever it put them: under `shorts` (`_answer`) or another
    such name, as a list on its own, as one short on its own, or, in an answer cut off before its end, each short
    that was written whole."""
    found = _answer(reply)
    listed_ = next((found[k] for k in _LISTS if isinstance(found.get(k), (list, dict))), None)
    if isinstance(listed_, dict):
        listed_ = [listed_]
    if listed_ is None:
        # No object that holds them: every object in the reply that reads as a short, one inside another not
        # counted twice (one short or a list written bare, or an answer that ends before its closing brackets).
        reply = reply or ""
        decoder = json.JSONDecoder()
        listed_, at = [], reply.find("{")
        while at >= 0:
            try:
                one, used = decoder.raw_decode(reply[at:])
            except ValueError:
                one, used = None, 1
            if isinstance(one, dict) and (any(k in one for k in _SPANS) or "first" in one or "from" in one):
                listed_.append(one)
                at = reply.find("{", at + used)
            else:
                at = reply.find("{", at + 1)
    return [proposed for proposed in listed_ if isinstance(proposed, dict)]


def unusable(reply: str | None) -> tuple[str, str]:
    """Why a reply proposes no short that can be read (`proposals` found none), as a reason (BLANK, CHOSE_NONE,
    UNREAD) and a few words saying it. Nothing of what the model wrote is repeated but the names it used."""
    from .. import text

    if not (reply or "").strip():
        return BLANK, "an empty answer"
    if text.read(reply) is None:
        return UNREAD, ("no JSON object in its answer" if "{" not in (reply or "")
                        else "its JSON could not be read, or was cut off")
    found = _answer(reply)
    if not found:
        return CHOSE_NONE, "an empty JSON object"
    listed_ = next((found[k] for k in _LISTS if k in found), None)
    if isinstance(listed_, list) and not listed_:
        return CHOSE_NONE, "it chose no short"
    if listed_ is None and not any(k in found for k in _SPANS):
        return UNREAD, ("a JSON object with no shorts in it (it holds "
                        f"{', '.join(_short(str(k), 24) for k in list(found)[:4]) or 'nothing'})")
    return UNREAD, "its shorts name no spans that can be read"


def _answer(reply: str | None) -> dict[str, Any]:
    """The last JSON object in a reply that holds `shorts`: a model that thinks aloud before it answers may write
    other objects first. Else the first object, as `text.read` reads one."""
    from .. import text

    reply = reply or ""
    decoder = json.JSONDecoder()
    at, last = reply.find("{"), None
    while at >= 0:
        try:
            found, used = decoder.raw_decode(reply[at:])
        except ValueError:
            found, used = None, 1
        if isinstance(found, dict) and isinstance(found.get("shorts"), list):
            last = found
            at = reply.find("{", at + used)
            continue
        at = reply.find("{", at + 1)
    return last if last is not None else (text.read(reply) or {})


def spans_said(said: str) -> list[dict[str, Any]]:
    """Shorts written by number, as `--spans` takes them: `12-15,3-4; 40-48` is two shorts, the first opening on
    sentences 12 to 15 and cut to 3 to 4."""
    out = []
    for short in said.split(";"):
        spans = [s for s in map(_span, [p for p in short.split(",") if p.strip()]) if s is not None]
        if spans:
            out.append({"title": None, "spans": spans, "hook": None, "why": None, "strength": 0.0})
    return out


# ---------------------------------------------------------------------------------- a proposal made a short


def made(proposal: dict[str, Any], shown: Sequence[dict[str, Any]], found: Sequence[dict[str, Any]],
         lines: Sequence[dict[str, Any]], *, shortest: float, longest: float, heard: Any = None,
         taken: Sequence[tuple[float, float]] = (), by: str = "") -> tuple[dict[str, Any] | None, str]:
    """A proposed short as a pick (`shorts.pick`'s, with its `spans`), or None, and what was done to it or why it
    was not used. Only sentences that were shown are used; a span is split where something not shown lies inside
    it; the short opens on a sentence that may open one; it is cut from its end to `longest`; it is not used
    when shorter than SHORT_BY of `shortest` or when it shares a moment with `taken`."""
    from . import _pieces, _room, _title

    scope = proposal.get("scope")
    by_n = {s["n"]: s for s in shown if scope is None or s["n"] in scope}
    numbers = sorted(by_n)
    runs: list[list[int]] = []          # each span, as places in `found`
    seen: set[int] = set()
    told: list[str] = []
    for first, last in proposal["spans"]:
        here = [by_n[n]["at"] for n in numbers[bisect_left(numbers, first):bisect_right(numbers, last)]]
        if not here:
            told.append(f"span {first}-{last} was not shown")
            continue
        run: list[int] = []
        for at in here:
            if at in seen:
                continue
            if run and at != run[-1] + 1:       # something not shown lies between: cut there
                runs.append(run)
                run = []
            run.append(at)
            seen.add(at)
        if run:
            runs.append(run)
    # A span that starts where the one before it ends is the same span: no cut between them.
    joined: list[list[int]] = []
    for run in runs:
        if joined and run[0] == joined[-1][-1] + 1:
            joined[-1] = joined[-1] + run
        else:
            joined.append(run)
    runs = joined
    while runs and not hook(found, runs[0][0]):
        told.append(f"dropped its opening \"{_short(found[runs[0][0]]['text'])}\": not a sentence to open on")
        runs[0] = runs[0][1:]
        if not runs[0]:
            runs = runs[1:]
    if not runs:
        return None, "; ".join(told) or "no sentence that was shown"

    def edges(run: list[int]) -> tuple[float, float]:
        start, end = found[run[0]]["start"], max(found[k]["end"] for k in run)
        return _room(found, run[0], run[-1], start, end) if heard else (start, end)

    def length() -> float:
        return sum(b - a for a, b in map(edges, runs))

    cut = 0
    while length() > longest and (len(runs) > 1 or len(runs[0]) > 1):
        runs[-1] = runs[-1][:-1]
        if not runs[-1]:
            runs = runs[:-1]
        cut += 1
    if cut:
        told.append(f"cut {cut} sentence{'s' if cut != 1 else ''} from its end to run under {longest:g} s")
    # One too short runs on, a whole sentence at a time, through what was shown and no other short holds.
    shown_at = {sentence["at"] for sentence in shown}
    held = {at for run in runs for at in run}
    added = 0
    while length() < shortest:
        after = runs[-1][-1] + 1
        if after not in shown_at or after in held or any(found[after]["start"] < b and a < found[after]["end"]
                                                         for a, b in taken):
            break
        runs[-1].append(after)
        held.add(after)
        added += 1
        if length() > longest:
            runs[-1].pop()
            added -= 1
            break
    if added:
        told.append(f"ran on {added} sentence{'s' if added != 1 else ''} to reach {shortest:g} s")
    # It does not end on a question left hanging: on to its answer while there is room, else without it.
    if _asks(found[runs[-1][-1]]["text"]):
        after = runs[-1][-1] + 1
        if after in shown_at and after not in held and not any(found[after]["start"] < b and a < found[after]["end"]
                                                                 for a, b in taken):
            runs[-1].append(after)
            if length() <= longest and not _asks(found[after]["text"]):
                told.append("ran on to the answer of the question it ended on")
            else:
                runs[-1].pop()
        if _asks(found[runs[-1][-1]]["text"]) and (len(runs[-1]) > 1 or len(runs) > 1):
            kept = [list(run) for run in runs]
            dropped = runs[-1].pop()
            runs = [run for run in runs if run]
            if length() >= shortest * SHORT_BY:
                told.append(f"left out the question it ended on, \"{_short(found[dropped]['text'])}\"")
            else:
                runs = kept
    seconds = length()
    if seconds > longest * 1.25:
        return None, f"one sentence of it runs {seconds:.0f} s"
    if seconds < shortest * SHORT_BY:
        return None, f"it runs {seconds:.0f} s, under {shortest:g} s"
    spans: list[dict[str, Any]] = []
    for run in runs:
        start, end = edges(run)
        # Two spans of sentences side by side in the recording, played apart, share only the room kept around
        # their words (`shorts._room`): each keeps its own side of it.
        for s in spans:
            if s["first"] == next(x["n"] for x in shown if x["at"] == run[-1]) + 1 and s["start"] < end <= s["start"] + 0.5:
                end = s["start"]
            if s["last"] == next(x["n"] for x in shown if x["at"] == run[0]) - 1 and s["end"] - 0.5 <= start < s["end"]:
                start = s["end"]
        if any(start < s["end"] and s["start"] < end for s in spans):
            # Two of its own spans would play the same moment twice: the later one is left out.
            told.append(f"left out {_clock(start)}-{_clock(end)}: it plays again what an earlier span plays")
            continue
        if any(start < b and a < end for a, b in taken):
            return None, f"it shares {_clock(start)}-{_clock(end)} with a short already chosen"
        # Everything said inside the span, someone speaking over it too, not only its own sentences.
        inside = [k for k in range(max(0, run[0] - 20), min(len(found), run[-1] + 21))
                  if (k < run[0] or k > run[-1]) and found[k]["start"] >= start - 1e-6 and found[k]["end"] <= end + 1e-6
                  and k in shown_at]
        spans.append({"start": round(start, 3), "end": round(end, 3),
                      "lines": _pieces(found, run[0], run[-1], lines, inside),
                      "first": next(s["n"] for s in shown if s["at"] == run[0]),
                      "last": next(s["n"] for s in shown if s["at"] == run[-1])})
    seconds = sum(s["end"] - s["start"] for s in spans)
    if seconds < shortest * SHORT_BY:
        return None, f"it runs {seconds:.0f} s, under {shortest:g} s"
    opening = found[runs[0][0]]["text"]
    why = [w for w in (f"edited by {by}" if by else "", proposal.get("why") or "",
                       f"opens on \"{_short(opening, 72)}\"",
                       f"{len(spans)} spans" if len(spans) > 1 else "") if w]
    pieces = [piece for span in spans for piece in span["lines"]]
    return {"start": min(s["start"] for s in spans), "end": max(s["end"] for s in spans),
            "seconds": round(seconds, 2), "score": proposal.get("strength", 0.0), "why": why,
            "speakers": sorted({p["who"] for p in pieces}), "lines": pieces, "spans": spans,
            "title": proposal.get("title") or _title(opening), "by": by, "told": told}, "; ".join(told)


def _asks(text: str) -> bool:
    return text.rstrip().rstrip("\"'”’)").endswith("?")


def _short(text: str, most: int = 48) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."


def _clock(seconds: float) -> str:
    from . import _clock as clock

    return clock(seconds)


# ---------------------------------------------------------------------------------- the opening

#: Words that make a claim a viewer stays for, as whole words or phrases.
CLAIMS = re.compile(r"\b(can't|cannot|can not|won't|never|nobody|no one|the only|the problem|the reason|the secret|"
                    r"the truth|the trick|the mistake|most people|every single|unless|what if|imagine|here's|"
                    r"the first|the biggest|the hardest|the worst|the best)\b")
#: Words that soften a claim, so it opens less well.
HEDGES = ("i think", "i guess", "i mean", "i feel like", "kind of", "sort of", "you know", "probably", "maybe")
#: Words for a number.
NUMBERS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twenty", "fifty",
           "hundred", "hundreds", "thousand", "thousands", "million", "millions", "billion", "billions", "percent",
           "half", "twice", "double", "triple", "figures", "dozen"}
#: A question that only asks to be agreed with ("…, right?"), which is a statement.
TAGGED = re.compile(r",\s*(right|you know|no|yeah|isn't it|aren't they|don't you think)\?\s*$", re.IGNORECASE)


def opening_score(text: str, opens: bool = True) -> tuple[float, list[str]]:
    """How well a sentence opens a short, by what can be counted in it, and why: a claim ("you can't", "never",
    "the only"), a number, words that carry one (`shorts.STRONG`) and a real question count for it; a sentence that
    hedges ("I think"), carries on from before ("And so…"), or is very short or very long counts against it. A
    sentence a short may not open on (`hook`) scores nothing."""
    from . import CARRIED, STRONG, _bare_words

    if not opens:
        return -9.0, ["not a sentence to open on"]
    low = " ".join(text.lower().replace("’", "'").split())
    words = _bare_words(text)
    said, why = 0.0, []
    claims = sorted(set(CLAIMS.findall(low)))
    if claims:
        said += 1.5 + 0.5 * (len(claims) > 1)
        why.append("claims: " + ", ".join(claims[:3]))
    if any(any(c.isdigit() for c in w) for w in words) or any(w in NUMBERS for w in words):
        said += 1.0
        why.append("a number")
    strong = sorted({w for w in words if w in STRONG})
    if strong:
        said += 0.5 * min(len(strong), 2)
        why.append("strong words: " + ", ".join(strong[:3]))
    if low.rstrip().endswith("?") and not TAGGED.search(low) and len(words) >= 5:
        said += 1.0
        why.append("a question")
    hedges = [h for h in HEDGES if re.search(rf"\b{re.escape(h)}\b", low)]
    if hedges:
        said -= 0.5 * min(len(hedges), 2)
        why.append("hedges: " + ", ".join(hedges[:2]))
    if words and words[0] in CARRIED:
        said -= 0.5
        why.append(f"starts \"{words[0]}\"")
    if len(words) < 6:
        said -= 1.0
        why.append("very short")
    elif len(words) > 45:
        said -= 0.5
        why.append("long")
    return round(said, 2), why


def _runs_of(short: dict[str, Any], shown: Sequence[dict[str, Any]]) -> list[tuple[int, int]]:
    """A short's spans as runs of numbered sentences, in the order seen: its own (an editor's), or else the
    sentences inside its stretch (a counted pick)."""
    if short.get("spans") and all("first" in s for s in short["spans"]):
        return [(s["first"], s["last"]) for s in short["spans"]]
    inside = [s["n"] for s in shown if s["start"] >= short["start"] - 0.05 and s["end"] <= short["end"] + 0.05]
    return [(inside[0], inside[-1])] if inside else []


def opened(short: dict[str, Any], shown: Sequence[dict[str, Any]], found: Sequence[dict[str, Any]],
           lines: Sequence[dict[str, Any]], *, shortest: float, longest: float, heard: Any = None,
           taken: Sequence[tuple[float, float]] = (), by: Any = None, name: Callable[[str], str] = lambda who: who
           ) -> tuple[dict[str, Any], str, bool]:
    """A short with its strongest opening moved to the front, then cut back to how the thought began, as an editor
    cuts one; what was done, in a line; and whether a model was asked. The opening is one of the short's own
    sentences that a short may open on (`hook`). With `by`, a text model, it is asked which (`OPENING`: the short's
    sentences, numbered, and the opening it has); its answer is used only when it names one of them. Without one,
    or when it answers nothing usable, the one counted best (`opening_score`) is moved there when it scores OPEN_BY
    more than the opening it has, and OPEN_AT_LEAST. The short is made again from its new spans (`made`), so every
    check holds; when that fails, or it would take more than SPANS spans, the short is kept as it was."""
    runs = _runs_of(short, shown)
    by_n = {s["n"]: s for s in shown}
    members = [n for a, b in runs for n in range(a, b + 1) if n in by_n]
    if len(members) < 2:
        return short, "", False
    current = members[0]
    # Not the short's last sentence, nor a question whose answer does not follow it in the short: an opening is
    # followed by what it opens.
    candidates = [n for n, after in zip(members[1:], members[2:]) if by_n[n]["opens"]
                  and (not _question(by_n[n]["text"]) or after == n + 1)]
    if not candidates:
        return short, "", False
    model = str(getattr(by, "model", "") or getattr(by, "name", "a model")) if by is not None else ""
    choice, why, asked, chooser = None, "", False, "counting"
    scored = {n: opening_score(by_n[n]["text"], by_n[n]["opens"]) for n in members}
    # Counting moves a claim, never a question: a question moved first plays apart from its answer.
    best = max(candidates, key=lambda n: scored[n][0] - 9.0 * _question(by_n[n]["text"]))
    mine = scored[current][0] if by_n[current]["opens"] else -9.0
    if by is not None:
        asked = True
        listing = listed([by_n[n] for n in sorted(members)], name)
        order = ", then ".join(f"[{a}]" if a == b else f"[{a}]-[{b}]" for a, b in runs)
        # Counting's choice, as a clue the model may take or leave.
        suggested = (f"\nCounting the words suggests [{best}] ({'; '.join(scored[best][1])})."
                     if scored[best][0] >= max(OPEN_AT_LEAST, mine + OPEN_BY) and not _question(by_n[best]["text"]) else "")
        prompt = OPENING.format(order=order, current=current, opening=by_n[current]["text"], listing=listing,
                                suggested=suggested)
        try:
            reply = by.write(prompt, limit=400, as_json=True)
            answer = _answer_open(reply)
        except Exception as error:   # noqa: BLE001 - a model that cannot be asked leaves the opening to counting
            answer, why = None, f"{model} could not be asked ({_first(error)})"
        if answer is not None:
            number, reason = answer
            if number == current:
                return short, f"{model} kept its opening" + (f": {reason}" if reason else ""), True
            if number in candidates:
                choice, why = number, f"{model} chose it" + (f": {reason}" if reason else "")
                chooser = "model"
            else:
                why = f"{model} named [{number}], not one of its sentences to open on"
        elif not why:
            why = f"{model} answered nothing usable"
    if choice is None:
        if scored[best][0] < max(OPEN_AT_LEAST, mine + OPEN_BY) or _question(by_n[best]["text"]):
            return short, why, asked
        choice = best
        why = (f"{why}; counted instead: " if why else "counted: ") + "; ".join(scored[best][1]) \
            + f" ({scored[best][0]:g} against {mine:g})"
    # Just after the opening it has: that opening is left out, not cut back to; else the short cuts back to it.
    following = choice == members[1] and runs[0][0] < choice
    spans = [(choice, runs[0][1]), *runs[1:]] if following else [(choice, choice), *runs]
    proposal = {"title": short.get("title"), "spans": spans, "why": None, "strength": short.get("score", 0.0)}
    again, told = made(proposal, shown, found, lines, shortest=shortest, longest=longest, heard=heard, taken=taken,
                       by=short.get("by", ""))
    moved_to = by_n[choice]["at"]
    if again is None or len(again["spans"]) > SPANS or again["spans"][0]["first"] != choice:
        return short, f"not opened on [{choice}] ({told or 'it would take more than ' + str(SPANS) + ' spans'})", asked
    said = _short(found[moved_to]["text"], 72)
    note = (f"opens on [{choice}] \"{said}\", leaving out [{current}] before it ({why})" if following else
            f"opens on [{choice}] \"{said}\", then cuts back ({why})")
    out = {**short, "start": again["start"], "end": again["end"], "seconds": again["seconds"], "lines": again["lines"],
           "spans": again["spans"], "speakers": again["speakers"],
           "why": [w for w in short.get("why", []) if not w.startswith("opens on ")] + [f"opens on \"{_short(said, 72)}\""],
           "told": [*short.get("told", []), *([told] if told else []), note],
           "opening": {"sentence": choice, "from": current, "by": chooser, "why": why}}
    if not short.get("by"):
        out["by"] = "counting"
    from . import _title

    if short.get("title") == _title(by_n[current]["text"]):
        out["title"] = _title(found[moved_to]["text"])          # a title that was its old opening's words
    return out, note, asked


def _question(text: str) -> bool:
    """Whether a sentence asks something, not only to be agreed with ("…, right?")."""
    return _asks(text) and not TAGGED.search(" ".join(text.split()))


def _answer_open(reply: str | None) -> tuple[int, str | None] | None:
    """The sentence a model says should open a short, and why; None when it says none that can be read."""
    from .. import text

    found = text.read(reply or "") or {}
    if not isinstance(found, dict):
        return None
    number = _number(found.get("open", found.get("opening")))
    return (number, _line(found.get("why"), WHY)) if number is not None else None


def screen_of(shown: Sequence[dict[str, Any]], video: Any, *, reader: Any = None, settings: Any = None,
              most: int = SCREEN_MOST) -> str:
    """What is on screen at each sentence, read from one frame in its middle (`reading.frames`), as each
    sentence's `screen`, so an editor knows what the slide behind a line says; and a line saying why it was not, or
    not all of it. Nothing is fetched: a reader whose model is not here reads nothing. Up to `most` sentences are
    read; past that, only what was read before and kept (`media shorts sentences --screen` reads them all)."""
    from ..reading import frames

    try:
        if reader is None:
            from ..reading import reader as chosen

            reader = chosen(settings=settings)
        ready = getattr(reader, "ready", None)
        if ready is not None and not ready():
            return "slides not shown to the editor: the reader's model is not here yet (`media read` any picture once)"
        moments = [(s["start"] + s["end"]) / 2 for s in shown]
        kept = len(shown) > most
        got = frames.on_screen(video, moments, reader=reader, settings=settings, kept_only=kept)
    except Exception as error:   # noqa: BLE001 - what is on screen is extra, never a reason to fail
        return f"slides not shown to the editor ({_first(error)[:160]})"
    read = 0
    for sentence, one in zip(shown, got):
        if one is not None and " ".join(one.text.split()):
            sentence["screen"] = " ".join(one.text.split())
            read += 1
    if kept:
        return (f"slides: {read} of {len(shown)} sentences' read before and kept, shown to the editor; "
                f"more than {most} are not read in a run (`media shorts sentences --screen` reads them all)")
    return f"slides: read at {len(shown)} sentences, words on screen at {read}" if read else ""


# ---------------------------------------------------------------------------------- choosing


def choose(lines: Sequence[dict[str, Any]], count: int, *, shortest: float, longest: float, heard: Any = None,
           left_out: list[dict[str, Any]] | None = None, by: Any = None, spans: str | None = None,
           name: Callable[[str], str] = lambda who: who, budget: int = BUDGET,
           progress: Callable[[str], None] | None = None, secret: Sequence[dict[str, Any]] | None = None,
           opening: bool = True, screen: Callable[[list[dict[str, Any]]], str] | None = None,
           holes: Sequence[tuple[float, float]] = (), favour: Callable[..., tuple[float, list[str]]] | None = None
           ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The `count` shorts of a script's lines, and how they were picked: `{picked_by, editor, notes}`. `holes` are
    stretches taken out of `lines` before (cut already): what is left either side of one is not one run.

    `by` is the editor, a text model (`text.Writer`); with none, or when it cannot be asked or answers nothing
    that can be used, the picks are counted (`shorts.pick`) and that is said in `notes`. `spans` are shorts
    written by number (`spans_said`), in place of asking anyone. Shorts the editor chose too few of are filled
    from the counted picks that share no moment with them. `name` is how a speaker is shown to the model.
    `secret` are the stretches said off the record, found in the whole script (`shorts.pick`); by default, in
    `lines`. Nothing in them is shown or used. The model is asked MOST_ASKS times at most, in all.

    With `opening`, each short chosen by the model or by counting then opens on its strongest sentence (`opened`):
    the model is asked once more for each, OPENING_ASKS times at most in a run; without one, it is counted. Shorts
    chosen by hand (`spans`) keep the order they were given in. `screen` fills in what is on screen at each
    numbered sentence (`screen_of`) before the model reads them, and says in a line how much it read.

    `favour` is what the source's notes say of a stretch (`steer.Steer.favour`): counting's picks are scored by it,
    and the editor's are ranked by it, its own order breaking ties."""
    from . import off_record, sentences

    found = sentences(lines, heard)
    secret = off_record(found) if secret is None else list(secret)
    shown = numbered(found, secret)
    if by is not None and spans is None and screen is not None:
        said = screen(shown)
        if said and progress:
            progress(said)
    chosen, how = _choose(lines, count, found, shown, secret, shortest=shortest, longest=longest, heard=heard,
                          left_out=left_out, by=by, spans=spans, name=name, budget=budget, progress=progress,
                          holes=holes, favour=favour)
    if screen is not None and by is not None and spans is None:
        how["screen"] = sum(1 for s in shown if s.get("screen"))
    if not opening or spans is not None or not chosen:
        return chosen, how
    asked = 0
    out: list[dict[str, Any]] = []
    for k, short in enumerate(chosen):
        taken = [(s["start"], s["end"]) for c in [*out, *chosen[k + 1:]] for s in (c.get("spans") or [c])]
        ask = by if by is not None and asked < OPENING_ASKS else None
        if ask is not None and progress:
            progress(f"asking {getattr(by, 'model', 'the model')} what \"{_short(short.get('title') or '', 40)}\" "
                     "opens on")
        short, note, was_asked = opened(short, shown, found, lines, shortest=shortest, longest=longest, heard=heard,
                                        taken=taken, by=ask, name=name)
        asked += was_asked
        if note:
            how.setdefault("notes", []).append(f"\"{short.get('title')}\": {note}")
        out.append(short)
    how["openings"] = asked
    return out, how


def _choose(lines: Sequence[dict[str, Any]], count: int, found: list[dict[str, Any]], shown: list[dict[str, Any]],
            secret: list[dict[str, Any]], *, shortest: float, longest: float, heard: Any, left_out: Any, by: Any,
            spans: str | None, name: Callable[[str], str], budget: int, progress: Callable[[str], None] | None,
            holes: Sequence[tuple[float, float]] = (), favour: Callable[..., tuple[float, list[str]]] | None = None
            ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """`choose`, before the opening pass."""
    from . import pick

    counted = pick(lines, count, shortest=shortest, longest=longest, heard=heard, left_out=left_out, secret=secret,
                   favour=favour)
    if by is None and spans is None:
        return counted, {"picked_by": "counting (no model)", "editor": None, "notes": []}
    notes: list[str] = []
    model = "by hand" if spans is not None else str(getattr(by, "model", "") or getattr(by, "name", "a model"))
    asks = 0
    seconds = 0.0
    reasons: list[str] = []           # why each ask that came to nothing did
    if spans is not None:
        proposed = spans_said(spans)
    else:
        pieces = parts(shown, budget, overlap=longest)
        if len(pieces) > MOST_ASKS:
            # Read where counting rates it best: the pieces that hold the most of its best picks, in time order.
            rated = pick(lines, count * MOST_ASKS, shortest=shortest, longest=longest, heard=heard, secret=secret)
            held = [sum(1 for c in rated if p[0]["start"] <= c["start"] < p[-1]["end"]) for p in pieces]
            keep = sorted(sorted(range(len(pieces)), key=lambda k: -held[k])[:MOST_ASKS])
            notes.append(f"{model} read {len(keep)} of {len(pieces)} pieces of the recording, where counting rates "
                         "it best")
            pieces = [pieces[k] for k in keep]
        proposed = []
        began = time.monotonic()
        waiting: list[tuple[list[dict[str, Any]], bool, tuple[int, int, float] | None]] = \
            [(piece, False, None) for piece in pieces]
        tried = 0
        while waiting:
            if tried >= MOST_ASKS:
                notes.append(f"{model} was asked {tried} times, as many as a run asks; {len(waiting)} "
                             f"piece{'s' if len(waiting) != 1 else ''} of the recording not read")
                break
            piece, halved, one = waiting.pop(0)
            # Nobody is asked about sentences no short can be cut from: too few seconds of them, or none to open on.
            kind, why_not = unaskable(piece, shortest, longest, holes)
            if kind:
                notes.append(f"{model} not asked about {_clock(piece[0]['start'])}-{_clock(piece[-1]['end'])}: "
                             f"{why_not}")
                reasons.append(kind)
                continue
            tried += 1
            if progress:
                progress(f"asking {model} to edit {len(piece)} sentences, {_clock(piece[0]['start'])}-"
                         f"{_clock(piece[-1]['end'])}")
            try:
                reply = by.write(asked(piece, count, shortest, longest, name, one), limit=4000, as_json=True)
            except Spent as error:
                # It thought through all it was allowed: half as much at once, each half asked on its own, once.
                if not halved and len(piece) >= 2 * FEWEST:
                    halves = parts(piece, len(listed(piece)) // 2 + max(len(listed([x])) + 1 for x in piece), overlap=0)
                    notes.append(f"{model} thought through all it was allowed on {len(piece)} sentences; asked "
                                 f"again in {len(halves)} pieces")
                    waiting[:0] = [(half, True, None) for half in halves]
                    continue
                notes.append(f"{model} answered nothing for {_clock(piece[0]['start'])}-{_clock(piece[-1]['end'])}"
                             f" ({_first(error)})")
                reasons.append(SPENT)
                continue
            except Exception as error:   # noqa: BLE001 - a model that cannot be asked leaves the picks to counting
                notes.append(f"{model} could not be asked ({_first(error)}); picked by counting")
                return counted, {"picked_by": "counting (no model)", "editor": model, "notes": notes,
                                 "asks": asks, "seconds": round(time.monotonic() - began, 1),
                                 "reasons": [*reasons, UNREACHED]}
            asks += 1
            here = proposals(reply)
            for proposal in here:           # a number it was not shown in this ask is not used
                proposal["scope"] = {sentence["n"] for sentence in piece}
            if not here:
                kind, said = unusable(reply)
                notes.append(f"{model} answered nothing usable for {_clock(piece[0]['start'])}-"
                             f"{_clock(piece[-1]['end'])}: {said}")
                reasons.append(kind)
                if kind != CHOSE_NONE and not halved and len(piece) >= 2 * FEWEST:
                    # An answer that cannot be read is often one too long to finish: half as much at once, once.
                    halves = parts(piece, len(listed(piece)) // 2 + max(len(listed([x])) + 1 for x in piece), overlap=0)
                    notes.append(f"asked again in {len(halves)} pieces")
                    waiting[:0] = [(half, True, None) for half in halves]
                elif kind == CHOSE_NONE and one is None and (fit := fits(piece, shortest, longest, holes)):
                    # A model that thinks little gives up on adding the lengths: asked once more, shown a run of
                    # sentences that is the right length, which it may use or better.
                    notes.append(f"asked again, shown that [{fit[0]}]-[{fit[1]}] run {fit[2]:g} s")
                    waiting.insert(0, (piece, halved, fit))
            proposed += here
        seconds = time.monotonic() - began
        # From several asks, the strongest first; from one, in the order the editor put them.
        if asks > 1:
            proposed.sort(key=lambda p: -p["strength"])
        if favour is not None and proposed:
            # What the notes say of each proposal's stretches comes first; the order above breaks ties.
            at = {one["n"]: one for one in shown}

            def liked(proposal: dict[str, Any]) -> float:
                stretches = [(at[a]["start"], at[b]["end"]) for a, b in proposal.get("spans") or []
                             if a in at and b in at]
                return favour(stretches)[0] if stretches else 0.0

            proposed = sorted(proposed, key=lambda p: -liked(p))
    chosen: list[dict[str, Any]] = []
    for proposal in proposed:
        if len(chosen) == count:
            break
        taken = [(s["start"], s["end"]) for c in chosen for s in c["spans"]]
        short, told = made(proposal, shown, found, lines, shortest=shortest, longest=longest, heard=heard,
                           taken=taken, by=model)
        named = proposal.get("title") or "+".join(f"{a}-{b}" for a, b in proposal["spans"])
        if short is None:
            notes.append(f"{model}'s \"{named}\" not used: {told}")
            reasons.append(REFUSED)
            continue
        if told:
            notes.append(f"{model}'s \"{named}\": {told}")
        chosen.append(short)
    how = {"editor": model, "asks": asks, "seconds": round(seconds, 1), "shown": len(shown), "reasons": reasons}
    if not chosen:
        notes.append(f"nothing {model} chose could be used; picked by counting" if asks or spans is not None
                     else f"{model} was not asked; picked by counting")
        return counted, {"picked_by": "counting (no model)", "notes": notes, **how}
    filled = 0
    for pick_ in counted:
        if len(chosen) >= count:
            break
        if any(pick_["start"] < s["end"] and s["start"] < pick_["end"] for c in chosen for s in c["spans"]):
            continue
        chosen.append(pick_)
        filled += 1
    if filled:
        notes.append(f"{filled} more picked by counting, {model} having chosen {len(chosen) - filled}")
    what = "by hand, by number" if spans is not None else f"{model} (a text model), from {len(shown)} numbered sentences"
    return chosen, {"picked_by": what, "notes": notes, **how}


def _first(error: BaseException) -> str:
    return str(error).partition("\n")[0][:400] or type(error).__name__


# ---------------------------------------------------------------------------------- the writer to ask


def writer(model: str | None = None, url: str | None = None, *, settings: Any = None) -> tuple[Any, str | None]:
    """The editor a run asks, and why there is none: the text slot as set (`CONSTRUCTIVE_MEDIA_URL_TEXT` and
    `_MODEL_TEXT`), or this run's `model` and `url` in place of what is set (a hosted one, by choice). It is
    given ASK_TIMEOUT to answer. None, with a reason, when none is set or it cannot be made."""
    from .. import text

    try:
        if model or url:
            from ..text.http import ChatServer

            found = ChatServer(model=model, url=url, settings=settings, timeout_s=ASK_TIMEOUT)
        else:
            found = text.writer(settings=settings)
    except Exception as error:   # noqa: BLE001 - with no editor, the picks are counted
        return None, _first(error)
    if isinstance(getattr(found, "timeout_s", None), (int, float)) and found.timeout_s < ASK_TIMEOUT:
        found.timeout_s = ASK_TIMEOUT
    return found, None


def where(found: Any) -> str:
    """Where an editor runs, in a few words: `on this machine` for a server on it, else its host."""
    from urllib.parse import urlsplit

    url = getattr(found, "url", None)
    if not url:
        return "through its adapter"
    host = urlsplit(url).hostname or ""
    return "on this machine" if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local") else f"at {host}"


def as_json(shown: Sequence[dict[str, Any]], **more: Any) -> str:
    return json.dumps({**more, "sentences": list(shown)}, indent=2, ensure_ascii=False)
