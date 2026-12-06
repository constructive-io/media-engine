"""Ums and uhs taken out of a short as it is made, its script left as written.

    media shorts render short-01.conv short-01.mp4 --fillers standard
    fillers = "standard"            # a run's plan, under [run]: the default there

The lines a short plays are heard as `media fillers` hears a recording (`fillers.pipeline.holes`): each run of
lines that follow each other in one recording, heard through one microphone, is listened to once, with a little
room either side, and what that level takes out (`fillers.decide`: gentle, standard, tight; and words asked for by
name, `remove`) is cut from the lines' spans before anything is laid out. A line is cut into pieces at each hole:

- each piece is its own clip, joined to the one before by a cut, its sound crossfaded as `media fillers` crossfades
  it; the keys, inline marks, name cards and overlays at a word go with the piece that word is in;
- a word of the script heard inside a hole (an "um," a word-for-word transcript wrote down) is not shown, so the
  captions say what is heard; every other word is captioned in its piece, timed as before;
- in a 9:16 short a jump where something was taken out is hidden as a change of framing: a piece is shown PUNCH
  times closer, and back at a later jump, each framing held at least HELD seconds (as `media fillers --picture
  punch` does, `fillers.pipeline.closer_shots`).

The script is never changed: what was taken out is told in what `render` says (`fillers`), and in a note.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

#: How much closer a piece is shown after a jump, in a 9:16 short.
PUNCH = 1.15
#: The shortest a framing is held before it changes again, in seconds (`fillers.pipeline.MIN_FRAMING_S`).
HELD = 3.0
#: A piece shorter than this, left between two holes or at a line's end, is taken out with them, in seconds.
SLIVER = 0.06
#: Lines this close in the recording, heard through one file, are heard as one stretch, in seconds.
TOUCHING = 0.05
#: A word of the script is kept in a piece when this much of it is there, in seconds, or this share of it.
KEPT_S, KEPT_SHARE = 0.04, 0.25

#: What to take out of a stretch of a file, `(file, start, end)` in its own seconds (`fillers.pipeline.holes`); or
#: what was taken out of a short before, in its source's time (its render's `fillers`), to lay it out again.
Holes = Callable[[Path, float, float], Sequence[dict[str, Any]]] | Sequence[dict[str, Any]]


def heard_in(clip: dict[str, Any]) -> tuple[Path, float] | None:
    """The file a line is heard through and where its own time starts in the short's source (a take's offset), or
    None when its sound is not one recording's (a file of sound laid over it, the take's microphones mixed)."""
    if clip.get("dubbed"):
        return None
    heard = clip.get("heard")
    if heard is not None:
        recording = heard.get("recording")
        if heard.get("mix") or recording is None or getattr(recording, "file", None) is None:
            return None
        return Path(recording.file), float(recording.offset)
    if clip.get("recording") is None:
        return None
    return Path(clip["recording"]), 0.0


def runs(clips: Sequence[dict[str, Any]]) -> list[list[int]]:
    """The clips in runs heard as one stretch: one after the other in one recording, through one file, joined by
    a cut that neither leads nor trails. A clip whose sound is not one recording's is in no run."""
    out: list[list[int]] = []
    for k, clip in enumerate(clips):
        heard = heard_in(clip)
        if heard is None:
            continue
        join = clip["join"]
        if out and out[-1][-1] == k - 1 and heard_in(clips[k - 1]) == heard and join.get("kind") == "cut" \
                and not join.get("lead") and not join.get("trail") \
                and abs(clip["a"] - clips[k - 1]["b"]) <= TOUCHING:
            out[-1].append(k)
        else:
            out.append([k])
    return out


def take_out(clips: list[dict[str, Any]], holes: Holes, *, aspect: str = "9:16", punch: float = PUNCH,
             say: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], Callable[[int], int], list[dict]]:
    """The clips with what `holes` finds taken out of them: `holes(file, start, end)` gives the stretches to take
    out of a file, in its own seconds, as `{start, end, crossfade, what}`; or `holes` is what was taken out before,
    in the source's time, as this returns it. Returns the new clips, where each old clip's place is among them (an
    index into the old list, or its length, to one into the new), and what was taken out, each `{line, start, end,
    crossfade, what}` in the short's source's time."""
    found: dict[int, list[dict[str, Any]]] = {}
    for run in runs(clips):
        file, offset = heard_in(clips[run[0]])  # type: ignore[misc]
        start, end = clips[run[0]]["a"], clips[run[-1]]["b"]
        if callable(holes):
            if say:
                say(f"fillers: listening to lines {clips[run[0]]['line']}-{clips[run[-1]]['line']} "
                    f"({end - start:.1f} s, {file.name})")
            heard = [{**h, "start": float(h["start"]) + offset, "end": float(h["end"]) + offset}
                     for h in holes(file, max(0.0, start - offset), end - offset)]
        else:
            heard = [h for h in holes if float(h["end"]) > start and float(h["start"]) < end]
        for hole in heard:
            a, b = float(hole["start"]), float(hole["end"])
            for k in run:
                if b > clips[k]["a"] and a < clips[k]["b"]:
                    found.setdefault(k, []).append({**hole, "start": a, "end": b})
    out: list[dict[str, Any]] = []
    first_of: list[int] = []
    told: list[dict[str, Any]] = []
    seen: set[tuple[float, float]] = set()
    for k, clip in enumerate(clips):
        first_of.append(len(out))
        mine = sorted(found.get(k, []), key=lambda h: h["start"])
        for hole in mine:
            if (hole["start"], hole["end"]) not in seen:
                seen.add((hole["start"], hole["end"]))
                told.append({"line": clip["line"], "start": round(hole["start"], 3), "end": round(hole["end"], 3),
                             "crossfade": hole.get("crossfade"), "what": list(hole.get("what") or [])})
        out += pieces(clip, mine)
    first_of.append(len(out))

    def moved(index: int) -> int:
        """Where a mark written before old clip `index` goes: before the first piece left of it, or of one after."""
        return first_of[min(max(index, 0), len(clips))]

    if punch and punch != 1.0 and aspect == "9:16":
        closer(out, punch)
    return out, moved, told


def pieces(clip: dict[str, Any], holes: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """One clip as the pieces left when `holes` (in the source's time, in order) are taken out of it: none when
    nothing is left, the clip itself when nothing is taken."""
    a, b = clip["a"], clip["b"]
    spans: list[tuple[float, float, dict[str, Any] | None]] = []     # (from, to, the hole before it)
    at, before = a, None
    for hole in holes:
        if hole["end"] <= at or hole["start"] >= b:
            continue
        if hole["start"] - at >= SLIVER:
            spans.append((at, hole["start"], before))
        at, before = max(at, hole["end"]), hole
    if b - at >= SLIVER:
        spans.append((at, b, before))
    if len(spans) == 1 and spans[0][0] == a and spans[0][1] == b:
        return [clip]
    from .edit import timed

    said = clip.get("timed") or (timed(clip["words"], clip["start"], clip["end"]) if clip.get("words") else [])
    # Each word goes in the piece most of it is in; one the holes took (an "um" written down) goes nowhere.
    home: list[int | None] = []
    for wa, wb in said:
        best, most = None, 0.0
        for n, (pa, pb, _) in enumerate(spans):
            share = min(wb, pb) - max(wa, pa)
            if share > most:
                best, most = n, share
        keep = best is not None and (most >= KEPT_S or most >= KEPT_SHARE * max(wb - wa, 1e-6))
        home.append(best if keep else None)
    out = []
    for n, (pa, pb, hole) in enumerate(spans):
        words = [w for w, h in enumerate(home) if h == n]
        index = {old: new for new, old in enumerate(words)}
        first = min(max(clip["start"], pa), pb)
        last = len(spans) - 1
        piece = {**clip, "a": pa, "b": pb, "start": first, "end": max(min(clip["end"], pb), first),
                 "said_b": min(max(clip.get("said_b", b), pa), pb),
                 "words": [clip["words"][w] for w in words],
                 "timed": [(min(max(said[w][0], pa), pb), min(max(said[w][1], pa), pb)) for w in words],
                 "keys": _keys(clip, home, index, n, spans),
                 "inline": _at_words(clip.get("inline", []), home, index, n, last),
                 "overlays": _at_words(clip.get("overlays", []), home, index, n, last),
                 "names": _at_words(clip.get("names", []), home, index, n, last),
                 "fillers": {"from": clip["a"], "piece": n, "of": len(spans)}}
        if clip.get("shown") is not None:
            piece["shown"] = _shown(clip["shown"], home, index, n)
        cut = {"kind": "cut", "crossfade": (hole or {}).get("crossfade") or 0.02, "fillers": True}
        if n:
            piece["join"] = cut
        elif hole is not None and clip["join"].get("kind") == "cut" and hole["start"] < a - 1e-6:
            piece["join"] = {**clip["join"], **cut}     # taken out across the join with the line before
        out.append(piece)
    return out


def _owner(word: int, home: Sequence[int | None], last: int) -> tuple[int, int | None]:
    """The piece a mark at word `word` goes with, and the word it is at there (None: at that piece's end): the word's
    own, or, for a word taken out, the next word kept; after the last, the last piece's end."""
    for w in range(word, len(home)):
        if home[w] is not None:
            return home[w], w  # type: ignore[return-value]
    return last, None


def _at_words(marks: Sequence[tuple[Any, ...]], home: Sequence[int | None], index: dict[int, int],
              n: int, last: int) -> list[tuple[Any, ...]]:
    """The marks (word first, then what they carry) that go with piece `n`, at their word there."""
    out = []
    for mark in marks:
        piece, word = _owner(mark[0], home, last)
        if piece == n:
            out.append((index[word] if word is not None else len(index), *mark[1:]))
    return out


def _keys(clip: dict[str, Any], home: Sequence[int | None], index: dict[int, int], n: int,
          spans: Sequence[tuple[float, float, Any]]) -> list[dict[str, Any]]:
    """A line's keys that fall in piece `n` of `spans`, timed in it: at a word, at seconds into the line (one in a
    hole goes at the start of the piece after it), or at its end."""
    out = []
    last = len(spans) - 1
    pa, pb = spans[n][0], spans[n][1]
    for key in clip.get("keys", []):
        where = key["at"]
        if "word" in where:
            piece, word = _owner(int(where["word"]), home, last)
            if piece == n:
                out.append({**key, "at": {"word": index[word]} if word is not None else {"end": True}})
        elif "end" in where:
            if n == last:
                out.append(key)
        else:
            at = clip["a"] + float(where["seconds"])
            owner = next((k for k, (_, b, _) in enumerate(spans) if at < b), last)
            if owner == n:
                out.append({**key, "at": {"seconds": round(min(max(at - pa, 0.0), pb - pa), 4)}})
    return out


def _shown(shown: Sequence[tuple[str, Any, str]], home: Sequence[int | None], index: dict[int, int],
           n: int) -> list[tuple[str, Any, str]]:
    """What a line shows that is shown in piece `n`: each shown word with the said words it stands for there. A word
    shown and not said goes with the word before it."""
    out: list[tuple[str, Any, str]] = []
    current = next((h for h in home if h is not None), 0)
    for word, stands, extra in shown:
        if stands is None:
            if current == n:
                out.append((word, None, extra))
            continue
        kept = [w for w in range(stands[0], stands[1]) if w < len(home) and home[w] is not None]
        if not kept:
            continue                        # all it stands for was taken out
        current = home[kept[0]]             # type: ignore[assignment]
        if current == n:
            mine = [index[w] for w in kept if home[w] == n]
            out.append((word, (mine[0], mine[-1] + 1), extra))
    return out


def closer(clips: list[dict[str, Any]], zoom: float = PUNCH, held: float = HELD) -> None:
    """Each jump where something was taken out hidden as a change of framing: in at one, out at a later one, each
    framing held at least `held` seconds. Lines that run on in one camera's picture keep the framing; a cut to another
    moment or camera ends a punch-in, and is a change of framing of its own."""
    inside, since = False, float("inf")      # seconds shown since the framing last changed
    for k, clip in enumerate(clips):
        if k:
            since += clips[k - 1]["b"] - clips[k - 1]["a"]
            if clip["join"].get("fillers"):
                if since >= held:
                    inside, since = not inside, 0.0
            elif not _runs_on(clips[k - 1], clip):
                inside, since = False, 0.0
        if inside:
            clip["punch"] = zoom


def _runs_on(before: dict[str, Any], clip: dict[str, Any]) -> bool:
    """Whether a clip's picture carries on from the one before: the next moment of the same recording, cut to."""
    seen = lambda c: (c.get("seen") or {}).get("recording") or c.get("recording")  # noqa: E731
    return clip["join"].get("kind") == "cut" and seen(before) == seen(clip) and abs(clip["a"] - before["b"]) <= TOUCHING
