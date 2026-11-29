"""The command for recording the clips a voice is cloned from."""

from __future__ import annotations

import argparse
import sys
from typing import Any

#: Where the page is served unless another port is asked for.
PORT = 8860


def register(commands: Any) -> None:
    command = commands.add_parser(
        "record", help="record the clips a voice is cloned from, mood by mood, in your browser",
        description="Serve a page that walks you through recording a voice into a library: words to read in each "
                    "mood, a meter while you read them, a check of every take (its length, its level, the room's "
                    "noise, and a quiet at each end), and the take you choose cut into the library's clip for that "
                    "mood, with the consent you give. Takes are kept in the library's originals/takes/, which is "
                    "never committed. It serves this machine only, until it is stopped.",
    )
    command.add_argument("library", nargs="?", default=".", help="the library to record into (default: here)")
    command.add_argument("--port", type=int, default=PORT, metavar="N",
                         help=f"the port to serve on (default: {PORT}; 0 for any free one)")
    command.add_argument("--no-listen", action="store_true",
                         help="do not have a transcriber write down a clip's words; you write them")
    command.add_argument("--no-open", action="store_true", help="do not open the page in a browser")
    command.set_defaults(run=run_record)


def run_record(arguments: argparse.Namespace) -> int | None:
    import time
    import webbrowser

    from ..record import RecordError, serve

    if not (serve.PAGE / "index.html").is_file():
        print("media: the recorder's page has not been built: pnpm --filter recorder build", file=sys.stderr)
        return 1
    try:
        served = serve.Recorder(arguments.library, port=arguments.port, listen=not arguments.no_listen)
    except RecordError as error:
        print(f"media: {error}", file=sys.stderr)
        return 1
    with served:
        print(served.address, flush=True)
        print(f"recording into {served.library}; stop with Ctrl-C", flush=True)
        if not arguments.no_open:
            webbrowser.open(served.address)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            print()
    return None
