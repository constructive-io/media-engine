"""The `media` command line.

Each group of commands lives in its own module and adds itself to the parser
with a `register(commands)` function. A command is a function that takes the
parsed arguments, prints what it did, and returns an exit status or None.
"""

from __future__ import annotations

import argparse
import sys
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
from ..render import RenderError
from ..vim3d.writing import SceneWriteError
from ..models import ModelError
from ..photos import PhotoError
from ..photos.organize import OrganizeError
from ..reframe import ReframeError
from ..scaffold import ScaffoldError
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
from . import captions, evals, fillers, generate, highlights, microphones, photos, record, reframe, shorts, talk
from ..shorts import ShortsError

GROUPS = (library, photos, analyze, listen, measure, takes, microphones, edit, cut, scripts, speech, talk, stage, generate,
          libraries, record, evals, fillers, captions, reframe, highlights, shorts, init, system)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="media", description="Constructive Media: one engine for video, images, audio and voice.",
    )
    root.add_argument("--version", action="version", version=f"constructive-media {__version__}")
    commands = root.add_subparsers(dest="command", required=True, metavar="command")
    for group in GROUPS:
        group.register(commands)
    return root


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    answers = None
    if argv[:1] == ["init"]:
        # A template asks what it likes, so what answers it is not known to the parser: --title "On tides".
        argv, answers = init.split(argv)
    arguments = parser().parse_args(argv)
    if answers is not None:
        arguments.answers = answers
    try:
        return arguments.run(arguments) or 0
    except (AdapterError, BrowserError, CaptionError, CleanError, ConvError, DatabaseError, DenoiseError, EditError, FaceError, FfmpegError,
            GenerateError, LaughterError, LibraryError, LipSyncError, ModelError, OrganizeError, PhotoError, ReframeError, ScaffoldError, SeparationError,
            SettingsError, SpeakerError, SpeechError, StageError, TakeError, TalkError, TextError,
from . import captions, evals, fillers, generate, highlights, microphones, photos, record, reframe, shorts, talk
from ..shorts import ShortsError

GROUPS = (library, photos, analyze, listen, measure, takes, microphones, edit, cut, scripts, speech, talk, stage, generate,
          libraries, record, evals, fillers, captions, reframe, highlights, shorts, init, system)
        print(f"media: {error}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as error:
        print(f"media: this command needs the {error.name!r} package, which is not installed. "
              "See the README for what to install.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
