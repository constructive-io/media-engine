"""Layers: how a line is said, laid over what it says.

A script is written to be read. A voice is handed it to be said, and the two
are not always the same: "2016" is *twenty sixteen*, "FAQ" is *F A Q*,
"example.com" is *example dot com*, and the name a transcriber wrote down as
"loo men" was "Lumen". A layer turns the one into the other. It never
changes the script: what the voice is given is kept beside each line as
`spoken`, and the line's text stays as it was written. Layers stack, in a set
order, and any of them can be switched off.

Presets, from the engine, that know only general English:

    numbers     money, percents, years, ranges, times, plurals and the rest in words (`numerals.aloud`)
    web         "example.com" is "example dot com"
    acronyms    "FAQ" is "F A Q", "CVEs" "C V Es", "R&D" "R and D"; a word kept as a word is left
    tech-words  common software names a voice gets wrong ("nginx" is "engine X"); off unless asked
    fillers     "um" and "uh" left out when a transcript is said again; off unless asked

`numbers`, `web` and `acronyms` are on unless switched off. A word list of a
project's own is a JSON file, kept beside the script or in a library and
never in the engine:

    {"heard": {"Lumen": ["loo men", "lumin"]},     what a transcriber misheard, put back
     "say":   {"Qx": "queue ex"},                   how a word is said
     "keep":  ["NOAA"]}                             capitals said as a word, not spelled out

`heard` is the shape `media mend` keeps mishearings in, and matches as mend
does: whole words in either case, a plural or a possessive kept.

    layers.chosen(None)                                  # the defaults
    layers.chosen("numbers,acronyms,words.json")         # these, and a word list
    layers.chosen("default,-acronyms,fillers")           # the defaults but one, and fillers
    layers.chosen("none")                                # the line as it is written

The order is fixed, whatever order they are asked in: word lists first, in
the order given, then tech-words, fillers, numbers, web, acronyms. A word
list's names and words come before anything general has a go at them, and
spelling capitals out comes last, after "R&D" or a word list's "NOAA" has
had its say.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import numerals

NUMBERS = "numbers"
WEB = "web"
ACRONYMS = "acronyms"
TECH_WORDS = "tech-words"
FILLERS = "fillers"
#: Every preset, in the order they are laid on.
PRESETS = (TECH_WORDS, FILLERS, NUMBERS, WEB, ACRONYMS)
#: On unless switched off.
DEFAULT = (NUMBERS, WEB, ACRONYMS)
NONE = "none"
DEFAULT_WORD = "default"


class LayerError(ValueError):
    """Layers asked for that cannot be laid: a name nobody knows, or a word list that cannot be read."""


# ── acronyms ────────────────────────────────────────────────────────────────

#: Capitals said as a word, not letter by letter.
SAID_AS_WORDS = frozenset("""
    NASA NATO SCUBA LASER RADAR GIF JPEG RAM ROM SIM PIN FEMA OPEC CRUD REST SOAP POSIX ASCII RAID
    GUI JSON YAML FOMO YOLO SWOT IKEA LEGO UNIX OSHA CAPEX OPEX ZIP WASM
""".split())
#: Words a script writes in capitals to have them said louder, not spelled.
SHOUTED = frozenset("""
    NO SO OK OH AH UH UM HI BY DO GO HE IF IN IS IT ME MY OF ON OR TO UP WE AM AN AS AT BE
    ALL AND ARE BUT CAN DID FOR GET GOT HAS HAD HER HIM HIS HOW ITS LET NOT NOW ONE OUR OUT SAY SEE
    SHE THE TOO TWO WAS WAY WHO WHY YES YET YOU BAD BIG WOW
    STOP HELP WHAT THIS THAT WITH VERY THEN THEM THEY WILL WHEN JUST LIKE LOOK COME HERE OVER MUST
    NEED REAL GOOD HUGE YEAH NOPE OKAY MORE MOST LESS EVER NEVER EVERY THERE WHERE THEIR STILL WAIT
    DONE GONE GREAT FIRST LAST BEST ONLY ALSO EACH SOME MANY MUCH NONE ZERO WHOLE RIGHT WRONG
    II III IV VI VII VIII IX XI XII XIII XIV XV XX
""".split())
_INITIALISM = re.compile(r"(?<![\w'’&])(?P<letters>[A-Z]{2,5})(?P<tail>s|['’]s)?(?![\w'’&])")
_AMPERSAND = re.compile(r"(?<![\w&])(?P<a>[A-Z])&(?P<b>[A-Z])(?![\w&])")


def acronyms(text: str, keep: Iterable[str] = ()) -> str:
    """Capitals said letter by letter: "FAQ" is "F A Q", "CVEs" "C V Es", "R&D" "R and D".

    A word in `keep`, one said as a word ("NASA") and one written in capitals
    to be said louder ("NO", "NEVER") is left as it is.
    """
    kept = SAID_AS_WORDS | SHOUTED | frozenset(keep)
    text = _AMPERSAND.sub(lambda match: f"{match['a']} and {match['b']}", text)

    def spelled(match: re.Match) -> str:
        letters, tail = match["letters"], match["tail"] or ""
        if letters in kept or letters + tail in kept:
            return match[0]
        return " ".join(letters[:-1]) + (" " if len(letters) > 1 else "") + letters[-1] + tail

    return _INITIALISM.sub(spelled, text)


# ── web ─────────────────────────────────────────────────────────────────────

#: How the end of an address is said: a word, or letters.
ENDINGS = {"com": "com", "org": "org", "net": "net", "dev": "dev", "app": "app", "co": "co", "gov": "gov",
           "io": "I O", "ai": "A I", "edu": "E D U", "us": "U S", "uk": "U K", "tv": "T V"}
_ADDRESS = re.compile(r"(?<![\w@.])(?P<scheme>https?://)?(?P<www>www\.)?(?P<name>[A-Za-z0-9-]{2,}\.(?:[A-Za-z0-9-]+\.)*)"
                      rf"(?P<end>{'|'.join(ENDINGS)})(?![\w-])(?P<path>/[\w/.-]*)?", re.IGNORECASE)
_MAIL = re.compile(r"(?<![\w.])(?P<who>[\w.+-]+)@(?=[A-Za-z0-9-]+\.)")


def web(text: str) -> str:
    """Addresses said as they are read out: "example.com" is "example dot com", "www." is "W W W dot"."""
    text = _MAIL.sub(lambda match: f"{match['who']} at ", text)

    def said(match: re.Match) -> str:
        name = match["name"][:-1].replace(".", " dot ")
        out = ("W W W dot " if match["www"] else "") + f"{name} dot {ENDINGS[match['end'].lower()]}"
        path = (match["path"] or "").strip("/")
        return out + (" slash " + " slash ".join(part for part in path.split("/") if part) if path else "")

    return _ADDRESS.sub(said, text)


# ── tech words ──────────────────────────────────────────────────────────────

#: Software names a voice reading letters gets wrong, and how they are said.
TECH = {
    "PostgreSQL": "Postgres Q L", "MySQL": "my S Q L", "SQLite": "S Q Lite", "GraphQL": "graph Q L",
    "nginx": "engine X", "kubectl": "cube control", "k8s": "Kubernetes", "Kubernetes": "koo ber NET eez",
    "OAuth": "oh auth", "iOS": "eye O S", "macOS": "mac O S", "PyPI": "pie P I", "npm": "N P M",
    "pnpm": "P N P M", "SaaS": "sass", "PaaS": "pass", "GitHub": "git hub", "GitLab": "git lab",
    "TypeScript": "type script", "CI/CD": "C I C D", "UI/UX": "U I U X", "JSON": "jay son",
    "YAML": "yammel", "WebAssembly": "web assembly", "Wasm": "wasm", "PyTorch": "pie torch",
    "NumPy": "num pie", "SciPy": "sigh pie", "Jupyter": "Jupiter", "Redis": "red iss", "gRPC": "G R P C",
}


def words_said(text: str, said: Mapping[str, str]) -> str:
    """Each word in `said` replaced, exactly as it is written there, by how it is said."""
    for word in sorted(said, key=len, reverse=True):
        text = re.sub(rf"(?<![\w&]){re.escape(word)}(?![\w&])", lambda _, to=said[word]: to, text)
    return text


# ── fillers ─────────────────────────────────────────────────────────────────

_FILLER = re.compile(r"(?i)(?:,\s*)?(?<![\w'’-])(?:u+m+|u+h+|uhm|erm|er|hmm+|mm+)(?![\w'’-])(?:\s*[,…]+|\.\.\.)?")


#: "Mm-hmm", "uh-huh" and "mhm" say yes: they are words, not fillers.
_YES = re.compile(r"(?i)(?<![\w'’-])(?:m+[- ]?h+m+|u+h[- ]?h+u+h+|m+hm+)(?![\w'’-])")


_EMPTY_SENTENCE = re.compile(r"(?i)(^\s*|[.!?]\s+)(?:(?:u+m+|u+h+|uhm|erm|er|hmm+|mm+)(?![\w'’-])[,\s]*)+[.!?…]+(?=\s|$)")


def fillers(text: str) -> str:
    """"um", "uh", "erm" and "hmm" left out, with the commas around them: "Um, I, uh, think" is "I think".

    A filler that began a sentence leaves the word after it to begin it. "Mm-hmm" and
    "uh-huh" are a yes and stay, and a line that is nothing but fillers is left as it is.
    """
    if not _FILLER.search(text):
        return text
    yeses: list[str] = []

    def kept(match: re.Match) -> str:
        yeses.append(match[0])
        return f"\x01{len(yeses) - 1}\x01"

    out = _YES.sub(kept, text)
    # A sentence that is only fillers goes with its full stop: "What? Um. Why?" is "What? Why?".
    while (fewer := _EMPTY_SENTENCE.sub(lambda match: match[1], out)) != out:  # "Um. Uh. Why?" too
        out = fewer

    def gone(match: re.Match) -> str:
        first = match[0].lstrip(", ")[:1]
        return " \x00" if first.isupper() else " "

    out = _FILLER.sub(gone, out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = re.sub(r"^[,.;:…]+\s*", "", out)
    out = re.sub(r"([,;:])(?=[.!?])", "", out)
    out = re.sub(r"\x00\s*(\w)", lambda match: match[1].upper(), out)
    out = re.sub(r"\x01(\d+)\x01", lambda match: yeses[int(match[1])], out.replace("\x00", "")).strip()
    return out if re.search(r"\w", out) else text


# ── a project's words ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class Words:
    """A project's own words: what is misheard, how words are said, and capitals said as words."""

    heard: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    say: Mapping[str, str] = field(default_factory=dict)
    keep: frozenset[str] = frozenset()
    name: str = "words"

    @classmethod
    def read(cls, path: str | Path) -> Words:
        path = Path(path)
        try:
            given = json.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise LayerError(f"{path}: the word list cannot be read: {error.strerror or error}") from error
        except json.JSONDecodeError as error:
            raise LayerError(f"{path}: not JSON: {error.msg} at line {error.lineno}") from error
        return cls.of(given, name=path.name)

    @classmethod
    def of(cls, given: Any, *, name: str = "words") -> Words:
        """A word list from what a JSON file holds, checked."""
        if not isinstance(given, dict):
            raise LayerError(f"{name}: a word list is an object with heard, say and keep in it")
        other = sorted(set(given) - {"heard", "say", "keep"})
        if other:
            raise LayerError(f"{name}: a word list holds heard, say and keep, not {', '.join(other)}")
        heard, say, keep = given.get("heard") or {}, given.get("say") or {}, given.get("keep") or []
        if not isinstance(heard, dict) or not all(
                isinstance(term, str) and (isinstance(as_, str) or (isinstance(as_, list)
                                                                   and all(isinstance(one, str) for one in as_)))
                for term, as_ in heard.items()):
            raise LayerError(f"{name}: heard is each term with what it is misheard as, a word or a list of them")
        if not isinstance(say, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in say.items()):
            raise LayerError(f"{name}: say is each word with how it is said")
        if not isinstance(keep, list) or not all(isinstance(one, str) for one in keep):
            raise LayerError(f"{name}: keep is a list of words in capitals said as words")
        return cls({term: tuple([as_] if isinstance(as_, str) else as_) for term, as_ in heard.items()},
                   dict(say), frozenset(keep), name)

    def __call__(self, text: str) -> str:
        from ..audio.upkeep import Rule

        for term, misheard in self.heard.items():
            for one in misheard:
                text = Rule(one, term).pattern().sub(lambda match, term=term: term + (match["tail"] or ""), text)
        return words_said(text, self.say)


# ── layers ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Layers:
    """The layers a script is said through, in the order they are laid on."""

    steps: tuple[tuple[str, Callable[[str], str]], ...] = ()

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.steps]

    def __call__(self, text: str) -> str:
        for _, step in self.steps:
            text = step(text)
        return text

    def fired(self, text: str) -> list[str]:
        """The layers that change `text`, in order."""
        changed = []
        for name, step in self.steps:
            after = step(text)
            if after != text:
                changed.append(name)
            text = after
        return changed


def chosen(asked: str | Sequence[str] | None = None, *, here: str | Path | None = None) -> Layers:
    """The layers asked for, by name or by a word list's path, in a string with commas or a list.

    None is the defaults. `none` is no layer at all; `default` the defaults;
    `-NAME` takes one away, and a list that starts by taking one away starts
    from the defaults (`-numbers` is web and acronyms). A word list is a path
    to a `.json` file, read from `here` when it is not absolute.
    """
    if asked is None:
        asked = [DEFAULT_WORD]
    elif isinstance(asked, str):
        asked = asked.split(",")
    asked = [piece.strip() for piece in asked if piece.strip()]
    if asked and asked[0].startswith("-") and asked[0][1:] in PRESETS:  # not a word list named "-words.json"
        asked = [DEFAULT_WORD, *asked]
    on: list[str] = []
    lists: list[Words] = []
    for one in (piece.strip() for piece in asked):
        if not one:
            continue
        if one == NONE:
            on, lists = [], []
        elif one == DEFAULT_WORD:
            on += [name for name in DEFAULT if name not in on]
        elif one.startswith("-") and one[1:] in PRESETS:
            on = [name for name in on if name != one[1:]]
        elif one in PRESETS:
            on += [one] if one not in on else []
        elif one.endswith(".json") or "/" in one:
            path = Path(one).expanduser()
            lists.append(Words.read(path if path.is_absolute() or here is None else Path(here) / path))
        else:
            from ..conv.values import did_you_mean

            raise LayerError(f"no layer is called {one!r}{did_you_mean(one.lstrip('-'), PRESETS) or '.'} "
                             f"The layers are {', '.join(PRESETS)}, a word list's .json, `default` and `none`")
    keep = frozenset().union(*(words.keep for words in lists))
    steps: list[tuple[str, Callable[[str], str]]] = [(words.name, words) for words in lists]
    makers: dict[str, Callable[[str], str]] = {
        TECH_WORDS: lambda text: words_said(text, TECH), FILLERS: fillers, NUMBERS: numerals.aloud, WEB: web,
        ACRONYMS: lambda text: acronyms(text, keep),
    }
    steps += [(name, makers[name]) for name in PRESETS if name in on]
    return Layers(tuple(steps))


def compared(text: str) -> str:
    """A text as the listen-back check compares it, whichever way it was written.

    A transcriber writes "FAQ" where the voice was given "F A Q", and
    "example.com" for "example dot com". Letters said one by one are put back
    together, and an address is read out, so neither is counted as a mistake.
    """
    text = web(numerals.aloud(text))
    return _LETTERS.sub(lambda match: match[0].replace(" ", ""), text)


#: Two or more capitals said one by one, with a plural after them: "F A Q", "C V Es".
_LETTERS = re.compile(r"(?<![\w'’])[A-Z](?: [A-Z])+(?:[Ee]?s)?(?![\w'’])")
