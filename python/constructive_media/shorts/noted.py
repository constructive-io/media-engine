"""A short's notes (docs/MEDIA-NOTES.md): what it was made from, and the facts the engine knows of it.

`media shorts render` writes `<short>.media-notes.json` beside each short it makes: the short's subject (its hash,
length, size), and its `origin`, each recording it shows or is heard through with the stretches of it each
stretch of the short is (`spans`, as the render laid them: joins, holds and fillers taken out included) and, for a
picture, the part of it the short shows (`frame`, keyed when the frame follows someone). What the engine found
while making it (fillers taken out, a line heard through a camera's own sound) and what the checks found are
notes on it, by `engine:shorts-render` and `rule:shorts-check@1`. A small copy (`--preview`, and the copies a run
keeps) gets the same origin, its picture being the same picture smaller.

`for_run(FOLDER)` writes them for the cuts of a run made before shorts wrote their own: from the spans its render
kept in `result.json`, or from its script, then marked `approximate` (joins and holds are not in a script).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from ..notes import clocks, store, ulid
from ..settings import Settings

RENDER = "media shorts render"
#: Who says what the render found.
BY = "engine:shorts-render"
#: Who says what the checks found.
CHECKS_BY = "rule:shorts-check@1"

_HASHES: dict[tuple[str, int, float], str | None] = {}


def hash_of(file: str | Path) -> str | None:
    """A file's `qh1:` hash, read once while it stays the same; None for one kept only in the cloud."""
    path = Path(file)
    try:
        held = path.stat()
    except OSError:
        return None
    key = (str(path), held.st_size, held.st_mtime)
    if key not in _HASHES:
        try:
            _HASHES[key] = store.identify(path) or _known(path)
        except OSError:
            _HASHES[key] = None
    return _HASHES[key]


def _known(path: Path) -> str | None:
    """The hash the engine's database keeps for a file it has seen (one kept only in the cloud is not read to
    hash it); None with no database."""
    try:
        from .. import db

        cur = db.cursor()
        cur.execute("SELECT content_hash FROM media.assets WHERE path = %s OR proxy_path = %s "
                    "ORDER BY ingested_at DESC LIMIT 1", (str(path), str(path)))
        row = cur.fetchone()
    except Exception:  # noqa: BLE001 - no database, or not this one's schema
        return None
    return None if not row else (row[0] if ":" in row[0] else f"qh1:{row[0]}")


class Trace:
    """What a render laid where, as it lays it: each recording and role, the stretches of the short it fills with
    which stretch of the recording, and for a picture, the part of it shown."""

    def __init__(self) -> None:
        self.entries: dict[tuple[str, str], dict[str, Any]] = {}

    def add(self, file: str | Path, role: str, out: Sequence[float], src: Sequence[float],
            frame: Iterable[tuple[float, list[float]]] = (), name: str | None = None) -> None:
        """`out` (seconds of the short) shows or plays `src` (seconds of `file`); `frame`, (seconds of the short,
        box) keys of the part of the picture shown."""
        o0, o1, s0, s1 = float(out[0]), float(out[1]), float(src[0]), float(src[1])
        if s0 < 0:                         # nothing of a recording is before its start
            o0, s0 = o0 - s0, 0.0
        if o1 - o0 <= 1e-3 or s1 - s0 <= 1e-3:
            return
        entry = self.entries.setdefault((str(file), role), {"file": Path(file), "role": role, "spans": [],
                                                            "frame": [], "name": name})
        span = {"src": [clocks.ms(s0), clocks.ms(s1)], "out": [clocks.ms(o0), clocks.ms(o1)]}
        last = entry["spans"][-1] if entry["spans"] else None
        if last and abs(last["out"][1] - span["out"][0]) < 1e-3 and abs(last["src"][1] - span["src"][0]) < 1e-3:
            last["out"][1], last["src"][1] = span["out"][1], span["src"][1]
        else:
            entry["spans"].append(span)
        entry["frame"].extend((clocks.ms(t), box) for t, box in frame)

    def sources(self, hashes: Callable[[Path], str | None] = hash_of) -> list[dict[str, Any]]:
        """`origin.from`: pictures first, then sounds, each in the order first laid."""
        out = []
        for role in ("picture", "sound"):
            for entry in self.entries.values():
                if entry["role"] != role or not entry["spans"]:
                    continue
                file: Path = entry["file"]
                one: dict[str, Any] = {}
                found = hashes(file)
                if found:
                    one["hash"] = found
                one.update(name=entry["name"] or file.name, path=str(file), role=role, spans=entry["spans"])
                frame = _frame(entry["frame"])
                if frame is not None:
                    one["frame"] = frame
                out.append(one)
        return out


def _frame(keys: list[tuple[float, list[float]]]) -> Any:
    """Frame keys as the notes say them: one box when it never moves (and none when it is the whole picture),
    else keys by the short's time."""
    if not keys:
        return None
    keys = sorted(keys, key=lambda key: key[0])
    boxes = {tuple(round(v, 4) for v in box) for _, box in keys}
    if len(boxes) == 1:
        box = keys[0][1]
        return None if box == [0.0, 0.0, 1.0, 1.0] else box
    out: list[dict[str, Any]] = []
    for t, box in keys:
        if out and out[-1]["out"] == t:
            out[-1]["box"] = box
        else:
            out.append({"out": t, "box": box})
    return out


def conv_hash(script: str | Path) -> str | None:
    try:
        return "sha256:" + hashlib.sha256(Path(script).read_bytes()).hexdigest()
    except OSError:
        return None


def origin(trace: Trace, *, script: str | Path, recipe: dict[str, Any] | None = None,
           hashes: Callable[[Path], str | None] = hash_of) -> dict[str, Any]:
    from .. import __version__

    said: dict[str, Any] = {"conv": Path(script).name}
    if (found := conv_hash(script)) is not None:
        said["conv_hash"] = found
    said.update(recipe or {})
    return {"made_by": RENDER, "engine": f"constructive-media {__version__}", "at": store.now(), "recipe": said,
            "from": trace.sources(hashes)}


def subject_of(target: Path, *, seconds: float | None = None, size: Sequence[int] | None = None,
               rate: float | None = None) -> dict[str, Any]:
    subject = store.subject_for(target)
    if seconds is not None:
        subject["seconds"] = round(float(seconds), 3)
    if size:
        subject["size"] = [int(size[0]), int(size[1])]
    if rate:
        subject["rate"] = round(float(rate), 3)
    return subject


def write(target: str | Path, made_from: dict[str, Any], *, said: Sequence[dict[str, Any]] = (),
          seconds: float | None = None, size: Sequence[int] | None = None, rate: float | None = None,
          settings: Settings | None = None) -> Path:
    """A short's notes file, beside it (in the engine's store when its folder cannot be written to), saying what it
    was made from, and with the engine's notes of it (`said`). A notes file beside it from a short made there before
    goes to the store under that short's hash (`notes.store`), and the new one names it `previous`."""
    target = Path(target)
    path, create = store.notes_file_for(target, settings=settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    subject = subject_of(target, seconds=seconds, size=size, rate=rate)
    with store.locked(path):
        if path.exists():
            data = store.load(path)
            before = data.get("origin") or {}
            if not before or before.get("made_by") == "changed in place":
                previous = [one for one in before.get("from") or [] if one.get("role") == "previous"]
                data["origin"] = {**made_from, "from": list(made_from["from"]) + previous}
                for key, value in subject.items():
                    if key != "first_seen":
                        data["subject"][key] = value
                store.write(path, data)
        else:
            store.write(path, store.new_file(subject, made_from))
    if said:
        store.append_new(path, list(said))
    return path


def copy(small: str | Path, of: str | Path, *, settings: Settings | None = None) -> Path | None:
    """The notes of a small copy of a short: the short's origin (the same picture, smaller), and what the engine said
    of the short. None when the short has no notes file."""
    small, of = Path(small), Path(of)
    found = store.gather(of, settings=settings, groups=False)
    if found.main is None or found.main.origin is None:
        return None
    made_from = {**found.main.origin, "recipe": {**(found.main.origin.get("recipe") or {}), "copy_of": of.name}}
    said = [{**one.raw, "id": ulid.new()} for one in found.main.notes if one.by.startswith(("engine:", "rule:"))]
    probed = _probed(small)
    return write(small, made_from, said=said, seconds=probed[0], size=probed[1], rate=probed[2], settings=settings)


def _probed(file: Path) -> tuple[float | None, list[int] | None, float | None]:
    from .. import ffmpeg

    try:
        found = ffmpeg.probe(file)
    except Exception:  # noqa: BLE001 - a copy that cannot be probed is still noted, without its size
        found = None
    if found is None:
        return None, None, None
    size = [found.width, found.height] if found.width else None
    return found.duration_s, size, found.fps


# What the engine says of a short

def filler_notes(taken: Sequence[dict[str, Any]], clips: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each filler taken out, as a `tag` at the moment of the short where the jump is."""
    out = []
    for hole in taken:
        after = next((c for c in clips if c["line"] == hole["line"] and abs(c["a"] - hole["end"]) < 0.02), None)
        what = [str(one) for one in hole.get("what") or []]
        value: dict[str, Any] = {"label": "filler taken out", "seconds": round(hole["end"] - hole["start"], 3)}
        if what:
            value["what"] = what
        out.append(store.note(BY, "tag", when=[after["at"], after["at"]] if after else None, value=value,
                              why=f"line {hole['line']}: {clocks.clock(hole['start'])}-{clocks.clock(hole['end'])} "
                                  "of its recording taken out"))
    return out


def camera_sound_notes(clips: Sequence[dict[str, Any]], sounds: Sequence[dict[str, Any] | None],
                       shot: Any) -> list[dict[str, Any]]:
    """A line of a take with microphones heard through a camera's own sound: a `quality` of the short's sound there."""
    if shot is None or not getattr(shot, "microphones", None):
        return []
    out = []
    for clip, heard in zip(clips, sounds):
        recording = (heard or {}).get("recording")
        if recording is None or recording.microphone:
            continue
        out.append(store.note(BY, "quality", when=[clip["at"], round(clip["at"] + clip["seconds"], 3)],
                              value={"aspect": "sound", "level": "camera sound"},
                              why=f"line {clip['line']} is heard through {recording.shown}, a camera's own sound"))
    return out


def check_notes(findings: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the checks found (`shorts.checks`), each a `tag` at its moment."""
    out = []
    for found in findings:
        at = float(found.get("at") or 0.0)
        out.append(store.note(CHECKS_BY, "tag", when=[at, at], value={"label": f"check {found.get('check')}"},
                              why=str(found.get("why") or "")[:400] or None))
    return out


def add_said(target: str | Path, said: Sequence[dict[str, Any]], *, settings: Settings | None = None) -> int:
    """Engine notes added to a short's notes file, once each. How many were new."""
    if not said:
        return 0
    path = store.paths.beside(Path(target))
    if not path.exists():
        found = hash_of(target)
        path = store.paths.in_store(found, settings) if found else path
        if not path.exists():
            return 0
    return len(store.append_new(path, list(said)))


# Cuts made before shorts wrote their notes

def approximate(script: str | Path, *, shoot: Any = None, hashes: Callable[[Path], str | None] = hash_of
                ) -> dict[str, Any] | None:
    """A short's origin read from its script alone: each line's stretch laid one after the other, from the camera
    and the recording the script names for it (a take's, by `shoot`). Joins, holds and fillers taken out are not in
    a script, so the times are near, not exact: the origin says `approximate`."""
    from . import edit

    try:
        made = edit.plan(script, shoot=shoot, words=False)
    except Exception:  # noqa: BLE001 - a script that cannot be read has no origin to give
        return None
    trace = Trace()
    for clip in made["clips"]:
        out = (clip["at"], clip["at"] + clip["seconds"])
        if made["shoot"] is None:
            trace.add(clip["recording"], "picture", out, (clip["a"], clip["b"]))
            trace.add(clip["recording"], "sound", out, (clip["a"], clip["b"]))
            continue
        seen = clip.get("seen", {}).get("recording")
        if seen is not None:
            trace.add(seen.file, "picture", out, (clip["a"] - seen.offset, clip["b"] - seen.offset), name=seen.shown)
        heard = clip.get("heard", {}).get("recording")
        if heard is not None:
            trace.add(heard.file, "sound", out, (clip["a"] - heard.offset, clip["b"] - heard.offset),
                      name=heard.shown)
    lines = _lines(made["clips"])
    told = origin(trace, script=script, recipe={"lines": lines, "cast": _cast(made)}, hashes=hashes)
    told["approximate"] = "laid line after line from the script: joins, holds and fillers taken out are not in it"
    return told


def _lines(clips: Sequence[dict[str, Any]], heard: Sequence[dict[str, Any] | None] = ()) -> list[dict[str, Any]]:
    """Each line of the script, where it is in the short, and who says it (pieces of one line made one)."""
    out: dict[int, dict[str, Any]] = {}
    for k, clip in enumerate(clips):
        a, b = clocks.ms(clip["at"]), clocks.ms(clip["at"] + clip["seconds"])
        if clip["line"] in out:
            out[clip["line"]]["out"][1] = max(out[clip["line"]]["out"][1], b)
            continue
        line: dict[str, Any] = {"line": clip["line"], "who": clip["who"], "out": [a, b]}
        seen = (clip.get("seen") or {}).get("recording")
        if seen is not None and hasattr(seen, "shown"):
            line["camera"] = seen.shown
        sound = heard[k] if k < len(heard) else None
        if sound and sound.get("told"):
            line["sound"] = str(sound["told"])
        out[clip["line"]] = line
    return list(out.values())


def _cast(made: dict[str, Any]) -> dict[str, str]:
    """Each character of the script who is a person the engine knows, as `persona:SLUG`."""
    from ..notes.recognition import person_id

    return {name: person_id(said["persona"]) for name, said in (made.get("cast") or {}).items() if said.get("persona")}


def framing(clips: Sequence[dict[str, Any]], keys: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Who the frame follows through the short, as stretches of it: `{out, follow}`."""
    from .edit import follows

    out: list[dict[str, Any]] = []
    for clip in clips:
        for a, b, who in follows(keys, clip):
            start, end = clocks.ms(clip["at"] + a), clocks.ms(clip["at"] + b)
            if out and out[-1]["follow"] == who and abs(out[-1]["out"][1] - start) < 0.05:
                out[-1]["out"][1] = end
            else:
                out.append({"out": [start, end], "follow": who})
    return out


def for_run(folder: str | Path, *, settings: Settings | None = None,
            say: Callable[[str], None] | None = None) -> dict[str, int]:
    """Notes files for the cuts a run made (`media shorts run`), beside each small copy: from the origin its render
    kept (`result.json`), else from its script, marked approximate. What the checks found (`checks.jsonl`) goes on
    too. A cut that has its notes already is left as it is."""
    from .run import State

    folder = Path(folder).expanduser().resolve()
    state = State(folder)
    findings: dict[str, list[dict[str, Any]]] = {}
    checked = folder / "checks.jsonl"
    if checked.is_file():
        for line in checked.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("cut"):
                findings[str(row["cut"])] = list(row.get("findings") or [])
    shoots: dict[str, Any] = {}
    counts = {"written": 0, "approximate": 0, "had": 0, "none": 0}
    for ident, job in sorted(state.jobs.items()):
        made = job.get("made") if isinstance(job.get("made"), dict) else None
        result_file = folder / "cuts" / ident / "result.json"
        if made is None and result_file.is_file():
            try:
                made = json.loads(result_file.read_text(encoding="utf-8"))
            except ValueError:
                made = None
        if not made or made.get("status", "done") != "done":
            continue
        small = _here(folder, ident, made.get("small"))
        script = _here(folder, ident, made.get("conv"))
        if small is None:
            counts["none"] += 1
            continue
        if store.paths.beside(small).exists():
            counts["had"] += 1
            continue
        told = made.get("origin")
        if told is None and script is not None:
            take = job.get("target") if job.get("kind") == "take" else job.get("take")
            shot = None
            if take:
                if take not in shoots:
                    shoots[take] = _shoot(take)
                shot = shoots[take]
            told = approximate(script, shoot=shot)
            if told is not None:
                told["recipe"].update(_recipe(job))
                counts["approximate"] += 1
        if told is None:
            counts["none"] += 1
            if say:
                say(f"{ident}: no origin (its script could not be read)")
            continue
        said = check_notes(findings.get(ident) or made.get("findings") or [])
        probed = _probed(small)
        write(small, told, said=said, seconds=probed[0] or made.get("seconds"), size=probed[1] or made.get("size"),
              rate=probed[2], settings=settings)
        counts["written"] += 1
    return counts


def _here(folder: Path, ident: str, said: Any) -> Path | None:
    if not said:
        return None
    path = Path(str(said))
    if path.is_file():
        return path
    here = folder / "cuts" / ident / path.name
    return here if here.is_file() else None


def _shoot(take: str) -> Any:
    from .shoot import Shoot

    try:
        # Laid out only: a line whose microphone is kept only in the cloud is placed on the camera's sound.
        return Shoot.load(take, fetch=False, camera_sound="allow")
    except Exception:  # noqa: BLE001 - a take the database no longer knows: its cuts' scripts are read alone
        return None


def _recipe(job: dict[str, Any]) -> dict[str, Any]:
    """What a run drew a cut with, as its recipe says it."""
    out: dict[str, Any] = {}
    for key in ("seed", "epoch", "n", "id"):
        if job.get(key) is not None:
            out[{"epoch": "round", "n": "draw", "id": "cut"}.get(key, key)] = job[key]
    if job.get("vary"):
        out["variation"] = job["vary"]
    pick = job.get("pick") or {}
    if pick.get("picked_by"):
        out["picked_by"] = pick["picked_by"]
    return out
