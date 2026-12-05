"""Music made on this machine from a description: ACE-Step 1.5.

[ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5) (MIT) makes a piece
of music from words: a genre, a mood, the instruments, a tempo. It fills the
`music` slot, so a script's sound on the `music` track that has a `prompt:`
and no `file:` is made by it, while sounds on every other track are still
made by whatever fills `audio`.

ACE-Step wants Python 3.11 or 3.12 and a large set of libraries of its own
(PyTorch among them). So it is run apart, by `acestep_runner.py` beside this
file, in an interpreter that has it, and nothing here imports a model
library. ACE-Step is installed by you:

    git clone https://github.com/ACE-Step/ACE-Step-1.5 ~/tools/acestep
    (cd ~/tools/acestep && uv sync)
    export CONSTRUCTIVE_MEDIA_EXTRA_MUSIC='{"python": "~/tools/acestep/.venv/bin/python"}'
    media generate music "warm felt piano and soft pads, slow, hopeful" --seconds 60

The interpreter is the one named in the settings, or the engine's own when
ACE-Step is installed beside the engine.

The model is `CONSTRUCTIVE_MEDIA_MODEL_MUSIC`, the name of an ACE-Step model
(`acestep-v15-turbo` unless you say). It is fetched the first time, about 10 GB,
into `checkpoints` when the settings name a folder, and into `music/acestep`
in the engine's models folder when they do not. It is kept there for the next
time: never in the folder a piece is made in, which is thrown away.

What is made has no voice in it: it is music to go under a script.

The same words with the same seed are the same music. A request with no seed
is given one worked out from its words, so a script makes the same music on
every machine.

Two models on one graphics processor at once can stop a machine dead, so
music is made while holding the lock that every `media` on the machine shares.

`CONSTRUCTIVE_MEDIA_EXTRA_MUSIC` is a JSON object of what to make music with,
in place of the defaults here:

    {"python": "~/tools/acestep/.venv/bin/python", "seconds": 60, "steps": 8,
     "shift": 3.0, "checkpoints": "~/models/acestep"}

`seconds` is how long a piece runs when a request does not say. `steps` is
how many passes the model makes; `shift` is how those passes are spread,
3 being right for the turbo models.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .. import gpu
from ..settings import Settings
from . import GenerateError, Request
from .moss import _reason, seed_of

DEFAULT_MODEL = "acestep-v15-turbo"
#: The program that runs the model, in an interpreter of its own.
RUNNER = Path(__file__).with_name("acestep_runner.py")
#: How long a piece runs when nobody says, and the shortest and longest the model makes.
SECONDS, SHORTEST, LONGEST = 30.0, 10.0, 600.0
DEFAULTS: dict[str, Any] = {"seconds": SECONDS, "steps": 8, "shift": 3.0, "checkpoints": None}
OPTIONS = ("python", "seconds", "steps", "shift", "checkpoints")


class AceStep:
    """A music model, ACE-Step, run in an interpreter that has it."""

    name = "acestep"

    def __init__(self, model: str | None = None, *, settings: Settings | None = None) -> None:
        self._settings = settings or Settings.from_env()
        self.model = model or self._settings.model("music") or DEFAULT_MODEL
        self.options = dict(DEFAULTS)
        extra = self._settings.extra("music")
        if extra:
            try:
                given = json.loads(extra)
            except ValueError as error:
                raise GenerateError(f"CONSTRUCTIVE_MEDIA_EXTRA_MUSIC is not JSON: {error}") from None
            if not isinstance(given, dict):
                raise GenerateError('CONSTRUCTIVE_MEDIA_EXTRA_MUSIC should be a JSON object, such as {"seconds": 60}')
            unknown = sorted(set(given) - set(OPTIONS))
            if unknown:
                raise GenerateError(f"CONSTRUCTIVE_MEDIA_EXTRA_MUSIC has {', '.join(unknown)}, which the acestep "
                                    f"adapter does not know; it knows: {', '.join(OPTIONS)}")
            self.options.update(given)

    def interpreter(self) -> list[str]:
        """What runs the model: an interpreter that has ACE-Step."""
        named = self.options.get("python")
        if named:
            found = Path(str(named)).expanduser()
            if not found.is_file():
                raise GenerateError(f"there is no Python at {found}")
            return [str(found)]
        if importlib.util.find_spec("acestep") is not None:
            return [sys.executable]
        raise GenerateError(
            "the acestep adapter runs ACE-Step, which is not installed here. Install it somewhere of its own "
            "(git clone https://github.com/ACE-Step/ACE-Step-1.5, then uv sync in it) and say where its Python is, "
            'with CONSTRUCTIVE_MEDIA_EXTRA_MUSIC=\'{"python": "/path/to/.venv/bin/python"}\''
        )

    def seconds(self, request: Request) -> float:
        return float(request.seconds or self.options["seconds"])

    def check(self, request: Request) -> None:
        """Refuse what cannot be made, before anything is run."""
        if request.medium != "audio":
            raise GenerateError(f"the acestep adapter makes music, not {request.medium}")
        if request.image is not None or request.like is not None:
            raise GenerateError("the acestep adapter makes music from words alone")
        seconds = self.seconds(request)
        if not SHORTEST <= seconds <= LONGEST:
            raise GenerateError(f"music of {seconds:g} seconds cannot be made: it runs from {SHORTEST:g} "
                                f"to {LONGEST:g} seconds. A shorter piece loops, or is cut where it is played")
        self.interpreter()

    def asked(self, request: Request, out: Path) -> dict[str, Any]:
        """What the runner is told, for one request."""
        checkpoints = self.options.get("checkpoints") or self._settings.models_dir / "music" / "acestep"
        return {
            "prompt": request.prompt, "seconds": self.seconds(request),
            "seed": seed_of(request.prompt) if request.seed is None else int(request.seed),
            "model": self.model, "steps": int(request.steps or self.options["steps"]),
            "shift": float(self.options["shift"]), "lyrics": "",
            "checkpoints": str(Path(str(checkpoints)).expanduser()),
            "out": str(out),
        }

    def command(self, request: Request, out: Path) -> list[str]:
        """The interpreter, the runner and what it is told. -P keeps the files beside the runner out of its way."""
        self.check(request)
        return [*self.interpreter(), "-P", str(RUNNER), json.dumps(self.asked(request, out))]

    def make(self, request: Request, target: Path) -> Path:
        self.check(request)
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Beside the target, not in scratch: what is made there is moved onto it, which needs the same disk.
        with tempfile.TemporaryDirectory(prefix="music-", dir=target.parent) as folder:
            out = Path(folder) / f"music{target.suffix}"
            command = self.command(request, out)
            # Run in a folder of its own: ACE-Step keeps a cache where it is run, and that goes with the folder.
            # Its weights do not: they are in `checkpoints`, which is never this folder.
            with gpu.alone(self._settings):
                done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=folder)
            if done.returncode or not out.is_file():
                raise GenerateError(f"the acestep adapter could not make the music: {_reason(done)}")
            out.replace(target)
        return target
