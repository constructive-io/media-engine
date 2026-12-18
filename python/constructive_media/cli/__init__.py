"""The `media` command line.

Each group of commands lives in its own module and adds itself to the parser
with a `register(commands)` function. A command is a function that takes the
parsed arguments, prints what it did, and returns an exit status or None.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence

from .. import __version__
from ..adapters import AdapterError
from ..audio.clean import CleanError
from ..audio.laughter import LaughterError
from ..audio.upkeep import UpkeepError
from ..browser import BrowserError
from ..captions import CaptionError
from ..conv import ConvError
from ..db import DatabaseError
from ..denoise import DenoiseError
from ..edit import EditError
from ..faces import FaceError
from ..ffmpeg import FfmpegError
from ..generate import GenerateError
from ..highlights import HighlightError
from ..libraries import LibraryError
from ..lipsync import LipSyncError
from ..visuals import VisualsError
from ..watch import WatchError
from ..reading import ReadingError
from ..render import RenderError
from ..constructive3d.writing import SceneWriteError
from ..models import ModelError
from ..photos import PhotoError
from ..photos.organize import OrganizeError
from ..reframe import ReframeError
from ..scaffold import ScaffoldError
from ..segmentation import SegmentationError
from ..separation import SeparationError
from ..settings import SettingsError
from ..speakers import SpeakerError
from ..speech import SpeechError
from ..stage import StageError
from ..takes import TakeError
from ..talk import TalkError
from ..text import TextError
from ..transcription import TranscriptionError
from . import analyze, cut, edit, init, libraries, library, listen, measure, scripts, speech, stage, system, takes
from . import captions, evals, fillers, generate, highlights, microphones, notes, photos, read, record, reframe, reel, scout, segment, shorts, talk
from . import spaces as space_commands
from . import watch
from ..shorts import ShortsError
from ..reel import ReelError, ScoutError, ScriptError
from ..scout import ScoutingError

GROUPS = (library, photos, notes, read, analyze, listen, measure, takes, microphones, edit, cut, scripts, speech, talk, stage, generate,
          libraries, record, evals, fillers, captions, reframe, segment, highlights, shorts, reel, scout, watch, init, system, space_commands)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="media", description="Constructive Media: one engine for video, images, audio and voice.",
    )
    root.add_argument("--version", action="version", version=f"constructive-media {__version__}")
    commands = root.add_subparsers(dest="command", required=True, metavar="command")
    for group in GROUPS:
        group.register(commands)
    return root


def _tidied(*, sweep: bool = True) -> None:
    """On the way in: SIGTERM and SIGHUP stop a command as Ctrl-C does, so what it works in is removed, and what
    killed commands left in the scratch folder is removed, once an hour at most (`scratch`)."""
    from .. import scratch

    scratch.stop_on_signals()
    freed = scratch.now_and_then() if sweep else 0
    if freed >= 1 << 20:
        print(f"media: gave back {scratch.amount(freed)} that killed runs left in {scratch.root()}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    answers = None
    if argv[:1] == ["init"]:
        # A template asks what it likes, so what answers it is not known to the parser: --title "On tides".
        argv, answers = init.split(argv)
    arguments = parser().parse_args(argv)
    if answers is not None:
        arguments.answers = answers
    arguments.argv = argv
    # `media tidy` sweeps as it is told (only with --yes), and says what it gave back.
    _tidied(sweep=arguments.command != "tidy")
    began = time.time()
    if arguments.command not in ("space", "spaces", "tidy"):
        from .. import spaces

        spaces.begin()   # what in a space is a person's before the command is never noted as the engine's
    try:
        return arguments.run(arguments) or 0
    except (AdapterError, BrowserError, CaptionError, CleanError, ConvError, DatabaseError, DenoiseError, EditError, FaceError, FfmpegError,
            GenerateError, LaughterError, LibraryError, LipSyncError, ModelError, OrganizeError, PhotoError, ReadingError, ReframeError, ScaffoldError, SegmentationError, SeparationError,
            SettingsError, SpeakerError, SpeechError, StageError, TakeError, TalkError, TextError,
            HighlightError, TranscriptionError, UpkeepError, VisualsError, RenderError, SceneWriteError,
            ShortsError, ReelError, ScoutError, ScoutingError, ScriptError, WatchError) as error:
        print(f"media: {error}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as error:
        print(f"media: this command needs the {error.name!r} package, which is not installed. "
              "See the README for what to install.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        if arguments.command not in ("space", "spaces", "tidy"):
            from .. import spaces

            # What it wrote into a space it was working in is noted there (`spaces.settle`); this never raises.
            spaces.settle(argv, began)
