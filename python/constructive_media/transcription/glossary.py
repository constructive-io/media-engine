"""A glossary: the names a recogniser mishears, and how they are written.

A small text file, one entry a line:

    # names.txt
    Pelacor Labs => Pellacor Labs        # heard => written
    quill store => Quillstore
    Orrin                               # a name alone: listened for, nothing replaced

`media transcript --glossary names.txt` gives the recogniser every name in it to listen for (its prompt; a
recogniser that takes none is not given one), and mends what it writes: each `heard => written`, as whole words,
in any case, in the script and in the words it keeps. Given a script or a words file in place of a recording,
it mends that and hears nothing. A word mended keeps what was round it, and a plural or a possessive: "quill
store's," is "Quillstore's,". (Transcripts kept in the database are mended by `media vocabulary --heard-as` and
`media mend`.)
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any


class GlossaryError(ValueError):
    """A glossary could not be read."""


def _key(heard: str) -> str:
    """Words heard as one key, however they were spaced or hyphenated: "Quill-store" and "quill  store" alike."""
    return " ".join(re.split(r"[\s-]+", heard.strip().lower()))


def _bare(word: str) -> str:
    """A word as it is compared: lower case, without punctuation or a possessive "'s"."""
    plain = re.sub(r"[^\w']", "", word.lower().replace("\u2019", "'"))
    return (plain[:-2] if plain.endswith("'s") else plain).replace("'", "")


@dataclass(frozen=True)
class Glossary:
    """`mends`: (heard, written) pairs; `names`: every name to listen for, written as it is spelled."""

    mends: tuple[tuple[str, str], ...] = ()
    names: tuple[str, ...] = ()

    @property
    def prompt(self) -> str | None:
        """The names, as a recogniser's vocabulary prompt: a bare list of terms."""
        return ", ".join(self.names) or None

    def _pattern(self) -> re.Pattern[str] | None:
        if not self.mends:
            return None
        heard = sorted((h for h, _ in self.mends), key=lambda h: -len(h))
        return re.compile(r"(?<!\w)(" + "|".join(r"[\s-]+".join(map(re.escape, re.split(r"[\s-]+", h.strip())))
                                                for h in heard)
                          + r")(?P<tail>['\u2019]s|s)?(?!\w)", re.IGNORECASE)

    def mend(self, text: str) -> str:
        """`text` with each name heard written as it is spelled."""
        pattern = self._pattern()
        if pattern is None:
            return text
        written = {_key(h): w for h, w in self.mends}
        return pattern.sub(lambda m: written[_key(m.group(1))]
                           + (m.group("tail") or ""), text)

    def mend_words(self, words: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Timed words (`{"start", "end", "text"}`) with each name heard written as it is spelled. A name heard as
        several words and written as one is one word, from the first's start to the last's end; one written as
        several is spread over the time it was heard in."""
        mends = sorted(((re.split(r"[\s-]+", h.strip()), w.split()) for h, w in self.mends), key=lambda m: -len(m[0]))
        out: list[dict[str, Any]] = []
        k = 0
        while k < len(words):
            for heard, written in mends:
                run = words[k:k + len(heard)]
                if len(run) == len(heard) and all(_bare(str(w["text"])) == _bare(h) for w, h in zip(run[:-1], heard)) \
                        and _bare(str(run[-1]["text"])) in (_bare(heard[-1]), _bare(heard[-1]) + "s"):
                    out.extend(_replaced(run, heard, written))
                    k += len(heard)
                    break
            else:
                out.append(dict(words[k]))
                k += 1
        return out

    def mend_segments(self, segments: Iterable[Any]) -> list[Any]:
        """Transcribed segments (`transcription.Segment`) with their text and their words mended."""
        from dataclasses import is_dataclass
        from types import SimpleNamespace

        from . import Word

        out = []
        for segment in segments:
            words = [{"start": w.start, "end": w.end, "text": w.text, "probability": getattr(w, "probability", None)}
                     for w in getattr(segment, "words", None) or ()]
            mended = tuple(Word(w["start"], w["end"], w["text"], w.get("probability")) for w in self.mend_words(words))
            if is_dataclass(segment):
                out.append(replace(segment, text=self.mend(segment.text), words=mended))
            else:
                out.append(SimpleNamespace(**{**vars(segment), "text": self.mend(segment.text), "words": mended}))
        return out

    def mend_script(self, text: str) -> str:
        """A `.conv` script with what each line says mended; its characters, marks and notes left as they are. A
        script with no `---` (only lines) is all body."""
        out, body = [], not any(line.strip() == "---" for line in text.splitlines())
        for line in text.splitlines(keepends=True):
            if not body:
                body = line.strip() == "---"
                out.append(line)
                continue
            said = re.match(r"^([A-Za-z0-9_\-]+(?:\[[^\]]*\])?:[ \t]*)(.*?)(\r?\n?)$", line)
            if said and not line.lstrip().startswith(("#", "@", "[")):
                out.append(said.group(1) + self.mend(said.group(2)) + said.group(3))
            else:
                out.append(line)
        return "".join(out)


def _replaced(run: Sequence[dict[str, Any]], heard: Sequence[str], written: Sequence[str]) -> list[dict[str, Any]]:
    """The words of `run` (heard as `heard`) as `written`, with the punctuation before the first and after the
    last kept."""
    first, last = str(run[0]["text"]), str(run[-1]["text"])
    before = re.match(r"^\W*", first).group(0)
    tail = re.match(r"^\W*" + re.escape(heard[-1]) + r"(.*)$", last, re.IGNORECASE)
    after = tail.group(1) if tail else re.search(r"\W*$", last).group(0)
    texts = list(written)
    texts[0] = before + texts[0]
    texts[-1] = texts[-1] + after
    if len(texts) == len(run):
        return [{**dict(w), "text": t} for w, t in zip(run, texts)]
    start, end = float(run[0]["start"]), float(run[-1]["end"])
    step = (end - start) / len(texts)
    return [{**dict(run[0]), "start": round(start + n * step, 3), "end": round(start + (n + 1) * step, 3), "text": t}
            for n, t in enumerate(texts)]


def parse(text: str) -> Glossary:
    """A glossary from its text: `heard => written` lines and plain names; `#` starts a note."""
    mends, names = [], []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=>" in line:
            heard, _, written = (part.strip() for part in line.partition("=>"))
            if not heard or not written:
                raise GlossaryError(f"line {number}: `heard => written`, with words on both sides: {raw.strip()!r}")
            mends.append((" ".join(heard.split()), " ".join(written.split())))
            name = " ".join(written.split())
        else:
            name = " ".join(line.split())
        if name not in names:
            names.append(name)
    return Glossary(tuple(mends), tuple(names))


def read(path: str | Path) -> Glossary:
    """The glossary in a file."""
    held = Path(path).expanduser()
    try:
        return parse(held.read_text(encoding="utf-8"))
    except OSError as error:
        raise GlossaryError(f"{held}: {error.strerror or error}") from None
    except GlossaryError as error:
        raise GlossaryError(f"{held}, {error}") from None
