"""A cut that is about something: a model chooses passages and puts them in an order.

A cut filled best first is a reel of good moments. Each passage earned its
place alone, and nothing says why one follows another. What a cut is about
is in the order: what opens it, what answers what, what it ends on. That is
read in the words, so a text model is asked.

The model is given little to do, and can do little harm:

- **It chooses and orders, and nothing else.** It is shown passages that
  already suit the cut, each one long enough, whole, scored and with a camera
  rolling, and answers with their numbers. A number it was not shown is
  ignored, so it cannot make up a moment or move the end of one.
- **It is shown the best of them, not all of them.** How many is `pool`.
- **What someone asked not to be used is not sent**, wherever the model runs:
  no ranking holds such a passage, and the model is shown only what is ranked.
- **Its reasons are kept.** Why each passage is where it is, the title and
  the one line the cut is about are stored with the cut, with the model's
  name.

The cut is then made as any other is: seen through a camera that was rolling,
heard through the microphone that heard it best.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from .. import db, text
from ..settings import Settings
from ..text import Writer
from . import EditError
from .assemble import OVER, Assembled, Part, Style, interview

#: How many passages a model is shown when nobody says.
POOL = 40
#: A length no cut reaches, so that everything that suits one is found.
EVERYTHING = 1e9
#: How much of each passage it is shown.
MOST_TEXT = 420
#: The longest a reason, a title and the line a cut is about may be.
WHY, TITLE, LOGLINE = 90, 80, 200

PROMPT = """You are an editor making a short film out of what people said in a recorded conversation.

Below are passages that could be used. Each has a number, how long it runs, and what was said.

Choose passages that together run about {seconds} seconds, and put them in the order they should be seen. \
Judge the ORDER, not each passage alone:
- open with something that makes a viewer want the next line
- every passage follows from the one before it: a question before its answer, a cause before its effect
- do not use two passages that say the same thing; use the better one
- end on something that lands, not on a thought that trails away
{about}
Answer ONLY with a JSON object. Use the numbers of the passages, exactly as given:
{{"title": "a few words", "logline": "one sentence saying what the film is about", \
"picks": [{{"id": 0, "why": "why it goes here, ten words at most"}}]}}

PASSAGES:
{passages}"""


@dataclass(frozen=True)
class Story:
    """A cut a model gave an order to."""

    made: Assembled
    title: str | None
    logline: str | None
    #: How many passages the model was shown, and how many of its picks could not be used.
    shown: int
    ignored: int
    model: str


def asked(pool: Sequence[Part], texts: Sequence[str], seconds: float, about: str | None = None) -> str:
    """What the model is asked: the passages by number, and how long the cut is to be."""
    listing = "\n".join(
        f"[{number}] ({part.end_s - part.start_s:.0f}s) {json.dumps(' '.join(said.split())[:MOST_TEXT], ensure_ascii=False)}"
        for number, (part, said) in enumerate(zip(pool, texts)))
    wanted = ("\nThe film is to be about: " + json.dumps(" ".join(about.split()), ensure_ascii=False) + "\n") \
        if about and about.strip() else ""
    return PROMPT.format(seconds=round(seconds), about=wanted, passages=listing)


def _line(value: Any, most: int) -> str | None:
    return (" ".join(value.split())[:most].rstrip() or None) if isinstance(value, str) else None


def picks(reply: str | None, shown: int) -> tuple[list[tuple[int, str | None]], int, str | None, str | None]:
    """A reply as `(number, why)` in the order given, how many picks were ignored, a title and a logline.

    A number is used once, and only if it is one the model was shown. Models
    write a number as text as often as not.
    """
    found = text.read(reply) or {}
    chosen: list[tuple[int, str | None]] = []
    ignored = 0
    listed = found.get("picks")
    for pick in listed if isinstance(listed, list) else []:
        number = pick.get("id") if isinstance(pick, dict) else pick
        try:
            number = int(str(number).strip().strip("[]"))
        except (TypeError, ValueError):
            ignored += 1
            continue
        if not 0 <= number < shown or number in {used for used, _ in chosen}:
            ignored += 1
            continue
        chosen.append((number, _line(pick.get("why"), WHY) if isinstance(pick, dict) else None))
    return chosen, ignored, _line(found.get("title"), TITLE), _line(found.get("logline"), LOGLINE)


def tell(
    name: str, shape: Style | None = None, *, pool: int = POOL, about: str | None = None,
    title: str | None = None, by: Writer | None = None, settings: Settings | None = None, **scope: Any,
) -> Story:
    """Have a model choose and order passages into a cut, and store it as `name`.

    `scope` is what `assemble.interview` takes to say whose passages they are
    and how they are seen: `take`, `takes`, `project`, `episode`, `recipe`,
    `method`, `per_take`, `switch`.
    """
    if pool < 2:
        raise EditError("a story is chosen from two passages or more")
    shape = shape or Style()
    reader = by or text.writer(settings=settings)
    # Everything that suits the cut, best first, found the way a cut finds it and not stored.
    with db.transaction(keep=False):
        found = interview(name, replace(shape, target_s=EVERYTHING, chronological=False),
                          **{**scope, "switch": False})
    shown = found.parts[:pool]
    if len(shown) < 2:
        raise EditError(f"only {len(shown)} passage here suits {name!r}: a story is chosen from two or more")
    cur = db.cursor()
    cur.execute("SELECT id, text FROM media_video.passages WHERE id = ANY(%s::uuid[])",
                ([str(part.passage_id) for part in shown],))
    said = {str(passage_id): words or "" for passage_id, words in cur.fetchall()}
    texts = [said.get(str(part.passage_id), "") for part in shown]

    reply = reader.write(asked(shown, texts, shape.target_s, about), limit=1500, as_json=True)
    chosen, ignored, called, logline = picks(reply, len(shown))
    used: list[tuple[Part, str | None]] = []
    total = 0.0
    for number, why in chosen:
        length = shown[number].end_s - shown[number].start_s
        if used and total + length > shape.target_s * OVER:
            ignored += 1
            continue
        used.append((shown[number], why))
        total += length
    if len(used) < 2:
        raise EditError(f"{reader.model} gave no order that could be used for {name!r}: it was shown "
                        f"{len(shown)} passages and chose {len(used)} of them")
    made = interview(
        name, shape, only=[part.passage_id for part, _ in used], title=title or called, logline=logline,
        notes={str(part.passage_id): why for part, why in used if why},
        told={"story": {"model": reader.model, "pool": len(shown), **({"about": about} if about else {})}},
        **scope,
    )
    return Story(made, title or called, logline, len(shown), ignored, reader.model)
