"""The transcript as a script you edit: what you leave in is what stays in the cut.

    00:03.4 | So, that's my opinion. See, I think [uh] network is extremely important, [um] mostly
    00:11.4 | [uh] But also I think it's not like {who you know.} ...

- Words in [brackets] are cut. Take the brackets off to keep them.
- Words in {braces} are put up for you to decide. Put brackets round them to cut them.
- Put brackets round anything else to cut it: a word, a sentence, a whole line.
- `[...]` is a long pause brought down; `...` leaves it as it was.
- Words can be cut, not added or changed. The time at the start of a line is only a guide.

`media fillers CLIP OUT --script OUT/script.txt` makes the cut the script describes, and
listens back to it as before.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

from .decide import CUT, REVIEW, Edit
from .transcript import Token
from .words import FILLERS, HEARD_AS_FILLER, norm

HEADER = """\
# The transcript as a script. What is left in is what stays in the cut.
#   [brackets]  cut. Take the brackets off to keep it.
#   {braces}    for you to decide. Put brackets round to cut it.
#   [...]       a long pause brought down. Write ... to leave it as it was.
# Put brackets round anything else to cut it. Words can be cut, not added or changed.
# Then: media fillers CLIP OUT --script this-file
"""


def _items(tokens: Sequence[Token], edits: Sequence[Edit]) -> list[tuple[str, int, float]]:
    """What is shown, in order: ("t", token index, time) or ("p", edit index, time)."""
    shown = {i for e in edits for i in e.tokens}
    items = [("t", i, t.start) for i, t in enumerate(tokens) if t.kind == "word" or i in shown]
    items += [("p", n, e.start) for n, e in enumerate(edits) if e.kind == "pause"]
    return sorted(items, key=lambda x: x[2])


def _text(tokens: Sequence[Token], item: tuple[str, int, float]) -> str:
    kind, i, _ = item
    if kind == "p":
        return "..."
    t = tokens[i]
    return t.text if t.kind == "word" else (t.text if t.text and t.text != "?" else "uh?")


def write(tokens: Sequence[Token], edits: Sequence[Edit], chosen: Sequence[int]) -> str:
    cut_tok = {i for n in chosen for i in edits[n].tokens}
    cut_pause = {n for n in chosen if edits[n].kind == "pause"}
    review_tok = {i for n, e in enumerate(edits) if n not in chosen and e.ruling == REVIEW for i in e.tokens}
    lines, line, state, start = [], [], None, None

    def close():
        if state == "cut":
            line.append("]")
        elif state == "review":
            line.append("}")

    items = _items(tokens, edits)
    for n, item in enumerate(items):
        kind, i, at = item
        mark = ("cut" if i in cut_pause else None) if kind == "p" else \
            ("cut" if i in cut_tok else "review" if i in review_tok else None)
        if start is None:
            start = at
        if mark != state:
            close()
            line.append(" [" if mark == "cut" else " {" if mark == "review" else " ")
            state = mark
        else:
            line.append(" ")
        line.append(_text(tokens, item))
        nxt = items[n + 1] if n + 1 < len(items) else None
        ends = kind == "t" and tokens[i].kind == "word" and tokens[i].text.rstrip().endswith((".", "?", "!"))
        if nxt is None or (ends and len("".join(line)) > 60 and mark is None):
            close()
            state = None
            text = re.sub(r"\[ ", "[", re.sub(r"\{ ", "{", "".join(line))).strip()
            text = re.sub(r"\s+([\]\}])", r"\1", text)
            lines.append(f"{int(start // 60):02d}:{start % 60:04.1f} | {text}")
            line, start = [], None
    return HEADER + "\n" + "\n".join(lines) + "\n"


_TIME = re.compile(r"^\s*\d+:\d+(?:\.\d+)?\s*\|\s?")
_PART = re.compile(r"\[([^\]]*)\]|\{([^}]*)\}|([^\s\[\]{}]+)")


def read(text: str, tokens: Sequence[Token], edits: Sequence[Edit]) -> tuple[list[Edit], list[int]]:
    """The edits a marked-up script asks for, and which of them to make."""
    said: list[tuple[str, bool]] = []  # (key, cut)
    for raw in text.splitlines():
        if raw.lstrip().startswith("#"):
            continue
        body = _TIME.sub("", raw)
        for m in _PART.finditer(body):
            cut = m.group(1) is not None
            inside = m.group(1) if cut else m.group(2) if m.group(2) is not None else m.group(3)
            for word in inside.split():
                said.append((_key(word), cut))
    items = _items(tokens, edits)
    keys = [_key(_text(tokens, it)) for it in items]
    cut_items: set[int] = set(range(len(items)))  # anything not found in the script is cut
    matcher = SequenceMatcher(None, keys, [k for k, _ in said], autojunk=False)
    unmatched = 0
    strays: list[str] = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if not said[j][1]:
                    cut_items.discard(i)
        elif op in ("insert", "replace"):
            # A filler or a pause that a newer listening no longer hears (it was the end of a
            # number, say) is simply not there. Anything else is a word added.
            extra = [j for j in range(j1, j2) if not (said[j][0] in FILLERS or said[j][0] in HEARD_AS_FILLER
                                                     or said[j][0] == "...")]
            unmatched += len(extra)
            strays += [" ".join(k for k, _ in said[max(0, j - 3): j + 4]) + f"  ({said[j][0]!r})" for j in extra]
    if unmatched:
        raise SystemExit(f"the script has {unmatched} word(s) that are not in the recording: "
                         "words can be cut, not added or changed:\n  " + "\n  ".join(strays[:20]))
    cut_tokens = {items[i][1] for i in cut_items if items[i][0] == "t"}
    cut_pauses = {items[i][1] for i in cut_items if items[i][0] == "p"}
    out = list(edits)
    chosen = [n for n, e in enumerate(edits)
              if (e.kind == "pause" and n in cut_pauses) or (e.tokens and set(e.tokens) <= cut_tokens)]
    covered = {i for n in chosen for i in edits[n].tokens}
    run: list[int] = []
    for i in sorted(cut_tokens - covered) + [None]:
        if run and (i is None or i != run[-1] + 1 and not _between_only_fillers(tokens, run[-1], i)):
            ts = [tokens[k] for k in run]
            out.append(Edit("script", ts[0].start, ts[-1].end, " ".join(t.text for t in ts), CUT, 1.0,
                            "cut in the script", tuple(run)))
            chosen.append(len(out) - 1)
            run = []
        if i is not None:
            run.append(i)
    return out, chosen


def _between_only_fillers(tokens: Sequence[Token], a: int, b: int) -> bool:
    return all(tokens[k].kind == "filler" for k in range(a + 1, b))


def _key(word: str) -> str:
    return "..." if word.strip() == "..." else norm(word.replace("?", ""))
