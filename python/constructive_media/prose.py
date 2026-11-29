"""How somebody writes: scripts in a persona's own manner, from passages of theirs.

A voice says a line the way a person sounds. This is the other half: what
the line is. A persona's prose is two things kept in a library, beside their
voice:

    prose/ada/style.md     a few sentences on how they write, by whoever keeps the library
    prose/ada/01.txt ...   passages of their own, a few hundred words each

Nothing is trained. A few thousand words is too little to teach a model
anybody's manner without teaching it those very pages, so the passages are
shown to it instead: whatever text model is configured is handed who the
persona is, the style, some of the passages and what to write about, and
writes it. Any model will do, and the same prose goes with whichever one is
there next year.

`pick` chooses the passages from everything somebody wrote or said: long
ones, dense with their own words, because a manner is carried by an argument
kept up and not by a sentence alone. `write` asks the model, for one persona
or for several talking together, and `as_conv` makes what came back into a
script that `media say` can say.

A model asked for prose answers with more than prose now and then: a
heading, a speaker nobody named, a note to the reader. What cannot be read
as a line by somebody asked for is left out and counted.
"""

from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import text as models

#: The file in a persona's folder that says how they write.
CARD = "style.md"
#: How many passages are kept for a persona, and the fewest and most words in one.
COUNT, SHORTEST, LONGEST = 12, 120, 320
#: How many of them a model is shown for one piece of writing, and how many words are asked for.
SHOWN, WORDS = 4, 300

_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_SENTENCE = re.compile(r"(?<=[.!?])[\"'”’)]*\s+")
_TURN = re.compile(r"^[*_#>\s]*([A-Za-z][\w .'’-]{0,40}?)[*_\s]*:[*_]*\s*(.*)$")


class ProseError(Exception):
    """Something could not be written, and why."""


@dataclass(frozen=True)
class Writing:
    """Whom a model writes as: who they are, how they write, and passages of theirs."""

    persona: str
    name: str | None = None
    bio: str | None = None
    card: str | None = None
    passages: tuple[str, ...] = ()

    @property
    def called(self) -> str:
        return self.name or self.persona


def paragraphs(text: str) -> list[str]:
    """The paragraphs of a text, each on one line. A line that is only a heading, a time or a name is left out."""
    found = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [line.strip() for line in block.split("\n")]
        lines = [line for line in lines if line and not line.startswith("#") and not re.fullmatch(r"[\[(]?[\d:.,\s>-]+[\])]?", line)]
        whole = " ".join(lines)
        if len(_WORD.findall(whole)) >= 4:
            found.append(whole)
    return found


def stretches(text: str, *, shortest: int = SHORTEST, longest: int = LONGEST) -> list[str]:
    """A text as passages of `shortest` to `longest` words, cut where a paragraph or a sentence ends."""
    pieces: list[str] = []
    for paragraph in paragraphs(text):
        if len(paragraph.split()) <= longest:
            pieces.append(paragraph)
            continue
        held: list[str] = []
        for sentence in _SENTENCE.split(paragraph):
            if held and len(" ".join([*held, sentence]).split()) > longest:
                pieces.append(" ".join(held))
                held = []
            held.append(sentence)
        if held:
            pieces.append(" ".join(held))
    found, held = [], []
    for piece in pieces:
        if held and len("\n\n".join([*held, piece]).split()) > longest:
            found.append("\n\n".join(held))
            held = []
        held.append(piece)
        if len("\n\n".join(held).split()) >= shortest:
            found.append("\n\n".join(held))
            held = []
    if held:
        found.append("\n\n".join(held))
    return [one for one in found if shortest <= len(one.split()) <= longest * 1.25]


def density(passage: str) -> float:
    """How much of a passage is its own words: the share of its longer words that are said only once or twice."""
    words = [word.lower() for word in _WORD.findall(passage) if len(word) >= 5]
    if not words:
        return 0.0
    return len(set(words)) / len(words) * min(1.0, len(passage.split()) / SHORTEST)


def pick(texts: Mapping[str, str], count: int = COUNT, *, shortest: int = SHORTEST, longest: int = LONGEST) -> list[str]:
    """The `count` passages that best carry how somebody writes, from everything of theirs in `texts`.

    Each text is cut into passages and the densest are taken, a text at a
    time in turn, so that one long text does not speak for all of them. The
    same texts give the same passages.
    """
    if count < 1:
        raise ProseError(f"{count} passages is none: ask for one or more")
    ranked = []
    for name in sorted(texts):
        found = stretches(texts[name], shortest=shortest, longest=longest)
        ranked.append(sorted(found, key=lambda one: (-density(one), one)))
    chosen: list[str] = []
    while len(chosen) < count and any(ranked):
        for found in ranked:
            if found and len(chosen) < count:
                one = found.pop(0)
                if one not in chosen:
                    chosen.append(one)
    return chosen


def describing(passages: Sequence[str], name: str) -> list[dict[str, str]]:
    """What a model is asked, to have it say how somebody writes from passages of theirs."""
    shown = "\n\n---\n\n".join(passages)
    return [
        {"role": "system", "content":
            "You describe how somebody writes, for another writer to write as they do. Say what can be copied: "
            "how long the sentences are and how they turn, what words they reach for and what they never say, "
            "how they begin and how they end, what they do with a question, a list, a joke. Say nothing of what "
            "they write about. Six to ten plain sentences, addressed to the writer as `you`, and nothing else."},
        {"role": "user", "content": f"Passages by {name}:\n\n{shown}"},
    ]


def describe(writer: models.Writer, passages: Sequence[str], name: str, *, limit: int = 2000) -> str:
    """How somebody writes, in a few sentences, as a text model reads it from passages of theirs."""
    if not passages:
        raise ProseError("there are no passages to describe")
    said = clean("".join(models.reply(writer, describing(passages, name), limit=limit)))
    if not said:
        raise ProseError(f"{writer.model} said nothing of how {name} writes")
    return said


def seed_of(words: str) -> int:
    """The seed a piece is given when it comes with none: the same for the same words."""
    return int(hashlib.sha256(" ".join(words.split()).encode("utf-8")).hexdigest()[:8], 16)


def shown(writing: Writing, count: int, seed: int) -> list[str]:
    """The passages of somebody's a model is shown this time: `count` of them, chosen by `seed`."""
    if count >= len(writing.passages):
        return list(writing.passages)
    return random.Random(f"{seed}:{writing.persona}").sample(list(writing.passages), count)


def _about(writing: Writing, count: int, seed: int) -> str:
    parts = [f"## {writing.called}"]
    if writing.bio:
        parts.append(writing.bio)
    if writing.card:
        parts.append("How they write:\n" + writing.card.strip())
    passages = shown(writing, count, seed)
    if passages:
        parts.append("Passages of their own. They are here for how they sound: the length and turn of the "
                     "sentences, the words chosen. Never repeat them, and never write about what they are about "
                     "unless asked to.\n\n" + "\n\n---\n\n".join(passages))
    return "\n\n".join(parts)


def asking(writers: Sequence[Writing], brief: str, *, words: int = WORDS, passages: int = SHOWN,
           notes: str | None = None, seed: int | None = None) -> list[dict[str, str]]:
    """What a model is asked, to have it write `brief` as one persona, or as several talking together."""
    if not writers:
        raise ProseError("say who is to write it")
    if not brief.strip():
        raise ProseError("say what is to be written about")
    if words < 1:
        raise ProseError(f"{words} words is none: ask for one or more")
    seed = seed_of(brief) if seed is None else seed
    spoken = ("It will be said aloud by a voice, so write only what is said: no headings, no lists, no stage "
              "directions, no notes, nothing in brackets or asterisks, and spell out what a voice would stumble "
              "on.")
    if len(writers) == 1:
        told = (f"You write as {writers[0].called}, in the first person, in their manner and not in yours. "
                f"{spoken} Paragraphs are parted by an empty line. About {words} words.")
    else:
        names = ", ".join(one.called.upper() for one in writers)
        told = (f"You write a conversation between {' and '.join(one.called for one in writers)}, each in "
                f"their own manner and not in yours. {spoken} Every turn is one line that begins with the "
                f"speaker's name in capitals and a colon, one of: {names}. Nobody else speaks. About {words} "
                "words in all.")
    system = "\n\n".join([told, *(_about(one, passages, seed) for one in writers)])
    asked = f"Write this: {brief.strip()}"
    if notes and notes.strip():
        asked += f"\n\nWhat is known, to write it from:\n\n{notes.strip()}"
    return [{"role": "system", "content": system}, {"role": "user", "content": asked}]


def clean(written: str) -> str:
    """What a model wrote, without what a voice cannot say: marks of emphasis, headings, a fence around it."""
    lines = []
    for line in written.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if line.startswith("```") or re.fullmatch(r"[-*_=]{3,}", line):
            continue
        line = re.sub(r"^#{1,6}\s+.*$", "", line)
        line = re.sub(r"(\*\*|__|\*|`)", "", line)
        line = re.sub(r"\[[^\]]*\]|<[^>]*>", "", line)
        lines.append(" ".join(line.split()))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def read(written: str, writers: Sequence[Writing]) -> tuple[list[tuple[str, str]], int]:
    """What a model wrote as lines, each with the persona who says it, and how many lines were left out.

    For one persona every paragraph is a line of theirs. For several, a
    line begins with a name: one that is nobody's who was asked for is left
    out with everything said under it, and counted.
    """
    written = clean(written)
    if len(writers) == 1:
        lines = [(writers[0].persona, " ".join(one.split())) for one in re.split(r"\n\s*\n", written) if one.strip()]
        mine = _TURN.match(lines[0][1]) if lines else None
        if mine and _who(mine.group(1), writers):       # it named the speaker though nobody asked it to
            lines = [(who, _TURN.match(said).group(2) if _TURN.match(said) and _who(_TURN.match(said).group(1), writers)
                      else said) for who, said in lines]
        return [(who, said) for who, said in lines if said], 0
    lines: list[tuple[str, str]] = []
    left, speaking = 0, None
    for line in written.split("\n"):
        if not line.strip():
            continue
        turn = _TURN.match(line)
        if turn and (who := _who(turn.group(1), writers)):
            speaking = who
            if turn.group(2).strip():
                lines.append((who, turn.group(2).strip()))
        elif turn and len(turn.group(1).split()) <= 3:
            speaking = None
            left += 1
        elif speaking and lines and lines[-1][0] == speaking:
            lines[-1] = (speaking, f"{lines[-1][1]} {line.strip()}")
        elif speaking:
            lines.append((speaking, line.strip()))
        else:
            left += 1
    return lines, left


def _who(named: str, writers: Sequence[Writing]) -> str | None:
    named = " ".join(named.lower().replace("_", " ").replace("-", " ").split())
    for one in writers:
        known = {one.persona.replace("-", " "), one.called.lower()}
        if named in known or named in {name.split()[0] for name in known}:
            return one.persona
    return None


@dataclass(frozen=True)
class Written:
    lines: tuple[tuple[str, str], ...]
    #: Lines the model wrote that nobody asked for said, and so were left out.
    left_out: int
    model: str
    seed: int

    @property
    def words(self) -> int:
        return sum(len(said.split()) for _, said in self.lines)


def write(writer: models.Writer, writers: Sequence[Writing], brief: str, *, words: int = WORDS,
          passages: int = SHOWN, notes: str | None = None, seed: int | None = None) -> Written:
    """Have a text model write `brief` as one persona, or as several talking together."""
    seed = seed_of(brief) if seed is None else seed
    messages = asking(writers, brief, words=words, passages=passages, notes=notes, seed=seed)
    # Room for the words asked for and half as many again, and for a model that thinks before it writes.
    written = "".join(models.reply(writer, messages, limit=words * 3 + 2000))
    lines, left = read(written, writers)
    if not lines:
        raise ProseError(f"{writer.model} wrote nothing that could be read as "
                         + ("a line" if len(writers) == 1 else "a line by anybody asked for"))
    return Written(tuple(lines), left, writer.model, seed)


def character(persona: str) -> str:
    """The name a script calls a persona by: capitals, digits and underscores."""
    return re.sub(r"[^A-Z0-9]+", "_", persona.upper()).strip("_") or "SPEAKER"


def as_conv(written: Written, writers: Sequence[Writing], *, title: str | None = None) -> str:
    """What was written, as a `.conv` script: its characters, then every line."""
    head = [f"# {' '.join(title.split())}"] if title and title.strip() else []
    head.append("@characters")
    for one in writers:
        name = f", name: {one.name}" if one.name and not re.search(r"[{},:]", one.name) else ""
        head.append(f"{character(one.persona)}: {{ persona: {one.persona}{name} }}")
    body = [f"{character(who)}: {said}" for who, said in written.lines]
    return "\n".join([*head, "---", *body]) + "\n"
