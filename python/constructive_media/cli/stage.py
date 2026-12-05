"""Commands for the stage: a render watched as a page, and filmed."""

from __future__ import annotations

import argparse
import signal
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


@contextmanager
def stopped_from_outside() -> Iterator[None]:
    """SIGTERM and SIGHUP (a `kill`, a closed terminal) stop the command as Ctrl-C does: by raising, so what it is
    working in is removed on the way out. Outside the main thread nothing changes."""
    def stop(number: int, frame: Any) -> None:
        raise SystemExit(128 + number)

    earlier = {}
    try:
        for number in (signal.SIGTERM, getattr(signal, "SIGHUP", None)):
            if number is not None:
                earlier[number] = signal.signal(number, stop)
    except ValueError:   # not the main thread: signals are not ours to take
        pass
    try:
        yield
    finally:
        for number, handler in earlier.items():
            signal.signal(number, handler)


def register(commands: Any) -> None:
    command = commands.add_parser(
        "film", help="film the page that follows a render, as a video",
        description="Turn a render into a video. The page is opened in a browser with no window and run "
                    "against the render's clock: it shows each slide where the script's `[slide …]` falls, "
                    "reveals its steps, draws whoever is speaking as `[speakers …]` asks, and each "
                    "`[video …]` clip is put in from its own frames. The sound goes under it. Filming is in "
                    "real time. Beside the film go its words (FILM.words.json, kept by `media say`) and its "
                    "script (FILM.script.json: every line and slide with when), to cut shorts from it by. With no page, a plain one is filmed: the speakers and what they say.",
    )
    command.add_argument("manifest", help="the manifest `media say` wrote, or the sound it is beside")
    command.add_argument("output", help="the video to write, such as out/scene.mp4")
    _page(command)
    command.add_argument("--url", metavar="ADDRESS",
                         help="film a page served somewhere else, which keeps the contract in docs/STAGE.md")
    command.add_argument("--size", default="1920x1080", metavar="WxH", help="how big the film is (default: 1920x1080)")
    command.add_argument("--fps", type=int, default=30, metavar="N", help="frames a second (default: 30)")
    command.add_argument("--bitrate", metavar="RATE",
                         help="bits a second for the video, such as 2M or 800k (default: about 8M at 1920x1080, "
                              "which keeps small text sharp; a quarter of it is a quarter of the file)")
    command.add_argument("--keep", metavar="FOLDER", help="leave the timeline, the frames and the clips here")
    command.add_argument("--clean", action="store_true",
                         help="draw nothing of the speakers over the page: no faces, names, waveform or captions, "
                              "whatever the script's [speakers …] asks. A film to cut shorts from, which put on "
                              "captions of their own; film it beside the usual one, such as out/talk-clean.mp4")
    command.set_defaults(run=run_film)

    command = commands.add_parser(
        "still", help="take pictures of the page at chosen moments of a render, without filming it",
        description="Put the page at a moment of the render and take a picture of it there, for as many "
                    "moments as are asked for. It takes a second or two where a film takes as long as the "
                    "render, so it is how a page that moves is looked at while it is being made. With no "
                    "moments there is one picture for every beat of the script, as it is left.",
    )
    command.add_argument("manifest", help="the manifest `media say` wrote, or the sound it is beside")
    command.add_argument("folder", help="the folder to write the pictures in, such as out/stills")
    command.add_argument("--at", nargs="+", metavar="MOMENT", action="extend",
                         help="seconds into the render (48.5), a slide of the script (land), one of its steps "
                              "(land:1), or so long after one (land:1+2.5). Default: the end of every beat")
    _page(command)
    command.add_argument("--url", metavar="ADDRESS",
                         help="a page served somewhere else, which keeps the contract in docs/STAGE.md")
    command.add_argument("--size", default="1920x1080", metavar="WxH", help="how big a picture is (default: 1920x1080)")
    command.add_argument("--sheet", action="store_true",
                         help="also lay the pictures four to a sheet, as sheet_01.jpg and on, to look at many at once")
    command.add_argument("--clean", action="store_true",
                         help="draw nothing of the speakers over the page, as `media film --clean` films it")
    command.add_argument("--json", action="store_true", help="print what was made as JSON")
    command.set_defaults(run=run_still)

    command = commands.add_parser(
        "stage", help="watch the page that follows a render, in your own browser",
        description="Serve a page with a render's timeline and sound, and say where it is. Open the address "
                    "to watch it with the sound: space plays and stops, the arrows go from slide to slide. "
                    "It is the same page `media film` films. It serves this machine only, until it is stopped.",
    )
    command.add_argument("manifest", nargs="?", help="the manifest `media say` wrote, or the sound it is beside; "
                                                     "without one the page is stepped through by hand")
    _page(command)
    command.add_argument("--port", type=int, default=0, metavar="N", help="the port to serve on (default: any free one)")
    command.add_argument("--write", metavar="FOLDER",
                         help="serve nothing: write the timeline, the sound, the clips and the faces here, for a "
                              "page that is built and served by something else")
    command.add_argument("--size", default="1920x1080", metavar="WxH",
                         help="how big the clips are cut (default: 1920x1080)")
    command.add_argument("--fps", type=int, default=30, metavar="N", help="frames a second for the clips (default: 30)")
    command.set_defaults(run=run_stage)

    command = commands.add_parser(
        "print", help="write a page as a PDF",
        description="Open a page in a browser with no window and write it as a PDF, laid out as the page's "
                    "own print styles ask. A document comes out as its pages; a deck as it is told to.",
    )
    command.add_argument("page", help="a folder with an index.html, an HTML file, or an address")
    command.add_argument("output", help="the PDF to write")
    command.add_argument("--pictures", action="store_true",
                         help="a picture of each page as the screen shows it, in place of the browser's printing: "
                              "for a deck whose glows, blurs and gradients print wrong. The words in it cannot be "
                              "selected")
    command.add_argument("--size", default="1920x1080", metavar="WxH",
                         help="with --pictures, how big a page is (default: 1920x1080)")
    command.set_defaults(run=run_print)


def _page(command: argparse.ArgumentParser) -> None:
    command.add_argument("--page", metavar="FOLDER",
                         help="the page to show: a folder with an index.html, or an HTML file (default: the plain page)")
    command.add_argument("--faces", metavar="FOLDER",
                         help="pictures named for personas, such as ada.png (default: a `faces` folder in the page's; "
                              "whoever has none there gets the one a library added has for them)")


def _size(written: str) -> tuple[int, int] | None:
    width, _, height = written.lower().partition("x")
    if width.isdigit() and height.isdigit():
        return int(width), int(height)
    print(f"media: {written}: a size is a width and a height, such as 1920x1080", file=sys.stderr)
    return None


def run_film(arguments: argparse.Namespace) -> int | None:
    from .. import libraries
    from ..stage import film

    size = _size(arguments.size)
    if size is None:
        return 2
    with stopped_from_outside():
        report = film.film(arguments.manifest, arguments.output, page=arguments.page, url=arguments.url, size=size,
                           fps=arguments.fps, faces=arguments.faces, more_faces=libraries.faces(),
                           keep=arguments.keep, bitrate=arguments.bitrate, clean=arguments.clean, tell=print)
    print(f"{report['seconds']:.1f} seconds, {report['slides']} slides, {report['clips']} clips, "
          f"{report['frames']} pictures, {report['bytes'] / 1_000_000:.1f} MB"
          f"{', nothing of the speakers drawn' if arguments.clean else ''}: {arguments.output}")
    if report["words"]:
        print(f"  its words and script, to cut shorts by: {Path(report['words']).name}, {Path(report['script']).name}")
    else:
        print(f"  its script: {Path(report['script']).name}; no words were kept with the render, so it has none "
              "(say it again with media say --keep, which hears each line once)")
    if report["notes"]:
        print(f"{len(report['notes'])} to look at, above")
    return None


def run_still(arguments: argparse.Namespace) -> int | None:
    from .. import libraries
    from ..stage import film

    size = _size(arguments.size)
    if size is None:
        return 2
    with stopped_from_outside():
        report = film.stills(arguments.manifest, arguments.folder, at=arguments.at, page=arguments.page,
                             url=arguments.url, size=size, faces=arguments.faces, more_faces=libraries.faces(),
                             sheets=arguments.sheet, clean=arguments.clean)
    if arguments.json:
        import json

        print(json.dumps(report, indent=2))
        return None
    for still in report["stills"]:
        print(f"  {still['t']:7.2f}s  {still['beat']:<18} {still['file']}")
    for note in report["notes"]:
        print(f"  the page raised: {note}")
    for laid in report["sheets"]:
        print(f"  {laid}")
    print(f"{len(report['stills'])} pictures: {arguments.folder}")
    return None


def run_stage(arguments: argparse.Namespace) -> int | None:
    import time
    from pathlib import Path

    from .. import libraries
    from ..stage import film, serve, timeline

    size = _size(arguments.size)
    if size is None:
        return 2
    faces = arguments.faces
    if faces is None and arguments.page:
        page = Path(arguments.page)
        beside = (page if page.is_dir() else page.parent) / "faces"
        faces = beside if beside.is_dir() else None
    if arguments.write:
        if not arguments.manifest:
            print("media: --write needs the render whose timeline is written", file=sys.stderr)
            return 2
        made = timeline.build(arguments.manifest, arguments.write, size=size, fps=arguments.fps, faces=faces,
                              more_faces=libraries.faces(), tell=print)
        print(f"{made['seconds']:.1f} seconds, {len(made['lines'])} lines, {len(made['slides'])} slides, "
              f"{len(made['clips'])} clips: {Path(arguments.write) / 'timeline.json'}")
        return None
    with stopped_from_outside(), film.scratch() as scratch:
        staged = None
        if arguments.manifest:
            staged = scratch / "stage"
            timeline.build(arguments.manifest, staged, size=size, fps=arguments.fps, faces=faces,
                           more_faces=libraries.faces(), tell=print)
        with serve.Stage(staged, page=arguments.page, port=arguments.port) as stage:
            print(stage.url(), flush=True)
            print("stop with Ctrl-C", flush=True)
            try:
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                print()
    return None


def run_print(arguments: argparse.Namespace) -> int | None:
    from pathlib import Path

    from .. import browser
    from ..stage import serve

    how = {}
    if arguments.pictures:
        size = _size(arguments.size)
        if size is None:
            return 2
        how["pictures"] = size
    if "://" in arguments.page:
        browser.browser().print(arguments.page, Path(arguments.output), **how)
    else:
        with serve.Stage(page=arguments.page) as stage:
            browser.browser().print(stage.url(), Path(arguments.output), **how)
    print(arguments.output)
    return None
