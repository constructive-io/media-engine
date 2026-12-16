"""Going through a run's cuts fast, and keeping what is said of each: `media shorts review RUN`.

    media shorts review out/             # 60 cuts: 30 from the top, 15 the score is least sure of, 15 at random
    media shorts review out/ --all       # every cut not judged yet, best first
    media shorts review out/ --pairs     # two cuts of the same source side by side: which one?
    media shorts review out/ --report    # what was said: keep rate of the top, by source, aspect and look

`RUN` is the folder `media shorts run` made (its `jobs.json` and `cuts/ID/`). The page is served on this machine
(`--host 0.0.0.0` lets a phone on the same network in); one cut plays at a time, its small copy, with its title,
where it came from, its score, the engine's notes and the lines its script says. A key or a tap answers it: keep,
maybe or kill, with stars, one reason and a note if wanted, and the next one plays.

The page is built in `apps/pages` (`src/review/`) into `reviewpage/` beside this file, and asks for everything
else: which cuts to show (`/api/review`: the sample, every cut not judged, pairs, or what was judged, to answer
again), the numbers (`/api/report`), the reasons offered (kept from the page in `chips.txt`), a correction taken
back, and a cut's script opened in the cut editor (`media shorts edit`), which this server starts beside itself
for a page on this machine.

Every answer is a line added to `verdicts.jsonl` in the run's folder, never changed after: the cut, the answer,
and what made the cut (its source and the source's fingerprint, its spans, the variations it was drawn with), so
what is learned from it does not need the run's other files. A cut answered again counts by its last answer.

Every answer is also a note on the cut (docs/MEDIA-NOTES.md), carried back to the footage it was cut from: a keep
or a kill weighs the stretches it used up or down, a pair the better cut's over the worse's. What was wrong with
a cut is said from the page's menu, at the moment it is playing: the wrong person framed, the wrong camera,
start later, end earlier, bad sound; or by a click on the picture, look here or not here. Each is a `correction`
(or a `quality`, or a `look`) on the cut, and reaches the footage as a hint the next cut follows. One said by
mistake is taken back from the page: a `withdraw` note, carried back the same way.

The reasons offered are `chips.txt` in the run's folder, one a line, when there is one; `CHIPS` otherwise. The
page writes that file when its list is changed there, and takes it away to go back to `CHIPS`.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import math
import random
import re
import secrets
import statistics
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import ShortsError

#: Where the answers go, in the run's folder.
VERDICTS = "verdicts.jsonl"
#: The reasons offered, one a line, when the run's folder has this file.
CHIPS_FILE = "chips.txt"
#: The reasons offered when it does not.
CHIPS = ["dull", "weak opening", "bad ending", "cut mid-word", "face cut off", "captions wrong", "too long",
         "too short", "repeats another", "wrong look", "audio bad", "needs someone's OK", "confidential",
         "great hook", "would post this"]
#: The answers to one cut.
ANSWERS = ("keep", "maybe", "kill")
#: The answers to a pair: the first, the second, or neither better.
CHOICES = ("a", "b", "same")
#: How many cuts a review shows, and how many pairs.
COUNT, PAIRS = 60, 30
#: The share of a review drawn from the top, from where the score is least sure, and at random.
SHARES = (("top", 0.5), ("unsure", 0.25), ("random", 0.25))
#: The top this many by score is the number that matters: how many of them are kept.
TOP = 30
#: The port the page is served on.
PORT = 8793

#: The page, as `apps/pages` builds it (`pnpm build` there): `index.html`, and the files it names in `assets/`.
PAGE = Path(__file__).with_name("reviewpage")
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".png": "image/png", ".map": "application/json"}
#: What the page may ask to be shown: the sample, every cut not judged, pairs, and what was judged already.
MODES = ("sample", "all", "pairs", "judged")
#: How many reasons a run may offer, and how long one may be (an answer keeps 80 letters of its reason).
MOST_CHIPS, CHIP_LETTERS = 60, 80


class ReviewError(ShortsError):
    """A run's folder could not be reviewed."""


# ------------------------------------------------------------------------------------------------ the cuts


def _found(folder: Path, said: Any, ident: str) -> Path | None:
    """A file a cut names, held to the run's folder: where it was written, or by its name in `cuts/ID/` when the
    folder has been moved or copied since."""
    if not said:
        return None
    path = Path(str(said))
    try:
        if path.is_absolute() and path.resolve().is_relative_to(folder) and path.is_file():
            return path.resolve()
    except OSError:
        pass
    here = (folder / "cuts" / ident / path.name).resolve()
    return here if here.is_relative_to(folder) and here.is_file() else None


def _aspect(vary: dict[str, Any], size: Any) -> str:
    if vary.get("aspect"):
        return str(vary["aspect"])
    try:
        width, height = (int(x) for x in size)
    except (TypeError, ValueError):
        return "unknown"
    near = {"9:16": 9 / 16, "4:5": 4 / 5, "1:1": 1.0, "16:9": 16 / 9}
    return min(near, key=lambda k: abs(near[k] - width / max(height, 1)))


def cuts(folder: str | Path) -> list[dict[str, Any]]:
    """The cuts a run made, best score first, each numbered by its rank: what the page and the answers need."""
    from .run import _clock

    where = Path(folder).expanduser().resolve()
    jobs_file = where / "jobs.json"
    if not jobs_file.is_file():
        raise ReviewError(f"{folder}: no jobs.json here; review the folder `media shorts run` made")
    try:
        jobs = json.loads(jobs_file.read_text(encoding="utf-8")).get("jobs", [])
    except (OSError, ValueError) as error:
        raise ReviewError(f"{jobs_file}: {error}") from None
    done = [j for j in jobs if j.get("status") == "done" and isinstance(j.get("made"), dict)]
    from . import checks as checking

    later = checking.kept(where)

    def scored(job: dict[str, Any]) -> Any:
        return checking.score_of(job, later)

    done.sort(key=lambda j: (-(scored(j) or 0), j["id"]))
    out = []
    for rank, job in enumerate(done, start=1):
        made, pick, vary = job["made"], job.get("pick") or {}, job.get("vary") or {}
        spans = [[float(a), float(b)] for a, b in pick.get("spans") or []]
        recording = f"take:{job.get('target')}" if job.get("kind") == "take" else job.get("target") or ""
        if job.get("kind") == "conv":
            recording, spans = _written(_found(where, made.get("conv"), job["id"]) or Path(str(job.get("script"))),
                                        job.get("script"))
        elif job.get("kind") == "reel":
            recording = job.get("source") or ""
        reasons = []
        if (job.get("judge") or {}).get("why"):
            rated = job["judge"].get("score")
            reasons.append(f"rated {f'{rated:g}' if isinstance(rated, (int, float)) else '-'}/10: {job['judge']['why']}")
        reasons += [str(w) for w in pick.get("why") or []][:3]
        findings = checking.findings_of(job, later)[0] or []
        named = [str(c) for c in made.get("checks") or []]
        named += [c for c in checking.penalty(findings)[1] if c not in named]      # checked after it was scored
        out.append({
            "id": job["id"], "rank": rank, "score": scored(job), "title": made.get("title") or pick.get("title")
            or job["id"], "source": job.get("source") or "", "kind": job.get("kind") or "",
            "seconds": made.get("seconds"), "aspect": _aspect(vary, made.get("size")),
            "look": Path(vary["look"]).stem if vary.get("look") else "none",
            "spans": spans, "start": job.get("start"), "end": job.get("end"),
            "where": ", cut to ".join(f"{_clock(a)}-{_clock(b)}" for a, b in spans),
            "file": job.get("music") or "" if job.get("kind") == "reel" else recording,
            "recording": recording or job.get("source") or "",
            "reasons": reasons, "checks": named + (["held back"] if checking.held(findings) else []),
            "notes": (checking.lines(findings) + [str(n) for n in made.get("notes") or []])[:10],
            "findings": findings, "held": checking.held(findings),
            "recipe": {**vary, "picked_by": pick.get("picked_by"), "rated": (job.get("judge") or {}).get("score"),
                       "seed": job.get("seed"), "round": job.get("epoch"), "draw": job.get("n")},
            "small": _found(where, made.get("small"), job["id"]),
            "sheet": _found(where, made.get("sheet"), job["id"]),
            "conv": made.get("conv") or "",
            "words": pick.get("words") or "",
        })
    return out


def _written(script: Path, written: Any) -> tuple[str, list[list[float]]]:
    """The recording a script written elsewhere is cut from (its `[source]`), and the stretches of it its lines
    are; the script itself and none when it does not say or cannot be read."""
    from .. import conv

    try:
        scene = conv.parse(script.read_text(encoding="utf-8"), source=str(script))
    except Exception:  # noqa: BLE001 - a script that does not read is only not paired by its moment
        return str(written or script), []
    items = scene["items"] if isinstance(scene, dict) else scene.items
    recording = str(written or script)
    spans: list[list[float]] = []
    for item in items:
        if item.get("type") == "mark" and item.get("kind") == "source":
            said = item.get("data") or {}
            if said.get("take"):
                recording = f"take:{said['take']}"
            elif said.get("file"):
                found = Path(str(said["file"])).expanduser()
                recording = str(found if found.is_absolute() else Path(str(written or script)).parent / found)
        times = item.get("overrides") or {}
        if item.get("type") == "line" and "start" in times and "end" in times:
            a, b = float(times["start"]), float(times["end"])
            if spans and 0 <= a - spans[-1][1] <= 1.0:
                spans[-1][1] = max(spans[-1][1], b)
            else:
                spans.append([a, b])
    return recording, spans


def lines_of(cut: dict[str, Any], folder: Path) -> list[dict[str, str]]:
    """What a cut's script says, line by line, `[cut]` between its spans; its words as picked when the script
    cannot be read (a reel has none)."""
    from .. import conv

    script = _found(folder, cut.get("conv"), cut["id"])
    if script is not None and script.suffix == ".conv":
        try:
            scene = conv.parse(script.read_text(encoding="utf-8"), source=str(script))
        except Exception:  # noqa: BLE001 - a script that does not read shows the words instead
            scene = None
        if scene is not None:
            items = scene["items"] if isinstance(scene, dict) else scene.items
            out = []
            for item in items:
                if item.get("type") == "line":
                    out.append({"who": str(item.get("speaker") or ""), "text": str(item.get("text") or "")})
                elif item.get("type") == "mark" and item.get("kind") == "cut" and out:
                    out.append({"who": "", "text": "[cut]"})
            if out:
                return out
    return [{"who": "", "text": part.strip()} for part in re.split(r"\s*\[cut\]\s*", cut.get("words") or "") if part.strip()]


# ------------------------------------------------------------------------------------------------ choosing


def _capped(ordered: Sequence[dict[str, Any]], n: int, keys: Sequence[Callable[[dict[str, Any]], Any]]) -> list:
    """The first `n` of `ordered`, no one source (or look, or any of `keys`) giving more than twice its even share
    while others are left; then the rest in order, when that leaves too few."""
    if n <= 0:
        return []
    caps = [max(1, math.ceil(n / max(1, len({key(c) for c in ordered})))) * 2 for key in keys]
    taken: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    counts: list[Counter] = [Counter() for _ in keys]
    for cut in ordered:
        if len(taken) >= n:
            break
        if all(counts[k][key(cut)] < caps[k] for k, key in enumerate(keys)):
            taken.append(cut)
            for k, key in enumerate(keys):
                counts[k][key(cut)] += 1
        else:
            held.append(cut)
    return taken + held[:n - len(taken)]


#: What a review is spread across: no one source, and no one shape and look, gives most of a part.
SPREAD: list[Callable[[dict[str, Any]], Any]] = [lambda c: c["source"], lambda c: (c["aspect"], c["look"])]


def choose(every: Sequence[dict[str, Any]], judged: set[str], count: int = COUNT, *, seed: Any = None,
           whole: bool = False) -> list[dict[str, Any]]:
    """The cuts to show, not judged yet, each with the part of the sample it is from: with `whole`, all of them,
    best first; otherwise `count` of them, half from the top, a quarter where the score is least sure (nearest
    the run's middle score) and a quarter at random, each part spread across sources and looks, shown mixed so
    the order says nothing of the score."""
    left = [c for c in every if c["id"] not in judged]
    if whole:
        return [{**c, "sample": "all"} for c in left]
    count = max(0, count)
    rng = random.Random(f"review:{seed}")
    wanted = {name: round(count * share) for name, share in SHARES}
    wanted["random"] = count - wanted["top"] - wanted["unsure"]
    keys = SPREAD
    top = _capped([c for c in left if not c.get("held")], wanted["top"], keys)     # held back: never from the top
    used = {c["id"] for c in top}
    middle = statistics.median([c["score"] or 0 for c in every]) if every else 0
    rest = [c for c in left if c["id"] not in used]
    unsure = _capped(sorted(rest, key=lambda c: (abs((c["score"] or 0) - middle), c["rank"])), wanted["unsure"], keys)
    used |= {c["id"] for c in unsure}
    rest = [c for c in left if c["id"] not in used]
    chance = rng.sample(rest, min(wanted["random"], len(rest)))
    shown = [{**c, "sample": "top"} for c in top] + [{**c, "sample": "unsure"} for c in unsure] + \
            [{**c, "sample": "random"} for c in chance]
    used |= {c["id"] for c in chance}
    if len(shown) < count:
        shown += [{**c, "sample": "top"} for c in left if c["id"] not in used][:count - len(shown)]
    rng.shuffle(shown)
    return shown


def _overlap(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> float:
    from .run import overlap

    return overlap([tuple(s) for s in a], [tuple(s) for s in b]) if a and b else 0.0


def pairs(every: Sequence[dict[str, Any]], judged: set[frozenset[str]], count: int = PAIRS, *,
          seed: Any = None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Pairs of cuts of the same recording (a take, a file, or the footage of a reel) to choose between, not
    asked before: those of the same moment (sharing the most of their time) first, then others of the same
    recording, each cut in one pair at most, spread across sources, which side each is on drawn at random."""
    rng = random.Random(f"pairs:{seed}")
    by_source: dict[str, list[dict[str, Any]]] = {}
    for cut in every:
        by_source.setdefault(cut.get("recording") or cut["source"], []).append(cut)
    found: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for source, these in by_source.items():
        options = []
        for i, a in enumerate(these):
            for b in these[i + 1:]:
                if frozenset((a["id"], b["id"])) not in judged:
                    options.append((_overlap(a["spans"], b["spans"]), rng.random(), a, b))
        options.sort(key=lambda o: (-o[0], o[1]))
        used: set[str] = set()
        found[source] = []
        for _, _, a, b in options:
            if a["id"] not in used and b["id"] not in used:
                used |= {a["id"], b["id"]}
                found[source].append((a, b) if rng.random() < 0.5 else (b, a))
    out: list[tuple[dict[str, Any], dict[str, Any]]] = []
    while len(out) < count and any(found.values()):
        for source in sorted(found, key=lambda s: -len(found[s])):
            if found[source] and len(out) < count:
                out.append(found[source].pop(0))
    return out


# ------------------------------------------------------------------------------------------------ the answers


def chips(folder: str | Path) -> list[str]:
    """The reasons offered: the run's `chips.txt`, one a line (`#` lines left out), or `CHIPS`."""
    file = Path(folder).expanduser() / CHIPS_FILE
    try:
        said = [line.strip() for line in file.read_text(encoding="utf-8").splitlines()]
    except OSError:
        return list(CHIPS)
    return [line for line in said if line and not line.startswith("#")] or list(CHIPS)


def own_chips(folder: str | Path) -> bool:
    """Whether the run has reasons of its own (a `chips.txt` that names any)."""
    file = Path(folder).expanduser() / CHIPS_FILE
    try:
        said = file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(line.strip() and not line.strip().startswith("#") for line in said)


def set_chips(folder: str | Path, said: Any) -> list[str]:
    """The reasons a run offers, written as its `chips.txt`, one a line, in the order given; `None` takes the
    file away, and `CHIPS` are offered again. Answers already given keep the reason they were given."""
    file = Path(folder).expanduser() / CHIPS_FILE
    if said is None:
        file.unlink(missing_ok=True)
        return chips(folder)
    if not isinstance(said, list) or not all(isinstance(one, str) for one in said):
        raise ReviewError("the reasons are a list of words")
    wanted: list[str] = []
    for one in said:
        one = " ".join(one.split())
        if not one:
            continue
        if one.startswith("#"):
            raise ReviewError("a reason cannot start with #: such a line of chips.txt is passed over")
        if len(one) > CHIP_LETTERS:
            raise ReviewError(f"a reason is {CHIP_LETTERS} letters at most")
        if one not in wanted:
            wanted.append(one)
    if not wanted:
        raise ReviewError("no reasons were given; go back to the usual ones instead")
    if len(wanted) > MOST_CHIPS:
        raise ReviewError(f"{MOST_CHIPS} reasons at most")
    beside = file.with_name(f".{CHIPS_FILE}.{secrets.token_hex(4)}")
    try:
        beside.write_text("\n".join(wanted) + "\n", encoding="utf-8")
        beside.replace(file)
    except OSError as error:
        beside.unlink(missing_ok=True)
        raise ReviewError(f"{file.name} cannot be written: {error.strerror or error}") from None
    return wanted


def verdicts(folder: str | Path) -> list[dict[str, Any]]:
    """Every answer given in a run's folder, in the order given; a line that does not read is passed over."""
    file = Path(folder).expanduser() / VERDICTS
    if not file.is_file():
        return []
    out = []
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if isinstance(said, dict):
            out.append(said)
    return out


def last_said(said: Iterable[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[frozenset[str], dict[str, Any]]]:
    """Each cut's last answer, and each pair's."""
    one: dict[str, dict[str, Any]] = {}
    two: dict[frozenset[str], dict[str, Any]] = {}
    for verdict in said:
        if verdict.get("type") == "pair" and isinstance(verdict.get("a"), dict) and isinstance(verdict.get("b"), dict):
            two[frozenset((verdict["a"].get("cut"), verdict["b"].get("cut")))] = verdict
        elif verdict.get("type", "cut") == "cut" and verdict.get("cut"):
            one[str(verdict["cut"])] = verdict
    return one, two


def corrections(said: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """What was said to be wrong with each cut and not taken back since, in the order said: the note's id, what
    it was, and the moment of the cut it was said at."""
    said = list(said)
    gone = {str(line.get("id")) for line in said if line.get("type") == "withdrawn"}
    out: dict[str, list[dict[str, Any]]] = {}
    for line in said:
        note = line.get("note")
        if line.get("type") != "correction" or not isinstance(note, dict) or not note.get("id"):
            continue
        if str(note["id"]) in gone or line.get("what") not in FIXES:
            continue
        where, value = note.get("where"), note.get("value")
        should = value.get("should") if isinstance(value, dict) else None
        out.setdefault(str(line.get("cut")), []).append({
            "id": str(note["id"]), "what": line["what"], "said": FIXES[line["what"]], "t": line.get("t"),
            "at": line.get("at"), "point": where.get("point") if isinstance(where, dict) else None,
            "should": should[len("follow:"):] if isinstance(should, str) and should.startswith("follow:") else None})
    return out


_PRINTS: dict[tuple[str, int, float], str | None] = {}


def fingerprint(path: str) -> str | None:
    """A source file's fingerprint (`media heard` keys recordings by it), when it is on this disk; never fetched
    from a cloud drive."""
    from ..cloud import in_cloud
    from ..ingest import quick_hash

    file = Path(path).expanduser()
    try:
        held = file.stat()
    except OSError:
        return None
    if not file.is_file() or in_cloud(file):
        return None
    key = (str(file), held.st_size, held.st_mtime)
    if key not in _PRINTS:
        try:
            _PRINTS[key] = quick_hash(file)
        except OSError:
            _PRINTS[key] = None
    return _PRINTS[key]


def _what(cut: dict[str, Any]) -> dict[str, Any]:
    """What made a cut, as an answer keeps it."""
    return {"cut": cut["id"], "rank": cut["rank"], "score": cut["score"], "sample": cut.get("sample"),
            "source": cut["source"], "kind": cut["kind"], "file": cut["file"],
            "fingerprint": fingerprint(cut["file"]) if cut["kind"] in ("file", "conv") and cut["file"] else None,
            "spans": cut["spans"], "start": cut["start"], "end": cut["end"], "seconds": cut["seconds"],
            "aspect": cut["aspect"], "look": cut["look"], "recipe": cut["recipe"]}


def _text(said: Any, most: int) -> str | None:
    if said is None or said == "":
        return None
    if not isinstance(said, str):
        raise ReviewError("a reason and a note are words")
    return said.strip()[:most] or None


def answer(folder: str | Path, cut: dict[str, Any], verdict: str, *, stars: Any = None, reason: Any = None,
           note: Any = None, sample: str | None = None, lock: threading.Lock | None = None) -> dict[str, Any]:
    """One cut's answer, added to `verdicts.jsonl`."""
    if verdict not in ANSWERS:
        raise ReviewError(f"{verdict!r}: an answer is {', '.join(ANSWERS)}")
    if stars not in (None, ""):
        if isinstance(stars, bool) or not isinstance(stars, (int, float)) or int(stars) != stars or not 1 <= stars <= 5:
            raise ReviewError("stars are 1 to 5")
        stars = int(stars)
    else:
        stars = None
    said = {"type": "cut", "at": _now(), "verdict": verdict, "stars": stars, "reason": _text(reason, 80),
            "note": _text(note, 2000), **_what({**cut, "sample": sample or cut.get("sample")})}
    return _add(folder, said, lock)


def choice(folder: str | Path, a: dict[str, Any], b: dict[str, Any], chose: str, *, reason: Any = None,
           note: Any = None, lock: threading.Lock | None = None) -> dict[str, Any]:
    """A pair's answer, added to `verdicts.jsonl`: `a`, `b`, or `same`."""
    if chose not in CHOICES:
        raise ReviewError(f"{chose!r}: a pair's answer is {', '.join(CHOICES)}")
    said = {"type": "pair", "at": _now(), "chose": chose, "winner": {"a": a["id"], "b": b["id"]}.get(chose),
            "reason": _text(reason, 80), "note": _text(note, 2000), "a": _what(a), "b": _what(b)}
    return _add(folder, said, lock)


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _add(folder: str | Path, said: dict[str, Any], lock: threading.Lock | None) -> dict[str, Any]:
    file = Path(folder).expanduser() / VERDICTS
    line = json.dumps(said, ensure_ascii=False) + "\n"
    with lock or threading.Lock(), open(file, "a", encoding="utf-8") as out:
        out.write(line)
    return said


# ------------------------------------------------------------------------------------------------ the numbers


def _rate(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    told = Counter(r["verdict"] for r in rows)
    return {"judged": len(rows), "keep": told["keep"], "maybe": told["maybe"], "kill": told["kill"],
            "rate": round(told["keep"] / len(rows), 3) if rows else None}


def report(folder: str | Path, *, top: int = TOP) -> dict[str, Any]:
    """What was said of a run's cuts: how many judged, the keep rate of the top `top` by score and of each part
    of the sample, by source, aspect and look, how often each reason was given, the stars, the score of what was
    kept and killed, and how often the higher score won a pair. A cut counts by its last answer."""
    every = cuts(folder)
    known = {c["id"]: c for c in every}
    one, two = last_said(verdicts(folder))
    rows = []
    for ident, said in one.items():
        cut = known.get(ident)
        rows.append({**said, "rank": cut["rank"] if cut else said.get("rank"),
                     "score": cut["score"] if cut else said.get("score")})

    def by(key: Callable[[dict[str, Any]], Any]) -> list[dict[str, Any]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            groups.setdefault(str(key(row)), []).append(row)
        return sorted(({"name": name, **_rate(these)} for name, these in groups.items()),
                      key=lambda g: (-g["judged"], g["name"]))

    def mean(values: Sequence[Any]) -> float | None:
        values = [float(v) for v in values if v is not None]
        return round(statistics.fmean(values), 1) if values else None

    kept = [r for r in rows if r["verdict"] == "keep"]
    agreed = asked = 0
    for said in two.values():
        if said.get("chose") not in ("a", "b"):
            continue
        a, b = (known.get(said[s]["cut"], said[s]) for s in ("a", "b"))
        if a.get("score") is None or b.get("score") is None or a["score"] == b["score"]:
            continue
        asked += 1
        higher = "a" if a["score"] > b["score"] else "b"
        agreed += said["chose"] == higher
    return {
        "folder": str(Path(folder).expanduser().resolve()), "cuts": len(every), **_rate(rows),
        "top": {"of": top, **_rate([r for r in rows if r.get("rank") and r["rank"] <= top])},
        "samples": by(lambda r: r.get("sample") or "unknown"),
        "sources": by(lambda r: r.get("source")), "aspects": by(lambda r: r.get("aspect")),
        "looks": by(lambda r: r.get("look")),
        "reasons": Counter(r["reason"] for r in rows if r.get("reason")).most_common(),
        "stars": mean([r.get("stars") for r in kept]),
        "score": {"keep": mean([r.get("score") for r in kept]),
                  "kill": mean([r.get("score") for r in rows if r["verdict"] == "kill"])},
        "pairs": {"judged": len(two), "same": sum(1 for s in two.values() if s.get("chose") == "same"),
                  "higher_score_won": agreed, "of": asked},
    }


def report_lines(told: dict[str, Any]) -> list[str]:
    """The numbers, a few lines for a person."""
    def rate(row: dict[str, Any]) -> str:
        return f"{row['rate']:.0%} kept of {row['judged']}" if row["judged"] else "none judged"

    out = [f"{told['judged']} of {told['cuts']} cuts judged: {told['keep']} keep, {told['maybe']} maybe, "
           f"{told['kill']} kill" + (f"; {told['pairs']['judged']} pairs" if told["pairs"]["judged"] else ""),
           f"top {told['top']['of']} by score: {rate(told['top'])}"]
    for name, key in (("sample", "samples"), ("source", "sources"), ("aspect", "aspects"), ("look", "looks")):
        if told[key]:
            out.append(f"by {name}: " + "; ".join(f"{g['name']} {g['keep']}/{g['judged']}" for g in told[key]))
    if told["reasons"]:
        out.append("reasons: " + ", ".join(f"{name} x{n}" for name, n in told["reasons"]))
    if told["stars"] is not None:
        out.append(f"stars on keeps: {told['stars']:g} on average")
    if told["score"]["keep"] is not None or told["score"]["kill"] is not None:
        out.append(f"score: keeps {told['score']['keep'] if told['score']['keep'] is not None else '-'}, kills "
                   f"{told['score']['kill'] if told['score']['kill'] is not None else '-'} on average")
    if told["pairs"]["of"]:
        out.append(f"pairs: the higher score won {told['pairs']['higher_score_won']} of {told['pairs']['of']}"
                   + (f" ({told['pairs']['same']} called the same)" if told["pairs"]["same"] else ""))
    return out


# ------------------------------------------------------------------------------------------------ the page


def _made(file: Path | None) -> str:
    """A few letters that change when a file is made again, so a browser does not show the one it kept."""
    try:
        return format(int(file.stat().st_mtime_ns // 1_000_000) & 0xFFFFFFFFFF, "x") if file else ""
    except OSError:
        return ""


def _shown(cut: dict[str, Any], folder: Path) -> dict[str, Any]:
    """A cut as the page shows it: no paths but its script's, its video and stills by the cut's id; and who is in
    it, for the page to offer when the wrong person is framed."""
    recipe = (_origin_of(cut) or {}).get("recipe") or {}
    people = sorted(set((recipe.get("cast") or {}).values()))
    script = _found(folder, cut.get("conv"), cut["id"])
    return {**{k: cut[k] for k in ("id", "rank", "score", "title", "source", "kind", "seconds", "aspect", "look",
                                   "where", "reasons", "checks", "notes", "conv", "held")},
            "sample": cut.get("sample"), "lines": lines_of(cut, folder), "people": people,
            # The script where the run's folder is now, when it is there: what the cut editor opens.
            "script": str(script) if script is not None else None,
            **_pictures(cut)}


def _pictures(cut: dict[str, Any]) -> dict[str, Any]:
    """Where the page asks for a cut's small copy and its stills: by the cut's id, never by a path."""
    return {"video": f"/media/{cut['id']}/small.mp4?v={_made(cut['small'])}" if cut["small"] else None,
            "sheet": f"/media/{cut['id']}/sheet.jpg?v={_made(cut['sheet'])}" if cut["sheet"] else None}


# ------------------------------------------------------------------------------------------------ as notes


#: The corrections the page offers, and what each is as a note.
FIXES = {"frame": "wrong person framed", "camera": "wrong camera", "start": "start later", "end": "end earlier",
         "sound": "bad sound", "look": "look here", "away": "not here"}


def _origin_of(cut: dict[str, Any]) -> dict[str, Any] | None:
    """What a cut's notes say it was made from, when it has notes."""
    from ..notes import store

    if not cut.get("small"):
        return None
    try:
        found = store.gather(cut["small"], groups=False)
    except Exception:  # noqa: BLE001 - a notes file that does not read: the cut is reviewed without it
        return None
    return found.main.origin if found.main is not None else None


def notes_for(cut: dict[str, Any], folder: Path) -> Path:
    """The cut's small copy, with a notes file that says what it was made from: the one its render wrote, or one
    read from its script now (`shorts.noted.approximate`) for a cut made before renders wrote them."""
    from . import noted

    small = cut.get("small")
    if not small:
        raise ReviewError("this cut has no small copy to keep notes beside")
    small = Path(small)
    if _origin_of(cut) is None:
        script = _found(folder, cut.get("conv"), cut["id"])
        shot = None
        if cut.get("kind") == "take" or str(cut.get("recording") or "").startswith("take:"):
            shot = noted._shoot(str(cut.get("recording") or "")[5:] or str(cut.get("source")))
        made_from = noted.approximate(script, shoot=shot) if script is not None else None
        if made_from is None:
            raise ReviewError("what this cut was made from is not known (no notes beside it, no script to read)")
        noted.write(small, made_from, seconds=noted._probed(small)[0] or cut.get("seconds"))
    return small


def _seconds_of(small: Path) -> float | None:
    """How long a cut is, as its notes say."""
    from ..notes import store

    try:
        found = store.gather(small, groups=False)
    except Exception:  # noqa: BLE001
        return None
    seconds = (found.main.subject if found.main is not None else {}).get("seconds")
    return float(seconds) if isinstance(seconds, (int, float)) else None


def _line_at(recipe: dict[str, Any], t: float | None) -> dict[str, Any] | None:
    if t is None:
        return None
    return next((line for line in recipe.get("lines") or [] if line["out"][0] - 1e-3 <= t <= line["out"][1] + 1e-3),
                None)


def _follows_at(recipe: dict[str, Any], t: float | None) -> str | None:
    if t is None:
        return None
    for stretch in recipe.get("framing") or []:
        if stretch["out"][0] - 1e-3 <= t <= stretch["out"][1] + 1e-3:
            return stretch.get("follow")
    return None


def _picture_at(made_from: dict[str, Any], t: float | None) -> str | None:
    """The hash of the recording a cut shows at `t`."""
    for source in made_from.get("from") or []:
        if source.get("role") != "picture" or not source.get("hash"):
            continue
        for span in source.get("spans") or []:
            if t is not None and span["out"][0] - 1e-3 <= t <= span["out"][1] + 1e-3:
                return source["hash"]
    return None


def correction_note(cut: dict[str, Any], made_from: dict[str, Any], what: str, *, t: float | None = None,
                    should: str | None = None, point: Sequence[float] | None = None, seconds: float | None = None,
                    by: str | None = None) -> dict[str, Any]:
    """What a chip or a click on the page says, as a note on the cut, in the cut's own time: the stretch of the
    line playing at `t` (or a second either side of it, for a place in the picture)."""
    from ..notes import store

    if what not in FIXES:
        raise ReviewError(f"{what!r}: a correction is one of {', '.join(FIXES)}")
    by = by or store.person()
    recipe = made_from.get("recipe") or {}
    cast = recipe.get("cast") or {}
    line = _line_at(recipe, t)
    when = [line["out"][0], line["out"][1]] if line else None
    context = {"conv": recipe.get("conv"), **({"line": line["line"]} if line else {})}
    context = {k: v for k, v in context.items() if v is not None}
    if what == "frame":
        followed = _follows_at(recipe, t)
        was = cast.get(followed) if followed else None
        if should is None and line and cast.get(line.get("who")) and cast.get(line.get("who")) != was:
            should = cast[line["who"]]            # who was talking, unless they were the one framed
        value: dict[str, Any] = {"what": "frame"}
        if was:
            value["was"] = f"follow:{was}"
        if should:
            value["should"] = f"follow:{should if ':' in should else 'persona:' + should}"
        return store.note(by, "correction", when=when, value=value, why=FIXES["frame"],
                          context={**context, "decision": "frame"})
    if what == "camera":
        value = {"what": "camera"}
        if (shown := _picture_at(made_from, t)) is not None:
            value["was"] = shown
        if should:
            value["should"] = should
        return store.note(by, "correction", when=when, value=value, why=FIXES["camera"],
                          context={**context, "decision": "camera"})
    if what in ("start", "end"):
        if t is None or seconds is None:
            raise ReviewError("start later and end earlier are said at a moment of the cut")
        length = round(float(seconds), 3)
        should_be = [round(t, 3), length] if what == "start" else [0.0, round(t, 3)]
        return store.note(by, "correction", value={"what": "span", "was": [0.0, length], "should": should_be},
                          why=FIXES[what], context={**context, "decision": "opening" if what == "start" else "ending"})
    if what == "sound":
        return store.note(by, "quality", when=when, value={"aspect": "sound", "level": "bad"}, sign=-1,
                          why=FIXES["sound"], context={**context, "decision": "sound"})
    if point is None or len(point) != 2 or t is None:
        raise ReviewError("look here and not here are a place in the picture, at a moment")
    x, y = (round(min(max(float(v), 0.0), 1.0), 4) for v in point)
    end = seconds if seconds is not None else t + 1.0
    return store.note(by, "look", when=[round(max(t - 1.0, 0.0), 3), round(min(t + 1.0, end), 3)],
                      where={"point": [x, y]}, sign=1 if what == "look" else -1, why=FIXES[what],
                      context={**context, "decision": "frame"})


def verdict_note(said: dict[str, Any], *, by: str | None = None) -> dict[str, Any]:
    """An answer on the page as a `verdict` note on the cut."""
    from ..notes import store

    value: dict[str, Any] = {"value": said["verdict"]}
    if said.get("stars"):
        value["stars"] = said["stars"]
    if said.get("reason"):
        value["reasons"] = [said["reason"]]
    context = {key: said.get(key) for key in ("run", "cut", "sample") if said.get(key) is not None}
    return store.note(by or store.person(), "verdict", at=_utc(said["at"]), value=value, why=said.get("note"),
                      context=context)


def _utc(at: str) -> str:
    return dt.datetime.fromisoformat(at).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def pair_notes(said: dict[str, Any], better: Path, worse: Path, *, by: str | None = None
               ) -> list[tuple[Path, dict[str, Any]]]:
    """A pair answered on the page as a `pair` note on each of the two cuts, naming both by hash."""
    from ..notes import store

    hashes = [store.identify(better), store.identify(worse)]
    if not all(hashes):
        raise ReviewError("the two cuts' small copies cannot both be read to name them")
    value = {"better": hashes[0], "worse": hashes[1]}
    reasons = {"why": said.get("note") or said.get("reason")}
    return [(cut, store.note(by or store.person(), "pair", at=_utc(said["at"]), value=dict(value),
                             context={"run": said.get("run"), "cut": cut.name}, **reasons))
            for cut in (better, worse)]


class Review:
    """The server: the page, the cuts it shows, the answers it is given, and the token a page must show to give
    one."""

    def __init__(self, folder: str | Path, *, count: int = COUNT, whole: bool = False, paired: bool = False,
                 host: str = "127.0.0.1", port: int = PORT, seed: Any = None) -> None:
        self.folder = Path(folder).expanduser().resolve()
        self.every = cuts(self.folder)
        self.by_id = {c["id"]: c for c in self.every}
        self.lock = threading.Lock()
        #: Held while the cuts to show are worked out, and while an editor is started.
        self.state = threading.RLock()
        self.token = secrets.token_urlsafe(24)
        self.paired = paired
        #: What is shown when the page does not say: as the command asked.
        self.mode = "pairs" if paired else "all" if whole else "sample"
        self.count = count
        self.seed = seed if seed is not None else dt.date.today().isoformat()
        #: How many times each list has been drawn again from the page: a new draw is another draw.
        self._draws: Counter = Counter()
        #: The cuts shown in each way, as last worked out: a page loaded again is shown the same ones.
        self._queues: dict[str, list[dict[str, Any]]] = {}
        #: The part of the sample each cut was last shown from: an answer keeps it.
        self.samples: dict[str, Any] = {}
        #: The cut editors started from the page, by the cut each is on.
        self._editors: dict[str, Any] = {}
        one, _ = last_said(verdicts(self.folder))
        self.answered = set(one)
        self.queue = self.shown(self.mode)
        self.host = host
        handler = type("Handler", (_Handler,), {"review": self})
        try:
            self._server = ThreadingHTTPServer((host, port), handler)
        except OSError as error:
            raise ReviewError(f"port {port} cannot be listened on: {error.strerror or error}; another review may "
                              "be running, or try --port") from None
        self._server.daemon_threads = True

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def address(self) -> str:
        return f"http://{'127.0.0.1' if self.host in ('0.0.0.0', '::', '') else self.host}:{self.port}"

    def nearby(self) -> str | None:
        """Where a phone on the same network finds the page, when it is served to the network."""
        if self.host not in ("0.0.0.0", "::", ""):
            return None
        import socket

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("10.254.254.254", 1))     # nothing is sent: this only picks the way out
                return f"http://{probe.getsockname()[0]}:{self.port}"
        except OSError:
            return None

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def start(self) -> Review:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        """Stop serving from another thread (`start`), and let go of the port."""
        self._server.shutdown()
        self.close()

    def close(self) -> None:
        """Let go of the port, once `serve_forever` has returned, and of the editors started from the page."""
        self._server.server_close()
        with self.state:
            editors, self._editors = list(self._editors.values()), {}
        for editor in editors:
            try:
                editor.stop()
            except Exception:  # noqa: BLE001 - one that is gone already is gone
                pass

    def page(self) -> bytes:
        """The page as it was built, with the token it must show to change anything."""
        try:
            page = (PAGE / "index.html").read_text(encoding="utf-8")
        except OSError:
            raise ReviewError("the review page is not built here: `pnpm --filter pages build:page review`") from None
        return page.replace("{{token}}", self.token).encode()

    def asset(self, name: str) -> Path | None:
        """One of the page's own files, by the exact name it has in the folder: nothing is found by a path."""
        try:
            held = {file.name: file for file in (PAGE / "assets").iterdir() if file.is_file()}
        except OSError:
            return None
        return held.get(name)

    def file(self, path: str) -> Path | None:
        found = re.fullmatch(r"/(?:media|cut)/([A-Za-z0-9_-]+)/(small\.mp4|sheet\.jpg)", path)
        if not found or found.group(1) not in self.by_id:
            return None
        return self.by_id[found.group(1)]["small" if found.group(2) == "small.mp4" else "sheet"]

    # What is shown -------------------------------------------------------------------------------

    def shown(self, mode: str | None = None, *, fresh: bool = False) -> list[dict[str, Any]]:
        """The cuts to go through in one of `MODES`, as the page shows them: worked out once, so a page loaded
        again shows the same ones; `fresh` draws them again from what is not judged now."""
        mode = mode or self.mode
        if mode not in MODES:
            raise ReviewError(f"{mode!r}: what is shown is one of {', '.join(MODES)}")
        with self.state:
            if fresh and mode in self._queues:
                self._draws[mode] += 1
                del self._queues[mode]
            if mode in self._queues and mode != "judged":
                return self._queues[mode]
            said = verdicts(self.folder)
            one, two = last_said(said)
            draw = self._draws[mode]
            seed = self.seed if not draw else f"{self.seed}:{draw}"
            if mode == "pairs":
                count = self.count if self.paired else PAIRS
                queue = [{"a": _shown(a, self.folder), "b": _shown(b, self.folder)}
                         for a, b in pairs(self.every, set(two), count, seed=seed)]
            elif mode == "judged":
                # What was answered, the last answered first: each is there to be answered again.
                order = {ident: n for n, ident in enumerate(one)}
                known = [c for c in self.every if c["id"] in one]
                known.sort(key=lambda c: -order[c["id"]])
                queue = [_shown({**c, "sample": one[c["id"]].get("sample")}, self.folder) for c in known]
            else:
                count = self.count if not self.paired else COUNT
                queue = [_shown(c, self.folder)
                         for c in choose(self.every, set(one), count, seed=seed, whole=mode == "all")]
            for item in queue:
                if "id" in item and item.get("sample"):
                    self.samples[item["id"]] = item["sample"]
            self._queues[mode] = queue
            return queue

    def told(self, mode: str | None = None, *, fresh: bool = False) -> dict[str, Any]:
        """Everything the page shows: the cuts in `mode`, each with what was last said of it, the reasons offered,
        and how far the run's review has come."""
        from ..notes import store

        mode = mode or self.mode
        queue = self.shown(mode, fresh=fresh)
        said = verdicts(self.folder)
        one, two = last_said(said)
        wrong = corrections(said)

        def with_said(cut: dict[str, Any]) -> dict[str, Any]:
            last = one.get(cut["id"])
            # Its small copy and stills as they are now: one made again since is shown, not the one a browser kept.
            return {**cut, **_pictures(self.by_id[cut["id"]]), "corrections": wrong.get(cut["id"], []),
                    "said": {key: last.get(key) for key in ("verdict", "stars", "reason", "note", "at")} if last
                    else None}

        items: list[dict[str, Any]] = []
        for item in queue:
            if "a" in item:
                last = two.get(frozenset((item["a"]["id"], item["b"]["id"])))
                chose = None
                if last:
                    # The sides may have been the other way round when it was answered.
                    chose = last.get("chose")
                    if chose in ("a", "b"):
                        chose = "a" if last.get("winner") == item["a"]["id"] else "b"
                items.append({"a": with_said(item["a"]), "b": with_said(item["b"]),
                              "said": {"chose": chose, "reason": last.get("reason"), "note": last.get("note"),
                                       "at": last.get("at")} if last else None})
            else:
                items.append(with_said(item))
        left = sum(1 for c in self.every if c["id"] not in one)
        return {"run": self.folder.name, "mode": mode, "asked": self.mode, "items": items,
                "chips": chips(self.folder), "chips_own": own_chips(self.folder), "usual": list(CHIPS),
                "cuts": len(self.every), "judged": len(one), "left": left, "pairs_judged": len(two),
                "count": self.count if mode == self.mode else PAIRS if mode == "pairs" else COUNT,
                "by": store.person(), "top": TOP}

    # What is said --------------------------------------------------------------------------------

    def post(self, body: dict[str, Any]) -> dict[str, Any]:
        if "pair" in body:
            ids = body.get("pair")
            if not isinstance(ids, list) or len(ids) != 2 or not all(i in self.by_id for i in ids):
                raise ReviewError("a pair is two cuts of this run")
            a, b = (self.by_id[i] for i in ids)
            said = choice(self.folder, a, b, str(body.get("chose")), reason=body.get("reason"), note=body.get("note"),
                          lock=self.lock)
            noted = self._noted(lambda: self._pair(said, a, b)) if said["chose"] in ("a", "b") else None
        else:
            cut = self.by_id.get(str(body.get("cut")))
            if cut is None:
                raise ReviewError("no such cut in this run")
            said = answer(self.folder, cut, str(body.get("verdict")), stars=body.get("stars"),
                          reason=body.get("reason"), note=body.get("note"), sample=self.samples.get(cut["id"]),
                          lock=self.lock)
            self.answered.add(cut["id"])
            noted = self._noted(lambda: self._verdict(said, cut))
        return {"ok": True, "judged": len(self.answered), "at": said["at"], **(noted or {})}

    def correct(self, body: dict[str, Any]) -> dict[str, Any]:
        """A chip or a click on the picture: a note on the cut at the moment playing, carried back to its footage,
        and a line in verdicts.jsonl."""
        from ..notes import add

        cut = self.by_id.get(str(body.get("cut")))
        if cut is None:
            raise ReviewError("no such cut in this run")
        t = body.get("t")
        t = float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) else None
        small = notes_for(cut, self.folder)
        made_from = _origin_of(cut) or {}
        length = _seconds_of(small) or cut.get("seconds")
        point = body.get("point")
        if point is not None and not (isinstance(point, list) and all(isinstance(v, (int, float)) for v in point)):
            raise ReviewError("a place in the picture is [x, y], each 0 to 1")
        should = body.get("should")
        note = correction_note(cut, made_from, str(body.get("what")), t=t, point=point,
                               should=str(should) if isinstance(should, str) and should else None,
                               seconds=length)
        added = add(small, note, near=[self.folder])
        line = {"type": "correction", "at": _now(), "cut": cut["id"], "what": body.get("what"), "t": t, "note": note}
        _add(self.folder, line, self.lock)
        return {"ok": True, "said": FIXES[str(body.get("what"))], "copies": sum(p.added for p in added.copies),
                "id": note["id"], "corrections": corrections(verdicts(self.folder)).get(cut["id"], [])}

    def withdraw(self, body: dict[str, Any]) -> dict[str, Any]:
        """A correction taken back: a `withdraw` note on the cut, carried back to the footage the correction
        reached, and a line in verdicts.jsonl. Only what was said on this page of this cut can be."""
        from ..notes import add, store

        cut = self.by_id.get(str(body.get("cut")))
        if cut is None:
            raise ReviewError("no such cut in this run")
        wanted = str(body.get("id") or "")
        standing = corrections(verdicts(self.folder)).get(cut["id"], [])
        found = next((one for one in standing if one["id"] == wanted), None)
        if found is None:
            raise ReviewError("no such correction on this cut, or it was taken back already")
        small = notes_for(cut, self.folder)
        added = add(small, store.note(store.person(), "withdraw", withdraws=[wanted]), near=[self.folder])
        _add(self.folder, {"type": "withdrawn", "at": _now(), "cut": cut["id"], "id": wanted, "what": found["what"]},
             self.lock)
        return {"ok": True, "said": found["said"], "copies": sum(p.added for p in added.copies),
                "corrections": [one for one in standing if one["id"] != wanted]}

    def reasons(self, body: dict[str, Any]) -> dict[str, Any]:
        """The reasons offered, changed from the page: the list as it is to be, or back to the usual ones."""
        with self.state:
            if body.get("usual") is True:
                said = set_chips(self.folder, None)
            elif "chips" not in body or body["chips"] is None:
                raise ReviewError("the reasons are a list of words")      # nothing said is not `the usual ones`
            else:
                said = set_chips(self.folder, body["chips"])
        return {"ok": True, "chips": said, "chips_own": own_chips(self.folder)}

    def edit(self, body: dict[str, Any]) -> dict[str, Any]:
        """A cut's script opened in the cut editor (`media shorts edit`): one is started on it, on a port of its
        own, and kept while this review is served; asked again, the same one answers."""
        from . import cutpage

        cut = self.by_id.get(str(body.get("cut")))
        if cut is None:
            raise ReviewError("no such cut in this run")
        script = _found(self.folder, cut.get("conv"), cut["id"])
        if script is None or script.suffix != ".conv":
            raise ReviewError("this cut has no script in the run's folder to edit")
        with self.state:
            editor = self._editors.get(cut["id"])
            if editor is None:
                try:
                    editor = cutpage.Editor(script, 0).start()
                except ShortsError as error:
                    raise ReviewError(str(error)) from None
                self._editors[cut["id"]] = editor
        return {"ok": True, "address": editor.address, "script": script.name}

    def _noted(self, write: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """Notes written for an answer; one that cannot be is said, and the answer stands."""
        try:
            return write()
        except Exception as error:  # noqa: BLE001
            return {"notes": f"not noted: {str(error).splitlines()[0][:200]}"}

    def _verdict(self, said: dict[str, Any], cut: dict[str, Any]) -> dict[str, Any]:
        from ..notes import add

        small = notes_for(cut, self.folder)
        added = add(small, verdict_note({**said, "run": self.folder.name}), near=[self.folder])
        return {"copies": sum(p.added for p in added.copies)}

    def _pair(self, said: dict[str, Any], a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
        from ..notes import add

        better, worse = (a, b) if said["chose"] == "a" else (b, a)
        copies = 0
        for small, note in pair_notes({**said, "run": self.folder.name}, notes_for(better, self.folder),
                                      notes_for(worse, self.folder)):
            copies += sum(p.added for p in add(small, note, near=[self.folder]).copies)
        return {"copies": copies}


def _host_allowed(host: str) -> bool:
    """A request named this server by an address or as localhost: never by a name a page elsewhere could make
    point here."""
    name = host.strip()
    if name.startswith("["):
        name = name[1:].split("]", 1)[0]
    elif name.count(":") == 1:
        name = name.rsplit(":", 1)[0]
    if name == "localhost":
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _this_machine(address: str) -> bool:
    """A request came from this machine itself, not from the network it may be served to."""
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


class _Handler(BaseHTTPRequestHandler):
    review: Review
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not _host_allowed(self.headers.get("Host") or ""):
            return self._send(HTTPStatus.FORBIDDEN, b"not served by that name", "text/plain")
        parts = urlsplit(self.path)
        path = parts.path
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        review = self.review
        try:
            if path in ("/", "/index.html"):
                return self._send(HTTPStatus.OK, review.page(), "text/html; charset=utf-8")
            if path.startswith("/assets/"):
                held = review.asset(path[len("/assets/"):])
                if held is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return self._send(HTTPStatus.OK, held.read_bytes(),
                                  TYPES.get(held.suffix, "application/octet-stream"), keep=True)
            if path == "/api/review":
                told = review.told(query.get("mode") or None)
                return self._json({**told, "here": _this_machine(self.client_address[0])})
            if path == "/api/report":
                # The numbers, without where the run is on this machine.
                return self._json({**report(review.folder), "folder": review.folder.name})
        except (ReviewError, ValueError) as error:
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        file = review.file(path)
        if file is None:
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        self._file(file, "video/mp4" if file.suffix == ".mp4" else "image/jpeg")

    def do_POST(self) -> None:  # noqa: N802
        if not _host_allowed(self.headers.get("Host") or "") or self.headers.get("X-Token") != self.review.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        review = self.review
        asked = {"/api/verdict": review.post, "/api/correction": review.correct, "/api/withdraw": review.withdraw,
                 "/api/chips": review.reasons, "/api/edit": review.edit,
                 "/api/draw": lambda body: review.told(str(body.get("mode") or "") or None, fresh=True)}
        path = urlsplit(self.path).path
        if path not in asked:
            return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
        # The cut editor is served to this machine only: a page reached over the network is not given one.
        if path == "/api/edit" and not _this_machine(self.client_address[0]):
            return self._json({"error": "the cut editor is opened from the machine the review runs on"},
                              HTTPStatus.FORBIDDEN)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(length, 1 << 16)) or b"{}")
            if not isinstance(body, dict):
                raise ReviewError("an answer is a JSON object")
            told = asked[path](body)
            if path == "/api/draw":
                told = {**told, "here": _this_machine(self.client_address[0])}
        except (ReviewError, ValueError) as error:
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:  # noqa: BLE001 - one bad request is answered, not the end of the server
            return self._json({"error": (str(error).splitlines() or ["it could not be done"])[-1].strip()[:300]},
                              HTTPStatus.BAD_REQUEST)
        self._json(told)

    def _json(self, answer: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(answer, default=str).encode(), "application/json")

    def _file(self, file: Path, kind: str) -> None:
        """A file, or the part of it a range asks for: a phone's player asks for a video in parts."""
        size = file.stat().st_size
        start, end = 0, size - 1
        ranged = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if ranged and (ranged.group(1) or ranged.group(2)):
            if ranged.group(1):
                start = int(ranged.group(1))
                end = min(int(ranged.group(2)), size - 1) if ranged.group(2) else size - 1
            else:
                start = max(0, size - int(ranged.group(2)))
            if start > end or start >= size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        self.send_response(HTTPStatus.PARTIAL_CONTENT if ranged and (ranged.group(1) or ranged.group(2))
                           else HTTPStatus.OK)
        self.send_header("Content-Type", kind)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(end - start + 1))
        if ranged and (ranged.group(1) or ranged.group(2)):
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        try:
            with open(file, "rb") as source:
                source.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = source.read(min(left, 1 << 16))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send(self, status: HTTPStatus, body: bytes, kind: str, *, keep: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        # The page's own files are named by what is in them: a browser may keep one.
        self.send_header("Cache-Control", "max-age=31536000, immutable" if keep else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass
