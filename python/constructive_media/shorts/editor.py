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
- does not use a sentence another short uses
Leave out greetings, thanks, housekeeping and anything that only makes sense in the room.
Answer ONLY with a JSON object:
{{"shorts": [{{"title": "a few words", "spans": [[first, last], [first, last]], "hook": "what it opens on, a few \
words", "why": "why it works, fifteen words at most", "strength": 1 to 10}}]}}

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
    """Numbered sentences as an editor reads them: `[12] 3:12.3 (4.5 s) HOST: What was said.`"""
    from . import _clock

    return "\n".join(f"[{s['n']}] {_clock(s['start'])} ({s['end'] - s['start']:.1f} s) {name(s['who'])}: {s['text']}"
                     + ("" if s["opens"] else " (no opening)") for s in shown)


def asked(shown: Sequence[dict[str, Any]], count: int, shortest: float, longest: float,
          name: Callable[[str], str] = lambda who: who) -> str:
    """What the model is asked: the numbered sentences, and the shorts wanted of them."""
    wanted = f"{count + EXTRA} or fewer" if count + EXTRA > 1 else "one"
    return PROMPT.format(asked=wanted, shortest=shortest, longest=longest, aim=round((shortest + longest) / 2),
                         listing=listed(shown, name))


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
        value = [value.get("from", value.get("first")), value.get("to", value.get("last", value.get("from")))]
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

    found = _answer(reply)
    listed_ = found.get("shorts")
    if not isinstance(listed_, list):
        return []
    out = []
    for proposed in listed_:
        if not isinstance(proposed, dict) or not isinstance(proposed.get("spans"), list):
            continue
        spans = [s for s in map(_span, proposed["spans"][:SPANS]) if s is not None]
        if not spans:
            continue
        strength = text.share((_number(proposed.get("strength")) or 0) / 10)
        out.append({"title": _line(proposed.get("title"), TITLE), "spans": spans,
                    "hook": _line(proposed.get("hook"), WHY), "why": _line(proposed.get("why"), WHY),
                    "strength": round(10 * (strength or 0.0), 1)})
    return out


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


# ---------------------------------------------------------------------------------- choosing


def choose(lines: Sequence[dict[str, Any]], count: int, *, shortest: float, longest: float, heard: Any = None,
           left_out: list[dict[str, Any]] | None = None, by: Any = None, spans: str | None = None,
           name: Callable[[str], str] = lambda who: who, budget: int = BUDGET,
           progress: Callable[[str], None] | None = None, secret: Sequence[dict[str, Any]] | None = None
           ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The `count` shorts of a script's lines, and how they were picked: `{picked_by, editor, notes}`.

    `by` is the editor, a text model (`text.Writer`); with none, or when it cannot be asked or answers nothing
    that can be used, the picks are counted (`shorts.pick`) and that is said in `notes`. `spans` are shorts
    written by number (`spans_said`), in place of asking anyone. Shorts the editor chose too few of are filled
    from the counted picks that share no moment with them. `name` is how a speaker is shown to the model.
    `secret` are the stretches said off the record, found in the whole script (`shorts.pick`); by default, in
    `lines`. Nothing in them is shown or used. The model is asked MOST_ASKS times at most, in all."""
    from . import off_record, pick, sentences

    found = sentences(lines, heard)
    secret = off_record(found) if secret is None else list(secret)
    counted = pick(lines, count, shortest=shortest, longest=longest, heard=heard, left_out=left_out, secret=secret)
    if by is None and spans is None:
        return counted, {"picked_by": "counting (no model)", "editor": None, "notes": []}
    shown = numbered(found, secret)
    notes: list[str] = []
    model = "by hand" if spans is not None else str(getattr(by, "model", "") or getattr(by, "name", "a model"))
    asks = 0
    seconds = 0.0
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
        waiting = [(piece, False) for piece in pieces]
        tried = 0
        while waiting:
            if tried >= MOST_ASKS:
                notes.append(f"{model} was asked {tried} times, as many as a run asks; {len(waiting)} "
                             f"piece{'s' if len(waiting) != 1 else ''} of the recording not read")
                break
            piece, halved = waiting.pop(0)
            tried += 1
            if progress:
                progress(f"asking {model} to edit {len(piece)} sentences, {_clock(piece[0]['start'])}-"
                         f"{_clock(piece[-1]['end'])}")
            try:
                reply = by.write(asked(piece, count, shortest, longest, name), limit=4000, as_json=True)
            except Spent as error:
                # It thought through all it was allowed: half as much at once, each half asked on its own, once.
                if not halved and len(piece) >= 2 * FEWEST:
                    halves = parts(piece, len(listed(piece)) // 2 + max(len(listed([x])) + 1 for x in piece), overlap=0)
                    notes.append(f"{model} thought through all it was allowed on {len(piece)} sentences; asked "
                                 f"again in {len(halves)} pieces")
                    waiting[:0] = [(half, True) for half in halves]
                    continue
                notes.append(f"{model} answered nothing for {_clock(piece[0]['start'])}-{_clock(piece[-1]['end'])}"
                             f" ({_first(error)})")
                continue
            except Exception as error:   # noqa: BLE001 - a model that cannot be asked leaves the picks to counting
                notes.append(f"{model} could not be asked ({_first(error)}); picked by counting")
                return counted, {"picked_by": "counting (no model)", "editor": model, "notes": notes,
                                 "asks": asks, "seconds": round(time.monotonic() - began, 1)}
            asks += 1
            here = proposals(reply)
            for proposal in here:           # a number it was not shown in this ask is not used
                proposal["scope"] = {sentence["n"] for sentence in piece}
            if not here:
                notes.append(f"{model} answered nothing usable for {_clock(piece[0]['start'])}-"
                             f"{_clock(piece[-1]['end'])}")
            proposed += here
        seconds = time.monotonic() - began
        # From several asks, the strongest first; from one, in the order the editor put them.
        if asks > 1:
            proposed.sort(key=lambda p: -p["strength"])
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
            continue
        if told:
            notes.append(f"{model}'s \"{named}\": {told}")
        chosen.append(short)
    how = {"editor": model, "asks": asks, "seconds": round(seconds, 1), "shown": len(shown)}
    if not chosen:
        notes.append(f"nothing {model} chose could be used; picked by counting")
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
