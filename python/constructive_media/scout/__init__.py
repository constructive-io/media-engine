"""Scouting: every recording in a folder tree heard, and the clips worth cutting from it found and ranked.

    media scout footage/ more-footage/ --out scouted/

For each recording with speech in it, one at a time:

1. its fingerprint is found and it is heard, or found heard before
   (`transcription.hearings`), which leaves its sound copy in the work folder;
2. its script is written (who speaks when, `conv.written`) from that copy;
3. the editor picks candidate clips from its sentences, as `media shorts` does
   (`shorts.editor`: the text model when one is set, counting otherwise);
4. each candidate is written as a `.conv` ready for `media shorts render`, its
   `[source]` the original recording, with three stills of it taken while the
   picture is at hand, and a line in `candidates.jsonl`;
5. `index.html` ranks every candidate found so far, across every recording:
   where it is from, when, how long, its title, why it was picked, and what to
   look out for (money talked of, something said off the record, footage
   marked not for posting).

Nothing is rendered: a person, or a runner, renders the ones chosen.

A run can be stopped and started again: what is done is kept in `state.json`
and is not done again, and a recording heard before is not heard again. It
stops before the next recording when a file called `STOP` is in the output
folder, or when the disk has less free than `stop_below` (a recording already
here costs a few megabytes; the floor is for what is brought down). The order is the
recordings already on this machine first, then those kept only in the cloud,
smallest first; each group in an order shuffled by `seed`, so a run started
again goes the same way.

A recording kept only in the cloud is brought down by being read, and only
when it fits above the floor. Once its sound copy and stills are made, the
`release` program, when one is given, is run with its path to give the space
back, or with `evict_after` the engine gives it back itself (`cloud.evict`, on
macOS; elsewhere it says so and keeps it); only a file that was kept only in
the cloud when the run first saw it, and as the run reached it, is ever released.

The graphics card is shared: each recording's hearing and picking hold the
engine's lock (`gpu.alone`), and `lock`, a folder made with `mkdir` that other
programs on the machine take the same way, is held around them too, one
recording at a time, so whatever else is waiting gets its turn in between.
"""

from __future__ import annotations

import fnmatch
import hashlib
import html
import json
import os
import random
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..settings import Settings

#: Folders never scouted: what the engine and editors make beside footage.
MADE = ("edits", "exports", "previews", "proxies", "renders", "work", "out", "shorts-*", "teasers-*", "reels-*",
        "vibes-*", "*.cut", "stills")
#: The shortest recording worth scouting, in seconds.
SHORTEST_RECORDING = 60.0
#: Roughly one candidate for this many seconds of recording, between FEWEST and MOST.
SECONDS_A_CANDIDATE = 360.0
FEWEST, MOST = 1, 10
#: Stills taken of each candidate, spread over it.
STILLS = 3
STILL_WIDTH = 480
#: Room kept beside a recording being brought down from the cloud, on top of its size, in bytes.
ROOM = 2 << 30
#: Below this much free space, in GB, the run stops before the next recording, whatever it is.
STOP_BELOW_GB = 10.0
#: How often the lock folder is tried again, in seconds.
LOCK_WAIT = 20.0

Say = Callable[[str], None]


class ScoutingError(RuntimeError):
    """A scout could not be run."""


# Finding the recordings


def made_here(path: Path, skip: Sequence[str]) -> bool:
    """Whether a folder or file is one the engine or an editor made, or one asked to be skipped (`skip`, patterns
    of names, matched without regard to case)."""
    name = path.name.lower()
    return any(fnmatch.fnmatch(name, pattern.lower()) for pattern in (*MADE, *skip))


def found(roots: Sequence[str | Path], skip: Sequence[str] = ()) -> list[Path]:
    """The recordings under `roots`: video files not made by the engine (a short beside its `.conv`, a phone copy
    `NAME.small.mp4`), in folders not skipped."""
    from ..ingest import VIDEO_EXTENSIONS

    out: list[Path] = []
    for root in roots:
        top = Path(root).expanduser()
        if top.is_file():
            out.append(top)
            continue
        for folder, names, files in os.walk(top):
            here = Path(folder)
            names[:] = sorted(name for name in names if not name.startswith(".") and not made_here(here / name, skip))
            for name in sorted(files):
                file = here / name
                if name.startswith(".") or file.suffix.lower() not in VIDEO_EXTENSIONS or made_here(file, skip):
                    continue
                if name.lower().endswith(".small.mp4") or file.with_suffix(".conv").exists():
                    continue
                out.append(file)
    return list(dict.fromkeys(out))


def count_for(seconds: float) -> int:
    """How many candidates to ask of a recording this long."""
    return max(FEWEST, min(MOST, round(seconds / SECONDS_A_CANDIDATE)))


def slug(path: Path, roots: Sequence[Path]) -> str:
    """A short name for a recording, unique and the same every run: its folder and name, and a hash of its path."""
    where = str(path)
    for root in roots:
        try:
            where = str(path.relative_to(root.parent))
            break
        except ValueError:
            continue
    words = re.sub(r"[^a-z0-9]+", "-", where.lower().rsplit(".", 1)[0]).strip("-")
    return f"{words[-60:].strip('-')}-{hashlib.sha1(str(path).encode()).hexdigest()[:6]}"


# Locks, the floor and stopping


@contextmanager
def folder_lock(folder: Path | None, say: Say | None = None) -> Iterator[None]:
    """Hold a lock other programs take the same way: a folder made with `mkdir`, removed when done."""
    if folder is None:
        yield
        return
    folder = Path(folder).expanduser()
    told = False
    while True:
        try:
            folder.mkdir()
            break
        except FileExistsError:
            if not told and say:
                say(f"waiting for {folder.name} (held by another job)")
                told = True
            time.sleep(LOCK_WAIT)
    try:
        yield
    finally:
        try:
            folder.rmdir()
        except OSError:
            pass


def free(path: Path) -> int:
    """Bytes free on the disk `path` is on."""
    return shutil.disk_usage(path).free


# State


class State:
    """What a scout has done, kept in `state.json` in its folder so a run started again goes on from there."""

    def __init__(self, out: Path) -> None:
        self.file = out / "state.json"
        self.held: dict[str, Any] = {"recordings": {}, "online_at_start": {}}
        if self.file.is_file():
            self.held = json.loads(self.file.read_text(encoding="utf-8"))
            self.held.setdefault("recordings", {})
            self.held.setdefault("online_at_start", {})

    def of(self, path: Path) -> dict[str, Any]:
        return self.held["recordings"].setdefault(str(path), {})

    def save(self) -> None:
        part = self.file.with_suffix(".part")
        part.write_text(json.dumps(self.held, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(part, self.file)


# One recording


def _stills(source: Path, chosen: dict[str, Any], target: Path, name: str) -> list[str]:
    """STILLS pictures of a candidate, spread over what it shows, STILL_WIDTH wide."""
    from .. import ffmpeg

    spans = chosen.get("spans") or [chosen]
    whole = sum(s["end"] - s["start"] for s in spans) or 1.0
    taken = []
    for k in range(STILLS):
        at_share, at = (k + 0.5) / STILLS * whole, None
        for span in spans:
            length = span["end"] - span["start"]
            if at_share <= length:
                at = span["start"] + at_share
                break
            at_share -= length
        at = at if at is not None else spans[-1]["end"] - 0.5
        still = target / f"{name}-{k + 1}.jpg"
        try:
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, at):.3f}",
                       "-i", source, "-frames:v", "1", "-vf", f"scale={STILL_WIDTH}:-2", "-q:v", "4", still)
        except ffmpeg.FfmpegError:
            continue
        if still.is_file():
            taken.append(still.name)
    return taken


def _warnings(conv: Path, not_for_posting: bool, off: Sequence[dict[str, Any]], chosen: dict[str, Any]) -> list[str]:
    from ..shorts import money_notes, off_record_notes

    said = [note.removeprefix("warning: ") for note in money_notes(conv) + off_record_notes(conv)]
    spans = chosen.get("spans") or [chosen]
    near = [o for o in off for s in spans if o["start"] < s["end"] + 30 and s["start"] - 30 < o["end"]]
    if near:
        said.append(f"said off the record nearby (\"{near[0]['said']}\" at {_clock(near[0]['start'])})")
    if not_for_posting:
        said.insert(0, "not for posting: from footage marked so")
    return said


#: What the text model's strength (0 to 10) is worth beside the counted score, which runs from about -2 to 5.
STRENGTH_WEIGHT = 0.3


def ranked(chosen: dict[str, Any], aim: float) -> dict[str, float | None]:
    """How a candidate ranks among every recording's: the counted score of its lines (`shorts.score`, the same
    yardstick whoever picked it), plus the model's strength when a model picked it. `{score, counted, strength}`."""
    from ..shorts import score

    # Spans cut together are counted as they will play: one after the other, with no time between them.
    window, at = [], 0.0
    for span in chosen.get("spans") or [chosen]:
        lines = sorted(span["lines"], key=lambda line: line["start"])
        if not lines:
            continue
        shift = at - lines[0]["start"]
        window += [{**line, "start": line["start"] + shift, "end": line["end"] + shift} for line in lines]
        at = max(line["end"] for line in window)
    counted, _ = score(window, aim=aim) if window else (0.0, [])
    strength = float(chosen["score"]) if chosen.get("by") else None
    return {"score": round(counted + STRENGTH_WEIGHT * (strength or 0.0), 3), "counted": counted,
            "strength": strength}


def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def _glossed(glossary: Any) -> str:
    """A glossary as it is kept beside a script written with it, to tell when the script is to be written again."""
    if glossary is None:
        return ""
    return "".join(f"{heard} => {written}\n" for heard, written in glossary.mends) + \
        "".join(f"{name}\n" for name in glossary.names)


def scout_one(source: Path, out: Path, *, name: str, seconds: float, count: int, shortest: float, longest: float,
              editor: Any, not_for_posting: bool, settings: Settings, say: Say,
              lock: Path | None = None, glossary: Any = None) -> list[dict[str, Any]]:
    """Hear one recording (or find it heard), pick its candidates and write them: `.conv`, stills, and what each
    is, returned as the lines of `candidates.jsonl`. `glossary` (`transcription.glossary`) gives the recogniser
    names to listen for, and mends those it mishears in the words, the script and the titles."""
    from .. import captions as said
    from .. import gpu
    from ..conv import written
    from ..shorts import _characters, checked_titles, graded_marks, lines_of, off_record, sentences
    from ..shorts import ASPECTS, edit
    from ..shorts import editor as editing
    from ..transcription import clean, hearings

    folder = out / "recordings" / name
    folder.mkdir(parents=True, exist_ok=True)
    script, words_at, used = folder / "script.conv", folder / "words.json", folder / "glossary.txt"
    prompt = glossary.prompt if glossary is not None else None
    with folder_lock(lock, say), gpu.alone(settings):
        # The prompt is part of how a recording is heard: a glossary that names something new is heard anew.
        heard = clean(hearings.hear(source, prompt=prompt, settings=settings, say=say), prompt)
        words = said.words_in(glossary.mend_segments(heard) if glossary is not None else heard)
        said.save_words(words, words_at)
        if not words:
            return []
        wanted = _glossed(glossary)
        if not script.is_file() or (used.read_text(encoding="utf-8") if used.is_file() else "") != wanted:
            written.write(source, script, settings=settings, glossary=glossary)
            if wanted:
                used.write_text(wanted, encoding="utf-8")
            else:
                used.unlink(missing_ok=True)
        every = lines_of(script)
        if not every:
            return []
        secret = off_record(sentences(every, words))
        picks, how = editing.choose(every, count, shortest=shortest, longest=longest, heard=words, by=editor,
                                    secret=secret, opening=True, progress=say)
    if not picks:
        return []
    if glossary is not None:
        for chosen in picks:
            if chosen.get("title"):
                chosen["title"] = glossary.mend(chosen["title"])
            chosen["why"] = [glossary.mend(why) for why in chosen.get("why") or ()]
    notes: list[str] = []
    checked_titles(picks, notes)
    try:
        marks, graded = graded_marks({source.name: (source, [((c["start"] + c["end"]) / 2) for c in picks[:4]])})
    except Exception:  # noqa: BLE001 - a grade is a refinement: without it the script has none
        marks, graded = [], []
    characters = _characters(script)
    candidates = out / "candidates"
    stills = candidates / "stills"
    stills.mkdir(parents=True, exist_ok=True)
    made = []
    for number, chosen in enumerate(picks, start=1):
        title = re.sub(r"[^a-z0-9]+", "-", (chosen.get("title") or "clip").lower()).strip("-")[:40] or "clip"
        stem = f"{name}--{number:02d}-{title}"
        conv = edit.write(candidates / f"{stem}.conv", video=source, chosen=chosen, characters=characters,
                          aspect="9:16", size=ASPECTS["9:16"], loud=-14.0, captions=True, framing="face",
                          note=f"picked for: {'; '.join(chosen['why'][:4])}", marks=marks, notes=graded,
                          absolute=True)
        spans = chosen.get("spans") or [chosen]
        made.append({
            "conv": str(conv), "source": str(source), "recording": name, "title": chosen.get("title"),
            "start": round(chosen["start"], 2), "end": round(chosen["end"], 2),
            "seconds": round(chosen.get("seconds") or sum(s["end"] - s["start"] for s in spans), 2),
            "spans": [[round(s["start"], 2), round(s["end"], 2)] for s in spans],
            **ranked(chosen, (shortest + longest) / 2), "why": list(chosen.get("why") or ()),
            "picked_by": chosen.get("by") or how.get("picked_by"),
            "warnings": _warnings(conv, not_for_posting, secret, chosen),
            "stills": [f"stills/{still}" for still in _stills(source, chosen, stills, stem)],
            "text": " ".join(line["text"] for line in chosen["lines"])[:600],
            "recording_seconds": round(seconds, 1),
        })
    return made


# The run


def run(roots: Sequence[str | Path], out: str | Path, *, skip: Sequence[str] = (), not_for_posting: Sequence[str] = (),
        shortest: float = 25.0, longest: float = 60.0, seed: int = 0, floor_gb: float = 45.0,
        stop_below_gb: float = STOP_BELOW_GB,
        release: Sequence[str] | None = None, evict_after: bool = False, lock: str | Path | None = None,
        editor: Any = None, model: bool = True, limit: int | None = None,
        shortest_recording: float = SHORTEST_RECORDING, glossary: Any = None,
        settings: Settings | None = None, say: Say = print) -> dict[str, Any]:
    """Scout every recording under `roots` into `out`; see the module. `not_for_posting` are patterns matched
    against each recording's path (`*Investor*`); `release` is a program and its arguments, run with a recording's
    path to give back the space of one brought down from the cloud; `evict_after` gives it back with the engine's
    own helper (`cloud.evict`, macOS), and where that cannot run says so once and keeps what is brought down.
    `glossary` is as `scout_one` takes it. Returns what was done."""
    from .. import cloud as drives
    from .. import ffmpeg
    from ..shorts import editor as editing
    from ..transcription import hearings

    if release and evict_after:
        raise ScoutingError("give recordings back with a program of your own or with the engine's, not both")
    evicter = None
    if evict_after:
        evicter, why = drives.evicting()
        if evicter is None:
            say(f"recordings brought down from the cloud are kept: {why}")

    settings = settings or Settings.from_env()
    outdir = Path(out).expanduser()
    outdir.mkdir(parents=True, exist_ok=True)
    lock_at = Path(lock).expanduser() if lock else None
    tops = [Path(r).expanduser() for r in roots]
    state = State(outdir)
    every = found(tops, skip)
    first_seen = state.held["online_at_start"]
    for path in every:
        first_seen.setdefault(str(path), hearings.online_only(path))
    state.save()
    if editor is None and model:
        editor, why = editing.writer(settings=settings)
        if editor is None:
            say(f"no text model ({why}): candidates are picked by counting")
    floor = int(floor_gb * (1 << 30))

    def order(path: Path) -> tuple[int, int, float]:
        cloud = bool(first_seen.get(str(path)))
        size = path.stat().st_size if cloud else 0
        return (int(cloud), size, random.Random(f"{seed}:{path}").random())

    queue = sorted(every, key=order)
    told = {"recordings": len(queue), "done": 0, "candidates": 0, "skipped": 0, "stopped": None}
    worked = 0
    for path in queue:
        mine = state.of(path)
        if mine.get("state") in ("done", "skipped", "failed"):
            continue
        if (outdir / "STOP").exists():
            told["stopped"] = "STOP"
            say("stopped: STOP is in the output folder")
            break
        if limit is not None and worked >= limit:
            told["stopped"] = "limit"
            break
        if free(outdir) < stop_below_gb * (1 << 30):
            told["stopped"] = "floor"
            say(f"stopped: less than {stop_below_gb:g} GB free")
            break
        cloud = hearings.online_only(path)
        was_cloud = bool(first_seen.get(str(path)))
        if cloud:
            size = path.stat().st_size
            if free(outdir) - size - ROOM < floor:
                mine.update(state="skipped", why=f"kept only in the cloud and too big to bring down above the "
                                                  f"floor ({size / (1 << 30):.1f} GB)")
                state.save()
                told["skipped"] += 1
                say(f"skipped {path.name}: {mine['why']}")
                continue
        worked += 1
        name = slug(path, tops)
        started = time.monotonic()
        try:
            described = ffmpeg.probe(path)
            if described is None or not described.has_audio or (described.duration_s or 0) < shortest_recording:
                mine.update(state="skipped", why="no sound" if described is None or not described.has_audio
                            else f"shorter than {shortest_recording:g} s")
                state.save()
                told["skipped"] += 1
                continue
            say(f"{path.name}: {_clock(described.duration_s or 0)}" + (" (from the cloud)" if cloud else ""))
            posting = any(fnmatch.fnmatch(str(path).lower(), pattern.lower()) for pattern in not_for_posting)
            made = scout_one(path, outdir, name=name, seconds=described.duration_s or 0.0,
                             count=count_for(described.duration_s or 0.0), shortest=shortest, longest=longest,
                             editor=editor, not_for_posting=posting, settings=settings, say=say, lock=lock_at,
                             glossary=glossary)
            with open(outdir / "candidates.jsonl", "a", encoding="utf-8") as lines:
                for candidate in made:
                    candidate["online_only"] = was_cloud
                    lines.write(json.dumps(candidate, ensure_ascii=False) + "\n")
            mine.update(state="done", name=name, seconds=described.duration_s, candidates=len(made),
                        took_s=round(time.monotonic() - started, 1), online_only=was_cloud)
            told["done"] += 1
            told["candidates"] += len(made)
            say(f"{path.name}: {len(made)} candidates in {time.monotonic() - started:.0f} s")
        except Exception as error:  # noqa: BLE001 - one recording that fails costs that recording
            first_line = (str(error).strip().splitlines() or [type(error).__name__])[0][:300]
            mine.update(state="failed", why=f"{type(error).__name__}: {first_line}")
            say(f"{path.name} failed: {mine['why']}")
        finally:
            if cloud and was_cloud and release:
                done = subprocess.run([*release, str(path)], capture_output=True, text=True)
                mine["released"] = done.returncode == 0 and hearings.online_only(path)
                if not mine["released"]:
                    say(f"{path.name} was not given back: {(done.stderr or done.stdout).strip()[:200]}")
            elif cloud and was_cloud and evicter is not None:
                mine["released"], why = drives.evict(path, runner=evicter)
                if not mine["released"]:
                    say(f"{path.name} was not given back: {why}")
            state.save()
            index(outdir)
    index(outdir)
    return told


# The index


def candidates(out: Path) -> list[dict[str, Any]]:
    """Every candidate found so far, best first."""
    file = out / "candidates.jsonl"
    if not file.is_file():
        return []
    every = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    kept: dict[str, dict[str, Any]] = {}
    for candidate in every:   # a recording scouted again: its later candidates stand
        kept[candidate["conv"]] = candidate
    return sorted(kept.values(), key=lambda c: (-c["score"], c["conv"]))


#: Two candidates whose words agree this much are one clip, found in two copies of a recording (a 720p and a 1080p,
#: a version made again).
SAME_WORDS = 0.85


def unique(every: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Candidates, best first, each clip once: one found again in another copy of its recording is listed with the
    better, under `also`."""
    import difflib

    kept: list[tuple[dict[str, Any], list[str]]] = []
    for candidate in every:
        words = re.findall(r"[a-z0-9']+", (candidate.get("text") or "").lower())
        twin = next((k for k, w in kept if w and words and difflib.SequenceMatcher(None, w, words, autojunk=False)
                     .ratio() >= SAME_WORDS), None)
        if twin is not None:
            # Shown once, warned of everything either copy is: footage not for posting stays so in any copy.
            twin.setdefault("also", []).append(candidate["conv"])
            twin["warnings"] = list(dict.fromkeys(
                sorted([*twin.get("warnings", []), *candidate.get("warnings", [])],
                       key=lambda w: not w.startswith("not for posting"))))
            continue
        kept.append((dict(candidate), words))
    return [k for k, _ in kept]


def index(out: Path) -> Path:
    """`index.html`: every candidate, best first, each clip once, with its stills, and a summary of the run."""
    out = Path(out)
    found_all = candidates(out)
    every = unique(found_all)
    state = State(out).held["recordings"]
    done = [r for r in state.values() if r.get("state") == "done"]
    hours = sum(r.get("seconds") or 0 for r in done) / 3600
    rows = []
    for rank, c in enumerate(every, start=1):
        warn = "".join(f"<li>{html.escape(w)}</li>" for w in c["warnings"])
        pics = "".join(f'<img src="candidates/{html.escape(s)}" loading="lazy" alt="">' for s in c["stills"])
        rows.append(
            f'<article class="c{" warned" if c["warnings"] else ""}"><div class="pics">{pics}</div><div class="what">'
            f'<h2>{rank}. {html.escape(c.get("title") or "")}</h2>'
            f'<p class="meta">{html.escape(Path(c["source"]).name)} · {_clock(c["start"])}–{_clock(c["end"])} · '
            f'{c["seconds"]:.0f} s · score {c["score"]:.2f} · {html.escape(str(c.get("picked_by") or ""))}'
            f'{" · cloud only" if c.get("online_only") else ""}</p>'
            f'<p class="src">{html.escape(c["source"])}</p>'
            + (f'<p class="src">also in {len(c["also"])} other cop{"y" if len(c["also"]) == 1 else "ies"}: '
               f'{html.escape(", ".join(Path(a).name for a in c["also"]))}</p>' if c.get("also") else "")
            + f'<p class="why">{html.escape("; ".join(c["why"][:4]))}</p>'
            + (f'<ul class="warn">{warn}</ul>' if warn else "")
            + f'<details><summary>words</summary><p>{html.escape(c.get("text") or "")}</p></details>'
            f'<p class="conv"><code>{html.escape(c["conv"])}</code></p></div></article>')
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Scouted clips</title>
<style>
:root{{--bg:#fafaf7;--fg:#1d1d1b;--mute:#6b6b66;--line:#e2e2dc;--warn:#9a3412;--warnbg:#fff4ed}}
@media (prefers-color-scheme: dark){{:root{{--bg:#151514;--fg:#ececE6;--mute:#a3a39b;--line:#2e2e2b;--warn:#fdba74;--warnbg:#2a1a10}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px}}
h1{{font-size:22px;margin:8px 0}} .sum{{color:var(--mute)}}
article{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:14px;border-top:1px solid var(--line);padding:14px 0}}
.pics{{display:grid;grid-template-columns:repeat(3,1fr);gap:4px}} .pics img{{width:100%;border-radius:4px}}
h2{{font-size:17px;margin:0 0 4px}} .meta,.src,.conv{{color:var(--mute);font-size:13px;margin:2px 0;overflow-wrap:anywhere}}
.warn{{background:var(--warnbg);color:var(--warn);margin:6px 0;padding:6px 6px 6px 24px;border-radius:4px;font-size:13px}}
@media (max-width:700px){{article{{grid-template-columns:1fr}}}}
</style></head><body><h1>Scouted clips</h1>
<p class="sum">{len(every)} clips ({len(found_all)} candidates, the same clip in copies of a recording shown once) from {len(done)} recordings ({hours:.1f} hours heard) of {len(state)} found;
updated {time.strftime("%Y-%m-%d %H:%M")}. Best first. Nothing here is rendered: each <code>.conv</code> renders with
<code>media shorts render</code>.</p>
{"".join(rows)}
</body></html>"""
    target = out / "index.html"
    part = target.with_suffix(".part")
    part.write_text(page, encoding="utf-8")
    os.replace(part, target)
    return target


def inventory(roots: Sequence[str | Path], skip: Sequence[str] = (), *, probe: bool = True) -> list[dict[str, Any]]:
    """The recordings a scout would go through, each with its size, whether it is kept only in the cloud, and how
    long it is (`probe`; a file kept only in the cloud is read only at its head and tail to find out)."""
    from .. import ffmpeg
    from ..transcription import hearings

    out = []
    for path in found(roots, skip):
        row = {"path": str(path), "size": path.stat().st_size, "online_only": hearings.online_only(path)}
        if probe:
            described = ffmpeg.probe(path)
            row["seconds"] = described.duration_s if described else None
            row["sound"] = bool(described and described.has_audio)
        out.append(row)
    return out


__all__ = ["ScoutingError", "candidates", "count_for", "found", "index", "inventory", "run", "scout_one"]
