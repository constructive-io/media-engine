"""Scratch: every temporary folder the engine makes, in one place, named for the process that made it.

    with scratch.folder("scene") as work:          # a folder, removed on the way out however it is left
        ...
    with scratch.file("said", ".wav") as path:     # a file's path in a folder of its own, removed with it
        ...
    held = scratch.make("reel")                    # a folder kept until it is let go (`release`) or the
                                                   # process ends

Each is `ROOT/PID-WHAT-RANDOM`: ROOT is `CONSTRUCTIVE_MEDIA_SCRATCH_DIR`, or `constructive-media` in the system's
temporary folder; PID is the process that made it; WHAT says what it is for. So what is in it can always be
counted (`media tidy`), and one left by a process that was killed outright (`kill -9`, the machine going down) is
known as nobody's and removed (`sweep`): by the next command, at most once an hour (`now_and_then`), or by
`media tidy --yes`. Nothing outside ROOT is touched, but for the stage's own `stage-PID-…` folders in the system's
temporary folder, which films made before they were made here.

A folder is removed when its block is left, done, failed or stopped: Ctrl-C, and, in the command line, SIGTERM and
SIGHUP, which stop the command as Ctrl-C does (`stop_on_signals`). One made with `make` and never let go is
removed when the process ends. `CONSTRUCTIVE_MEDIA_SCRATCH_KEEP=on` leaves every folder where it is, to look into:
each is marked kept, and the sweep passes it by; `media tidy --yes` removes it once its process has ended.
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import signal
import stat
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .settings import Settings, SettingsError


class ScratchError(SettingsError):
    """The scratch folder cannot be used safely."""

#: A folder of a process that has ended is left this long after it last changed before it is swept: a process
#: number can be taken again, and a folder can be handed on to a process that outlives the one that made it.
GRACE_S = 10 * 60
#: How often a command sweeps on its way in.
EVERY_S = 60 * 60
#: Written in ROOT when it was last swept.
STAMP = ".swept"
#: Written in a folder kept to look into, so no sweep takes it.
KEPT = ".kept"
#: A folder made here: `PID-WHAT-RANDOM`.
NAMED = re.compile(r"(?P<pid>\d+)-(?P<what>[a-z0-9-]+)-(?P<random>[A-Za-z0-9_]+)")
#: A film's folder, as films made them in the system's temporary folder before this.
STAGED = re.compile(r"stage-(?P<pid>\d+)-[A-Za-z0-9_]+")

_lock = threading.Lock()
_held: dict[Path, int] = {}      # folders made and not let go, with the process that made each
_registered = False
_installed = False


def _settings(settings: Settings | None) -> Settings:
    if settings is not None:
        return settings
    try:
        return Settings.from_env()
    except SettingsError:
        # A setting the scratch folder does not read is wrong: the command that reads it says so, not this.
        return Settings.for_scratch()


def root(settings: Settings | None = None) -> Path:
    """The folder every temporary folder is made in, as a whole path. It is not made here."""
    return _settings(settings).scratch.absolute()


def _ready(top: Path) -> Path:
    """Make ROOT if it is not there, as this user's alone, and make sure it is: a folder of this user's that nobody
    else can write in, or nothing is made in it."""
    try:
        top.mkdir(mode=0o700, parents=True, exist_ok=True)
    except FileExistsError:
        raise ScratchError(f"{top} is not a folder; set CONSTRUCTIVE_MEDIA_SCRATCH_DIR to one") from None
    seen = top.lstat()
    if stat.S_ISLNK(seen.st_mode):
        raise ScratchError(f"{top} is a link; set CONSTRUCTIVE_MEDIA_SCRATCH_DIR to the folder itself")
    if hasattr(os, "getuid"):
        if not stat.S_ISDIR(seen.st_mode):
            raise ScratchError(f"{top} is not a folder; set CONSTRUCTIVE_MEDIA_SCRATCH_DIR to one")
        if seen.st_uid != os.getuid():
            raise ScratchError(f"{top} is another user's; set CONSTRUCTIVE_MEDIA_SCRATCH_DIR to a folder of your own")
        if seen.st_mode & 0o022:
            os.chmod(top, stat.S_IMODE(seen.st_mode) & ~0o022)
    return top


def _what(what: str) -> str:
    named = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")[:40].strip("-")
    return named or "work"


def make(what: str, *, settings: Settings | None = None) -> Path:
    """A new folder, `ROOT/PID-WHAT-RANDOM`, kept until `release` or the process's end."""
    global _registered
    settings = _settings(settings)
    top = _ready(root(settings))
    made = Path(tempfile.mkdtemp(prefix=f"{os.getpid()}-{_what(what)}-", dir=top))
    if settings.scratch_keep:
        (made / KEPT).touch()
    with _lock:
        _held[made] = os.getpid()
        if not _registered:
            atexit.register(_at_exit)
            _registered = True
    return made


def release(folder: str | Path, *, settings: Settings | None = None) -> None:
    """Remove a folder `make` made, unless folders are being kept."""
    folder = Path(folder)
    with _lock:
        _held.pop(folder, None)
    if not (folder / KEPT).exists():
        shutil.rmtree(folder, ignore_errors=True)


def _at_exit() -> None:
    with _lock:
        mine = [folder for folder, pid in _held.items() if pid == os.getpid()]   # never a parent's, after a fork
        _held.clear()
    for folder in mine:
        if not (folder / KEPT).exists():
            shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def folder(what: str, keep: str | Path | None = None, *, settings: Settings | None = None) -> Iterator[Path]:
    """A new folder to work in, removed when the block is left, however it is left. `keep` is a folder to work in
    instead and leave as it is, as a command's `--keep` asks."""
    if keep is not None:
        kept = Path(keep).expanduser()
        kept.mkdir(parents=True, exist_ok=True)
        yield kept
        return
    made = make(what, settings=settings)
    try:
        yield made
    finally:
        release(made)


@contextmanager
def file(what: str, suffix: str = "", *, settings: Settings | None = None) -> Iterator[Path]:
    """The path of a file not yet written, `WHAT.SUFFIX` in a new folder of its own, removed with the folder when
    the block is left."""
    with folder(what, settings=settings) as made:
        yield made / f"{_what(what)}{suffix}"


# Stopping


def _stop(number: int, frame: Any) -> None:
    raise SystemExit(128 + number)


def stop_on_signals() -> list[int]:
    """SIGTERM and SIGHUP (a `kill`, a closed terminal) stop the process as Ctrl-C does, by raising, so every folder
    being worked in is removed on the way out; the exit status is 128 and the signal's number, as a shell gives.

    Done once, from the main thread, and only for a signal nobody has taken: one ignored (as `nohup` does) or
    handled already is left as it is, and a command that takes one later has it. Says which it took."""
    global _installed
    if _installed or threading.current_thread() is not threading.main_thread():
        return []
    _installed = True
    taken = []
    for number in (signal.SIGTERM, getattr(signal, "SIGHUP", None)):
        if number is None:
            continue
        try:
            if signal.getsignal(number) is signal.SIG_DFL:
                signal.signal(number, _stop)
                taken.append(int(number))
        except (OSError, ValueError):
            pass
    return taken


# Sweeping


def alive(pid: int) -> bool:
    """Whether a process of that number is running, whoever's it is."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:   # there, and somebody else's
        return True
    return True


def size(path: str | Path) -> int:
    """The bytes of every file under `path`, links not followed; what cannot be read counts nothing."""
    path = Path(path)
    try:
        if not path.is_dir() or path.is_symlink():
            return path.lstat().st_size
    except OSError:
        return 0
    total = 0
    for top, _, names in os.walk(path, onerror=lambda error: None):
        for name in names:
            try:
                total += os.lstat(os.path.join(top, name)).st_size
            except OSError:
                pass
    return total


@dataclass(frozen=True)
class Leftover:
    """A folder in ROOT (or a film's in the system's temporary folder), and whose it is."""

    path: Path
    pid: int
    what: str
    #: `ended`: its process has ended, and it is swept; `young`: its process has ended, but it changed too lately
    #: to be sure; `running`: its process is still going; `kept`: left to look into.
    state: str
    bytes: int

    def as_dict(self) -> dict[str, Any]:
        return {"path": str(self.path), "pid": self.pid, "what": self.what, "state": self.state, "bytes": self.bytes}


def _found(top: Path, pattern: re.Pattern[str], *, grace: float, now: float, sized: bool) -> Iterator[Leftover]:
    try:
        if top.is_symlink():   # a root that is a link is not used
            return
        entries = list(top.iterdir())
    except OSError:
        return
    for entry in sorted(entries):
        named = pattern.fullmatch(entry.name)
        if not named:
            continue
        try:
            if entry.is_symlink() or not entry.is_dir():
                continue
            changed = entry.stat().st_mtime
        except OSError:
            continue
        pid = int(named["pid"])
        if pid == os.getpid() or alive(pid):
            state = "running"
        elif (entry / KEPT).exists():
            state = "kept"
        elif now - changed < grace:
            state = "young"
        else:
            state = "ended"
        what = named.groupdict().get("what") or "stage"
        yield Leftover(entry, pid, what, state, size(entry) if sized else 0)


def survey(settings: Settings | None = None, *, grace: float = GRACE_S, temp: str | Path | None = None,
           sized: bool = True) -> list[Leftover]:
    """Every folder in ROOT, and every film's `stage-PID-…` in the system's temporary folder (`temp`), and whose
    each is. Anything else, there or anywhere, is not looked at."""
    now = time.time()
    found = list(_found(root(settings), NAMED, grace=grace, now=now, sized=sized))
    found += _found(Path(temp or tempfile.gettempdir()), STAGED, grace=grace, now=now, sized=sized)
    return found


def sweep(settings: Settings | None = None, *, grace: float = GRACE_S, temp: str | Path | None = None,
          kept_too: bool = False) -> int:
    """Remove every folder whose process has ended (`survey`'s `ended`; with `kept_too`, those kept to look into as
    well), and say how many bytes were given back. One still in use, or that changed in the last `grace` seconds,
    is left as it is. Never raises: another sweep may be removing the same folder."""
    freed = 0
    for left in survey(settings, grace=grace, temp=temp, sized=False):
        if left.state == "ended" or (kept_too and left.state == "kept"):
            gone = size(left.path)
            shutil.rmtree(left.path, ignore_errors=True)
            if not left.path.exists():
                freed += gone
    return freed


def now_and_then(settings: Settings | None = None, *, every: float = EVERY_S) -> int:
    """`sweep`, if ROOT has not been swept in the last `every` seconds; the bytes given back. Cheap when it has
    been: one file is looked at. Never raises."""
    try:
        settings = _settings(settings)
        top = root(settings)
        stamp = top / STAMP
        try:
            if time.time() - stamp.stat().st_mtime < every:
                return 0
        except OSError:
            pass
        _ready(top)
        stamp.touch()
        return sweep(settings)
    except Exception:  # noqa: BLE001 - tidying never stops a command
        return 0


def amount(count: int) -> str:
    """Bytes as a person reads them: `1.2 GB`, `340 MB`, `12 KB`."""
    for unit, power in (("TB", 40), ("GB", 30), ("MB", 20), ("KB", 10)):
        if count >= 1 << power:
            value = count / (1 << power)
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
    return f"{count} B"

