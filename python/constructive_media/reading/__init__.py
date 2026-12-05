"""Reading: the words on a page or a frame, apart from what reads them.

A `Reader` is given a picture (a page of a document, a slide, a frame of a
video) and returns what it read: the text in the order it read it, and its
lines, each with where it is on the picture and how sure the reader is, when
the reader can tell.

A reader is chosen like any adapter, by name, and the model it runs by
`CONSTRUCTIVE_MEDIA_MODEL_READING`. A reader is named, and several are named
at once, as specs (`spec`):

    onnx                          the built-in reader, with its default model
    onnx:ppocrv6_small            the built-in reader, with a model named
    onnx:/path/to/a/folder        the built-in reader, with a pair of models of your own
    http:a-model                  a model on the server CONSTRUCTIVE_MEDIA_URL_READING names
    http:a-model@http://host:8090/v1   a model on another server

No reader should be believed alone: read a page that matters with two from
different families and compare them.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import adapters
from ..settings import Settings


class ReadingError(RuntimeError):
    """A picture could not be read, or a reader could not be found or reached."""


@dataclass(frozen=True)
class Line:
    """One line of what was read.

    `box` is the line's left, top, width and height, each a share of the
    picture from 0 to 1, or None when the reader does not say where it is.
    `confidence` is from 0 to 1, or None when the reader does not say.
    """

    text: str
    box: tuple[float, float, float, float] | None = None
    confidence: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"text": self.text, "box": list(self.box) if self.box else None, "confidence": self.confidence}

    @classmethod
    def from_dict(cls, told: dict[str, Any]) -> Line:
        box = told.get("box")
        return cls(str(told.get("text", "")), tuple(float(v) for v in box) if box else None,  # type: ignore[arg-type]
                   None if told.get("confidence") is None else float(told["confidence"]))


@dataclass(frozen=True)
class Reading:
    """What one reader read on one picture.

    `text` is all of it, in the order the reader gave it (a model may write
    Markdown or HTML tables; the built-in reader writes plain lines). `cut_off`
    is true when the reader stopped because it had used all the room it was
    given, which a model that loops does. `notes` say anything else worth
    knowing, such as a page the reader found turned on its side.
    """

    text: str
    lines: tuple[Line, ...] = ()
    reader: str = ""
    model: str = ""
    seconds: float = 0.0
    cut_off: bool = False
    notes: tuple[str, ...] = field(default=())

    @property
    def words(self) -> list[str]:
        return self.text.split()

    def as_dict(self) -> dict[str, Any]:
        return {"text": self.text, "lines": [line.as_dict() for line in self.lines], "reader": self.reader,
                "model": self.model, "seconds": round(self.seconds, 3), "cut_off": self.cut_off,
                "notes": list(self.notes)}

    @classmethod
    def from_dict(cls, told: dict[str, Any]) -> Reading:
        return cls(str(told.get("text", "")), tuple(Line.from_dict(line) for line in told.get("lines") or ()),
                   str(told.get("reader", "")), str(told.get("model", "")), float(told.get("seconds") or 0.0),
                   bool(told.get("cut_off")), tuple(str(note) for note in told.get("notes") or ()))


@runtime_checkable
class Reader(Protocol):
    """Something that reads the words on a picture."""

    name: str
    #: What is recorded beside each reading, so readings by two models are told apart.
    model: str
    #: Anything else that shapes what it reads (a prompt, a threshold), in a few characters: a reading is reused
    #: only by a reader with the same name, model and recipe.
    recipe: str

    def read(self, image: Path) -> Reading:
        """What is written on the picture in `image`."""
        ...


@dataclass(frozen=True)
class Spec:
    """A reader as it is named: its adapter, and the model and server when they are not the settings' own."""

    adapter: str
    model: str | None = None
    url: str | None = None

    def __str__(self) -> str:
        return self.adapter + (f":{self.model}" if self.model else "") + (f"@{self.url}" if self.url else "")


_SPEC = re.compile(r"^(?P<adapter>[A-Za-z0-9_.-]+)(?::(?P<model>[^@]+?))?(?:@(?P<url>https?://\S+))?$")


def spec(text: str) -> Spec:
    """A reader named as `ADAPTER[:MODEL][@URL]`: `onnx`, `onnx:ppocrv6_small`, `http:a-model@http://host:8090/v1`."""
    found = _SPEC.match(text.strip())
    if not found:
        raise ReadingError(f"{text!r} does not name a reader: write ADAPTER, ADAPTER:MODEL or ADAPTER:MODEL@URL, "
                           "such as onnx or http:a-model")
    return Spec(found["adapter"], found["model"] or None, found["url"] or None)


def reader(name: str | Spec | None = None, *, settings: Settings | None = None) -> Reader:
    """The reader a name or spec asks for, or the configured default.

    With no settings given, the process's own, and the reader is built once
    and reused. Settings given, or a spec with a model or a server, build a
    reader of its own, with those in place of the process's.
    """
    chosen = spec(name) if isinstance(name, str) else name
    if settings is None and (chosen is None or (chosen.model is None and chosen.url is None)):
        return adapters.get("reading", chosen.adapter if chosen else None)
    settings = settings or Settings.from_env()
    adapter = adapters.registry().describe("reading", chosen.adapter if chosen else None, settings=settings)
    if chosen is None:
        chosen = Spec(adapter.name)
    own = dataclasses.replace(
        settings,
        models={**settings.models, **({"reading": chosen.model} if chosen.model else {})},
        urls={**settings.urls, **({"reading": chosen.url} if chosen.url else {})},
    )
    try:
        return adapter.factory(settings=own)
    except TypeError:
        raise ReadingError(f"the {chosen.adapter!r} reader cannot be given a model or a server of its own: "
                           f"set CONSTRUCTIVE_MEDIA_MODEL_READING instead") from None
