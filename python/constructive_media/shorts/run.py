"""Many cuts made unattended, from a plan: `media shorts run PLAN.toml`.

    media shorts run plan.toml            # runs until its budget is spent, or a STOP file is made
    media shorts run plan.toml --dry-run  # the first cuts it would sample, and nothing made

A plan is a TOML file a person writes and edits: the sources to cut from (recordings, takes, or a folder of
`.conv` scripts someone else wrote), reels (footage and music for `media reel`), the variations to sample from
(shape, length, look, captions, the wide cut, the opening pass, the grade, the editor on or off), a seed, and a
budget (hours, cuts, disk). Everything it makes goes in one folder, beside the plan unless it says another:

    jobs.json          every cut: what was sampled for it, how far it got, what came of it
    run.log            one line for each thing that happened: a pick, the lock taken and let go, a cut made
    index.html         the cuts, best first: three stills each, the length, the source, the title and the
    index.md           editor's reasons, the engine's warnings; made again as each cut is done
    cuts/ID-TITLE/     each cut's script (.conv), its small copy (.small.mp4) and its stills (sheet.jpg)
    STOP               made by a person: the run lets the cuts being made finish, then stops

**Two kinds of work, apart.** Picking asks the text model (the editor, `editor.choose`) and, when the plan says,
asks it again to rate the cut: that is the graphics processor's work, done one cut at a time. With `lock` set,
the run takes that folder (made with `mkdir`, as a shell loop does) around each cut's questions, and lets go of it
after, so others sharing the machine take turns. Making the cut (its framing, its render, its stills) is the
processor's: `workers` cuts at once, each in a process of its own, so one that fails or hangs is only that cut.

**Sampled, seeded, logged.** Each cut's variations are drawn from the plan by a generator seeded with the plan's
seed and the cut's number, and kept in jobs.json, with the stretch the editor read: the same plan makes the same
choices, and any cut can be made again from what was kept. A pick whose stretches overlap an earlier one's by
more than `overlap` is not made. The stretch the editor reads is drawn where the source has enough left to cut
(`window`): away from what this round has cut, and less often from what was read before and came to nothing; a
source with no such stretch left is picked over. Nobody is asked about a stretch too short to cut from
(`editor.unaskable`). When every source is picked over, the run starts a new round with a new seed.

**It notices when it runs dry.** When `share` of the last `recent` picks came to nothing (a repeat, or nothing to
cut), the run first widens: the editor reads stretches `widen` times as long, and the sources are drawn by how
much of each is left. Still dry, it starts a new round, `rounds` times at most; then it stops picking, makes the
cuts that wait, and stops, saying so in run.log and on the page (the plan's `[dry]`; `stop = false` keeps it
going). A round that ends because every source is picked over counts among those rounds too. Why each pick not
made was not is counted there too (`not_made`).

**Made to be left alone.** A run continues where the last left off (a cut being made when it stopped is made
again), stops at its budget (hours, cuts, gigabytes written), or when the disk's free space falls under its floor,
and a cut that fails is told of and skipped. Only footage already on this disk is read (`cloud.in_cloud`): a take's
recording kept only in the cloud keeps its words and is never read. Each cut is kept as its script and a small
copy; the full size is made later from the script (`media shorts render`), when it is wanted.

**Heard through the take's microphones.** A take's lines are heard through its microphones, never silently through
a camera's own sound (`shoot.sound`). A take whose microphone is kept only in the cloud is not cut from with the
cameras' sound in its place: with `fetch_cloud = true` the run brings that microphone down (`cloud.fetch`, keeping
`free_gb` free) and gives it back to the drive when it stops (`cloud.evict`, only what it brought down); without it,
the take is left out, said in run.log and on the review page. A microphone of a take that `media sync` has not
placed is said too. `camera_sound = "allow"` cuts from such a take with the cameras' sound all the same. A cut with a
line heard through a camera's own sound in a take that has microphones is warned of and scored down. A script
written elsewhere from one camera's file of a take whose microphones are here is made as a cut from the take
(`as_take`): the same lines, in take time, seen through that camera and heard through the microphones.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from bisect import bisect_left
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ShortsError

#: The variations a cut is drawn from, and what each is when the plan does not say.
VARY = {"aspect": ["9:16"], "seconds": [25, 60], "look": [""], "captions": [""], "widen": [9], "opening": [True],
        "grade": [True], "model": [True], "frame": [""], "window": [0]}
#: A pick that shares more than this share of its time with an earlier pick of the same source is not made.
OVERLAP = 0.6
#: Picks in a row that overlap earlier ones, after which a source is picked over for this round.
PICKED_OVER = 12
#: How long the editor reads for one cut: this many times the longest cut, within these bounds, in seconds.
WINDOW_TIMES, WINDOW_LEAST, WINDOW_MOST = 6, 120.0, 480.0
#: What a plan's `[run] checks` may say: every check, all but the one that hears the cut, or none.
CHECKED = ("all", "quick", "off")
#: How long to wait before a new round when the last one picked nothing new, in seconds: the sources are used up.
RESTED = 120.0
#: Running dry, when the plan's `[dry]` does not say: how many of the last picks are looked at, the share of them
#: that came to nothing at which the run is dry, how many times as long a stretch the editor then reads, how many
#: new rounds a run starts at most (a round ends when it is dry still, or every source is picked over), and whether
#: it stops when they are used.
DRY = {"recent": 40, "share": 0.8, "widen": 2.0, "rounds": 1, "stop": True}
#: How much less a line counts, in drawing a stretch to read, when it was read before for a cut no longer and
#: nothing came of it.
TRIED = 0.1
#: How often a folder of scripts is looked at again for new ones, in seconds.
RESCAN = 300.0
#: The kinds of a source in a plan.
KINDS = ("file", "take", "convs")
#: Footage with more pixels than this (4K UHD) is large: `large_at_once` of its cuts are made at a time.
LARGE_PIXELS = 3840 * 2160
#: Music a reel may be cut to, in a folder of beds.
MUSIC = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")


class RunError(ShortsError):
    """A plan could not be read, or a run could not be made from it."""


#: The engine's database is one connection: the run's threads read takes through it one at a time.
_DATABASE = threading.Lock()


# ------------------------------------------------------------------------------------------------ the plan


@dataclass
class Source:
    """One thing to cut from: a recording (`file`, with its `script` and `words`), a take, or a folder of scripts."""

    name: str
    kind: str
    target: str
    script: Path | None = None
    words: Path | None = None
    ranges: list[tuple[float, float]] = field(default_factory=list)
    weight: float = 1.0
    vary: dict[str, Any] = field(default_factory=dict)
    #: In a folder of scripts, those whose path holds any of these words are left alone.
    skip: list[str] = field(default_factory=list)


@dataclass
class Reel:
    """Footage and music for `media reel`: a scout's folder used as it is, or footage scouted once."""

    name: str
    scout: Path | None
    footage: list[Path]
    music: list[Path]
    weight: float = 1.0
    vary: dict[str, Any] = field(default_factory=dict)


@dataclass
class Plan:
    path: Path
    folder: Path
    seed: int
    sources: list[Source]
    reels: list[Reel]
    vary: dict[str, Any]
    hours: float
    outputs: int
    disk_gb: float
    free_gb: float
    floor_wait_s: float
    memory_gb: float
    large_at_once: int
    workers: int
    lock: Path | None
    yield_s: float
    backlog: int
    overlap: float
    timeout_s: float
    encoder: str | None
    hardware: bool
    keep_full: bool
    judge: bool
    local_only: bool
    text: dict[str, Any]
    #: When the run is running dry and what it does then (`DRY`).
    dry: dict[str, Any] = field(default_factory=lambda: dict(DRY))
    #: How much each cut is checked when it is made (`checks.for_run`): `all`, `quick` (not heard) or `off`.
    checks: str = "all"
    #: Bring down a take's microphone kept only in the cloud, and give it back when the run stops.
    fetch_cloud: bool = False
    #: What a take's line no microphone can be had for is heard through (`shoot.CAMERA_SOUND`).
    camera_sound: str = "refuse"
    #: The ums and uhs taken out of each cut as it is made (`shorts.fillers`): a level of `media fillers`, or "off".
    fillers: str = "standard"
    #: Words taken out with them, wherever they are said (`media fillers --remove`): none unless the plan says.
    remove: list[str] = field(default_factory=list)


def _seconds(said: Any) -> float:
    """`95`, `"1:35"` or `"1:01:35"` as seconds."""
    if isinstance(said, (int, float)):
        return float(said)
    parts = str(said).strip().split(":")
    try:
        return sum(float(p) * 60 ** k for k, p in enumerate(reversed(parts)))
    except ValueError:
        raise RunError(f"{said!r} is not a time: seconds, or m:ss") from None


def _ranges(said: Any, where: str) -> list[tuple[float, float]]:
    out = []
    for each in said or []:
        first, _, last = str(each).partition("-") if isinstance(each, str) else (each[0], "", each[1])
        a, b = _seconds(first), _seconds(last)
        if b <= a:
            raise RunError(f"{where}: the range {each!r} ends before it starts")
        out.append((a, b))
    return out


def _path(said: Any, base: Path) -> Path:
    found = Path(os.path.expandvars(str(said))).expanduser()
    return found if found.is_absolute() else base / found


def _vary(said: Any, where: str) -> dict[str, Any]:
    if said is None:
        return {}
    if not isinstance(said, dict):
        raise RunError(f"{where}: vary is a table of variations")
    unknown = set(said) - set(VARY)
    if unknown:
        raise RunError(f"{where}: no variation called {', '.join(sorted(unknown))} (they are {', '.join(VARY)})")
    return dict(said)


def _dry(said: Any, where: str) -> dict[str, Any]:
    """A plan's `[dry]`: when the run is running dry, and what it does then; `DRY` where it does not say."""
    if said is None:
        return dict(DRY)
    if not isinstance(said, dict) or set(said) - set(DRY):
        unknown = ", ".join(sorted(set(said) - set(DRY))) if isinstance(said, dict) else "that"
        raise RunError(f"{where}: [dry] has nothing called {unknown} (it has {', '.join(DRY)})")
    try:
        out = {"recent": int(said.get("recent", DRY["recent"])), "share": float(said.get("share", DRY["share"])),
               "widen": float(said.get("widen", DRY["widen"])), "rounds": int(said.get("rounds", DRY["rounds"])),
               "stop": said.get("stop", DRY["stop"])}
    except (TypeError, ValueError):
        raise RunError(f"{where}: [dry] takes numbers (recent, share, widen, rounds) and stop = true or false") \
            from None
    if not isinstance(out["stop"], bool):
        raise RunError(f"{where}: [dry] stop is true or false")
    if out["recent"] < 1 or not 0 < out["share"] <= 1 or out["widen"] < 1 or out["rounds"] < 0:
        raise RunError(f"{where}: [dry] wants recent of 1 or more, share over 0 and up to 1, widen of 1 or more, "
                       "rounds of 0 or more")
    return out


def load(path: str | Path, folder: str | Path | None = None) -> Plan:
    """A plan read from its TOML file, its paths made whole (relative ones from the plan's folder)."""
    import tomllib

    where = Path(path).expanduser().resolve()
    try:
        said = tomllib.loads(where.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise RunError(f"{where}: {error}") from None
    base = where.parent
    known = {"seed", "folder", "budget", "run", "text", "vary", "source", "reel", "dry"}
    if set(said) - known:
        raise RunError(f"{where.name}: nothing called {', '.join(sorted(set(said) - known))} in a plan")
    budget, run, text = said.get("budget", {}), said.get("run", {}), said.get("text", {})
    sources = []
    for k, s in enumerate(said.get("source", []), start=1):
        kinds = [kind for kind in KINDS if kind in s]
        if len(kinds) != 1:
            raise RunError(f"{where.name}: source {k} names one of file, take or convs")
        kind = kinds[0]
        target = str(s[kind])
        name = str(s.get("name") or (f"take-{target}" if kind == "take" else Path(target).stem))
        sources.append(Source(
            name=re.sub(r"[^A-Za-z0-9_.-]+", "-", name), kind=kind,
            target=target if kind == "take" else str(_path(target, base)),
            script=_path(s["script"], base) if s.get("script") else None,
            words=_path(s["words"], base) if s.get("words") else None,
            ranges=_ranges(s.get("ranges"), f"source {name}"), weight=float(s.get("weight", 1.0)),
            vary=_vary(s.get("vary"), f"source {name}"),
            skip=[str(w).lower() for w in ([s["skip"]] if isinstance(s.get("skip"), str) else s.get("skip") or [])]))
    reels = []
    for k, r in enumerate(said.get("reel", []), start=1):
        name = str(r.get("name") or f"reel-{k}")
        if not r.get("scout") and not r.get("footage"):
            raise RunError(f"{where.name}: reel {name} names a scout's folder or footage")
        music = []
        for m in ([r["music"]] if isinstance(r.get("music"), str) else r.get("music") or []):
            found = _path(m, base)
            music += sorted(p for p in found.iterdir() if p.suffix.lower() in MUSIC) if found.is_dir() else [found]
        if not music:
            raise RunError(f"{where.name}: reel {name} names no music")
        reels.append(Reel(name=re.sub(r"[^A-Za-z0-9_.-]+", "-", name),
                          scout=_path(r["scout"], base) if r.get("scout") else None,
                          footage=[_path(f, base) for f in ([r["footage"]] if isinstance(r.get("footage"), str)
                                                              else r.get("footage") or [])],
                          music=music, weight=float(r.get("weight", 1.0)), vary=_vary(r.get("vary"), f"reel {name}")))
    if not sources and not reels:
        raise RunError(f"{where.name}: a plan names at least one source or reel")
    cores = os.cpu_count() or 4
    lock = run.get("lock") or None
    from .shoot import CAMERA_SOUND

    camera_sound = str(run.get("camera_sound", "refuse"))
    if camera_sound not in CAMERA_SOUND:
        raise RunError(f"{where.name}: camera_sound is {' or '.join(CAMERA_SOUND)}, not {camera_sound!r}")
    checked = str(run.get("checks", "all"))
    if checked not in CHECKED:
        raise RunError(f"{where.name}: checks is {' or '.join(CHECKED)}, not {checked!r}")
    from ..fillers import LEVELS

    fillers = str(run.get("fillers", "standard"))
    if fillers not in ("off", *LEVELS):
        raise RunError(f"{where.name}: fillers is off, {', '.join(LEVELS)}; not {fillers!r}")
    remove = run.get("remove") or []
    if isinstance(remove, str):
        remove = [remove]
    if not isinstance(remove, list) or not all(isinstance(r, str) and r.strip() for r in remove):
        raise RunError(f"{where.name}: remove is a list of words to take out, as `media fillers --remove` takes them")
    if remove and fillers == "off":
        raise RunError(f"{where.name}: remove takes words out with the fillers; it needs fillers on")
    out = Path(folder).expanduser() if folder else _path(said.get("folder", "."), base)
    return Plan(
        path=where, folder=out.resolve(), seed=int(said.get("seed", 1)), sources=sources, reels=reels,
        vary={**VARY, **_vary(said.get("vary"), "vary")}, hours=float(budget.get("hours", 1.0)),
        outputs=int(budget.get("outputs", 0)), disk_gb=float(budget.get("disk_gb", 0)),
        free_gb=float(budget.get("free_gb", 0)), floor_wait_s=float(budget.get("floor_wait_min", 30)) * 60,
        memory_gb=float(run.get("memory_gb", 0)), large_at_once=int(run.get("large_at_once", 0)), workers=int(run.get("workers") or max(1, cores // 4)),
        lock=_path(lock, base) if lock else None, yield_s=float(run.get("yield_s", 0.0)),
        backlog=int(run.get("backlog", 0)), overlap=float(run.get("overlap", OVERLAP)),
        timeout_s=float(run.get("timeout_min", 30)) * 60, encoder=run.get("encoder") or None,
        hardware=bool(run.get("hardware", False)), keep_full=bool(run.get("keep_full", False)),
        judge=bool(run.get("judge", True)), local_only=bool(run.get("local_only", True)),
        text={k: text[k] for k in ("model", "url", "extra") if text.get(k)},
        dry=_dry(said.get("dry"), where.name), checks=checked,
        fetch_cloud=bool(run.get("fetch_cloud", False)), camera_sound=camera_sound, fillers=fillers,
        remove=[str(r) for r in remove])


# ------------------------------------------------------------------------------------------------ sampling


def _draw(rng: random.Random, said: Any) -> Any:
    """One value of a variation: a list is drawn from evenly, a table by its weights, anything else is itself."""
    if isinstance(said, dict):
        keys = list(said)
        return rng.choices(keys, weights=[float(said[k]) for k in keys])[0] if keys else None
    if isinstance(said, list):
        return rng.choice(said) if said else None
    return said


def variation(plan: Plan, entry: Source | Reel, rng: random.Random) -> dict[str, Any]:
    """The variations of one cut, drawn from the plan's, the source's own taking their place."""
    vary = {**plan.vary, **entry.vary}
    lo, hi = (float(x) for x in vary["seconds"]) if isinstance(vary["seconds"], list) and len(vary["seconds"]) == 2 \
        else (float(_draw(rng, vary["seconds"])),) * 2
    middle = rng.uniform(lo, hi)
    room = max(5.0, middle * 0.2)
    out = {key: _draw(rng, vary[key]) for key in VARY if key != "seconds"}
    out["shortest"], out["longest"] = round(max(lo, middle - room), 1), round(min(hi, middle + room), 1)
    if out["longest"] - out["shortest"] < 5:
        out["shortest"] = max(1.0, out["longest"] - 5)
    for key in ("opening", "grade", "model"):
        # A table's keys are words: `{ true = 5, false = 1 }` draws "true" or "false".
        out[key] = out[key] if isinstance(out[key], bool) else str(out[key]).strip().lower() not in ("false", "0", "no", "off", "")
    for key in ("widen", "window"):
        out[key] = float(out[key]) if out[key] not in (None, "") else None
    if out["look"]:
        out["look"] = str(_path(out["look"], plan.path.parent))
    return out


def left(lines: Sequence[dict[str, Any]], taken: Sequence[tuple[float, float]],
         tried: Sequence[tuple[float, float, float]] = (), shortest: float = 0.0,
         favour: Callable[[float, float], float] | None = None) -> list[tuple[float, float, float, bool]]:
    """What is left of a source to cut from: each of its sentences (or lines) that shares no time with a stretch
    already `taken`, as (start, end, how much it counts, whether a cut may open on it), in time order. One counts
    its seconds, and TRIED of them when it lies in a stretch `tried` before (start, end, the shortest cut asked of
    it) for a cut no longer than `shortest`, of which nothing came: what failed for a short cut fails for a longer
    one. One with no `opens` of its own may open a cut. `favour` is how much more or less a sentence counts by what
    the source's notes say of it (`steer.Steer.factor`): a stretch people kept cuts of is read more often."""
    out = []
    cut = _merged(taken)
    begins = [x for x, _ in cut]
    for line in sorted(lines, key=lambda line: line["start"]):
        a, b = float(line["start"]), float(line["end"])
        at = bisect_left(begins, b) - 1         # the last stretch taken that starts before the line ends
        if b <= a or (at >= 0 and cut[at][1] > a):
            continue
        again = any(x - 0.01 <= a and b <= y + 0.01 and least <= shortest + 1e-6 for x, y, least in tried)
        worth = (b - a) * (TRIED if again else 1.0) * (favour(a, b) if favour is not None else 1.0)
        out.append((a, b, worth, bool(line.get("opens", True))))
    return out


def window(rng: random.Random, ranges: Sequence[tuple[float, float]], length: float,
           taken: Sequence[tuple[float, float]], *, free: Sequence[tuple[float, float, float, bool]] | None = None,
           least: float = 0.0, runs: int = 3) -> tuple[float, float] | None:
    """A stretch `length` long inside `ranges` for the editor to read, the stretches already `taken` from it
    drawn less often: a start every 15 s is weighed by how little of what follows it is taken.

    With `free`, what is left of the source (`left`), a start is weighed by how much of what is left lies in its
    stretch, and one a cut of `least` seconds cannot be made from (`editor.cuttable`: its `runs` longest runs of
    what is left add up to less; an editor's cut is three runs at most, a counted one is one), or with nothing left
    that a cut may open on, is never drawn: None when there is no stretch to cut from, so the editor is not asked
    about what is cut already."""
    starts = []
    for a, b in ranges:
        last = max(a, b - length)
        starts += [(a + 15.0 * k, min(b, a + 15.0 * k + length)) for k in range(int((last - a) // 15.0) + 1)]
    if not starts:
        return ranges[0]
    if free is not None:
        from .editor import cuttable

        begins = [f[0] for f in free]
        weights = []
        for a, b in starts:
            inside = []
            for found in free[bisect_left(begins, a - 0.01):]:
                if found[0] > b:
                    break
                if found[1] <= b + 0.01:
                    inside.append(found)
            counted = sum(worth for _, _, worth, _ in inside)
            enough = cuttable([{"start": x, "end": y} for x, y, _, _ in inside], runs, taken) >= least
            weights.append(counted if enough and counted > 0 and any(opens for *_, opens in inside) else 0.0)
        return rng.choices(starts, weights=weights)[0] if any(weights) else None
    weights = []
    for a, b in starts:
        covered = sum(max(0.0, min(b, y) - max(a, x)) for x, y in taken) / max(b - a, 1e-6)
        weights.append(max(0.0, 1.0 - min(covered, 1.0)) ** 2 + 0.01)
    return rng.choices(starts, weights=weights)[0]


def overlap(spans: Sequence[tuple[float, float]], other: Sequence[tuple[float, float]]) -> float:
    """How much of the shorter of two picks the other shares, 0 to 1."""
    shared = sum(max(0.0, min(b, y) - max(a, x)) for a, b in spans for x, y in other)
    shorter = min(sum(b - a for a, b in spans), sum(y - x for x, y in other))
    return shared / shorter if shorter > 0 else 0.0


# ------------------------------------------------------------------------------------------------ the lock


class Lock:
    """A folder made with `mkdir` while the graphics processor is in use, as a shell loop takes it
    (`until mkdir LOCK; do sleep 20; done; ...; rmdir LOCK`): held for one cut's questions, never for the run.
    None is no lock. `yield_s` is how long to wait, after letting go, before taking it again, so another waiting
    on it gets in."""

    def __init__(self, path: Path | None, *, poll: float = 1.0, yield_s: float = 0.0,
                 say: Callable[[str], None] = lambda line: None) -> None:
        self.path, self.poll, self.yield_s, self.say = path, poll, yield_s, say
        self._mine = threading.Lock()
        self._freed = 0.0
        self.held = False

    @contextmanager
    def __call__(self, why: str, stop: threading.Event | None = None) -> Iterator[bool]:
        """Hold the lock for `why`; yields False, holding nothing, when `stop` is set while waiting."""
        if self.path is None:
            yield True
            return
        with self._mine:
            wait = self._freed + self.yield_s - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            began = time.monotonic()
            while True:
                try:
                    self.path.mkdir()
                    break
                except FileExistsError:
                    if stop is not None and stop.is_set():
                        yield False
                        return
                    time.sleep(self.poll)
            self.held = True
            self.say(f"lock taken for {why} (waited {time.monotonic() - began:.1f} s)")
            taken = time.monotonic()
            try:
                yield True
            finally:
                try:
                    self.path.rmdir()
                except OSError as error:
                    self.say(f"lock could not be let go: {error}")
                self.held = False
                self._freed = time.monotonic()
                self.say(f"lock freed after {self._freed - taken:.1f} s")


# ------------------------------------------------------------------------------------------------ state


class State:
    """The run's folder: its jobs (jobs.json), its log (run.log), and what it has written."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.file = folder / "jobs.json"
        self.lock = threading.RLock()
        said = json.loads(self.file.read_text(encoding="utf-8")) if self.file.is_file() else {}
        self.jobs: dict[str, dict[str, Any]] = {j["id"]: j for j in said.get("jobs", [])}
        self.run: dict[str, Any] = said.get("run", {"epoch": 0, "next": 0, "spent_s": 0.0, "runs": 0})

    def log(self, line: str) -> None:
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock, open(self.folder / "run.log", "a", encoding="utf-8") as out:
            out.write(f"{stamp} {line}\n")

    def save(self) -> None:
        with self.lock:
            part = self.file.with_name(".jobs.json.part")
            part.write_text(json.dumps({"run": self.run, "jobs": list(self.jobs.values())}, indent=1,
                                       ensure_ascii=False), encoding="utf-8")
            part.replace(self.file)

    def add(self, job: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.jobs[job["id"]] = job
            self.save()
        return job

    def update(self, ident: str, **changes: Any) -> dict[str, Any]:
        with self.lock:
            self.jobs[ident].update(changes)
            self.save()
            return self.jobs[ident]

    def of(self, *statuses: str) -> list[dict[str, Any]]:
        with self.lock:
            return [j for j in self.jobs.values() if j["status"] in statuses]

    def written(self) -> int:
        """Bytes written into the run's folder."""
        return sum(f.stat().st_size for f in self.folder.rglob("*") if f.is_file())


# ------------------------------------------------------------------------------------------------ sources


def _texts(pick: dict[str, Any]) -> str:
    """A pick's words in the order they are heard, `[cut]` between its spans."""
    return " [cut] ".join(" ".join(line["text"] for line in span["lines"]) for span in (pick.get("spans") or [pick]))


def _spans(pick: dict[str, Any]) -> list[tuple[float, float]]:
    return [(float(s["start"]), float(s["end"])) for s in (pick.get("spans") or [pick])]


class Said:
    """What was said in a source, read once: its lines, the words heard, what is off the record, and how a
    speaker is named; with `window`, the editor's numbered sentences of a stretch of it."""

    def __init__(self, source: Source, local_only: bool) -> None:
        from . import _words, lines_of, off_record, sentences

        self.source = source
        self.name: Callable[[str], str] = lambda who: who
        if source.kind == "take":
            from . import cameras
            from .shoot import Shoot, ShootError

            try:
                shot = Shoot.load(source.target, fetch=not local_only)
            except ShootError as error:
                raise RunError(str(error)) from None
            if not shot.cameras:
                raise RunError(f"take {source.target}: no camera of it is on this disk")
            _, _, self.lines, heard = cameras.spoken(shot)
            self.heard = heard or None
            self.name = cameras.character_name
            self.away = [r.shown for r in shot.recordings if not r.here]
        else:
            if source.script is None or not source.script.is_file():
                raise RunError(f"{source.name}: its script ({source.script or 'not named'}) is not there; write it "
                               "once with `media transcript`")
            self.lines = lines_of(source.script)
            self.heard, _ = _words(Path(source.target), str(source.words) if source.words else None)
            self.away = []
        if not self.lines:
            raise RunError(f"{source.name}: nothing is said in it")
        # What the source's notes say (`steer`): stretches never to use are hidden as what is said off the record is.
        from . import steer as steering

        self.steer = steering.for_take(shot) if source.kind == "take" else steering.for_file(source.target)
        self.secret = off_record(sentences(self.lines, self.heard)) + self.steer.avoided()
        self.factor = self.steer.factor if self.steer else None
        self.ranges = source.ranges or [(self.lines[0]["start"], self.lines[-1]["end"])]
        self._shown: tuple[Any, list[dict[str, Any]]] = (None, [])

    def shown(self, taken: Sequence[tuple[float, float]] = ()) -> list[dict[str, Any]]:
        """Its sentences as an editor would be shown them now (`editor.numbered`), with what earlier cuts used
        taken out as it is before an ask (`untaken`): none said off the record, each with whether a cut may open on
        it, by counting's measure (`shorts.opens`), which lets through all a model may open on and more. For
        drawing the stretches to read where enough is left; read again only when more is taken."""
        key = tuple((float(a), float(b)) for a, b in taken)
        if self._shown[0] != key:
            from . import opens, sentences
            from .editor import numbered

            lines, heard = self.untaken(self.lines, self.heard, taken)
            found = sentences(lines, heard) if lines else []
            self._shown = (key, [{**s, "opens": opens(found, s["at"])} for s in numbered(found, self.secret)])
        return self._shown[1]

    def within(self, start: float, end: float) -> tuple[list[dict[str, Any]], Any]:
        from . import within

        return within(self.lines, self.heard, start, end)

    def numbers(self, pick: dict[str, Any], start: float, end: float,
                taken: Sequence[tuple[float, float]] = ()) -> str:
        """A pick as the sentence numbers `--spans` takes, read in the same stretch: `12-15,3-4`. Sentences in
        `taken` (hidden from the editor) are left out, a span split where they were: `12-13,15-15`."""
        from . import sentences
        from .editor import numbered

        lines, heard = self.within(start, end)
        shown = numbered(sentences(lines, heard), self.secret)
        out = []
        for a, b in _spans(pick):
            inside = [s["n"] for s in shown if s["start"] >= a - 0.06 and s["end"] <= b + 0.06
                      and not any(s["start"] < y and x < s["end"] for x, y in taken)]
            run: list[int] = []
            for n in inside + [None]:  # type: ignore[list-item]
                if run and (n is None or n != run[-1] + 1):
                    out.append(f"{run[0]}-{run[-1]}")
                    run = []
                if n is not None:
                    run.append(n)
        return ",".join(out)

    def untaken(self, lines: list[dict[str, Any]], heard: Any, taken: Sequence[tuple[float, float]]
                ) -> tuple[list[dict[str, Any]], Any]:
        """A stretch's lines and words with what earlier cuts of this round used taken out, so the editor is shown
        only what is left."""
        if not taken:
            return lines, heard
        free = lambda a, b: not any(a < y and x < b for x, y in taken)  # noqa: E731
        return ([line for line in lines if free(line["start"], line["end"])],
                [w for w in heard if free(w["start"], w["end"])] if heard is not None else None)


def _on_disk(paths: Sequence[Path]) -> list[Path]:
    from ..cloud import in_cloud

    return [p for p in paths if p.is_file() and not in_cloud(p)]


#: What a script reads: its `[source X]` and `[sound X ...]` marks, and a line's `source:X`, `sound:X`, `camera:X`.
_MARKS = re.compile(r"^\[(source|sound)\s+(\"[^\"]+\"|[^\]]+?)(?:\s+[a-z]+:[^\s\]]+)*\s*\]", re.M)
_KEYS = re.compile(r"[\[,\s](source|sound|camera):\s*(\"[^\"]+\"|[^,\]\s]+)")


def script_reads(script: Path) -> tuple[list[Path], str | None, list[str]]:
    """What a short's script reads: the files it names (from its folder), the take it is cut from (if one), and the
    take's recordings it names by label (a line's `camera:` or `sound:`)."""
    text = script.read_text(encoding="utf-8", errors="replace")
    files: list[Path] = []
    take, labels = None, []
    for kind, said in [*_MARKS.findall(text), *_KEYS.findall(text)]:
        said = said.strip('"')
        if said.lower().startswith("take:"):
            take = said[5:].strip()
        elif said.lower() in ("best", "mix", "auto"):
            continue
        elif "/" in said or Path(said).suffix.lower() in (".mp4", ".mov", ".m4v", ".wav", ".mp3", ".m4a", ".aac",
                                                          ".flac", ".mkv", ".mts"):
            path = Path(said).expanduser()
            files.append(path if path.is_absolute() else script.parent / path)
        else:
            labels.append(said)
    return list(dict.fromkeys(files)), take, list(dict.fromkeys(labels))


# ------------------------------------------------------------------------------------------------ the editor


def writer(plan: Plan) -> tuple[Any, str | None]:
    """The text model the plan's cuts are edited and rated by: the text slot as set, or the plan's `[text]` in its
    place; its `extra` sent with each question too. None, with why, when there is none."""
    from . import editor

    found, why = editor.writer(plan.text.get("model"), plan.text.get("url"))
    if found is not None and plan.text.get("extra") and isinstance(getattr(found, "extra", None), dict):
        found.extra = {**found.extra, **plan.text["extra"]}
    return found, why


JUDGE = """You choose short clips of talks and conversations for social video (Reels, Shorts, TikTok).
Here is one clip, its words in the order they are heard; [cut] marks a cut between two moments.

Title: {title}
Words: {words}

Rate it from 1 to 10: does it open on a hook (a claim, a number, a question), carry one clear idea, make sense with
no context, and end on a finished thought? Answer with JSON only: {{"score": N, "why": "one short sentence"}}"""


def judged(by: Any, pick: dict[str, Any]) -> dict[str, Any] | None:
    """The editor's own rating of a pick, 1 to 10, and why; None when it cannot be asked or answers nothing usable."""
    try:
        reply = by.write(JUDGE.format(title=pick.get("title") or "", words=_texts(pick)[:4000]), limit=2000,
                         as_json=True)
    except Exception as error:  # noqa: BLE001 - a rating not had leaves the cut unrated, never failed
        return {"score": None, "why": f"not rated: {str(error).splitlines()[0][:160] if str(error) else error}"}
    found = re.search(r"\{.*\}", reply or "", re.S)
    try:
        said = json.loads(found.group(0)) if found else {}
        score = float(said.get("score"))
    except (ValueError, TypeError, AttributeError):
        return {"score": None, "why": "not rated: the answer could not be read"}
    return {"score": max(1.0, min(10.0, score)), "why": str(said.get("why") or "")[:300]}


# ------------------------------------------------------------------------------------------------ not made

#: Why a pick was not made, in a few words, beside the editor's own (`editor.TOO_LITTLE` and the rest).
CUT_ALREADY = "its stretch is cut already"
SAME = "the same as another cut"
SAME_REEL = "the same reel again"
COUNTED_NONE = "counting found nothing to cut"
LEFT_OUT = "its source is left out"
FAILED = "the pick failed"
NOT_HERE = "its footage is not here"
UNUSABLE = "the model answered nothing usable"
#: The words that tell why, in a job kept before reasons were (`reason`), looked for in this order.
_SAID = [("everything in its stretch is used already", CUT_ALREADY), ("the same reel as", SAME_REEL),
         ("the same as", SAME), ("source left out", LEFT_OUT), ("pick failed", FAILED), ("not there:", NOT_HERE),
         ("in the cloud:", NOT_HERE), ("answered nothing usable", UNUSABLE), ("answered nothing for", UNUSABLE),
         ("not used:", "the model's picks could not be used"), ("could not be asked", "the model could not be asked"),
         ("nothing to pick", COUNTED_NONE)]


def reason(job: dict[str, Any]) -> str:
    """Why a job that was not made was not, in a few words: what was kept with it, or read from what it says."""
    if job.get("reason"):
        return str(job["reason"])
    why = str(job.get("why") or "")
    return next((reason for said, reason in _SAID if said in why), "another reason")


def not_made(jobs: Sequence[dict[str, Any]]) -> dict[str, int]:
    """How many picks were not made (repeats and skips), by why, the most first."""
    counts: dict[str, int] = {}
    for job in jobs:
        if job.get("status") in ("duplicate", "skipped"):
            counts[reason(job)] = counts.get(reason(job), 0) + 1
    return dict(sorted(counts.items(), key=lambda found: (-found[1], found[0])))


def not_made_told(jobs: Sequence[dict[str, Any]]) -> str:
    """`not_made` in a line: `120 not made: 80 its stretch is cut already, 40 ...`; nothing when all were made."""
    counts = not_made(jobs)
    return f"{sum(counts.values())} not made: " + ", ".join(f"{n} {why}" for why, n in counts.items()) if counts \
        else ""


def _merged(spans: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    """Stretches in time order, those that touch made one."""
    out: list[tuple[float, float]] = []
    for a, b in sorted((float(s[0]), float(s[1])) for s in spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ------------------------------------------------------------------------------------------------ the run


class Runner:
    def __init__(self, plan: Plan, *, say: Callable[[str], None] | None = None) -> None:
        self.plan = plan
        self.state = State(plan.folder)
        self.say = say or (lambda line: None)
        self.stop = threading.Event()
        self.lock = Lock(plan.lock, yield_s=plan.yield_s, say=self.log)
        self.said: dict[str, Said | RunError] = {}
        self.by, self.why_no_model = None, None
        self.saturated: set[str] = set()
        self.dups: dict[str, int] = {}
        #: Running dry: whether each of the last picks came to something, whether the run has widened, how many
        #: new rounds it has started, and why it stopped picking (when it has).
        self.recent: deque[bool] = deque(maxlen=plan.dry["recent"])
        self.widened = False
        self.rounds = 0
        self.ran_dry = ""
        self.dry_scanned = False
        self.page_lock = threading.Lock()
        self.began = time.monotonic()
        self.spent_before = float(self.state.run.get("spent_s", 0.0))
        self.why_stopped = ""
        self.running: dict[str, subprocess.Popen[bytes]] = {}
        self.low_since: float | None = None
        self.sized: dict[str, bool] = {}
        self.size_of: dict[str, int] = {}
        self.cameras: dict[str, list[Path]] = {}
        self.plan_read = plan.path.stat().st_mtime if plan.path.exists() else 0.0
        self.memory_told = 0.0
        self.scanned = -math.inf
        self.ready: dict[str, str] = {}
        self.fetching = threading.Lock()
        #: A trial (`dry`) brings nothing down from the cloud and keeps nothing: it says what a run would do.
        self.trial = False

    # -- log and budget --

    def log(self, line: str) -> None:
        self.state.log(line)
        self.say(line)

    def spent(self) -> float:
        return self.spent_before + time.monotonic() - self.began

    def done(self) -> list[dict[str, Any]]:
        return self.state.of("done")

    def over(self) -> str:
        """Why the run should stop now, or nothing."""
        plan = self.plan
        if (plan.folder / "STOP").exists():
            return "a STOP file was made"
        if self.spent() >= plan.hours * 3600:
            return f"its {plan.hours:g} hours are spent"
        if plan.outputs and len(self.done()) >= plan.outputs:
            return f"{plan.outputs} cuts are made"
        if plan.disk_gb and self.state.run.get("bytes", 0) >= plan.disk_gb * 1e9:
            return f"{plan.disk_gb:g} GB are written"
        if self.ran_dry and self.dry_scanned and not self.state.of("picked", "rendering"):
            return self.ran_dry                   # picking stopped; the cuts that waited are made
        if self.low_disk():
            # Swap and other programs make the free space come and go: nothing new is started while it is under
            # the floor, and the run stops only when it stays there.
            if self.low_since is None:
                self.low_since = time.monotonic()
                self.log(f"the disk has less than {plan.free_gb:g} GB free: nothing new is started until it has "
                         f"more (the run stops if it stays under for {plan.floor_wait_s / 60:.0f} min)")
            elif time.monotonic() - self.low_since >= plan.floor_wait_s:
                return f"the disk has had less than {plan.free_gb:g} GB free for {plan.floor_wait_s / 60:.0f} min"
        elif self.low_since is not None:
            self.log(f"the disk has {shutil.disk_usage(plan.folder).free / 1e9:.0f} GB free again: going on")
            self.low_since = None
        return ""

    def low_disk(self) -> bool:
        return bool(self.plan.free_gb) and shutil.disk_usage(self.plan.folder).free < self.plan.free_gb * 1e9

    def held_back(self) -> str:
        """Why no new cut is started just now, or nothing: the disk under its floor, or too little memory free."""
        if self.low_since is not None or self.low_disk():
            return "disk"
        if self.plan.memory_gb:
            free = available_memory()
            if free is not None and free < self.plan.memory_gb * 1e9:
                return "memory"
        return ""

    # -- picking --

    def source_said(self, source: Source) -> Said | None:
        if source.name not in self.said:
            try:
                if source.kind == "file" and self.plan.local_only and not _on_disk([Path(source.target)]):
                    raise RunError(f"{source.target}: not on this disk (kept only in the cloud, or not there); "
                                   "left out")
                if source.kind == "take":
                    why = self.microphones(source.target)
                    if why:
                        raise RunError(why)
                with _DATABASE:
                    self.said[source.name] = Said(source, self.plan.local_only)
                found = self.said[source.name]
                self.log(f"source {source.name}: {len(found.lines)} lines"
                         + (f"; not read, kept only in the cloud: {', '.join(found.away)}" if found.away else ""))
            except Exception as error:  # noqa: BLE001 - a source that cannot be read is left out of the run
                self.said[source.name] = RunError(str(error).splitlines()[0] if str(error) else repr(error))
                self.log(f"source {source.name} left out: {self.said[source.name]}")
        found = self.said[source.name]
        return found if isinstance(found, Said) else None

    def entries(self) -> list[Source | Reel]:
        return [s for s in self.plan.sources if s.kind != "convs" and s.name not in self.saturated
                and not isinstance(self.said.get(s.name), RunError)] + \
               [r for r in self.plan.reels if r.name not in self.saturated]

    def sample(self, n: int, epoch: int) -> dict[str, Any] | None:
        """Cut number `n` of round `epoch`: which source, which variations, and (for a recording or a take) which
        stretch the editor reads; drawn from the plan's seed, so the same plan draws the same."""
        entries = self.entries()
        if not entries:
            return None
        rng = random.Random(f"{self.plan.seed}:{epoch}:{n}")
        # Widened, the sources are drawn by how much of each is left as well: the ones used least come up most.
        entry = rng.choices(entries, weights=[max(e.weight, 0.0) * (self.share_left(e, epoch) if self.widened
                                                                    else 1.0) + 1e-9 for e in entries])[0]
        vary = variation(self.plan, entry, rng)
        job: dict[str, Any] = {"id": f"c{epoch:02d}{n:05d}" if epoch else f"c{n:05d}", "n": n, "epoch": epoch,
                               "seed": self.plan.seed, "source": entry.name, "vary": vary, "status": "new",
                               "attempts": 0}
        if isinstance(entry, Reel):
            # Music this reel has not been cut to yet, at this shape and length, when there is some.
            made = {(j.get("music"), j["vary"]["aspect"], round(j["vary"]["longest"] / 5))
                    for j in list(self.state.jobs.values()) if j.get("kind") == "reel"
                    and j.get("source") == entry.name and j.get("epoch") == epoch
                    and j["status"] not in ("duplicate", "skipped")}
            fresh = [m for m in entry.music if (str(m), vary["aspect"], round(vary["longest"] / 5)) not in made]
            job.update(kind="reel", music=str(rng.choice(fresh or entry.music)))
            return job
        said = self.source_said(entry)
        if said is None:
            return self.sample(n, epoch)      # left out now: drawn again from the sources that are left
        length = float(vary.get("window") or 0) * 60 or \
            min(max(WINDOW_TIMES * vary["longest"], WINDOW_LEAST), WINDOW_MOST)
        if self.widened:
            length *= self.plan.dry["widen"]
        from .editor import SHORT_BY, SPANS

        taken, tried = self.used(entry.name, epoch)

        def free(shortest: float) -> list[tuple[float, float, float, bool]]:
            return left(said.shown(taken), [], tried, shortest, favour=said.factor)

        # An editor's cut is three runs of sentences at most and may run a fifth short; a counted one is one run.
        runs, by = (SPANS, SHORT_BY) if vary.get("model") else (1, 1.0)
        found = window(rng, said.ranges, length, taken, free=free(vary["shortest"]), least=by * vary["shortest"],
                       runs=runs)
        lowest = self.lowest(entry)
        if found is None and lowest < vary["shortest"]:
            # No stretch has enough left for a cut this long: one as short as the plan allows is asked for.
            found = window(rng, said.ranges, length, taken, free=free(lowest), least=by * lowest, runs=runs)
            if found is not None:
                vary["shortest"] = lowest
        if found is None and not vary.get("model"):
            # Nothing left in one run for a counted cut; an editor's, of up to three, may yet be made here: the
            # source is not picked over while one may (this draw's counting costs nothing, and likely finds none).
            found = window(rng, said.ranges, length, taken, free=free(lowest), least=SHORT_BY * lowest, runs=SPANS)
        widest = self.widest(entry)
        if found is None and widest > length:
            # Nor is it while the longest stretch the plan reads holds a cut that this draw's shorter one does not.
            found = window(rng, said.ranges, widest, taken, free=free(lowest), least=SHORT_BY * lowest, runs=SPANS)
            if found is not None:
                vary["shortest"] = min(vary["shortest"], lowest)
        if found is None:
            self.saturated.add(entry.name)
            self.log(f"{entry.name}: picked over for round {epoch}: no stretch of it has {SHORT_BY * lowest:.0f} s "
                     "left to cut, with a sentence to open on")
            return self.sample(n, epoch)
        a, b = found
        job.update(kind="take" if entry.kind == "take" else "file", target=entry.target, start=round(a, 2),
                   end=round(b, 2))
        return job

    def used(self, source: str, epoch: int) -> tuple[list[tuple[float, float]], list[tuple[float, float, float]]]:
        """What this round has cut from a source (its picks' stretches), and the stretches read for it of which
        nothing came, each with the shortest cut asked of it (the last 200 of them)."""
        taken, tried = [], []
        for job in list(self.state.jobs.values()):
            if job.get("source") != source or job.get("epoch") != epoch or "start" not in job:
                continue
            if job["status"] in ("duplicate", "skipped"):
                tried.append((float(job["start"]), float(job["end"]), float(job["vary"]["shortest"])))
            elif job.get("pick"):
                taken += [(float(a), float(b)) for a, b in job["pick"]["spans"]]
        return taken, tried[-200:]

    def widest(self, entry: Source) -> float:
        """The longest stretch the plan reads of a source for one cut, in seconds, widened when the run is."""
        said = {**self.plan.vary, **entry.vary}
        some = lambda value: [float(x) for x in (value if isinstance(value, (list, dict)) else [value])]  # noqa: E731
        found = [60 * minutes for minutes in some(said.get("window") or 0) if minutes > 0]
        if len(found) < len(some(said.get("window") or 0)):
            # A window left to the engine is some times the cut's longest length, within its bounds.
            found.append(min(max(WINDOW_TIMES * max(some(said["seconds"]), default=0.0), WINDOW_LEAST), WINDOW_MOST))
        return max(found) * (self.plan.dry["widen"] if self.widened else 1.0)

    def lowest(self, entry: Source) -> float:
        """The shortest cut the plan allows of a source, in seconds."""
        said = {**self.plan.vary, **entry.vary}["seconds"]
        found = [float(x) for x in (said if isinstance(said, (list, dict)) else [said])]
        return max(1.0, min(found)) if found else 1.0

    def share_left(self, entry: Source | Reel, epoch: int) -> float:
        """How much of a source this round has not cut, 0 to 1 (1 for a reel, and for a source not read yet)."""
        said = self.said.get(entry.name)
        if not isinstance(said, Said):
            return 1.0
        within = lambda found: sum(s["end"] - s["start"] for s in found  # noqa: E731
                                   if any(a - 0.01 <= s["start"] and s["end"] <= b + 0.01 for a, b in said.ranges))
        whole = within(said.lines)
        return min(1.0, within(said.shown(self.used(entry.name, epoch)[0])) / whole) if whole > 0 else 0.0

    def pick(self, job: dict[str, Any]) -> dict[str, Any]:
        """Ask the editor for the cut a job samples (when its variation has the model on and one is set), and
        rate it; one cut's questions with the lock held. Fills in `pick`, or says why there is none."""
        from . import _title, checked_titles
        from . import editor as editing

        source = next(s for s in self.plan.sources if s.name == job["source"])
        said = self.source_said(source)
        if said is None:
            return {**job, "status": "skipped", "why": "source left out", "reason": LEFT_OUT}
        vary = job["vary"]
        lines, heard = said.within(job["start"], job["end"])
        # What earlier cuts of this round used is not shown again: the editor finds the next best, not the same.
        taken = [tuple(s) for j in self.state.jobs.values() if j.get("source") == job["source"] and j.get("pick")
                 and j.get("epoch") == job["epoch"] and j["status"] not in ("duplicate", "skipped")
                 for s in j["pick"]["spans"]]
        lines, heard = said.untaken(lines, heard, taken)
        if not lines:
            return {**job, "status": "duplicate", "why": "everything in its stretch is used already",
                    "reason": CUT_ALREADY}
        from . import sentences

        def choose(by: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            return editing.choose(lines, 1, shortest=vary["shortest"], longest=vary["longest"], heard=heard, by=by,
                                  secret=said.secret, opening=bool(vary.get("opening")), name=said.name,
                                  holes=taken, favour=said.steer.favour if said.steer else None)

        # The model is not asked, and the lock not waited for, about a stretch it could make no cut of: that one is
        # counted, which costs nothing and opens on more than a model may.
        unasked, why = editing.unaskable(editing.numbered(sentences(lines, heard), said.secret), vary["shortest"],
                                         vary["longest"], taken)
        model = self.by if vary.get("model") and not unasked else None
        picks: list[dict[str, Any]] = []
        how: dict[str, Any] = {}
        began = time.monotonic()
        if model is None:
            picks, how = choose(None)
            if not picks:
                return {**job, "status": "skipped", "why": f"not asked: {why}" if unasked else "nothing to pick",
                        "reason": unasked or COUNTED_NONE}
            if unasked and self.by is not None and vary.get("model"):
                how.setdefault("notes", []).append(f"{getattr(self.by, 'model', 'the model')} not asked: {why}")
        asks = self.by is not None and (model is not None or self.plan.judge)
        with self.lock(f"{job['id']} ({source.name})", self.stop) if asks else _nothing() as held:
            if not held:
                return {**job, "status": "new"}
            if model is not None:
                began = time.monotonic()
                picks, how = choose(model)
            if picks:
                checked_titles(picks, how.setdefault("notes", []))
            judge = judged(self.by, picks[0]) if picks and self.by is not None and self.plan.judge else None
            asked_s = time.monotonic() - began
        if not picks:
            # Why the editor's asks came to nothing, the commonest of them; with no editor, counting found none.
            said_why = how.get("reasons") or [COUNTED_NONE]
            return {**job, "status": "skipped", "why": "; ".join(how.get("notes") or []) or "nothing to pick",
                    "reason": max(dict.fromkeys(said_why), key=said_why.count)}
        chosen = picks[0]
        noted: list[str] = []
        if said.steer:
            steer = said.steer.fresh()
            steer.kept_out(job["start"], job["end"])
            steer.picked(_spans(chosen))
            noted = list(dict.fromkeys(steer.used.values()))
        return {**job, "status": "picked", **({"noted": noted} if noted else {}), "asked_s": round(asked_s, 1),
                "judge": judge, "pick": {
            "spans": _spans(chosen), "numbers": said.numbers(chosen, job["start"], job["end"], taken),
            "title": chosen.get("title") or _title(chosen["lines"][0]["text"]),
            "seconds": round(sum(b - a for a, b in _spans(chosen)), 1), "why": chosen.get("why") or [],
            "edited": chosen.get("told") or [], "picked_by": how.get("picked_by"), "notes": how.get("notes") or [],
            "speakers": chosen.get("speakers") or [], "words": _texts(chosen)[:1200]}}

    def duplicate(self, job: dict[str, Any]) -> str:
        """Why a picked job repeats an earlier one of this round, or nothing."""
        if job["kind"] == "reel":
            key = (job["source"], job["music"], job["vary"]["aspect"], round(job["vary"]["longest"] / 5))
            for other in self.state.jobs.values():
                if other.get("kind") == "reel" and other["id"] != job["id"] and other.get("epoch") == job["epoch"] \
                        and other["status"] not in ("duplicate", "skipped") and \
                        (other["source"], other["music"], other["vary"]["aspect"],
                         round(other["vary"]["longest"] / 5)) == key:
                    return f"the same reel as {other['id']}"
            return ""
        for other in self.state.jobs.values():
            if other.get("source") != job["source"] or other["id"] == job["id"] or not other.get("pick") \
                    or other.get("epoch") != job["epoch"] or other["status"] in ("duplicate", "skipped"):
                continue
            shared = overlap(job["pick"]["spans"], other["pick"]["spans"])
            if shared > self.plan.overlap:
                return f"{shared:.0%} the same as {other['id']}"
        return ""

    def waiting(self) -> int:
        """How many cuts the picker has picked that wait to be made (scripts written elsewhere do not count: the
        editor keeps picking while they are made)."""
        return sum(1 for j in self.state.of("picked") if j.get("kind") != "conv")

    def picker(self) -> None:
        """Pick cuts, one at a time, while there is room in the backlog, until the run stops."""
        backlog = self.plan.backlog or 6 * self.plan.workers
        while not self.stop.is_set():
            if self.waiting() >= backlog or self.held_back() == "disk":
                self.stop.wait(2.0)
                continue
            with self.state.lock:
                epoch, n = self.state.run["epoch"], self.state.run["next"]
                self.state.run["next"] = n + 1
            job = None
            try:
                job = self.sample(n, epoch)
                if job is None:
                    if self.new_round("every source is picked over or left out"):
                        return
                    continue
                if job["kind"] == "reel":
                    job["status"] = "picked"
                else:
                    job = self.pick(job)
                    if job["status"] == "new":       # stopped while waiting for the lock
                        break
            except Exception as error:  # noqa: BLE001 - one pick that fails is told of and skipped
                said = str(error).splitlines()[0] if str(error) else repr(error)
                job = {**(job or {"id": f"c{epoch:02d}{n:05d}" if epoch else f"c{n:05d}", "n": n, "epoch": epoch,
                                  "source": "?"}), "status": "skipped", "why": f"pick failed: {said}"[:500],
                       "reason": FAILED}
            if job["status"] == "picked":
                why = self.duplicate(job)
                if why:
                    job.update(status="duplicate", why=why, reason=SAME_REEL if job["kind"] == "reel" else SAME)
            # A source whose picks keep coming to nothing, repeats and skips alike, is picked over for this round.
            if job["status"] == "picked":
                self.dups[job["source"]] = 0
            else:
                self.dups[job["source"]] = self.dups.get(job["source"], 0) + 1
                if self.dups[job["source"]] >= PICKED_OVER and job["source"] not in self.saturated:
                    self.saturated.add(job["source"])
                    self.log(f"{job['source']}: picked over for round {epoch}")
            self.state.add(job)
            told = job.get("pick", {})
            self.log(f"{job['id']} {job['status']}: {job.get('source')}"
                     + (f" {told.get('seconds')} s \"{told.get('title')}\"" if told else "")
                     + (f", rated {job['judge']['score']}" if (job.get("judge") or {}).get("score") else "")
                     + (f" ({job['why']})" if job.get("why") else ""))
            try:
                if self.dry(job["status"] == "picked"):
                    return
            except Exception as error:  # noqa: BLE001 - taking stock that fails is told of; the picking goes on
                self.log(f"could not tell whether the run is running dry: {error}")

    def dry(self, fresh: bool) -> bool:
        """Take note of whether a pick came to something, and when `share` of the last `recent` did not, do the
        next thing for a run running dry: widen (longer stretches read, the sources used least drawn most), then a
        new round (`new_round`, which stops picking when the plan's `[dry]` allows no more of them). Whether
        picking has stopped."""
        said = self.plan.dry
        self.recent.append(fresh)
        nothing = sum(1 for each in self.recent if not each)
        if len(self.recent) < said["recent"] or nothing < said["share"] * len(self.recent):
            return False
        told = f"running dry: {nothing} of the last {len(self.recent)} picks were repeats or had nothing to cut"
        self.recent.clear()
        if not self.widened:
            self.widened = True
            self.saturated.clear()
            self.dups.clear()
            self.log(f"{told}; widening: stretches {said['widen']:g} times as long are read, and the sources used "
                     "least are drawn most")
            return False
        self.log(f"{told}, widened")
        return self.new_round(f"{nothing} of the last {said['recent']} picks were repeats or had nothing to cut, "
                              "after widening")

    def dried(self, why: str) -> bool:
        """The run has run dry and nothing more helps: picking stops, and the run when the cuts that wait are made
        (`over`); with `stop = false` in the plan's `[dry]`, it rests and picks on. Whether picking has stopped."""
        if not self.plan.dry["stop"]:
            self.log(f"ran dry: {why}; waiting {RESTED:.0f} s before picking on (`stop = false` in the plan's [dry])")
            self.stop.wait(RESTED)
            return self.stop.is_set()
        self.ran_dry = f"it ran dry: {why}"
        self.scanned = -math.inf                  # scripts written elsewhere are looked for once more, and made
        with self.state.lock:
            self.state.run["dry"] = self.ran_dry
            self.state.save()
        self.log(f"ran dry: {why}; picking stops, and the run when the {self.waiting()} cuts that wait are made")
        return True

    def new_round(self, why: str) -> bool:
        """Start the next round, with a new seed: the same stretches may be cut again, in other variations. Whether
        picking has stopped instead: the round just ended picked nothing new, so another would not either, or the
        run has started as many new rounds as the plan's `[dry]` allows (`rounds`)."""
        epoch = self.state.run["epoch"]
        with self.state.lock:
            jobs = list(self.state.jobs.values())
        # What the round sampled and went on to make: cuts with their pick, and reels, which have none.
        fresh = sum(1 for j in jobs if j.get("epoch") == epoch and j["status"] not in ("duplicate", "skipped")
                    and (j.get("pick") or j.get("kind") == "reel"))
        unread = not any(isinstance(s, Said) for s in self.said.values()) and not self.plan.reels and \
            bool(self.said) and all(isinstance(s, RunError) for s in self.said.values())
        if not fresh and not unread:
            if any(s.kind != "convs" for s in self.plan.sources) or self.plan.reels:
                if self.dried(f"round {epoch} picked nothing new"):
                    return True
            else:
                # Only scripts written elsewhere to make: wait for more of them.
                self.log(f"round {epoch} picked nothing new; waiting {RESTED:.0f} s before the next")
                self.stop.wait(RESTED)
            if self.stop.is_set():
                return True
        elif not unread and self.rounds >= self.plan.dry["rounds"]:
            most = self.plan.dry["rounds"]
            if self.dried(f"{why}" + (f", and the {most} new round{'s' if most != 1 else ''} the plan allows "
                                      f"{'are' if most != 1 else 'is'} used" if most
                                      else ", and the plan allows no new round")):
                return True
        self.rounds += 1
        self.widened = False
        self.recent.clear()
        with self.state.lock:
            self.state.run["epoch"] += 1
            self.state.run["next"] = 0
            self.state.save()
        self.saturated.clear()
        self.dups.clear()
        self.log(f"round {self.state.run['epoch']} begins, with a new seed: {why}")
        if unread:
            self.log("no source can be read; the run stops")
            self.stop.set()
            return True
        return False

    # -- scripts written by others --

    def scan(self) -> None:
        """Each new script in a folder of them, whose footage is on this disk, made a job of its own."""
        if time.monotonic() - self.scanned < RESCAN:
            return
        self.scanned = time.monotonic()
        dry = bool(self.ran_dry)            # read after: a run that dries during this look is looked at once more
        # A take refused for its sound is looked at again: its microphone may have been brought down or placed since.
        self.ready = {take: why for take, why in self.ready.items() if not why}
        for source in self.plan.sources:
            if source.kind != "convs":
                continue
            folder = Path(source.target)
            if not folder.is_dir():
                continue
            for script in sorted(folder.rglob("*.conv")):
                if script.name.endswith(".before.conv") or script.name.startswith(".") \
                        or script.stem in ("script", "heard", "transcript") \
                        or any(word in str(script).lower() for word in source.skip):
                    continue
                key = f"{script.resolve()}@{int(script.stat().st_mtime)}"
                known = next((j for j in self.state.jobs.values() if j.get("key") == key), None)
                if known is not None and known["status"] != "skipped":
                    continue
                files, take, labels = script_reads(script)
                missing = [str(f) for f in files if not f.is_file()]
                away = [str(f) for f in files if f.is_file() and f not in _on_disk([f])]
                moved = None if take or missing or len(files) != 1 else self.of_take(script, files[0])
                if moved:
                    take, labels = moved, []        # made from the take, heard through its microphones
                if take and not missing and not away:
                    # Its microphones first (brought down when the plan says), then what it names is looked at.
                    unheard = self.microphones(take)
                    if unheard:
                        away.append(unheard)
                if take and labels:
                    away += self.take_away(take, labels)
                if missing or (away and self.plan.local_only):
                    # Looked at again next time: it may be written, or fetched, by then.
                    if known is None:
                        why = f"not there: {', '.join(missing)}" if missing else f"in the cloud: {', '.join(away)}"
                        self.state.add({"id": f"v{self.convs() + 1:05d}", "kind": "conv", "source": source.name,
                                        "script": str(script), "key": key, "take": take, "as_take": bool(moved),
                                        "status": "skipped",
                                        "why": why[:400], "attempts": 0, "vary": {}, "epoch": self.state.run["epoch"]})
                    continue
                if known is not None:
                    self.state.update(known["id"], status="picked", why="", take=take, as_take=bool(moved))
                    self.log(f"{known['id']} picked: {script}, its footage here now")
                    continue
                ident = f"v{self.convs() + 1:05d}"
                self.state.add({"id": ident, "kind": "conv", "source": source.name, "script": str(script),
                                "key": key, "take": take, "as_take": bool(moved), "status": "picked", "attempts": 0,
                                "vary": {},
                                "epoch": self.state.run["epoch"]})
                self.log(f"{ident} picked: {script}")
        self.dry_scanned = dry

    def of_take(self, script: Path, file: Path) -> str | None:
        """The take a script's one file is a camera of, when that take has microphones placed and the script can be
        moved into it (`shoot.movable`): it is made from the take, so it is heard through them. None otherwise."""
        from .shoot import Shoot, ShootError, member, movable

        try:
            if not movable(script.read_text(encoding="utf-8", errors="replace")):
                return None
            with _DATABASE:
                take = member(file)
                if take is None:
                    return None
                shot = Shoot.load(take, fetch=False)
        except Exception:  # noqa: BLE001 - a file whose take cannot be read is made as it is
            return None
        try:
            found = shot.find(str(file.resolve()))
        except ShootError:
            return None
        if not found.picture or not any(r.microphone for r in shot.recordings):
            return None
        return take

    def convs(self) -> int:
        return sum(1 for j in self.state.jobs.values() if j.get("kind") == "conv")

    def microphones(self, take: str) -> str:
        """Why `take` is not to be cut from, for its sound, or nothing: its microphones kept only in the cloud are
        brought down when the plan says `fetch_cloud` (and given back when the run stops); without that, or when
        one cannot be, the take is left out unless the plan says `camera_sound = "allow"`. Its microphones not
        placed are said. Looked at once a take, and kept for the review page (`run.sound`)."""
        if take in self.ready:
            return self.ready[take]
        from ..cloud import ALREADY, fetch
        from .shoot import Shoot, ShootError

        try:
            with _DATABASE:
                shot = Shoot.load(take, fetch=False)
        except ShootError as error:
            return str(error)
        told: list[str] = []
        if shot.unplaced_microphones:
            told.append(f"warning: take {take}: its microphone {', '.join(shot.unplaced_microphones)} is not placed "
                        f"on its timeline, so it is not heard (`media sync {take}` places it)")
        away = shot.away if self.plan.local_only else []
        failed = []
        if away and self.plan.fetch_cloud and self.trial:
            told.append(f"take {take}: a run would bring {', '.join(r.shown for r in away)} down from the cloud")
        elif away and self.plan.fetch_cloud:
            # One download at a time, so each is measured against the free space the others left.
            with self.fetching:
                for recording in away:
                    self.log(f"take {take}: bringing {recording.shown} down from the cloud ({recording.file})")
                    done, why = fetch(recording.file, keep_free=self.plan.free_gb * 1e9)
                    if done and why != ALREADY:
                        # Brought down by this run: its to give back.
                        with self.state.lock:
                            fetched = self.state.run.setdefault("fetched", [])
                            if str(recording.file) not in fetched:
                                fetched.append(str(recording.file))
                            self.state.save()
                        told.append(f"take {take}: {recording.shown} brought down from the cloud; given back when "
                                    "the run stops")
                    elif not done:
                        failed.append(f"{recording.shown} ({why})")
        elif away:
            failed = [f"{r.shown} (kept only in the cloud)" for r in away]
        why = ""
        if failed:
            if self.plan.camera_sound == "allow":
                told.append(f"warning: take {take}: its microphone {', '.join(failed)} is not heard; its lines are "
                            "heard through the cameras' own sound, as the plan allows")
            else:
                why = (f"take {take}: its microphone {', '.join(failed)} cannot be heard; left out rather than heard "
                       "through the cameras' own sound (`fetch_cloud = true` brings it down; `camera_sound = "
                       "\"allow\"` cuts with the cameras' sound)")
                told.append(f"warning: {why}")
        for line in told:
            self.log(line)
        with self.state.lock:
            self.state.run.setdefault("sound", {})[take] = told
            self.state.save()
        self.ready[take] = why
        return why

    def give_back(self) -> None:
        """Give the files the run brought down back to the cloud drive (`cloud.evict`): only those it brought down."""
        from ..cloud import evict

        with self.state.lock:
            fetched = list(self.state.run.get("fetched", []))
        for path in fetched:
            done, why = evict(path)
            self.log(f"{Path(path).name}: " + ("given back to the cloud drive" if done else
                                               f"not given back ({why}); it stays on this disk"))
            if done:
                with self.state.lock:
                    self.state.run["fetched"] = [p for p in self.state.run.get("fetched", []) if p != path]
                    self.state.save()

    def take_away(self, take: str, labels: Sequence[str]) -> list[str]:
        """The recordings of `take` named by `labels` that are kept only in the cloud."""
        from .shoot import Shoot, ShootError

        try:
            with _DATABASE:
                shot = Shoot.load(take, fetch=False)
        except ShootError:
            return []
        out = []
        for label in labels:
            try:
                found = shot.find(label)
            except ShootError:
                continue
            if not found.here:
                out.append(found.shown)
        return out

    # -- making --

    def priority(self, job: dict[str, Any], made: dict[str, int]) -> float:
        rated = (job.get("judge") or {}).get("score")
        base = 8.0 if job["kind"] == "conv" else 5.0 if job["kind"] == "reel" else (rated if rated else 5.0)
        return base - (0.3 if job["kind"] == "reel" else 0.15) * made.get(job["source"], 0)

    def next_job(self) -> dict[str, Any] | None:
        why = self.held_back()
        if why:
            if why == "memory" and time.monotonic() - self.memory_told > 600:
                self.memory_told = time.monotonic()
                self.log(f"less than {self.plan.memory_gb:g} GB of memory free: waiting to start the next cut")
            return None
        with self.state.lock:
            waiting = self.state.of("picked")
            if not waiting:
                return None
            made: dict[str, int] = {}
            for j in self.state.of("done", "rendering"):
                made[j["source"]] = made.get(j["source"], 0) + 1
            if self.plan.large_at_once:
                # Footage larger than 4K takes a decoder of its size for each line of a cut: a few at once fill memory.
                large = sum(1 for j in self.state.of("rendering") if self.large(j))
                if large >= self.plan.large_at_once:
                    waiting = [j for j in waiting if not self.large(j)]
                    if not waiting:
                        return None
            job = max(waiting, key=lambda j: (self.priority(j, made), -j.get("n", 0)))
            return self.state.update(job["id"], status="rendering", attempts=job.get("attempts", 0) + 1,
                                     began=time.time())

    def large(self, job: dict[str, Any]) -> bool:
        """Whether a cut reads footage larger than 4K (`LARGE_PIXELS`), looked at once for each file."""
        if job["id"] in self.sized:
            return self.sized[job["id"]]
        files: list[Path] = []
        take = job.get("take") or (job.get("target") if job.get("kind") == "take" else None)
        if job.get("kind") == "file":
            files = [Path(job["target"])]
        elif job.get("kind") == "conv":
            files = script_reads(Path(job["script"]))[0]
        if take:
            if take not in self.cameras:
                from .shoot import Shoot, ShootError

                try:
                    with _DATABASE:
                        self.cameras[take] = [r.file for r in Shoot.load(take, fetch=False).cameras]
                except ShootError:
                    self.cameras[take] = []
            files += self.cameras[take]
        self.sized[job["id"]] = any(self.pixels(f) > LARGE_PIXELS for f in _on_disk(files))
        return self.sized[job["id"]]

    def pixels(self, file: Path) -> int:
        from .. import ffmpeg

        key = str(file)
        if key not in self.size_of:
            try:
                found = ffmpeg.probe(file)
                self.size_of[key] = (found.width or 0) * (found.height or 0) if found is not None else 0
            except Exception:  # noqa: BLE001 - a file that cannot be read is not counted as large
                self.size_of[key] = 0
        return self.size_of[key]

    def make(self, job: dict[str, Any]) -> None:
        """Make one cut in a process of its own (`one`), and keep what came of it."""
        folder = self.plan.folder / "cuts" / job["id"]
        folder.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, "-m", "constructive_media", "shorts", "run", str(self.plan.path),
                   str(self.plan.folder), "--one", job["id"]]
        self.log(f"{job['id']} making ({job['kind']}, {job['source']})")
        began = time.monotonic()
        with open(folder / "log.txt", "ab") as out:
            process = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            self.running[job["id"]] = process
            try:
                process.wait(timeout=self.plan.timeout_s)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            finally:
                self.running.pop(job["id"], None)
        result_file = folder / "result.json"
        result = json.loads(result_file.read_text(encoding="utf-8")) if result_file.is_file() else None
        seconds = round(time.monotonic() - began, 1)
        if result and result.get("status") == "done":
            from . import checks

            checks.heard_for_run(result, lambda: self.lock(f"{job['id']}'s captions", self.stop), self.log)
            result["score"], result["checks"] = score(job, result)
            size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
            with self.state.lock:
                self.state.run["bytes"] = self.state.run.get("bytes", 0) + size
            self.state.update(job["id"], status="done", made=result, took_s=seconds, folder=str(folder))
            self.log(f"{job['id']} done in {seconds:.0f} s: {Path(result.get('small') or '').name}, score "
                     f"{result['score']}")
        elif self.stop.is_set() and process.returncode and process.returncode < 0 and not result:
            self.state.update(job["id"], status="picked")    # stopped under it: made again next run
        else:
            tail = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
            why = (result or {}).get("error") or (f"took longer than {self.plan.timeout_s / 60:.0f} min"
                                                  if seconds >= self.plan.timeout_s else " / ".join(tail)[-400:])
            self.state.update(job["id"], status="failed", error=why, took_s=seconds)
            self.log(f"{job['id']} failed in {seconds:.0f} s: {why[:300]}")
        self.page()

    def worker(self) -> None:
        while not self.stop.is_set():
            job = self.next_job()
            if job is None:
                self.stop.wait(2.0)
                continue
            try:
                self.make(job)
            except Exception as error:  # noqa: BLE001 - one cut that fails never stops the run
                self.state.update(job["id"], status="failed", error=str(error)[:500])
                self.log(f"{job['id']} failed: {error}")

    def prepare(self) -> None:
        """Each reel's scout made ready: a scout's folder copied with the clips not on this disk left out."""
        for reel in self.plan.reels:
            folder = self.plan.folder / "reels" / reel.name / "scout"
            if (folder / "scout.json").is_file():
                continue
            if reel.scout is None:
                continue        # scouted by its first job
            from ..reel import scouting

            found = scouting.load(reel.scout)
            here = {str(p) for p in _on_disk([Path(c["file"]) for c in found.get("clips", [])])}
            kept = {**found, "clips": [c for c in found.get("clips", []) if c["file"] in here],
                    "moments": [m for m in found.get("moments", []) if m["file"] in here]}
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "scout.json").write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            self.log(f"reel {reel.name}: {len(kept['moments'])} of {len(found.get('moments', []))} moments on this "
                     "disk")

    def go(self) -> dict[str, Any]:
        """Run until the budget is spent or the run is stopped; what was made."""
        with self.state.lock:
            for job in self.state.of("rendering"):
                job["status"] = "picked" if job.get("attempts", 0) < 2 else "failed"
                job.setdefault("error", "the run stopped while it was being made, twice")
            self.state.run["runs"] = self.state.run.get("runs", 0) + 1
            self.state.run.pop("dry", None)          # why an earlier run stopped picking: this one finds out again
            self.state.save()
        self.rescored()
        self.by, self.why_no_model = writer(self.plan)
        self.log(f"run {self.state.run['runs']} of {self.plan.path.name}: seed {self.plan.seed}, "
                 f"{self.plan.workers} workers, lock {self.plan.lock or 'none'}, editor "
                 + (f"{self.by.model}" if self.by is not None else f"none ({self.why_no_model}): picked by counting"))
        self.why_stopped = self.over()
        if self.why_stopped:
            self.stop.set()
        else:
            self.prepare()
        threads = [] if self.stop.is_set() else [threading.Thread(target=self.picker, name="picker", daemon=True)]
        threads += [threading.Thread(target=self.worker, name=f"worker-{k}", daemon=True)
                    for k in range(self.plan.workers if threads else 0)]
        for thread in threads:
            thread.start()
        last_page = 0.0
        try:
            while not self.stop.is_set():
                self.why_stopped = self.over()
                if self.why_stopped:
                    self.stop.set()
                    break
                self.scan()
                self.reread()
                if time.monotonic() - last_page > 60:
                    with self.state.lock:
                        self.state.run["spent_s"] = round(self.spent(), 1)
                        self.state.save()
                    self.page()
                    last_page = time.monotonic()
                time.sleep(2.0)
        except KeyboardInterrupt:
            self.why_stopped = "it was interrupted"
            self.stop.set()
        self.log(f"stopping: {self.why_stopped or 'stopped'}; letting the {len(self.running)} cuts being made finish")
        for thread in threads:
            thread.join()
        with self.state.lock:
            self.state.run["spent_s"] = round(self.spent(), 1)
            self.state.save()
        self.give_back()
        self.page()
        with self.state.lock:
            unmade = not_made_told(list(self.state.jobs.values()))
        if unmade:
            self.log(unmade)                         # why each pick not made was not, counted
        done = self.done()
        if self.why_stopped.startswith("a STOP file"):
            (self.plan.folder / "STOP").unlink(missing_ok=True)       # done its work: the next run goes on
        self.log(f"stopped: {self.why_stopped}; {len(done)} cuts made")
        from . import report

        with self.state.lock:
            numbers = report.section(list(self.state.jobs.values()), self.state.run, self.plan.folder)[0]
        for line in numbers[2:-1]:
            self.log(f"numbers: {line.removeprefix('- ')}")
        return {"folder": str(self.plan.folder), "made": len(done), "why": self.why_stopped,
                "page": str(self.plan.folder / "index.html")}

    def reread(self) -> None:
        """The plan read again when its file has changed: its sources, weights, variations, budget and lock are
        used from the next cut on (how many workers is kept until the next run)."""
        try:
            changed = self.plan.path.stat().st_mtime
        except OSError:
            return
        if changed == self.plan_read:
            return
        self.plan_read = changed
        try:
            plan = load(self.plan.path, self.plan.folder)
        except RunError as error:
            self.log(f"the plan was changed and cannot be read; going on with the last: {error}")
            return
        plan.workers = self.plan.workers
        self.plan = plan
        self.ready = {}                     # `fetch_cloud` or `camera_sound` may have changed
        self.lock.path, self.lock.yield_s = plan.lock, plan.yield_s
        self.said = {name: said for name, said in self.said.items() if not isinstance(said, RunError)}
        self.saturated.clear()
        self.recent = deque(self.recent, maxlen=plan.dry["recent"])
        self.log("the plan was changed: read again, used from the next cut")

    def rescored(self) -> None:
        """Each cut already made checked again for words said off the record and money, as the engine finds them
        now, and scored again: a check made better since is not missed by the cuts made before it."""
        from . import money_notes, off_record_notes

        changed = 0
        with self.state.lock:
            for job in self.state.of("done"):
                made, script = job.get("made") or {}, Path((job.get("made") or {}).get("conv") or "")
                if not script.suffix == ".conv" or not script.is_file():
                    continue
                kept = [n for n in made.get("notes", []) if not re.search(r"off the\s+record|: money \(", n)]
                notes = off_record_notes(script) + money_notes(script) + kept
                if notes != made.get("notes"):
                    made["notes"] = notes
                    made["score"], made["checks"] = score(job, made)
                    changed += 1
            if changed:
                self.state.save()
        if changed:
            self.log(f"{changed} cuts made before checked again for money and what is off the record, and scored again")

    def page(self) -> None:
        with self.page_lock:
            write_page(self.plan, self.state, self.spent(), self.why_stopped if self.stop.is_set() else "")


@contextmanager
def _nothing() -> Iterator[bool]:
    yield True


def available_memory() -> float | None:
    """Bytes of memory free for new work (free, inactive and purgeable pages; Linux's MemAvailable), or None where
    it cannot be read."""
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            found = re.search(r"^MemAvailable:\s+(\d+) kB", meminfo.read_text(), re.M)
            return float(found.group(1)) * 1024 if found else None
        said = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    size = re.search(r"page size of (\d+) bytes", said)
    pages = {k.strip().lower(): int(v) for k, v in re.findall(r"^(Pages [^:]+):\s+(\d+)\.", said, re.M)}
    if not size or not pages:
        return None
    return float(sum(pages.get(k, 0) for k in ("pages free", "pages inactive", "pages speculative",
                                                  "pages purgeable")) * int(size.group(1)))


# ------------------------------------------------------------------------------------------------ one cut


def one(plan: Plan, ident: str) -> dict[str, Any]:
    """Make job `ident`'s cut into its folder (`cuts/ID/`): its script written from its pick, framed, made as a
    small copy, its stills taken, its warnings gathered; written to result.json there too."""
    from .. import ffmpeg

    state = State(plan.folder)
    job = state.jobs[ident]
    if plan.hardware:
        ffmpeg.decode_in_hardware()          # the framing's looks at the footage too, not only the render
    folder = plan.folder / "cuts" / ident
    folder.mkdir(parents=True, exist_ok=True)
    say = lambda line: print(line, file=sys.stderr, flush=True)  # noqa: E731
    try:
        result = {"reel": _one_reel, "conv": _one_conv}.get(job["kind"], _one_short)(plan, job, folder, say)
        result["status"] = "done"
        from . import checks

        result.update(checks.for_run(plan, job, result, say))      # what a machine can find wrong with it
        if result.get("findings") and result.get("small"):
            from . import noted

            noted.add_said(result["small"], noted.check_notes(result["findings"]))
    except Exception as error:  # noqa: BLE001 - told in result.json; the run goes on
        import traceback

        traceback.print_exc()
        result = {"status": "failed", "error": (str(error).splitlines() or [repr(error)])[0][:500]}
    (folder / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return result


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40] or "cut"


def _one_short(plan: Plan, job: dict[str, Any], folder: Path, say: Callable[[str], None]) -> dict[str, Any]:
    from . import make
    from .edit import render

    vary, source = job["vary"], next(s for s in plan.sources if s.name == job["source"])
    common = dict(count=1, aspect=vary["aspect"], shortest=vary["shortest"], longest=vary["longest"],
                  editor=None, spans=job["pick"]["numbers"], start=job["start"], end=job["end"], opening=False,
                  look=vary.get("look") or None, grade=bool(vary.get("grade", True)), render=False, progress=say)
    shot = None
    if job["kind"] == "take":
        from . import cameras
        from .shoot import Shoot

        shot = Shoot.load(source.target, fetch=not plan.local_only, camera_sound=plan.camera_sound)
        told = cameras.make(source.target, folder, shoot=shot,
                            **({"widen": float(vary["widen"])} if vary.get("widen") is not None else {}), **common)
    else:
        told = make(source.target, folder, script=source.script,
                    words=str(source.words) if source.words else None, **common)
    script = Path(told["shorts"][0]["script"])
    named = folder / f"{job['id']}-{_slug(job['pick']['title'])}.conv"
    script.replace(named)
    _edited(named, job)
    _steered(named, source, shot)
    made = _render(named, plan, say, shoot=shot, words=source.words if job["kind"] != "take" else None, job=job)
    return {**made, "notes": told.get("editor", {}).get("notes", []) + made["notes"],
            "framed": told["shorts"][0].get("framed"), "title": job["pick"]["title"]}


def _steered(script: Path, source: Source, shot: Any) -> None:
    """A cut's script changed as its source's notes say (`steer`): its start and end, framing, cameras, microphones,
    who says each line; each note that did so said at its head."""
    from . import steer as steering

    steer = steering.for_take(shot) if shot is not None else steering.for_file(source.target)
    if steer:
        steer.apply(script, shot=shot, picture=steering.sizes(source.target if shot is None else None, shot))


def _edited(script: Path, job: dict[str, Any]) -> None:
    """A written short's script with the job's own variations (its `[frame]`, its captions) and a note of where
    it came from: the job, its seed, the editor's reasons and rating."""
    vary = job["vary"]
    text = script.read_text(encoding="utf-8")
    head, sep, body = text.partition("\n---\n")
    follows = re.fullmatch(r"follow:([A-Z][A-Z0-9_]*)", vary.get("frame") or "")
    if follows and not re.search(rf"^{follows.group(1)}\s*:", head, re.M):
        vary = {**vary, "frame": ""}            # not in this short: its framing is left as written
    if vary.get("frame"):
        mark = f"[frame {vary['frame']}]"
        # The job's framing for the whole short: each line's own framing keys give way to it.
        body = re.sub(r",\s*(?:follow|zoom|offset|ease):[^,\]\n]*", "", body)
        body = re.sub(r"\[\s*(?:follow|zoom|offset|ease):[^,\]\n]*,\s*", "[", body)
        body, count = re.subn(r"^\[frame [^\]\n]*\]$", mark, body, count=1, flags=re.M)
        if not count:
            body = re.sub(r"^(\[output [^\]\n]*\])$", rf"\1\n{mark}", body, count=1, flags=re.M)
    if vary.get("captions") and not vary.get("look"):
        body = re.sub(r"^\[captions [a-z]+", f"[captions {vary['captions']}", body, count=1, flags=re.M)
    pick, judge = job["pick"], job.get("judge") or {}
    notes = [f"# cut {job['id']}: seed {job['seed']}, round {job['epoch']}, draw {job['n']}; read "
             f"{job['start']:g}-{job['end']:g} s; spans {pick['numbers']}; picked by {pick.get('picked_by')}"]
    if pick.get("why"):
        notes.append("# editor: " + "; ".join(pick["why"])[:400])
    if judge.get("score"):
        notes.append(f"# rated {judge['score']:g}/10: {judge.get('why', '')}")
    notes += [f"# notes: {said}" for said in job.get("noted") or []]
    script.write_text("\n".join(notes) + "\n" + head + sep + body, encoding="utf-8")


def _render(script: Path, plan: Plan, say: Callable[[str], None], *, shoot: Any = None,
            target: Path | None = None, words: Path | None = None, job: dict[str, Any] | None = None
            ) -> dict[str, Any]:
    """A short made from its script as a small copy (the full size kept only when the plan says), its stills, and
    the engine's warnings of it. `words` is the source's words file the plan names, to time the script's words by
    (else the one beside the recording). The small copy's notes say what it was made from (`shorts.noted`), with
    what the run drew it with (`job`)."""
    from . import money_notes, noted, off_record_notes
    from .edit import preview, render

    target = target or script.with_suffix(".mp4")
    told = render(script, target, shoot=shoot, encoder=plan.encoder, hardware=plan.hardware, progress=say,
                  fillers=plan.fillers, remove=plan.remove, **({"words": str(words)} if words else {}),
                  recipe=noted._recipe(job) if job else None)
    small = preview(target, encoder=plan.encoder)
    if not plan.keep_full:
        target.unlink(missing_ok=True)
        if told.get("notes_file") and Path(told["notes_file"]).parent == target.parent:
            Path(told["notes_file"]).unlink(missing_ok=True)     # the small copy's notes say it all
    sheet = stills(small, small.with_name(small.name.replace(".small.mp4", ".sheet.jpg")), told["seconds"])
    warned = off_record_notes(script) + money_notes(script)
    return {"conv": str(script), "small": str(small), "full": str(target) if plan.keep_full else None,
            "sheet": str(sheet) if sheet else None, "seconds": round(told["seconds"], 1), "size": told["size"],
            "notes": warned + told["notes"], "encoder": told.get("encoder"),
            "grade": ", ".join(sorted({k for g in told.get("graded", []) for k in g if k != "line"})) or "none",
            **({"fillers": told["fillers"]} if told.get("fillers") else {}),
            **({"origin": told["origin"]} if told.get("origin") else {})}


def _one_conv(plan: Plan, job: dict[str, Any], folder: Path, say: Callable[[str], None]) -> dict[str, Any]:
    script = Path(job["script"])
    shot = None
    made_from = script
    if job.get("take"):
        from .shoot import Shoot

        shot = Shoot.load(job["take"], fetch=not plan.local_only, camera_sound=plan.camera_sound)
    if job.get("as_take") and shot is not None:
        # One camera's file of a take with microphones: made from the take, heard through them.
        from .shoot import as_take

        files = script_reads(script)[0]
        moved = as_take(script.read_text(encoding="utf-8"), shot, shot.find(str(files[0].resolve()))) if files \
            else None
        if moved is not None:
            # Made beside the original, so what it names from its folder (a look, a picture) is found as written;
            # a name starting with `.` is not taken for a new script by the scan.
            made_from = script.with_name(f".{job['id']}.{script.name}")
            made_from.write_text(moved, encoding="utf-8")
            say(f"made from take {shot.name}")
    try:
        made = _render(made_from, plan, say, shoot=shot, target=folder / f"{job['id']}-{script.stem}.mp4", job=job)
    finally:
        shutil.copy2(made_from, folder / script.name)
        if made_from != script:
            made_from.unlink(missing_ok=True)
    title = next((line[2:].split(":")[0] for line in script.read_text(encoding="utf-8").splitlines()
                  if line.startswith("# ")), script.stem)
    return {**made, "conv": str(folder / script.name), "written": str(script), "title": title[:120]}


def _one_reel(plan: Plan, job: dict[str, Any], folder: Path, say: Callable[[str], None]) -> dict[str, Any]:
    from .. import reel as reels

    entry = next(r for r in plan.reels if r.name == job["source"])
    scout = plan.folder / "reels" / entry.name / "scout"
    if not (scout / "scout.json").is_file():
        clips = _on_disk([p for f in entry.footage for p in (sorted(f.rglob("*")) if f.is_dir() else [f])
                          if p.suffix.lower() in (".mp4", ".mov", ".m4v", ".mts")])
        if not clips:
            raise RunError(f"reel {entry.name}: no footage on this disk")
        reels.scout([str(c) for c in clips], scout, progress=say)
    vary = job["vary"]
    length = round((vary["shortest"] + vary["longest"]) / 2)
    aspect = vary["aspect"] if vary["aspect"] in ("9:16", "1:1", "4:5", "16:9") else "9:16"
    target = folder / f"{job['id']}-{entry.name}-{Path(job['music']).stem}.mp4"
    told = reels.make([str(scout)], target, music=job["music"], length=length, aspect=aspect, preview=True,
                      progress=say)
    small = Path(told.get("preview") or target.with_name(f"{target.stem}.small.mp4"))
    if not plan.keep_full:
        target.unlink(missing_ok=True)
    sheet = stills(small, small.with_name(small.name.replace(".small.mp4", ".sheet.jpg")), told["seconds"])
    return {"conv": told["script"], "small": str(small), "sheet": str(sheet) if sheet else None,
            "seconds": told["seconds"], "notes": [told["advice"]] if told.get("advice") else [],
            "title": f"{entry.name} to {Path(job['music']).stem}", "shots": told.get("shots")}


def stills(video: Path, target: Path, seconds: float, *, tall: int = 400) -> Path | None:
    """Three stills of a cut side by side (a fifth, a half and four fifths in), `tall` pixels high."""
    from .. import ffmpeg

    if not video.is_file():
        return None
    inputs: list[str | Path] = []
    for at in (0.2, 0.5, 0.8):
        inputs += ["-ss", f"{max(0.0, seconds * at):.2f}", "-i", video]
    graph = ";".join(f"[{k}:v]scale=-2:{tall},setsar=1[s{k}]" for k in range(3)) + ";[s0][s1][s2]hstack=3[out]"
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                   "-map", "[out]", "-frames:v", "1", "-q:v", "4", target)
    except ffmpeg.FfmpegError:
        return None
    return target


# ------------------------------------------------------------------------------------------------ the score

#: What each of the engine's warnings takes off a cut's score, and the words that find it in a note.
CHECKS = [
    ("off the record", 40, re.compile(r"off the\s+record", re.I)),
    ("camera sound", 30, re.compile(r"camera's own sound", re.I)),
    ("money", 25, re.compile(r": money \(|money shown|figures? on (a|the) slide", re.I)),
    ("carried zoom", 8, re.compile(r"carried|held into", re.I)),
    ("sliver", 8, re.compile(r"sliver", re.I)),
    ("framing", 8, re.compile(r"face (was )?not found|no face|half a face|cut off|faces? in the picture", re.I)),
    ("title replaced", 3, re.compile(r"title .*(replaced|names)", re.I)),
]


def score(job: dict[str, Any], made: dict[str, Any]) -> tuple[int, list[str]]:
    """A cut's score, 0 to 100, and the checks that took from it: the editor's rating (1 to 10, as tens; 50 when
    unrated), less each warning the engine gave (`CHECKS`, framing counted up to three times), a little less for a
    pick made by counting, a little more for a length that suits a phone (25 to 50 s)."""
    rated = (job.get("judge") or {}).get("score")
    value = float(rated) * 10 if rated else 50.0
    checks: list[str] = []
    notes = [*made.get("notes", []), *((job.get("pick") or {}).get("notes") or [])]
    for name, cost, found in CHECKS:
        hits = sum(1 for note in notes if found.search(note))
        if hits:
            times = min(hits, 3) if name == "framing" else 1
            value -= cost * times
            checks.append(name + (f" x{hits}" if hits > 1 else ""))
    if job.get("kind") in ("file", "take") and "counting" in str((job.get("pick") or {}).get("picked_by") or ""):
        value -= 5
        checks.append("picked by counting")
    if 25 <= float(made.get("seconds") or 0) <= 50:
        value += 3
    from .checks import penalty

    cost, found = penalty(made.get("findings"))             # what the machine checks found in the finished cut
    return int(max(0, min(100, round(value - cost)))), checks + found


# ------------------------------------------------------------------------------------------------ the page


def _clock(seconds: float) -> str:
    seconds = float(seconds)
    return f"{int(seconds // 3600)}:{int(seconds % 3600 // 60):02d}:{seconds % 60:04.1f}" if seconds >= 3600 \
        else f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def write_page(plan: Plan, state: State, spent: float, stopped: str = "") -> None:
    """index.html and index.md in the run's folder: the cuts made, best first, and how the run is going."""
    with state.lock:
        jobs = [dict(j) for j in state.jobs.values()]
    done = sorted((j for j in jobs if j["status"] == "done"), key=lambda j: -j["made"].get("score", 0))
    counts: dict[str, int] = {}
    for j in jobs:
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    hours = max(spent / 3600, 1e-6)
    rate = len(done) / hours
    left = max(0.0, plan.hours - hours)
    expected = len(done) + (0 if stopped else rate * left)
    if plan.outputs:
        expected = min(expected, plan.outputs)
    written = state.run.get("bytes", 0) / 1e9
    free = shutil.disk_usage(plan.folder).free / 1e9
    # Dry, with picking stopped and the cuts that waited still being made, it says so while it runs on.
    dry = f"running, picking stopped ({state.run['dry']}), the cuts that wait being made" if state.run.get("dry") \
        else "running"
    status = (f"stopped: {stopped}" if stopped else dry) + \
        f"; {hours:.1f} of {plan.hours:g} h; {len(done)} cuts made ({rate:.1f} an hour, about {expected:.0f} by the " \
        f"end); {', '.join(f'{v} {k}' for k, v in sorted(counts.items()))}; {written:.2f} GB written, {free:.0f} GB free"
    status += f". {not_made_told(jobs)}" if not_made(jobs) else ""

    def rel(path: str | None) -> str:
        return os.path.relpath(path, plan.folder) if path else ""

    def where(j: dict[str, Any]) -> str:
        if j["kind"] == "conv":
            return f"{j['source']}: {Path(j['script']).name}"
        if j["kind"] == "reel":
            return f"{j['source']}, to {Path(j['music']).stem}"
        spans = ", cut to ".join(f"{_clock(a)}-{_clock(b)}" for a, b in (j.get("pick") or {}).get("spans", []))
        return f"{j['source']} {spans}"

    def reasons(j: dict[str, Any]) -> list[str]:
        out = []
        if (j.get("judge") or {}).get("why"):
            out.append(f"rated {j['judge'].get('score') or '-'}/10: {j['judge']['why']}")
        out += [w for w in (j.get("pick") or {}).get("why", [])[:3]]
        return out

    def warnings(j: dict[str, Any]) -> list[str]:
        from .checks import lines as found_lines

        return (found_lines(j["made"].get("findings"))
                + [n.removeprefix("warning: ") for n in j["made"].get("notes", [])
                   if any(found.search(n) for _, _, found in CHECKS) or n.startswith("warning")])[:8]

    rows_md, rows_html = [], []
    for rank, j in enumerate(done, start=1):
        m = j["made"]
        vary = j.get("vary") or {}
        what = " · ".join(x for x in [vary.get("aspect"), Path(vary["look"]).stem if vary.get("look") else "",
                                       f"widen {vary['widen']}" if j["kind"] == "take" and vary.get("widen") else "",
                                       vary.get("frame") or "", f"grade {m.get('grade')}" if m.get("grade") else ""]
                          if x)
        m.setdefault("small", m.get("conv", "")); m.setdefault("conv", ""); m.setdefault("seconds", 0)
        rows_md.append(f"## {rank}. {m.get('title')} ({m.get('score')})\n\n"
                       f"![]({rel(m.get('sheet'))})\n\n"
                       f"- **Cut:** [{Path(m['small']).name}]({rel(m['small'])}), {m['seconds']:.0f} s; "
                       f"script `{rel(m['conv']) if str(m['conv']).startswith(str(plan.folder)) else m['conv']}`\n"
                       f"- **From:** {where(j)}; {what}\n"
                       + "".join(f"- **Why:** {r}\n" for r in reasons(j))
                       + (f"- **Checks:** {', '.join(m.get('checks') or [])}\n" if m.get("checks") else "")
                       + "".join(f"- warning: {w}\n" for w in warnings(j)))
        rows_html.append(
            f"<tr><td class=n>{rank}<div class=score>{m.get('score')}</div></td>"
            f"<td><a href=\"{html.escape(rel(m['small']))}\"><img loading=lazy src=\"{html.escape(rel(m.get('sheet')))}\" "
            f"alt=\"stills\"></a></td><td><div class=title>{html.escape(str(m.get('title')))}</div>"
            f"<div class=meta>{m['seconds']:.0f} s · {html.escape(where(j))} · {html.escape(what)} · {j['id']}</div>"
            + "".join(f"<div class=why>{html.escape(r)}</div>" for r in reasons(j))
            + "".join(f"<span class=warn>{html.escape(c)}</span>" for c in m.get("checks") or [])
            + "".join(f"<div class=note>{html.escape(w)}</div>" for w in warnings(j))
            + f"<div class=meta><a href=\"{html.escape(rel(m['conv']) if str(m['conv']).startswith(str(plan.folder)) else 'file://' + m['conv'])}\">script</a></div></td></tr>")
    failed = [j for j in jobs if j["status"] == "failed"]
    # What the takes are heard through: microphones left out, brought down or not placed, and the cuts that were heard
    # through a camera's own sound in a take with microphones.
    with state.lock:
        sound = [line for told in (state.run.get("sound") or {}).values() for line in told]
    cameras = [j["id"] for j in done if any(c.startswith("camera sound") for c in j["made"].get("checks") or [])]
    if cameras:
        sound.append(f"warning: {len(cameras)} cuts have lines heard through a camera's own sound in a take with "
                     f"microphones: {', '.join(cameras[:20])}{' and more' if len(cameras) > 20 else ''}")
    from . import report

    numbers_md, numbers_html = report.section(jobs, state.run, plan.folder)
    sound_md = ["## Sound", "", *[f"- {line}" for line in sound], ""] if sound else []
    sound_html = ("<h2>Sound</h2><ul>" + "".join(f"<li class=note>{html.escape(line)}</li>" for line in sound)
                  + "</ul>") if sound else ""
    tail_md = ["", "## Failed", ""] + [f"- {j['id']} ({j.get('source')}): {j.get('error', '')[:200]}" for j in failed] \
        if failed else []
    how = (f"Stop it: `touch {plan.folder / 'STOP'}` (the cuts being made finish first). Go on: run "
           f"`media shorts run {plan.path}` again. Make a cut full size: `media shorts render SCRIPT.conv`.")
    md = "\n".join([f"# Cuts from {plan.path.name}", "", status, "", how, "", *numbers_md, *sound_md, *rows_md,
                    *tail_md, ""])
    page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="120"><title>Cut review</title><style>
:root{{--bg:#fafafa;--fg:#1a1a1a;--muted:#666;--line:#ddd;--warn:#b54708;--warnbg:#fef0c7}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111;--fg:#eee;--muted:#999;--line:#333;--warn:#fdb022;--warnbg:#3a2a05}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.4 system-ui,sans-serif;margin:0 auto;max-width:1200px;padding:16px}}
table{{border-collapse:collapse;width:100%}}td{{border-top:1px solid var(--line);padding:10px 8px;vertical-align:top}}
img{{max-width:100%;height:auto;max-height:240px;border-radius:4px}}.n{{width:3em;text-align:center;color:var(--muted)}}
.score{{font-size:20px;font-weight:600;color:var(--fg)}}.title{{font-weight:600;font-size:16px}}.meta,.why{{color:var(--muted);font-size:13px}}
.warn{{display:inline-block;background:var(--warnbg);color:var(--warn);border-radius:3px;padding:0 6px;margin:4px 4px 0 0;font-size:12px}}
.note{{color:var(--warn);font-size:12px}}code{{font-size:12px}}a{{color:inherit}}
@media (max-width:700px){{td{{display:block;border:0}}tr{{display:block;border-top:1px solid var(--line)}}.n{{text-align:left}}}}
</style></head><body><h1>Cuts from {html.escape(plan.path.name)}</h1><p>{html.escape(status)}</p>
<p class=meta>{html.escape(how)}</p>{numbers_html}{sound_html}<table>{''.join(rows_html)}</table>
{('<h2>Failed</h2><ul>' + ''.join(f'<li>{j["id"]} ({html.escape(str(j.get("source")))}): {html.escape(str(j.get("error", ""))[:200])}</li>' for j in failed) + '</ul>') if failed else ''}
</body></html>"""
    for name, text in (("index.md", md), ("index.html", page)):
        part = plan.folder / f".{name}.part"
        part.write_text(text, encoding="utf-8")
        part.replace(plan.folder / name)


# ------------------------------------------------------------------------------------------------ entry


def run(plan_file: str | Path, folder: str | Path | None = None, *, workers: int | None = None,
        say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Run a plan until its budget is spent or it is stopped (`Runner`); what was made."""
    plan = load(plan_file, folder)
    if workers:
        plan.workers = workers
    runner = Runner(plan, say=say)

    def stop(signum: int, _: Any) -> None:
        runner.why_stopped = f"it was told to stop (signal {signum})"
        runner.stop.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, stop)
    told = runner.go()
    with runner.state.lock:
        told["not_made"] = not_made(list(runner.state.jobs.values()))
    return told


class _Trial:
    """A run's state that is kept nowhere: what `dry` samples against."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.run: dict[str, Any] = {}
        self.lock = threading.RLock()

    def save(self) -> None:
        pass


def dry(plan_file: str | Path, folder: str | Path | None = None, count: int = 10,
        say: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    """The first `count` cuts a plan would sample, nothing asked, made, written or brought down from the cloud:
    each source's stretch and variations. `say` is told what a run would write in its log of each source: how many
    lines it has, or why it is left out."""
    plan = load(plan_file, folder)
    runner = Runner.__new__(Runner)
    runner.plan, runner.said, runner.saturated, runner.dups, runner.widened = plan, {}, set(), {}, False
    runner.ready, runner.fetching, runner.trial = {}, threading.Lock(), True
    runner.state = _Trial()  # type: ignore[assignment]
    runner.log = say or (lambda line: None)  # type: ignore[method-assign]
    return [job for n in range(count) if (job := runner.sample(n, 0)) is not None]
