"""`media photos` and `media faces`: a collection of photographs dated, its people named, and put in order."""

from __future__ import annotations

import argparse
from pathlib import Path


def register(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "photos", help="put photographs on record, date them, go through them on a page and put them in order",
        description="A collection of photographs, most often old and in no order: put on record where it is, "
                    "dated from the camera, the file name or the folder, its faces found and grouped, and then "
                    "gone through on a page that names faces and fixes dates. Photographs are copied or renamed "
                    "only when asked, and every move can be put back.")
    actions = command.add_subparsers(dest="action", required=True, metavar="action")

    action = actions.add_parser(
        "add", help="put every photograph in a folder on record, dated, with its faces found and grouped",
        description="Put every photograph in a folder (and the folders in it) on record, read when each was "
                    "taken, find the faces in each, group the faces that look like one person and offer each "
                    "the person it is most like, of those already named. Photographs stay where they are. A "
                    "folder already added is gone over again quickly: only what is new is looked at.")
    action.add_argument("folder", type=Path)
    action.add_argument("--project", help="a label that groups these photographs")
    action.set_defaults(run=run_add)

    action = actions.add_parser(
        "serve", help="a page on this machine to go through the photographs, name faces and fix dates",
        description="Serve a page on this machine, and open it: every photograph in the order it was taken, "
                    "the faces in each to name, the groups of faces nobody has named, each person's suggested "
                    "faces to confirm with a key, and everything that sorts, copies or renames them, each shown "
                    "on a card before a file is moved and put back from the page's history. It is served to "
                    "this machine only. Stop it with Ctrl-C.")
    action.add_argument("--port", type=int, default=8790, help="the port to serve on (default: 8790)")
    action.add_argument("--no-open", action="store_true", help="do not open the page in a browser")
    action.add_argument("--beside", action="store_true", default=None,
                        help="say faces named on the page in notes beside each photograph, not in the engine's "
                             "store (CONSTRUCTIVE_MEDIA_PHOTO_NOTES)")
    action.set_defaults(run=run_serve)

    action = actions.add_parser(
        "dates", help="read when every photograph was taken again, and list them",
        description="Read every photograph's date again, from the camera, the file name, the folders it is "
                    "in or the file, in that order, and list each with where its date came from. A date a "
                    "person gave is kept.")
    action.add_argument("match", nargs="?", help="only photographs whose path matches this")
    action.set_defaults(run=run_dates)

    action = actions.add_parser(
        "date", help="say when photographs were taken",
        description="Say when photographs were taken, as finely as is known: 1987, 1987-12, 1987-12-25, "
                    "Dec 1987 or 1980s. It is kept over anything the files say. --clear takes it back.")
    action.add_argument("match", help="the photographs whose path matches this")
    action.add_argument("when", nargs="?", help="when they were taken")
    action.add_argument("--clear", action="store_true", help="take back the date a person gave")
    action.set_defaults(run=run_date)

    action = actions.add_parser(
        "organize", help="copy or rename photographs by when they were taken and who is in them",
        description="Show where each photograph would go, named by a pattern: by default "
                    "'{year}/{date} {people} {name}' when copying and '{date} {people} {name}' when renaming. "
                    "Nothing is changed without --apply. Copying (--into FOLDER) leaves the originals as they "
                    "are; --rename renames them where they are. Each --apply is a batch that `media photos "
                    "undo` puts back. A pattern can hold {year} {month} {day} {date} {time} {people} {name} "
                    "{folder} and {camera}.")
    action.add_argument("--into", type=Path, metavar="FOLDER", help="copy into this folder")
    action.add_argument("--rename", action="store_true", help="rename the photographs where they are")
    action.add_argument("--pattern", help="how to name each photograph")
    action.add_argument("--match", help="only photographs whose path matches this")
    action.add_argument("--who", help="only photographs this person is in")
    action.add_argument("--apply", action="store_true", help="do it, rather than show what would be done")
    action.add_argument("--show", type=int, default=30, metavar="N",
                        help="how many planned moves to show (default: 30)")
    action.set_defaults(run=run_organize)

    action = actions.add_parser(
        "undo", help="put back a batch of photographs copied or renamed",
        description="Put back the latest batch of `media photos organize --apply`, or the batch named: a "
                    "rename is renamed back and a copy is removed, unless it has been changed since. With "
                    "--list, list the batches.")
    action.add_argument("batch", nargs="?", help="the batch, or the start of its id")
    action.add_argument("--list", action="store_true", help="list the batches")
    action.set_defaults(run=run_undo)

    action = actions.add_parser(
        "done", help="say photographs have been gone through, so they can be sorted",
        description="Say photographs have been gone through: their faces named or set aside, their date set "
                    "or let be. --ready marks every photograph whose clear faces are all named or set aside "
                    "and that has at least one named (--all-ready: or none). --not takes it back.")
    action.add_argument("match", nargs="?", help="the photographs whose path matches this")
    action.add_argument("--ready", action="store_true", help="every photograph ready, with a named face")
    action.add_argument("--all-ready", action="store_true", help="every photograph ready, named faces or not")
    action.add_argument("--not", dest="undone", action="store_true", help="say they are not done after all")
    action.set_defaults(run=run_done)

    action = actions.add_parser(
        "sort", help="move done photographs into a sorted folder, each named for when and who",
        description="Show where each photograph marked done would go: into FOLDER, in a folder for its year, "
                    "named '{date}-{first}-{id}', as 2005-04-09-Ada-Ben-Cy-+2-9f2c41ab07.jpg: up to three "
                    "people's first names (or the short name each is given) and the photograph's lasting id. "
                    "Other files of the same photograph are moved into Duplicates beside FOLDER, never "
                    "deleted. Nothing is changed without --apply, and `media photos undo` puts a sort back. "
                    "A photograph sorted is renamed where it is when who is in it or its date changes.")
    action.add_argument("into", type=Path, metavar="FOLDER", help="the sorted folder")
    action.add_argument("--apply", action="store_true", help="do it, rather than show what would be done")
    action.add_argument("--show", type=int, default=30, metavar="N", help="how many moves to show (default: 30)")
    action.set_defaults(run=run_sort)

    action = actions.add_parser(
        "short", help="say what a person is called in file names",
        description="Say what a person is called in sorted file names: letters, digits and hyphens, as Dave "
                    "or David-D. With no name, they are called by their first name again. Sorted photographs "
                    "of them are renamed.")
    action.add_argument("who", help="the person's name or slug")
    action.add_argument("short", nargs="?", help="what to call them")
    action.set_defaults(run=run_short)

    action = actions.add_parser(
        "export", help="write every name, date and done mark a person gave to one file",
        description="Write everything a person said of the photographs to one file, each photograph known by "
                    "its whole file's hash: the people, the dates people gave, which are done, and each face "
                    "named or set aside with its box. Put it anywhere; `media photos import` puts it back on "
                    "the same photographs wherever they are, after `media photos add`.")
    action.add_argument("file", type=Path)
    action.set_defaults(run=run_export)

    action = actions.add_parser(
        "import", help="put back what an export says onto the photographs on record",
        description="Put back names, dates and done marks from `media photos export`, onto the photographs on "
                    "record with the same hash. Add the photographs first with `media photos add`.")
    action.add_argument("file", type=Path)
    action.set_defaults(run=run_import)

    action = actions.add_parser(
        "alike", help="find photographs that are one picture kept more than once, and keep the best copy",
        description="Find photographs that are one picture kept more than once though their files differ: a "
                    "print scanned twice, a smaller copy, a JPEG saved from a TIFF. Each is fingerprinted by how "
                    "it looks, at every quarter turn, and pairs are checked by their edges. Lists each set, sure "
                    "or maybe, with the best copy starred and why. --keep-sure keeps the starred copy of every "
                    "sure set whose copies do not differ: it gets the others' names, dates and done marks, and "
                    "the others are moved --aside into a folder or to the --trash, and taken off record. "
                    "`media photos undo` puts them back.")
    action.add_argument("--find", action="store_true", help="look for look-alikes first (fingerprints what is new)")
    action.add_argument("--keep-sure", action="store_true", help="keep the starred copy of every sure set")
    where = action.add_mutually_exclusive_group()
    where.add_argument("--aside", type=Path, metavar="FOLDER", help="move the other copies into this folder")
    where.add_argument("--trash", action="store_true", help="move the other copies to the trash")
    action.add_argument("--show", type=int, default=20, metavar="N", help="how many sets to list (default: 20)")
    action.set_defaults(run=run_alike)

    action = actions.add_parser(
        "empty", help="move a folder of duplicate copies to the trash, each checked to be a copy kept elsewhere",
        description="Move every file in a folder of copies (Duplicates) to the trash, but only those whose whole "
                    "hash is that of a photograph kept elsewhere, or of a lesser copy set aside for one. Anything "
                    "else is left, and said why. Nothing moves without --apply.")
    action.add_argument("folder", type=Path)
    action.add_argument("--apply", action="store_true", help="do it, rather than say what would be done")
    action.set_defaults(run=run_empty)

    command = commands.add_parser(
        "faces", help="find, group and name the faces in photographs",
        description="The faces in photographs on record: found and put into numbers by a model, grouped when "
                    "they look like one person, and named by a person. Every named face is kept as an example, "
                    "and each unnamed face is offered the person it is most like, for a person to confirm. "
                    "`media photos serve` does all of this on a page.")
    actions = command.add_subparsers(dest="action", required=True, metavar="action")

    action = actions.add_parser("find", help="find the faces in photographs not yet looked at",
                                description="Find the faces in every photograph on record not yet looked at by "
                                            "the face model. Names given to faces found before are kept.")
    action.add_argument("match", nargs="?", help="only photographs whose path matches this")
    action.add_argument("--again", action="store_true", help="look at photographs already looked at")
    action.add_argument("--adapter", help="the face finder to use (default: the configured one)")
    action.set_defaults(run=run_find)

    action = actions.add_parser("group", help="group the faces nobody has named by who they look like")
    action.set_defaults(run=run_group)

    action = actions.add_parser("suggest", help="offer every unnamed face the person it is most like")
    action.set_defaults(run=run_suggest)

    action = actions.add_parser("people", help="list everyone with faces named, and the groups still to name")
    action.set_defaults(run=run_people)

    action = actions.add_parser(
        "name", help="say whose the faces of a group are, or one face's",
        description="Say whose the faces of a group are (by its number, from `media faces people`), or one "
                    "face's (by its id). With --new, someone not yet known is added.")
    action.add_argument("which", help="a group's number, or a face's id")
    action.add_argument("who", help="the person's name or slug")
    action.add_argument("--new", action="store_true", help="add the person if nobody has that name yet")
    action.add_argument("--beside", action="store_true", default=None,
                        help="say it in notes beside each photograph, not in the engine's store "
                             "(CONSTRUCTIVE_MEDIA_PHOTO_NOTES)")
    action.set_defaults(run=run_name)


def _say(line: str) -> None:
    print(line, flush=True)


def run_add(arguments: argparse.Namespace) -> int:
    from .. import photos

    added = photos.add(arguments.folder, arguments.project, say=_say)
    for line in added.failed[:20]:
        print(f"  failed       {line}")
    print(f"{added.files} photographs, {added.faces} faces found, {added.groups} groups to name, "
          f"{added.suggested} faces suggested. Next: media photos serve")
    return 1 if added.failed and len(added.failed) == added.files else 0


def run_serve(arguments: argparse.Namespace) -> int:
    from ..photos import serve

    serve.run(port=arguments.port, open_page=not arguments.no_open, say=_say, beside=arguments.beside)
    return 0


def run_dates(arguments: argparse.Namespace) -> int:
    from ..photos import dates

    found = dates.date_all(arguments.match)
    sources: dict[str, int] = {}
    for name, when in found:
        print(f"  {when.label() if when else 'undated':<18} {when.source if when else '':<9} {name}")
        key = when.source if when else "undated"
        sources[key] = sources.get(key, 0) + 1
    print(f"{len(found)} photographs: " + ", ".join(f"{n} from the {k}" if k != "undated" else f"{n} undated"
                                                   for k, n in sorted(sources.items())))
    return 0


def run_date(arguments: argparse.Namespace) -> int:
    from .. import db
    from ..photos import PhotoError, dates

    if not arguments.clear and not arguments.when:
        raise PhotoError("say when they were taken, or --clear to take back a date a person gave")
    try:
        when = None if arguments.clear else dates.parse(arguments.when)
    except ValueError as error:
        raise PhotoError(str(error)) from error
    cur = db.cursor()
    cur.execute("SELECT id FROM media.assets WHERE medium = 'image' AND path ~* %s", (arguments.match,))
    ids = [row[0] for row in cur.fetchall()]
    if not ids:
        raise PhotoError(f"no photograph on record matches {arguments.match!r}")
    changed = dates.set_by_person(ids, when)
    print(f"{changed} photographs {'now have no date a person gave' if when is None else 'taken ' + when.label()}")
    return 0


def run_organize(arguments: argparse.Namespace) -> int:
    from ..photos import organize

    moves = organize.plan(into=arguments.into, pattern=arguments.pattern, rename=arguments.rename,
                          match=arguments.match, who=arguments.who)
    if not moves:
        print("nothing to move: every photograph already has the name the pattern gives it")
        return 0
    for move in moves[:arguments.show]:
        target = move.target.name if arguments.rename else move.target.relative_to(arguments.into.expanduser().resolve())
        print(f"  {move.source.name:<28} -> {target}")
    if len(moves) > arguments.show:
        print(f"  ... and {len(moves) - arguments.show} more")
    if not arguments.apply:
        print(f"{len(moves)} photographs would be {'renamed' if arguments.rename else 'copied'}. "
              "Nothing was changed: add --apply to do it.")
        return 0
    done = organize.apply(moves, rename=arguments.rename)
    for source, why in done.failed:
        print(f"  failed       {source.name}: {why}")
    print(f"{done.moved} photographs {'renamed' if arguments.rename else 'copied'} as batch {str(done.batch)[:8]}. "
          "To put them back: media photos undo")
    return 1 if done.failed else 0


def run_undo(arguments: argparse.Namespace) -> int:
    from ..photos import organize

    if arguments.list:
        for batch in organize.batches():
            state = "put back" if batch.undone else ""
            print(f"  {str(batch.batch)[:8]}  {batch.done_at:%Y-%m-%d %H:%M}  {batch.mode:<6} {batch.files:>6} files  "
                  f"{state}")
        return 0
    batch, undone, failed = organize.undo(arguments.batch)
    for target, why in failed:
        print(f"  left         {target}: {why}")
    print(f"{undone} photographs of batch {str(batch)[:8]} put back")
    return 1 if failed else 0


def run_find(arguments: argparse.Namespace) -> int:
    from ..faces import finder, store

    using = finder(arguments.adapter)

    def progress(looked: store.Looked, number: int, total: int) -> None:
        if looked.error:
            print(f"  failed       {looked.name}: {looked.error}")
        elif number % 25 == 0 or number == total:
            print(f"  looked at {number} of {total}", flush=True)

    looked = store.look(arguments.match, again=arguments.again, using=using, progress=progress)
    print(f"{sum(item.faces for item in looked)} faces in {len(looked)} photographs, by {using.model}")
    return 0


def run_group(arguments: argparse.Namespace) -> int:
    from ..faces import store

    sizes = store.group()
    print(f"{len(sizes)} groups of faces to name" + (f", the largest of {sizes[0]}" if sizes else ""))
    return 0


def run_suggest(arguments: argparse.Namespace) -> int:
    from ..faces import store

    print(f"{store.suggest()} faces offered someone, to confirm")
    return 0


def run_people(arguments: argparse.Namespace) -> int:
    from ..faces import store

    people = store.people()
    for person in people:
        print(f"  {person.name:<28} {person.faces:>5} named  {person.suggested:>5} suggested")
    groups = store.groups()
    for group in groups[:30]:
        like = f"  looks like {group.like}" if group.like else ""
        print(f"  group {group.number:<5} {group.faces:>5} faces{like}")
    if len(groups) > 30:
        print(f"  ... and {len(groups) - 30} more groups")
    print(f"{len(people)} people, {len(groups)} groups to name")
    return 0


def run_name(arguments: argparse.Namespace) -> int:
    from ..faces import store

    if arguments.which.isdigit():
        named = store.name_group(int(arguments.which), arguments.who, new=arguments.new, beside=arguments.beside)
    else:
        named = store.name_faces([arguments.which], arguments.who, new=arguments.new, beside=arguments.beside)
    suggested = store.suggest()
    print(f"{named} faces are {arguments.who}'s; {suggested} faces offered someone, to confirm")
    return 0


def run_done(arguments: argparse.Namespace) -> int:
    from .. import db
    from ..photos import PhotoError, sorting

    if arguments.ready or arguments.all_ready:
        ids = sorting.ready(named_only=not arguments.all_ready)
    elif arguments.match:
        cur = db.cursor()
        cur.execute("SELECT id FROM media.assets WHERE medium = 'image' AND path ~* %s", (arguments.match,))
        ids = [row[0] for row in cur.fetchall()]
    else:
        raise PhotoError("say which photographs: a path to match, or --ready")
    changed = sorting.mark_done(ids, not arguments.undone)
    print(f"{changed} photographs {'not ' if arguments.undone else ''}done. Next: media photos sort FOLDER")
    return 0


def run_sort(arguments: argparse.Namespace) -> int:
    from ..photos import sorting

    steps = sorting.plan(arguments.into) + sorting.stale()
    if not steps:
        print("nothing to sort: mark photographs done first (media photos done, or on the page)")
        return 0
    root = arguments.into.expanduser().resolve()
    for step in steps[:arguments.show]:
        where = step.target.relative_to(root.parent) if root.parent in step.target.parents else step.target
        print(f"  {step.mode:<6} {step.source.name:<28} -> {where}")
    if len(steps) > arguments.show:
        print(f"  ... and {len(steps) - arguments.show} more")
    counts = {mode: sum(step.mode == mode for step in steps) for mode in ("sort", "rename", "aside")}
    if not arguments.apply:
        print(f"{counts['sort']} photographs would be sorted, {counts['rename']} renamed and {counts['aside']} "
              "other files set aside. Nothing was changed: add --apply to do it.")
        return 0
    done = sorting.apply(steps, arguments.into)
    for source, why in done.failed:
        print(f"  failed       {source}: {why}")
    print(f"{done.sorted} sorted, {done.renamed} renamed, {done.aside} set aside as batch {str(done.batch)[:8]}. "
          "To put them back: media photos undo")
    return 1 if done.failed else 0


def run_short(arguments: argparse.Namespace) -> int:
    from ..faces import store
    from ..photos import sorting

    person = store._person(arguments.who, False)
    short = sorting.set_short_name(person, arguments.short)
    steps = sorting.stale()
    renamed = sorting.apply(steps).renamed if steps else 0
    print(f"{arguments.who} is {short} in file names; {renamed} sorted photographs renamed")
    return 0


def run_export(arguments: argparse.Namespace) -> int:
    from ..photos import sorting

    written = sorting.export(arguments.file)
    print(f"{written} photographs written to {arguments.file}")
    return 0


def run_import(arguments: argparse.Namespace) -> int:
    from ..photos import sorting

    done = sorting.import_(arguments.file)
    print(f"{done.photos} photographs found by their hash ({done.unknown} not on record): {done.named} faces "
          f"named, {done.drawn} drawn")
    return 0


def run_alike(arguments: argparse.Namespace) -> int:
    from ..photos import PhotoError, alike

    if arguments.find:
        found = alike.find(say=_say)
        print(f"{found.pairs} pairs look alike, {found.sure} surely ({found.fingerprinted} photographs fingerprinted)")
    sets = alike.sets()
    for each in sets[:arguments.show]:
        flags = ("sure" if each.sure else "maybe") + (", they differ a little" if each.differ else "")
        print(f"  set {each.number} ({flags})")
        for copy in each.copies:
            star = "*" if copy.id == each.best else " "
            why = f"  [{', '.join(copy.reasons)}]" if copy.reasons else ""
            print(f"   {star} {copy.width}x{copy.height} {copy.bytes // 1000:>6} KB  {Path(copy.path).name}{why}")
    if len(sets) > arguments.show:
        print(f"  ... and {len(sets) - arguments.show} more sets")
    if not arguments.keep_sure:
        sure = sum(each.sure and not each.differ for each in sets)
        print(f"{len(sets)} sets, {sure} sure. Keep the starred copy of the sure ones with --keep-sure and --aside "
              "FOLDER or --trash, or choose on the page (media photos serve, Look-alikes).")
        return 0
    if not arguments.trash and arguments.aside is None:
        raise PhotoError("say where the other copies go: --aside FOLDER or --trash")
    kept = [alike.keep(each.best, [copy.id for copy in each.copies], aside=arguments.aside, trash=arguments.trash)
            for each in sets if each.sure and not each.differ]
    for done in kept:
        for source, why in done.failed:
            print(f"  failed       {source}: {why}")
    print(f"{len(kept)} sets settled: {sum(d.files for d in kept)} files "
          f"{'in the trash' if arguments.trash else 'set aside'}, {sum(d.names for d in kept)} names carried over. "
          "To put them back: media photos undo")
    return 0


def run_empty(arguments: argparse.Namespace) -> int:
    from ..photos import alike

    done = alike.empty(arguments.folder, apply=arguments.apply)
    for path, why in done.kept[:20]:
        print(f"  left         {Path(path).name}: {why}")
    if not arguments.apply:
        print(f"{done.trashed} files would go to the trash, {len(done.kept)} left. Nothing was changed: add --apply.")
        return 0
    print(f"{done.trashed} files moved to the trash, {len(done.kept)} left. To put them back: media photos undo")
    return 0
