"""A life, read out of a family tree file, to tell as a story.

A family tree kept anywhere can be saved as a GEDCOM file (`.ged`): people,
the families they were born into and made, what happened to them and when,
and the records each thing is known from. This reads one, and writes down
what it says of one person as a *life sheet*: who they were, where they come
from, what happened in order, and what the file does not say.

    media life tree.ged                       # who is in it
    media life tree.ged "Ada Marsh" --out ada.md
    media write narrator "the life of Ada Marsh" --notes ada.md --out ada.conv
    media say ada.conv

A sheet is what `media write` is given to write from, and what a person reads
to check the story against. Every line in it says how many records are behind
it, because a story about somebody's life should say only what is known, and
say so where it is thin.

**Nothing is made up here.** No model is asked anything: a sheet is the file,
put in order. What a family remembers and no record holds goes in a file of
your own, joined on with `--with`, and is marked as what was told. What you
have found in records since, and the tree does not have yet, is joined on with
`--records`, and is marked as that.

**The living.** A file does not say who is alive. Somebody with no death in
it, born less than a hundred years ago or with no birth written, is taken to
be: the sheet names them as such at the top, because a story about a living
person is theirs to agree to.

Only what GEDCOM 5.5.1 and 7 share is read, by this file alone: nothing is
installed for it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

#: How many generations back a sheet goes when nobody says: parents and grandparents.
GENERATIONS = 2
#: Somebody born longer ago than this is not taken to be alive.
LIFETIME = 100

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December")
#: What happened, by its tag, as a sheet says it.
HAPPENED = {
    "BIRT": "born", "CHR": "christened", "BAPM": "baptised", "DEAT": "died", "BURI": "buried", "CREM": "cremated",
    "MARR": "married", "DIV": "divorced", "ENGA": "engaged", "RESI": "lived", "OCCU": "worked as",
    "EDUC": "studied", "GRAD": "graduated", "IMMI": "arrived", "EMIG": "left", "NATU": "became a citizen",
    "CENS": "counted in a census", "RETI": "retired", "PROB": "their will was proved", "WILL": "made a will",
    "ADOP": "adopted", "BARM": "bar mitzvah", "BASM": "bat mitzvah", "CONF": "confirmed", "ORDN": "ordained",
    "RELI": "of the faith", "TITL": "held the title", "_MILT": "served", "MILI": "served", "EVEN": "", "FACT": "",
}
#: Tags that hold something said of a person, and are not things that happened.
NOT_EVENTS = {"NAME", "SEX", "FAMC", "FAMS", "SOUR", "OBJE", "NOTE", "CHAN", "REFN", "RIN", "UID", "SUBM"}
LINE = re.compile(r"^\s*(\d+)\s+(?:(@[^@]+@)\s+)?(\S+)(?: (.*))?$")


class GedcomError(Exception):
    """A family tree file cannot be read, or does not have who was asked for."""


@dataclass
class Node:
    """One line of the file, and the lines under it."""

    tag: str
    value: str = ""
    xref: str = ""
    children: list[Node] = field(default_factory=list)

    def first(self, tag: str) -> Node | None:
        return next((one for one in self.children if one.tag == tag), None)

    def all(self, tag: str) -> list[Node]:
        return [one for one in self.children if one.tag == tag]

    def text(self, tag: str) -> str:
        found = self.first(tag)
        return found.value.strip() if found else ""


@dataclass(frozen=True)
class When:
    """A date as a file writes it: maybe only a year, maybe only about."""

    year: int | None = None
    month: int | None = None
    day: int | None = None
    about: str = ""       # "about", "before", "after", "between" or nothing
    until: int | None = None
    written: str = ""

    @property
    def order(self) -> tuple[int, int, int]:
        """Where it falls among others: `before 1946` ahead of what is dated in 1946, `after` behind it."""
        month = self.month or {"before": -1, "after": 13}.get(self.about, 0)
        return (self.year if self.year is not None else 9999, month, self.day or 0)

    def said(self) -> str:
        """As a sheet says it: `3 May 1921`, `about 1883`, `between 1900 and 1910`."""
        if self.year is None:
            return self.written
        plain = " ".join(str(one) for one in (self.day, MONTH_NAMES[self.month - 1] if self.month else None, self.year)
                         if one)
        if self.about == "between" and self.until:
            return f"between {plain} and {self.until}"
        return f"{self.about} {plain}".strip()


@dataclass(frozen=True)
class Event:
    """One thing that happened, or is said of somebody, and what it is known from."""

    tag: str
    what: str
    when: When
    place: str = ""
    value: str = ""
    sources: tuple[str, ...] = ()
    note: str = ""
    #: Who else it is about, when it comes from a family: a wedding, a child born.
    others: tuple[str, ...] = ()


@dataclass
class Person:
    id: str
    names: list[str]
    sex: str = ""
    events: list[Event] = field(default_factory=list)
    born_into: list[str] = field(default_factory=list)
    made: list[str] = field(default_factory=list)
    sources: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.names[0] if self.names else "somebody with no name written"

    def one(self, tag: str) -> Event | None:
        return next((event for event in self.events if event.tag == tag), None)

    @property
    def born(self) -> Event | None:
        return self.one("BIRT")

    @property
    def died(self) -> Event | None:
        return self.one("DEAT") or self.one("BURI")

    def living(self, today: date | None = None) -> bool:
        """Whether they are taken to be alive: no death written, and not born too long ago to be."""
        if self.died:
            return False
        year = self.born.when.year if self.born else None
        return year is None or (today or date.today()).year - year < LIFETIME

    def span(self) -> str:
        """`1921 to 1988`, `born 1947`, or nothing."""
        born = self.born.when.year if self.born else None
        died = self.died.when.year if self.died else None
        if born and died:
            return f"{born} to {died}"
        if born:
            return f"born {born}"
        return f"died {died}" if died else ""


@dataclass
class Family:
    id: str
    partners: list[str] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)


@dataclass
class Tree:
    people: dict[str, Person]
    families: dict[str, Family]
    sources: dict[str, str]
    made: str = ""        # the day the file says it was made

    def parents(self, person: Person) -> list[Person]:
        return [self.people[one] for family in person.born_into if family in self.families
                for one in self.families[family].partners if one in self.people]

    def siblings(self, person: Person) -> list[Person]:
        found: dict[str, Person] = {}
        for family in person.born_into:
            for one in self.families[family].children if family in self.families else ():
                if one != person.id and one in self.people:
                    found[one] = self.people[one]
        return _in_order(found.values())

    def unions(self, person: Person) -> list[tuple[Family, list[Person], list[Person]]]:
        """Each family they made: it, who with, and the children in order."""
        found = []
        for one in person.made:
            family = self.families.get(one)
            if family:
                found.append((family, [self.people[other] for other in family.partners
                                       if other != person.id and other in self.people],
                              _in_order(self.people[child] for child in family.children if child in self.people)))
        return found


def _in_order(people: Any) -> list[Person]:
    return sorted(people, key=lambda one: (one.born.when.order if one.born else (9999, 0, 0), one.name))


def nodes(text: str) -> list[Node]:
    """The file as its records, each with what is under it. CONT and CONC are joined onto what they carry on."""
    top: list[Node] = []
    stack: list[Node] = []
    for number, raw in enumerate(text.lstrip("﻿").splitlines(), start=1):
        if not raw.strip():
            continue
        found = LINE.match(raw)
        if not found:
            raise GedcomError(f"line {number} is not a line of a family tree file: {raw.strip()[:60]!r}")
        level, xref, tag, value = int(found[1]), found[2] or "", found[3].upper(), found[4] or ""
        if level > len(stack):
            raise GedcomError(f"line {number} is at level {level}, with nothing at level {level - 1} above it")
        del stack[level:]
        if tag in ("CONT", "CONC") and stack:
            stack[-1].value += ("\n" if tag == "CONT" else "") + value
            continue
        node = Node(tag, value, xref)
        (stack[-1].children if stack else top).append(node)
        stack.append(node)
    return top


def when(written: str) -> When:
    """A date as a file writes it, understood as far as it can be."""
    words = written.upper().replace(",", " ").split()
    about = ""
    if words and words[0] in ("ABT", "ABOUT", "CAL", "EST", "CIRCA", "C."):
        about, words = "about", words[1:]
    elif words and words[0] in ("BEF", "BEFORE"):
        about, words = "before", words[1:]
    elif words and words[0] in ("AFT", "AFTER"):
        about, words = "after", words[1:]
    elif words and words[0] in ("BET", "FROM"):
        about, words = "between", words[1:]
    until = None
    for joiner in ("AND", "TO"):
        if joiner in words:
            rest = [one for one in words[words.index(joiner) + 1:] if one.isdigit() and len(one) >= 3]
            until, words = (int(rest[-1]) if rest else None), words[:words.index(joiner)]
    if about == "between" and until is None:
        about = "after" if written.upper().startswith("FROM") else ""
    year = month = day = None
    for word in words:
        if word[:3] in MONTHS and not word.isdigit():
            month = MONTHS.index(word[:3]) + 1
        elif word.isdigit() and len(word) >= 3:
            year = int(word)
        elif word.isdigit() and month is None and day is None:
            day = int(word)
    if month is None:
        day = None
    return When(year, month, day, about if year else "", until, written.strip())


def _cited(node: Node, sources: dict[str, str]) -> tuple[str, ...]:
    """What a thing is known from: each record once, by its title and where in it."""
    found: list[str] = []
    for one in node.all("SOUR"):
        title = sources.get(one.value.strip(), one.value.strip())
        page = one.text("PAGE")
        named = f"{title}: {page}" if page and title else (title or page)
        named = " ".join(named.split())
        if named and named not in found:
            found.append(named)
    return tuple(found)


def _event(node: Node, sources: dict[str, str], others: tuple[str, ...] = ()) -> Event:
    kind = node.text("TYPE")
    what = HAPPENED.get(node.tag, "") or kind.lower() or node.tag.lower()
    return Event(node.tag, what, when(node.text("DATE")), node.text("PLAC"), node.value.strip(),
                 _cited(node, sources), " ".join(node.text("NOTE").split()), others)


def parse(text: str) -> Tree:
    """Everybody in the file, the families, and what each thing is known from."""
    records = nodes(text)
    if not records or records[0].tag != "HEAD":
        raise GedcomError("this is not a family tree file: a GEDCOM file starts with `0 HEAD`")
    sources = {one.xref: " ".join(one.text("TITL").split()) or one.xref for one in records if one.tag == "SOUR"}
    people: dict[str, Person] = {}
    families: dict[str, Family] = {}
    for record in records:
        if record.tag == "INDI":
            names = []
            for one in record.all("NAME"):
                name = " ".join(one.value.replace("/", " ").split())
                if name and name not in names:
                    names.append(name)
            person = Person(record.xref, names, record.text("SEX").upper()[:1],
                            born_into=[one.value.strip() for one in record.all("FAMC")],
                            made=[one.value.strip() for one in record.all("FAMS")],
                            sources=_cited(record, sources))
            for one in record.children:
                if one.tag not in NOT_EVENTS and (one.tag in HAPPENED or one.first("DATE") or one.first("PLAC")):
                    person.events.append(_event(one, sources))
            people[record.xref] = person
        elif record.tag == "FAM":
            family = Family(record.xref,
                            [one.value.strip() for one in record.children if one.tag in ("HUSB", "WIFE")],
                            [one.value.strip() for one in record.all("CHIL")])
            family.events = [_event(one, sources) for one in record.children
                             if one.tag in HAPPENED and one.tag not in ("HUSB", "WIFE", "CHIL")]
            families[record.xref] = family
    if not people:
        raise GedcomError("the file has nobody in it")
    head = records[0].first("DATE")
    return Tree(people, families, sources, head.value.strip() if head else "")


def read(path: str | Path) -> Tree:
    file = Path(path).expanduser()
    if not file.is_file():
        raise GedcomError(f"there is no file {file}")
    data = file.read_bytes()
    for encoding in ("utf-8", "utf-16", "cp1252"):
        try:
            return parse(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    raise GedcomError(f"{file} cannot be read as text")


def find(tree: Tree, who: str) -> Person:
    """The one person asked for: by the words of their name, a year they were born, or their id in the file."""
    asked = who.strip()
    if asked in tree.people or f"@{asked.strip('@')}@" in tree.people:
        return tree.people[asked if asked in tree.people else f"@{asked.strip('@')}@"]
    words = [word.lower() for word in re.findall(r"[^\W\d]+(?:['.-][^\W\d]+)*", asked)]
    years = [int(year) for year in re.findall(r"\b\d{4}\b", asked)]
    if not words:
        raise GedcomError(f"`{who}` names nobody: give some of a name, as the file writes it")

    def is_them(person: Person) -> bool:
        said = [set(re.findall(r"[^\W\d]+(?:['.-][^\W\d]+)*", name.lower())) for name in person.names]
        named = any(all(word in one for word in words) for one in said)
        return named and (not years or (person.born is not None and person.born.when.year in years))

    found = _in_order(person for person in tree.people.values() if is_them(person))
    if not found:
        raise GedcomError(f"nobody in the file is called `{who}`. `media life FILE` lists who is in it")
    if len(found) > 1:
        listed = "; ".join(f"{one.name} ({one.span() or 'no dates'}, {one.id.strip('@')})" for one in found[:12])
        raise GedcomError(f"{len(found)} people in the file answer to `{who}`: {listed}. Say more of the name, "
                          "the year they were born, or the id")
    return found[0]


def _known(event: Event) -> str:
    """How well a thing is known: how many records are behind it."""
    count = len(event.sources)
    return "no record named" if not count else f"{count} record{'' if count == 1 else 's'}"


def _age(person: Person, at: When) -> str:
    born = person.born.when.year if person.born else None
    if born is None or at.year is None or at.year < born:
        return ""
    return f", aged about {at.year - born}"


def _said(event: Event) -> str:
    """One thing that happened, as words: `lived in Hull`, `worked as a keeper of lights, in Hull`."""
    said = event.what
    if event.value and event.value.upper() != "Y":
        said += f" {event.value}" if said else event.value
    if event.place:
        said += f"{', ' if event.value and event.value.upper() != 'Y' else ' '}in {event.place}"
    if event.tag == "RESI" and not event.place and not event.value:
        said += " somewhere the file does not name"
    return said.strip() or "something the file does not name"


def _person_line(person: Person, tree: Tree) -> str:
    """Somebody in one line: their name, when and where they were born and died."""
    parts = [person.name]
    for event, word in ((person.born, "born"), (person.died, "died")):
        if event and (event.when.said() or event.place):
            parts.append(" ".join(one for one in (word, event.when.said(), f"in {event.place}" if event.place else "")
                                  if one))
    if person.living():
        parts.append("may be living")
    return ", ".join(parts)


def timeline(tree: Tree, person: Person) -> list[tuple[When, str, Event]]:
    """Everything that happened to them and around them, in order: their own, their families', their people's."""
    rows: list[tuple[When, str, Event]] = []
    for event in person.events:
        rows.append((event.when, _said(event), event))
    for family, partners, children in tree.unions(person):
        names = " and ".join(one.name for one in partners) or "somebody the file does not name"
        for event in family.events:
            rows.append((event.when, f"{_said(event)}; with {names}" if event.tag != "MARR"
                         else f"married {names}" + (f" in {event.place}" if event.place else ""), event))
        for child in children:
            if child.born:
                rows.append((child.born.when, f"their child {child.name} was born"
                             + (f" in {child.born.place}" if child.born.place else ""), child.born))
            if child.died and person.died and child.died.when.order < person.died.when.order:
                rows.append((child.died.when, f"their child {child.name} died", child.died))
    for parent in tree.parents(person):
        if parent.died:
            word = {"M": "father", "F": "mother"}.get(parent.sex, "parent")
            rows.append((parent.died.when, f"their {word}, {parent.name}, died"
                         + (f" in {parent.died.place}" if parent.died.place else ""), parent.died))
    for _family, partners, _children in tree.unions(person):
        for partner in partners:
            if partner.died and (not person.died or partner.died.when.order < person.died.when.order):
                rows.append((partner.died.when, f"{partner.name}, who they made a family with, died", partner.died))
    return sorted(rows, key=lambda row: row[0].order)


def _forebears(tree: Tree, person: Person, generations: int, of: str = "") -> list[str]:
    lines: list[str] = []
    if generations < 1:
        return lines
    for parent in tree.parents(person):
        word = {"M": "father", "F": "mother"}.get(parent.sex, "parent")
        whose = f"{of}{word}"
        lines.append(f"- Their {whose}: {_person_line(parent, tree)}.")
        work = [event.value for event in parent.events if event.tag == "OCCU" and event.value]
        if work:
            lines.append(f"  - Worked as: {'; '.join(dict.fromkeys(work))}.")
        lines += _forebears(tree, parent, generations - 1, f"{whose}'s ")
    return lines


def sheet(tree: Tree, person: Person, *, generations: int = GENERATIONS, more: tuple[tuple[str, str], ...] = (),
          found: tuple[tuple[str, str], ...] = (), today: date | None = None) -> str:
    """The life sheet: what the file says of one person, in order, with how well each thing is known.

    `more` is what was joined on: each a name for it and its words, kept apart as what was told.
    `found` is what records found since say, that the file does not have yet: kept apart as that.
    """
    they = {"M": "He", "F": "She"}.get(person.sex, "They")
    out = [f"# The life of {person.name}, as the family tree has it", ""]
    out += ["Everything below is from the family tree file" + (f", made {tree.made}" if tree.made else "") + ". "
            "Each line says how many records are behind it. A story told from this says only what is here, "
            "and where a line has no record or the sheet says a thing is not known, the story says so or leaves "
            "it out. It does not add a date, a place, a feeling or a reason that is not here.", ""]
    alive = [one.name for one in [person, *tree.parents(person), *tree.siblings(person),
                                  *[each for _f, partners, children in tree.unions(person)
                                    for each in (*partners, *children)]] if one.living(today)]
    if alive:
        out += [f"**May be living:** {', '.join(dict.fromkeys(alive))}. The file does not say who is alive; nobody "
                "here has a death written. A story about a living person is theirs to agree to before it is shared.",
                ""]

    out += ["## Who", "", f"- {_person_line(person, tree)}."]
    if len(person.names) > 1:
        out.append(f"- Also written as: {'; '.join(person.names[1:])}.")
    if person.sex in ("M", "F"):
        out.append(f"- {they} is written in the file as {'a man' if person.sex == 'M' else 'a woman'}.")

    forebears = _forebears(tree, person, generations)
    out += ["", "## Where they come from", ""]
    out += forebears or ["- The file names no parents."]

    siblings = tree.siblings(person)
    if siblings:
        out += ["", "## Brothers and sisters", ""] + [f"- {_person_line(one, tree)}." for one in siblings]

    unions = tree.unions(person)
    if unions:
        out += ["", "## The family they made", ""]
        for family, partners, children in unions:
            names = " and ".join(_person_line(one, tree) for one in partners) or "somebody the file does not name"
            married = next((event for event in family.events if event.tag == "MARR"), None)
            out.append(f"- With {names}." + (f" Married {married.when.said()}".rstrip() + "." if married else
                                              " The file has no wedding for them."))
            out += [f"  - Child: {_person_line(child, tree)}." for child in children]

    out += ["", "## What happened, in order", ""]
    rows = timeline(tree, person)
    if not rows:
        out.append("- The file has nothing that happened to them.")
    for at, said, event in rows:
        own = event in person.events
        head = at.said() or "No date"
        age = "" if event.tag == "BIRT" and own else _age(person, at)
        out.append(f"- **{head}**{age}: {said}. [{_known(event)}]")
        if event.note:
            out.append(f"  - The file notes: {event.note}")
        for source in event.sources[:3]:
            out.append(f"  - From: {source}")
        if len(event.sources) > 3:
            out.append(f"  - And {len(event.sources) - 3} more.")

    gaps = []
    if not person.born or person.born.when.year is None:
        gaps.append("when they were born")
    elif person.born.when.month is None:
        gaps.append("the day they were born (only the year is written)")
    if person.born and not person.born.place:
        gaps.append("where they were born")
    if not person.living(today) and (not person.died or person.died.when.year is None):
        gaps.append("when they died")
    if not tree.parents(person):
        gaps.append("who their parents were")
    for family, partners, _children in unions:
        if not any(event.tag == "MARR" and event.when.year for event in family.events):
            gaps.append(f"when they and {' and '.join(one.name for one in partners) or 'their partner'} married")
    if not any(event.tag == "OCCU" for event in person.events):
        gaps.append("what work they did")
    bare = sum(1 for _at, _said_, event in rows if not event.sources)
    if bare:
        gaps.append(f"what {bare} of the lines above are known from (no record is named for them)")
    out += ["", "## What the file does not say", ""] + [f"- {one[0].upper()}{one[1:]}." for one in gaps]
    out += ["- What they were like, what they said, what they felt, why they did what they did. Records do not "
            "hold these. Only people who knew them do."]

    for name, words in found:
        out += ["", f"## What else is recorded: {name}", "",
                "This is not from the file. It is from records found since, each named beside what it says. "
                "Where it and the file differ, it says which is the better known.", "", words.strip()]
    for name, words in more:
        out += ["", f"## What was told: {name}", "",
                "This is not from the file. It is what somebody remembers or has written down. A story says it "
                "as what is remembered, not as what is recorded.", "", words.strip()]
    return "\n".join(out) + "\n"


def listing(tree: Tree) -> list[dict[str, Any]]:
    """Everybody in the file: for choosing whose life to tell."""
    return [{"id": one.id.strip("@"), "name": one.name, "span": one.span(), "living": one.living(),
             "events": len(one.events), "records": len({source for event in one.events for source in event.sources})}
            for one in sorted(tree.people.values(), key=lambda one: (one.name.split()[-1:], one.name))]
