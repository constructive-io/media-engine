"""`media notes`: the notes file beside a picture, a recording or a video (docs/MEDIA-NOTES.md).

    media notes talk.mp4                       what is true of it now, in plain words
    media notes add short.mp4 verdict --value '{"value": "keep", "stars": 4}'
    media notes find footage/ --who ada --kind speaker
    media notes trace short.mp4                what it was made from, and what was made from it
    media notes merge footage/                 fold a sync service's conflicted copies back in
    media notes check footage/                 every notes file held to the spec
    media notes index footage/                 into the database, when there is one
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WORDS = ("add", "find", "trace", "merge", "check", "index", "metadata")


def register(commands: Any) -> None:
    command = commands.add_parser(
        "notes", help="the notes beside a file: who is in it, where to look and cut, what people made of it",
        description="Every picture, recording or video can have a notes file beside it, FILE.media-notes.json: "
                    "what the file is (by its content, so a moved or renamed file keeps its notes), what it was "
                    "made from, and a log of what people and models have said about it, each placed in its time "
                    "and its picture. `media notes FILE` says what is true of it now (a person over a model, a "
                    "newer note over an older), with the notes of every take it is part of. See "
                    "docs/MEDIA-NOTES.md.",
        epilog="examples:\n"
               "  media notes talk.mp4 --log\n"
               "  media notes add talk.mp4 speaker --when 1:00-2:10 --who \"Ada Example\"\n"
               "  media notes add talk.mp4 look --when 3:02-3:20 --box 0,0,0.2,1 --sign - --why \"a private screen\"\n"
               "  media notes add short.mp4 verdict --value '{\"value\": \"keep\", \"stars\": 4}'\n"
               "  media notes add photo.jpg rating --stars 4 --why \"the light\"\n"
               "  media notes add talk.mp4 comment --when 3:02-3:20 --text \"use this for the opening\"\n"
               "  media notes metadata photos/\n"
               "  media notes find footage/ --who ada --kind speaker\n"
               "  media notes find photos/ --stars 4\n"
               "  media notes trace short.mp4 --in shorts/",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    command.add_argument("target", metavar="FILE|add|find|trace|merge|check|index|metadata",
                         help="a media file, to say what its notes hold now; or one of: add FILE KIND (a person's "
                              "note), find [FOLDER] (search the notes files under a folder), trace FILE (what it "
                              "was made from and what was made from it), merge FOLDER (fold conflicted copies "
                              "in), check FILE|FOLDER (hold notes files to the spec), index FOLDER (mirror them "
                              "into the database), metadata FILE|FOLDER (say in each file's notes what the "
                              "file says of itself: camera, lens, exposure, when, how long)")
    command.add_argument("more", nargs="*", metavar="ARG", help="with add: FILE KIND; with the others: the file or "
                                                                "folder")
    shown = command.add_argument_group("showing a file's notes")
    shown.add_argument("--log", action="store_true", help="every note in the order written, not only what stands")
    shown.add_argument("--json", action="store_true", help="print JSON for a program (also with find, check)")
    added = command.add_argument_group("add FILE KIND")
    added.add_argument("--when", metavar="FROM-TO", help="the stretch it is about, in the file's time: 1:00-2:10 "
                                                         "(default: the whole file)")
    added.add_argument("--at", metavar="TIME", help="one moment, for still and cut: 1:02.5")
    added.add_argument("--who", action="append", default=[], metavar="NAME",
                       help="a person it is about: persona:SLUG, or a name (made persona:a-name); repeatable. With "
                            "find: notes about this person")
    added.add_argument("--box", metavar="X,Y,W,H", help="a place in the picture, in fractions of it (0 to 1)")
    added.add_argument("--point", metavar="X,Y", help="a spot in the picture, in fractions of it")
    added.add_argument("--camera", metavar="HASH", help="in a take: which camera the place is on")
    added.add_argument("--sign", metavar="+|-", help="+ do, look here, good; - don't, keep out, bad")
    added.add_argument("--sure", type=float, metavar="0-1", help="how sure (a person is 1 unless they say)")
    added.add_argument("--why", metavar="WORDS", help="why, in words")
    added.add_argument("--label", metavar="WORDS", help="value.label, for moment, object, topic, tag and scene; with "
                                                       "find: notes whose label or value says this")
    added.add_argument("--stars", type=int, metavar="1-5",
                       help="value.stars, for rating; with find: notes of this many stars or more")
    added.add_argument("--text", metavar="WORDS", help="value.text, for comment and description")
    added.add_argument("--value", metavar="JSON", help="the value, as a JSON object: '{\"value\": \"keep\", "
                                                       "\"stars\": 4}'")
    added.add_argument("--by", metavar="person:ID", help="who says it (default: CONSTRUCTIVE_MEDIA_PERSON, else "
                                                        "person:me)")
    added.add_argument("--replaces", action="append", default=[], metavar="ID", help="a note this one replaces")
    added.add_argument("--withdraws", action="append", default=[], metavar="ID",
                       help="a note to withdraw; with the kind withdraw")
    added.add_argument("--no-flow", dest="flow", action="store_false",
                       help="leave the files this one was made from alone (by default the note is copied back to "
                            "them, in their time)")
    added.add_argument("--near", action="append", default=[], metavar="FOLDER",
                       help="where else the files it was made from may be")
    found = command.add_argument_group("find, trace, merge")
    found.add_argument("--kind", help="with find: only notes of this kind")
    found.add_argument("--in", dest="within", action="append", default=[], metavar="FOLDER",
                       help="with trace: where else to look for what was made from it")
    found.add_argument("--dry-run", action="store_true", help="with merge and metadata: say what would be done, "
                                                               "change nothing")
    found.add_argument("--gps", action="store_true",
                       help="with metadata: say where it was taken too (left out unless asked: the notes go where "
                            "the file goes)")
    command.set_defaults(run=run_notes)

    viewer = commands.add_parser(
        "view", help="a page to go through a folder on: stars, picks, tags and comments, kept in each file's notes",
        description="Serve a page on this machine, and open it: each picture, recording and video of FOLDER shown "
                    "one at a time, with the rest in a strip under it (G shows them as a grid, where many are "
                    "chosen and rated at once). The arrows move, Space plays, keys 1 to 5 give stars, P picks and "
                    "X rejects, and a tag or a comment goes on the file, on a stretch of a video (drag on the "
                    "timeline, or I and O) or on a place in the picture (Shift and drag); ? lists every key. "
                    "Everything said is a note in the file's notes file beside it (docs/MEDIA-NOTES.md); nothing "
                    "else is kept and no database is needed. The page's 'Export & move' menu copies what was "
                    "picked to a folder (as 'media share' does), moves files to another folder with their notes, "
                    "and moves what was rejected to the cutting room floor and back (as 'media sweep' does): each "
                    "shows what it would do and asks first, and nothing is ever deleted. "
                    "It is served to this machine only. Stop it with Ctrl-C.")
    viewer.add_argument("folder", metavar="FOLDER", nargs="?", default=".")
    viewer.add_argument("--port", type=int, default=8791, help="the port to serve on (default: 8791)")
    viewer.add_argument("--no-open", action="store_true", help="do not open the page in a browser")
    viewer.set_defaults(run=run_view)

    sweep = commands.add_parser(
        "sweep", help="move what was turned down out of a folder, to a cutting room floor that keeps its place",
        description="Move every picture, recording and video of FOLDER that was turned down (X in `media view`) "
                    "to the floor: a folder named `Cutting Room Floor` beside FOLDER or beside a folder it is in "
                    "(the nearest there is, or CONSTRUCTIVE_MEDIA_FLOOR, or a new one beside FOLDER). A file's "
                    "place there is its path from the folder the floor is in, so it keeps its name and folders. "
                    "Its notes file goes with it. A file with no stars and no answer stays. What is on the floor "
                    "and is no longer turned down is put back. Nothing is written over. A folder that is shared "
                    "is shared with all that is under it: keep the floor outside it.")
    sweep.add_argument("folder", metavar="FOLDER", nargs="?", default=".")
    sweep.add_argument("--below", type=int, metavar="STARS",
                       help="also move what has fewer stars than this (2 to 5); a pick stays")
    sweep.add_argument("--back", action="store_true", help="put everything of FOLDER that is on the floor back")
    sweep.add_argument("--floor", metavar="FOLDER", help="the floor to use")
    sweep.add_argument("--dry-run", dest="dry", action="store_true", help="say what would move, move nothing")
    sweep.set_defaults(run=run_sweep)

    share = commands.add_parser(
        "share", help="copy what was picked in a folder into another to hand over, without the notes",
        description="Copy the files of FOLDER that were picked (P in `media view`) or have four stars or more "
                    "into another folder, under the same names and folders, and leave every notes file behind: "
                    "what was said of a file is not handed over with it. What was turned down is never copied. "
                    "Run again, only what is new or changed is copied, and what was put there before and is no "
                    "longer chosen is said (--prune takes it out). A file it did not put there is never touched.")
    share.add_argument("folder", metavar="FOLDER")
    share.add_argument("--to", required=True, metavar="FOLDER", help="where the copies go")
    share.add_argument("--stars", type=int, default=4, help="the fewest stars a file is shared with (default: 4)")
    share.add_argument("--picks", action="store_true", help="only what was picked, whatever its stars")
    share.add_argument("--tag", metavar="WORD", help="only what has this tag")
    share.add_argument("--prune", action="store_true",
                       help="take out what an earlier share put there and is no longer chosen")
    share.add_argument("--dry-run", dest="dry", action="store_true", help="say what would be copied, copy nothing")
    share.set_defaults(run=run_share)

    notice = commands.add_parser(
        "notice", help="say in each file's notes what the engine's database already knows of it",
        description="For every picture, recording and video at FOLDER (or one FILE), what the engine's tables hold "
                    "of it (who said each line, the voices heard, things seen, flags, shots kept, faces named) is "
                    "said in its notes file, beside it (photographs': the engine's store, unless --beside). No "
                    "model is run, and a file kept only in the cloud is never read. Run again, it says nothing "
                    "twice. See docs/MEDIA-NOTES.md.")
    notice.add_argument("target", metavar="FOLDER|FILE")
    notice.add_argument("--beside", action="store_true", default=None,
                        help="photographs' notes beside them, not in the engine's store")
    notice.add_argument("--dry-run", dest="dry", action="store_true", help="say what would be noted, write nothing")
    notice.set_defaults(run=run_notice)


def _count(number: int, one: str = "file") -> str:
    return f"{number} {one}{'' if number == 1 else 's'}"


def run_sweep(arguments: argparse.Namespace) -> int:
    from ..notes import floor

    try:
        told = floor.sweep(arguments.folder, below=arguments.below, back=arguments.back, floor=arguments.floor,
                           dry=arguments.dry)
    except floor.FloorError as error:
        print(f"media sweep: {error}", file=sys.stderr)
        return 1
    would = "would go" if told.dry else "went"
    for one in told.out:
        print(f"  to the floor  {one.media}  ({one.why})")
    for one in told.back:
        print(f"  back          {one.to}  ({one.why})")
    for media, why in told.left:
        print(f"  left          {media}: {why}")
    print(f"{_count(len(told.out))} {would} to {told.floor}, {len(told.back)} {'would come' if told.dry else 'came'}"
          f" back" + (f", {len(told.left)} left where they are" if told.left else "")
          + (" (a dry run: nothing moved)" if told.dry else ""))
    known = floor.tell_database(told)
    if known:
        print(f"the engine's database knows where {_count(known)} went")
    return 1 if told.left else 0


def run_share(arguments: argparse.Namespace) -> int:
    from ..notes import share

    try:
        told = share.share(arguments.folder, arguments.to, stars=arguments.stars, picks_only=arguments.picks,
                           tag=arguments.tag, prune=arguments.prune, dry=arguments.dry)
    except share.ShareError as error:
        print(f"media share: {error}", file=sys.stderr)
        return 1
    for target in told.copied:
        print(f"  {'would copy' if told.dry else 'copied'}  {target}")
    for target in told.pruned:
        print(f"  {'would take out' if told.dry else 'taken out'}  {target}")
    for target in told.stale:
        print(f"  no longer chosen  {target}")
    for path, why in told.left:
        print(f"  left  {path}: {why}")
    print(f"{_count(told.chosen)} chosen: {len(told.copied)} {'to copy' if told.dry else 'copied'}, {told.same} "
          f"there already" + (f", {len(told.pruned)} taken out" if told.pruned else "")
          + f", in {told.to}" + (" (a dry run: nothing copied)" if told.dry else ""))
    if told.stale:
        print(f"{_count(len(told.stale))} put there before {'is' if len(told.stale) == 1 else 'are'} no longer "
              "chosen: --prune takes them out")
    if told.unrated:
        print(f"{_count(told.unrated)} in the folder {'is' if told.unrated == 1 else 'are'} not rated yet, and "
              "not shared")
    print("No notes file was copied.")
    return 1 if told.left else 0


def run_view(arguments: argparse.Namespace) -> int:
    from ..notes import viewer

    folder = Path(arguments.folder).expanduser()
    if not folder.is_dir():
        return _fail(f"{folder}: not a folder")
    try:
        viewer.run(folder, port=arguments.port, open_page=not arguments.no_open)
    except viewer.ViewError as error:
        return _fail(str(error))
    return 0


def run_notice(arguments: argparse.Namespace) -> int:
    from ..notes import notice

    target = Path(arguments.target).expanduser()
    if not target.exists():
        return _fail(f"{target}: no such file or folder")
    told = notice.notice(target, beside=arguments.beside, dry=arguments.dry, say=print)
    print(f"{told.files} files, {told.known} known to the engine, {told.added} notes added"
          + (" (a dry run: nothing written)" if arguments.dry else ""))
    for one in told.unknown[:20]:
        print(f"  not noted: {one}")
    if len(told.unknown) > 20:
        print(f"  … and {len(told.unknown) - 20} more not known to the engine")
    return 0


def _fail(message: str) -> int:
    print(f"media notes: {message}", file=sys.stderr)
    return 1


def run_notes(arguments: argparse.Namespace) -> int:
    from ..notes import NotesError

    word = arguments.target if arguments.target in WORDS else None
    rest = list(arguments.more)
    try:
        if word == "add":
            if len(rest) != 2:
                return _fail("add takes a file and a kind: media notes add FILE KIND [--when …]")
            return _add(arguments, Path(rest[0]).expanduser(), rest[1])
        if word == "find":
            return _find(arguments, Path(rest[0]).expanduser() if rest else Path("."))
        if word in ("trace", "merge", "check", "index", "metadata"):
            if len(rest) != 1:
                return _fail(f"{word} takes one {'file' if word == 'trace' else 'file or folder'}")
            target = Path(rest[0]).expanduser()
            return {"trace": _trace, "merge": _merge, "check": _check, "index": _index,
                    "metadata": _metadata}[word](arguments, target)
        if rest:
            return _fail(f"one file at a time, or one of: {', '.join(WORDS)}")
        return _show(arguments, Path(arguments.target).expanduser())
    except NotesError as error:
        return _fail(str(error))
    except (ValueError, OSError) as error:
        return _fail(str(error))


# Words

def _person(note_value: Any, people: dict[str, str]) -> str:
    return people.get(note_value, note_value)


def summary(note: Any, people: dict[str, str] | None = None) -> str:
    """A note in a few words: what it says, of whom."""
    people = people or {}
    value = note.value or {}
    kind = note.kind
    parts: list[str] = []
    if kind == "verdict":
        said = str(value.get("value", ""))
        if value.get("stars"):
            said += f", {value['stars']} star{'s' if value['stars'] != 1 else ''}"
        if value.get("reasons"):
            said += ": " + "; ".join(value["reasons"])
        parts.append(said)
    elif kind == "rating":
        stars = value.get("stars")
        stars = int(stars) if isinstance(stars, float) and stars.is_integer() else stars
        parts.append(f"{stars} star{'s' if stars != 1 else ''}")
    elif kind == "metadata":
        fields = value.get("fields") or {}
        shown = [str(fields[name]) for name in ("make", "model", "lens", "taken") if fields.get(name)]
        parts.append(f"{value.get('source')}: " + (", ".join(shown) or f"{len(fields)} fields"))
    elif kind == "pair":
        parts.append(f"{_short(value.get('better'))} better than {_short(value.get('worse'))}")
    elif kind == "correction":
        what = value.get("what")
        parts.append(f"{what}: should be {_said(value.get('should'))}, was {_said(value.get('was'))}"
                     if "should" in value or "was" in value else str(what))
    elif kind == "quality":
        parts.append(f"{value.get('aspect')} {value.get('level')}")
    elif kind == "permission":
        parts.append({True: "may be shown", False: "may not be shown", "ask": "ask first"}.get(value.get("ok"), "?")
                     + (f" ({value['for']})" if value.get("for") else ""))
    elif kind == "withdraw":
        parts.append("withdraws " + ", ".join(note.withdraws))
    elif kind == "person":
        parts.append(" and ".join(name for name in ("seen", "heard") if value.get(name)) or "there")
    elif kind == "interest":
        parts.append(f"rank {value.get('rank', 1)}")
    elif kind == "moment" and value.get("verdict"):
        # a verdict on a cut, carried back to the footage it used
        said = f"{value.get('label')}: {value['verdict']}"
        if value.get("stars"):
            said += f", {value['stars']} star{'s' if value['stars'] != 1 else ''}"
        parts.append(said)
    else:
        for name in ("label", "text", "level", "aspect", "at", "reason", "word", "use", "place", "file", "where"):
            if name in value:
                parts.append(str(value[name]) if name != "at" or kind != "cut" else f"{value[name]} point")
                break
        else:
            rest = {key: one for key, one in value.items()}
            if rest:
                parts.append(json.dumps(rest, ensure_ascii=False))
        if kind == "camera" and "camera" in value:
            parts = [_short(value["camera"])]
    if note.who:
        parts.append(", ".join(_person(one, people) for one in note.who))
    if note.where:
        parts.append(_place(note.where))
    said = " ".join(part for part in parts if part)
    if note.sign == -1:
        said = "not: " + said if said else "not"
    if note.why:
        said += f" ({note.why})"
    return said


def _said(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _short(hash_: Any) -> str:
    return str(hash_)[:16] + "…" if isinstance(hash_, str) and len(hash_) > 16 else str(hash_)


def _place(where: dict[str, Any]) -> str:
    def fractions(values: list[float]) -> str:
        return ",".join(f"{one:.2f}".rstrip("0").rstrip(".") if one else "0" for one in values)

    head = f"on {_short(where['camera'])} " if where.get("camera") else ""
    if "box" in where:
        return head + f"[box {fractions(where['box'])}]"
    if "point" in where:
        return head + f"[at {fractions(where['point'])}]"
    if "track" in where:
        return head + f"[moving, {len(where['track'])} keys]"
    if "face" in where:
        return head + f"[{where['face']}]"
    if "crop" in where:
        return head + f"[{where['crop']['aspect']} crop {fractions(where['crop']['box'])}]"
    return head


def _who_said(note: Any) -> str:
    said = note.by + (f" for {note.for_}" if note.for_ else "")
    if note.sure is not None and note.sure != 1:
        said += f" ({note.sure:g})"
    if note.via:
        said += f", from {_short(note.via.get('from'))}"
    return said


def _stretches(spans: list[tuple[float, float]], note: Any) -> str:
    from ..notes import clocks

    if note.when is None and len(spans) == 1 and spans[0][0] == float("-inf") and spans[0][1] == float("inf"):
        return "whole"
    out = []
    for start, end in spans:
        if start == float("-inf"):
            out.append(f"..{clocks.clock(end)}")
        elif end == float("inf"):
            out.append(f"{clocks.clock(start)}..")
        else:
            out.append(clocks.stretch((start, end)))
    return ", ".join(out)


def _describe_subject(subject: dict[str, Any]) -> str:
    from ..notes import clocks

    bits = [subject.get("kind", "?")]
    if subject.get("seconds") is not None:
        bits.append(clocks.clock(subject["seconds"]))
    if subject.get("size"):
        bits.append(f"{subject['size'][0]}x{subject['size'][1]}")
    if subject.get("hash"):
        bits.append(_short(subject["hash"]))
    else:
        bits.append("no hash yet")
    return ", ".join(bits)


def _show(arguments: argparse.Namespace, media: Path) -> int:
    from ..notes import clocks, paths, store

    if media.name.endswith(paths.SUFFIX):
        media = paths.media_for(media)
    found = store.gather(media)
    if not found.files:
        if arguments.json:
            print(json.dumps({"file": str(media), "notes": None}))
            return 0
        print(f"{media.name}: no notes yet (add one with: media notes add {media} KIND)")
        return 0
    own = next((one for _, one in found.files if not one.is_group), None)
    subject = own.subject if own is not None else {"kind": paths.kind_of(media), "name": media.name,
                                                    **({"hash": found.hash} if found.hash else {})}
    origin = own.origin if own is not None else None
    people: dict[str, str] = {}
    for _, one in found.files:
        people.update(one.people)
    current = found.view()
    if arguments.json:
        print(json.dumps({
            "file": str(media), "hash": found.hash, "files": [str(path) for path, _ in found.files],
            "subject": subject, "origin": origin, "people": people,
            "view": current.to_json(),
            "notes": [dict(note.to_json(), **({"file": str(found.came_from[note.id])}
                                              if found.came_from[note.id] != found.files[0][0] else {}))
                      for note in found.notes],
        }, ensure_ascii=False, indent=2))
        return 0
    print(f"{subject.get('name') or media.name}  {_describe_subject(subject)}")
    print("notes in: " + ", ".join(str(path) for path, _ in found.files))
    if origin:
        print(f"made by {origin.get('made_by')}" + (f" on {origin['at'][:10]}" if origin.get("at") else "") + ", from:")
        for source in origin.get("from") or []:
            spans = ", ".join(clocks.stretch(span["src"]) for span in source.get("spans") or [])
            print(f"  {source.get('name') or '?'}  {source.get('role') or ''}  {spans or 'whole'}  "
                  f"{_short(source.get('hash'))}".rstrip())
    if arguments.log:
        print(f"every note ({len(found.notes)}), oldest first:")
        for note in found.notes:
            taken = ""
            if note.replaces:
                taken += f" replaces {', '.join(note.replaces)}"
            print(f"  {note.id}  {note.at[:19]}  {note.kind:<11} {_stretches([_interval(note)], note):<16} "
                  f"{summary(note, people)}  - {_who_said(note)}{taken}")
        return 0
    gone = len(current.withdrawn) + len(current.replaced)
    print(f"now: {len(current.standing)} standing, {len(current.overruled)} overruled, {gone} withdrawn or replaced")
    for one in sorted(current.standing, key=lambda one: (one.spans[0][0], one.note.kind)):
        print(f"  {_stretches(one.spans, one.note):<20} {one.note.kind:<11} {summary(one.note, people)}"
              f"  - {_who_said(one.note)}")
    if current.disagreements:
        print("disagreements (a model people keep overruling is something to learn from):")
        for one in current.disagreements:
            where = "whole" if one.when[0] == float("-inf") and one.when[1] == float("inf") else \
                _stretches([one.when], one.loser)
            print(f"  {where:<20} {one.kind:<11} {one.winner.author} over {one.loser.author}")
    return 0


def _interval(note: Any) -> tuple[float, float]:
    return (float("-inf"), float("inf")) if note.when is None else note.when


# Adding

def _numbers(text: str, count: int, what: str) -> list[float]:
    try:
        values = [float(one) for one in text.split(",")]
    except ValueError:
        raise ValueError(f"{what} is {count} numbers with commas between: {text!r}") from None
    if len(values) != count:
        raise ValueError(f"{what} is {count} numbers with commas between: {text!r}")
    return values


def _person_id(name: str, people: dict[str, str]) -> str:
    if ":" in name:
        return name
    for key, said in people.items():
        if said.lower() == name.lower():
            return key
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError(f"{name!r} is not a name")
    return f"persona:{slug}"


def default_by() -> str:
    from ..notes.store import person

    return person()


def _add(arguments: argparse.Namespace, media: Path, kind: str) -> int:
    from ..notes import clocks, paths, store

    if media.name.endswith(paths.SUFFIX):
        media = paths.media_for(media)
    if not media.exists():
        return _fail(f"{media}: no such file")
    value: dict[str, Any] = {}
    if arguments.value:
        try:
            value = json.loads(arguments.value)
        except json.JSONDecodeError as error:
            return _fail(f"--value is not JSON: {error.msg}")
        if not isinstance(value, dict):
            return _fail("--value is a JSON object: '{\"label\": \"opening\"}'")
    if arguments.label:
        value["label"] = arguments.label
    if arguments.stars is not None:
        value["stars"] = arguments.stars
    if arguments.text:
        value["text"] = arguments.text
    when = None
    if arguments.when and arguments.at:
        return _fail("--when or --at, not both")
    if arguments.when:
        when = list(clocks.span(arguments.when))
    elif arguments.at:
        moment = clocks.seconds(arguments.at)
        when = [moment, moment]
    where: dict[str, Any] | None = None
    if arguments.box and arguments.point:
        return _fail("--box or --point, not both")
    if arguments.box:
        where = {"box": _numbers(arguments.box, 4, "--box")}
    elif arguments.point:
        where = {"point": _numbers(arguments.point, 2, "--point")}
    if arguments.camera:
        if where is None:
            return _fail("--camera says which camera a --box or --point is on")
        where["camera"] = arguments.camera
    sign = None
    if arguments.sign is not None:
        signs = {"+": 1, "-": -1, "+1": 1, "-1": -1, "1": 1}
        if arguments.sign not in signs:
            return _fail("--sign is + or -")
        sign = signs[arguments.sign]
    people: dict[str, str] = {}
    here = paths.beside(media)
    if here.exists():
        people = store.read(here).people
    by = arguments.by or default_by()
    if not by.startswith(("person:", "model:", "rule:", "engine:", "app:")):
        by = f"person:{by}"
    made = store.note(by, kind, when=when, where=where, who=[_person_id(one, people) for one in arguments.who],
                      value=value, sign=sign, sure=arguments.sure, why=arguments.why,
                      replaces=arguments.replaces or None, withdraws=arguments.withdraws or None)
    done = store.add(media, made, flow=arguments.flow, near=[Path(one).expanduser() for one in arguments.near])
    print(f"added {kind} {made['id']} to {done.path}")
    for copy in done.copies:
        print(f"  and {copy.added} note{'s' if copy.added != 1 else ''} to {copy.path} (it was made from that)")
    for line in done.unsure:
        print(f"  unsure: {line}")
    return 0


# Finding

def _matches(note: Any, arguments: argparse.Namespace, people: dict[str, str]) -> bool:
    if arguments.kind and note.kind != arguments.kind:
        return False
    for wanted in arguments.who:
        wanted = wanted.lower()
        named = [one.lower() for one in note.who] + [people.get(one, "").lower() for one in note.who]
        if not any(wanted in one for one in named):
            return False
    if arguments.stars is not None:
        stars = note.value.get("stars")
        if not (isinstance(stars, (int, float)) and not isinstance(stars, bool) and stars >= arguments.stars):
            return False
    if arguments.label:
        said = json.dumps(note.value, ensure_ascii=False).lower()
        if arguments.label.lower() not in said:
            return False
    return True


def _find(arguments: argparse.Namespace, folder: Path) -> int:
    from ..notes import NotesError, paths, store, view

    if not folder.is_dir():
        return _fail(f"{folder}: not a folder")
    hits: list[dict[str, Any]] = []
    broken = []
    for path in paths.walk(folder):
        try:
            notes = store.read(path)
        except NotesError as error:
            broken.append(f"{path}: {error.problems[0]}")
            continue
        for one in view(notes).standing:
            if _matches(one.note, arguments, notes.people):
                hits.append({"file": path, "notes": notes, "standing": one})
    if arguments.json:
        print(json.dumps([{"notes_file": str(hit["file"]), "subject": hit["notes"].subject,
                           "note": hit["standing"].note.to_json()} for hit in hits], ensure_ascii=False, indent=2))
    else:
        for hit in hits:
            one, notes = hit["standing"], hit["notes"]
            stored = notes.hash is not None and hit["file"] == paths.in_store(notes.hash)
            name = f"{notes.name or notes.hash} (in the engine's store)" if stored else paths.media_for(hit["file"])
            print(f"{name}  {_stretches(one.spans, one.note)}  {one.note.kind}  {summary(one.note, notes.people)}"
                  f"  - {_who_said(one.note)}")
        print(f"{len(hits)} note{'s' if len(hits) != 1 else ''} found", file=sys.stderr)
    for line in broken:
        print(f"media notes: skipped {line}", file=sys.stderr)
    return 0


# What a file says of itself

def _metadata(arguments: argparse.Namespace, target: Path) -> int:
    from ..notes import metadata

    if not target.exists():
        return _fail(f"{target}: no such file or folder")
    told = metadata.note_all(target, gps=arguments.gps, dry=arguments.dry_run, say=print)
    print(f"{told.files} file{'s' if told.files != 1 else ''}, {told.added} note{'s' if told.added != 1 else ''} "
          "added" + (" (a dry run: nothing written)" if arguments.dry_run else ""))
    for line in told.skipped[:20]:
        print(f"  not read: {line}")
    if len(told.skipped) > 20:
        print(f"  … and {len(told.skipped) - 20} more not read")
    return 0


# Tracing

def _trace(arguments: argparse.Namespace, media: Path) -> int:
    from ..notes import NotesError, paths, store

    if media.name.endswith(paths.SUFFIX):
        media = paths.media_for(media)
    found = store.gather(media, groups=False)
    hash_ = found.hash
    print(f"{media.name}  {_short(hash_) if hash_ else 'no hash yet'}")
    if found.main is not None and found.main.origin:
        _trace_up(found.main, media.parent, [Path(one).expanduser() for one in arguments.within], "  ", set(), 0)
    else:
        print("  an original: made from nothing the notes know of")
    if not hash_:
        return 0
    folders = [media.parent, *[Path(one).expanduser() for one in arguments.within]]
    children = []
    seen: set[Path] = set()
    for folder in folders:
        for path in paths.walk(folder):
            if path in seen:
                continue
            seen.add(path)
            try:
                notes = store.read(path)
            except NotesError:
                continue
            for source in (notes.origin or {}).get("from") or []:
                if source.get("hash") == hash_:
                    children.append((path, notes, source))
                    break
    if children:
        print("made from it:")
        for path, notes, source in children:
            made = paths.media_for(path)
            here = "here" if made.exists() else "not here"
            print(f"  {notes.name or made.name}  as {source.get('role') or '?'}  {made} ({here})")
    else:
        print(f"made from it: nothing found in {', '.join(str(one) for one in folders)}")
    return 0


def _trace_up(notes: Any, folder: Path, near: list[Path], indent: str, seen: set[str], depth: int) -> None:
    from ..notes import paths, store

    origin = notes.origin
    print(f"{indent}made by {origin.get('made_by')}" + (f" on {origin['at'][:10]}" if origin.get("at") else "")
          + ", from:")
    for source in origin.get("from") or []:
        hash_ = source.get("hash")
        if not hash_:
            print(f"{indent}  {source.get('name')}  ({source.get('role') or '?'}): no hash")
            continue
        where, _, unsure = store.locate(source, [folder, *near])
        media = paths.media_for(where)
        if where == paths.in_store(hash_):
            said = "not found here; its notes are in the engine's store" if where.exists() else "not found here"
        else:
            said = str(media) + (" (unsure: only in the cloud)" if unsure else "")
        print(f"{indent}  {source.get('name') or '?'}  ({source.get('role') or '?'})  {_short(hash_)}  {said}")
        if where.exists() and hash_ not in seen and depth < 6:
            seen.add(hash_)
            try:
                parent = store.read(where)
            except Exception:  # noqa: BLE001 - a broken file further up is said, not raised
                print(f"{indent}    (its notes file could not be read)")
                continue
            if parent.origin:
                _trace_up(parent, where.parent, near, indent + "    ", seen, depth + 1)


# Merging, checking, indexing

def _merge(arguments: argparse.Namespace, folder: Path) -> int:
    from ..notes import paths, store

    if not folder.exists():
        return _fail(f"{folder}: no such folder")
    copies = list(paths.walk(folder, conflicted=True)) if folder.is_dir() else [folder]
    if not copies:
        print(f"no conflicted copies of notes files under {folder}")
        return 0
    for copy in copies:
        original = paths.conflicted_original(copy)
        if arguments.dry_run:
            print(f"would merge {copy.name} into {original.name}")
            continue
        done = store.merge(copy)
        line = f"merged {copy.name} into {original.name}: {done.added} note{'s' if done.added != 1 else ''} added"
        if done.clashes:
            line += f"; {len(done.clashes)} id{'s' if len(done.clashes) != 1 else ''} said differently, the file's kept"
        print(line)
    return 0


def _check(arguments: argparse.Namespace, target: Path) -> int:
    from ..notes import NotesError, paths, store, warnings

    if target.is_dir():
        files = list(paths.walk(target))
        conflicted = list(paths.walk(target, conflicted=True))
    elif target.exists():
        files, conflicted = [target if target.name.endswith(".json") else paths.beside(target)], []
    else:
        return _fail(f"{target}: no such file or folder")
    report = []
    bad = 0
    for path in files:
        try:
            notes = store.read(path)
        except NotesError as error:
            bad += 1
            report.append({"file": str(path), "ok": False, "problems": error.problems})
            continue
        except OSError as error:
            bad += 1
            report.append({"file": str(path), "ok": False, "problems": [str(error)]})
            continue
        size = path.stat().st_size
        said = warnings(notes)
        if size > store.LIMIT:
            said.append(f"$: {size:,} bytes, over the {store.LIMIT:,} a notes file may hold")
        report.append({"file": str(path), "ok": True, "notes": len(notes.notes), "warnings": said})
    for copy in conflicted:
        report.append({"file": str(copy), "ok": True, "warnings": ["a conflicted copy: media notes merge folds it in"]})
    if arguments.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for one in report:
            if one["ok"]:
                count = f"{one['notes']} notes" if "notes" in one else ""
                print(f"ok   {one['file']}  {count}".rstrip())
                for line in one.get("warnings", []):
                    print(f"     {line}")
            else:
                print(f"BAD  {one['file']}")
                for line in one["problems"]:
                    print(f"     {line}")
        if not report:
            print(f"no notes files under {target}")
    return 1 if bad else 0


def _index(arguments: argparse.Namespace, folder: Path) -> int:
    from ..notes import index, paths

    if not folder.exists():
        return _fail(f"{folder}: no such folder")
    why = index.ready()
    if why is not None:
        print(f"media notes: nothing indexed: {why}. The notes files are the record; the index can be made later.")
        return 0
    files = list(paths.walk(folder)) if folder.is_dir() else [folder]
    told = index.index(files)
    print(f"indexed {told.notes} note{'s' if told.notes != 1 else ''} from {told.files} file"
          f"{'s' if told.files != 1 else ''} into media.notes")
    for line in told.skipped:
        print(f"  skipped {line}")
    return 0
