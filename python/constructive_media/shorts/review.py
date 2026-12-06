"""Going through a run's cuts fast, and keeping what is said of each: `media shorts review RUN`.

    media shorts review out/             # 60 cuts: 30 from the top, 15 the score is least sure of, 15 at random
    media shorts review out/ --all       # every cut not judged yet, best first
    media shorts review out/ --pairs     # two cuts of the same source side by side: which one?
    media shorts review out/ --report    # what was said: keep rate of the top, by source, aspect and look

`RUN` is the folder `media shorts run` made (its `jobs.json` and `cuts/ID/`). The page is served on this machine
(`--host 0.0.0.0` lets a phone on the same network in); one cut plays at a time, its small copy, with its title,
where it came from, its score, the engine's notes and the lines its script says. A key or a tap answers it: keep,
maybe or kill, with stars, one reason and a note if wanted, and the next one plays.

Every answer is a line added to `verdicts.jsonl` in the run's folder, never changed after: the cut, the answer,
and what made the cut (its source and the source's fingerprint, its spans, the variations it was drawn with), so
what is learned from it does not need the run's other files. A cut answered again counts by its last answer.

The reasons offered are `chips.txt` in the run's folder, one a line, when there is one; `CHIPS` otherwise.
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
from urllib.parse import urlsplit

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

PAGE = Path(__file__).with_name("review.html")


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


def _shown(cut: dict[str, Any], folder: Path) -> dict[str, Any]:
    """A cut as the page shows it: no paths but its script's, its video and stills by the cut's id."""
    return {**{k: cut[k] for k in ("id", "rank", "score", "title", "source", "kind", "seconds", "aspect", "look",
                                   "where", "reasons", "checks", "notes", "conv")},
            "sample": cut.get("sample"), "lines": lines_of(cut, folder),
            "video": f"/cut/{cut['id']}/small.mp4" if cut["small"] else None,
            "sheet": f"/cut/{cut['id']}/sheet.jpg" if cut["sheet"] else None}


class Review:
    """The server: the page, the cuts it shows, the answers it is given, and the token a page must show to give
    one."""

    def __init__(self, folder: str | Path, *, count: int = COUNT, whole: bool = False, paired: bool = False,
                 host: str = "127.0.0.1", port: int = PORT, seed: Any = None) -> None:
        self.folder = Path(folder).expanduser().resolve()
        self.every = cuts(self.folder)
        self.by_id = {c["id"]: c for c in self.every}
        self.lock = threading.Lock()
        self.token = secrets.token_urlsafe(24)
        self.paired = paired
        seed = seed if seed is not None else dt.date.today().isoformat()
        one, two = last_said(verdicts(self.folder))
        if paired:
            self.queue = [{"a": _shown(a, self.folder), "b": _shown(b, self.folder)}
                          for a, b in pairs(self.every, set(two), count, seed=seed)]
        else:
            self.queue = [_shown(c, self.folder) for c in choose(self.every, set(one), count, seed=seed, whole=whole)]
        self.samples = {item["id"]: item["sample"] for item in self.queue if "id" in item}
        self.answered = set(one)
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
        self._server.server_close()

    def close(self) -> None:
        """Let go of the port, once `serve_forever` has returned."""
        self._server.server_close()

    def page(self) -> bytes:
        said = {"token": self.token, "mode": "pairs" if self.paired else "cuts", "chips": chips(self.folder),
                "run": self.folder.name, "judged": len(self.answered), "items": self.queue}
        # Inside a <script>: nothing in it may close the tag.
        data = json.dumps(said, ensure_ascii=False).replace("</", "<\\/")
        return PAGE.read_text(encoding="utf-8").replace("/*{{review}}*/null", data).encode()

    def file(self, path: str) -> Path | None:
        found = re.fullmatch(r"/cut/([A-Za-z0-9_-]+)/(small\.mp4|sheet\.jpg)", path)
        if not found or found.group(1) not in self.by_id:
            return None
        return self.by_id[found.group(1)]["small" if found.group(2) == "small.mp4" else "sheet"]

    def post(self, body: dict[str, Any]) -> dict[str, Any]:
        if "pair" in body:
            ids = body.get("pair")
            if not isinstance(ids, list) or len(ids) != 2 or not all(i in self.by_id for i in ids):
                raise ReviewError("a pair is two cuts of this run")
            a, b = (self.by_id[i] for i in ids)
            choice(self.folder, a, b, str(body.get("chose")), reason=body.get("reason"), note=body.get("note"),
                   lock=self.lock)
        else:
            cut = self.by_id.get(str(body.get("cut")))
            if cut is None:
                raise ReviewError("no such cut in this run")
            answer(self.folder, cut, str(body.get("verdict")), stars=body.get("stars"), reason=body.get("reason"),
                   note=body.get("note"), sample=self.samples.get(cut["id"]), lock=self.lock)
            self.answered.add(cut["id"])
        return {"ok": True, "judged": len(self.answered)}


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


class _Handler(BaseHTTPRequestHandler):
    review: Review
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not _host_allowed(self.headers.get("Host") or ""):
            return self._send(HTTPStatus.FORBIDDEN, b"not served by that name", "text/plain")
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            return self._send(HTTPStatus.OK, self.review.page(), "text/html; charset=utf-8")
        file = self.review.file(path)
        if file is None:
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        self._file(file, "video/mp4" if file.suffix == ".mp4" else "image/jpeg")

    def do_POST(self) -> None:  # noqa: N802
        if not _host_allowed(self.headers.get("Host") or "") or self.headers.get("X-Token") != self.review.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        if urlsplit(self.path).path != "/api/verdict":
            return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(length, 1 << 16)) or b"{}")
            if not isinstance(body, dict):
                raise ReviewError("an answer is a JSON object")
            told = self.review.post(body)
        except (ReviewError, ValueError) as error:
            return self._send(HTTPStatus.BAD_REQUEST, json.dumps({"error": str(error)}).encode(), "application/json")
        self._send(HTTPStatus.OK, json.dumps(told).encode(), "application/json")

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

    def _send(self, status: HTTPStatus, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass
