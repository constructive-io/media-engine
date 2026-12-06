"""A run's numbers, to read each morning: `media shorts report RUN`.

    media shorts report out/            # a few lines
    media shorts report out/ --json     # all of it

What a run made and what it did not, and how what the machine found sits with what a person said:

- **made**, by kind, and how many an hour;
- **not made**, by reason: the reason the run kept with each job (`too little left to ask about`, `the model chose
  nothing`), and for a job kept without one what it says, with what differs from one to the next taken out (a time,
  another cut's name, a title, the model's name), so "the editor answered nothing usable" counts once;
- **checks**: how many cuts have each kind of finding (`checks`), how many are held back, what the engine's own
  warnings took from (money, a camera's sound), and which checks were not made, and why;
- **scores**: the lowest, the quartiles and the highest, and how many reached 70 and 80;
- once there are answers (`media shorts review`): the keep and kill rates, of all and of the top by score; and for
  each kind of finding, of the cuts judged that had it, how many were not kept (a check a person keeps what it
  flagged is wrong), beside how many of those without it were; and for the reasons a person gave that a check
  looks for ("cut mid-word", "face cut off", "captions wrong", "audio bad"), how many of those cuts the check had
  flagged (the rest it missed).

Nothing is written: the run's folder is only read. `media shorts run` logs the lines when it stops and shows them
on its page.
"""

from __future__ import annotations

import html
import json
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from . import checks as checking
from . import review

#: The reasons a person gives (`review.CHIPS`) that a check looks for, and the kinds of finding that answer each.
REASONS = {"cut mid-word": ("mid-word",), "face cut off": ("face cut off", "no face"),
           "captions wrong": ("captions",), "audio bad": ("silent", "loudness")}


def reason(why: Any) -> str:
    """A reason a cut was not made, with what differs from one cut to the next taken out, so alike reasons count
    together."""
    said = str(why or "no reason kept").split(";")[0].strip()
    said = re.sub(r"^\S+ answered\b", "the editor answered", said)
    said = re.sub(r"^\S+['’]s [\"“].*?[\"”] not used", "the editor's pick not used", said)
    said = re.sub(r"\bnothing \S+ chose\b", "nothing the editor chose", said)
    said = re.sub(r"^(not there|in the cloud|pick failed|source left out)\b.*", r"\1", said)
    said = re.sub(r"\s+for -?\d+:\d\d(?:\.\d+)?-+\d+:\d\d(?:\.\d+)?", "", said)
    said = re.sub(r"\b[a-z]\d{4,}\b", "another cut", said)
    said = re.sub(r"(?:/[^\s/:]+){2,}/?", "a file", said)
    said = re.sub(r"-?\d+(?:\.\d+)?", "N", said)
    return said[:90] or "no reason kept"


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def numbers(folder: str | Path, *, file: str | Path | None = None, top: int = review.TOP) -> dict[str, Any]:
    """A run's numbers (see the module): `file` is where its cuts' findings were kept when checked afterwards
    (`checks.jsonl` in the run's folder by default)."""
    where = Path(folder).expanduser().resolve()
    jobs_file = where / "jobs.json"
    if not jobs_file.is_file():
        raise review.ReviewError(f"{folder}: no jobs.json here; report on the folder `media shorts run` made")
    try:
        state = json.loads(jobs_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise review.ReviewError(f"{jobs_file}: {error}") from None
    return of(state.get("jobs", []), state.get("run") or {}, later=checking.kept(where, file),
              said=review.verdicts(where), top=top, folder=str(where))


def of(jobs: list[dict[str, Any]], run: dict[str, Any] | None = None, *, later: dict[str, dict[str, Any]] | None = None,
       said: list[dict[str, Any]] | None = None, top: int = review.TOP, folder: str = "") -> dict[str, Any]:
    """The numbers of a run's jobs, its findings kept afterwards (`later`) and the answers given (`said`)."""
    later = later or {}
    done = [j for j in jobs if j.get("status") == "done" and isinstance(j.get("made"), dict)]
    done.sort(key=lambda j: (-(checking.score_of(j, later) or 0), str(j.get("id"))))
    rank = {str(j["id"]): k for k, j in enumerate(done, start=1)}
    hours = float((run or {}).get("spent_s") or 0) / 3600
    not_made = Counter()
    for job in jobs:
        if job.get("status") in ("skipped", "duplicate", "failed"):
            # The reason the run kept with the job (`run.reason`), where it kept one; else what the job says.
            not_made[(job["status"], str(job.get("reason") or reason(job.get("why") or job.get("error"))))] += 1

    # What the checks found.
    kinds: Counter = Counter()
    engine: Counter = Counter()
    unmade: Counter = Counter()
    found: dict[str, set[str]] = {}
    checked = held = flagged = 0
    for job in done:
        findings, not_checked = checking.findings_of(job, later)
        mine = {str(f.get("check")) for f in findings or [] if isinstance(f, dict)}
        for name in job["made"].get("checks") or []:
            name = re.sub(r" x\d+$", "", str(name))
            if name not in checking.COSTS:
                engine[name] += 1
        if findings is None:
            continue
        checked += 1
        found[str(job["id"])] = mine
        flagged += bool(mine)
        held += checking.held(findings)
        kinds.update(mine)
        for line in not_checked:
            names, _, why = str(line).partition(":")
            for name in names.split(","):
                unmade[(name.strip(), why.strip().split(" (")[0][:80])] += 1

    scores = sorted(float(checking.score_of(j, later) or 0) for j in done)
    spread = None
    if scores:
        quarters = statistics.quantiles(scores, n=4, method="inclusive") if len(scores) > 1 else [scores[0]] * 3
        spread = {"lowest": scores[0], "quarter": quarters[0], "middle": quarters[1], "three_quarters": quarters[2],
                  "highest": scores[-1], "at_least_70": sum(1 for s in scores if s >= 70),
                  "at_least_80": sum(1 for s in scores if s >= 80),
                  "by_tens": {str(t): n for t, n in sorted(Counter(min(int(s // 10) * 10, 90) for s in scores).items())}}

    # What a person said, and how the checks sit with it.
    one, _ = review.last_said(said or [])
    rows = [{**v, "rank": rank.get(ident, v.get("rank"))} for ident, v in one.items()]
    told = Counter(r.get("verdict") for r in rows)
    in_top = [r for r in rows if r.get("rank") and r["rank"] <= top]
    judged_checked = [r for r in rows if str(r.get("cut")) in found]
    agreement = []
    for kind in checking.COSTS:
        with_it = [r for r in judged_checked if kind in found[str(r["cut"])]]
        without = [r for r in judged_checked if kind not in found[str(r["cut"])]]
        if not with_it:
            continue
        agreement.append({"check": kind, "flagged": len(with_it),
                          "kept": sum(1 for r in with_it if r.get("verdict") == "keep"),
                          "not_kept": sum(1 for r in with_it if r.get("verdict") != "keep"),
                          "not_kept_rate": _rate(sum(1 for r in with_it if r.get("verdict") != "keep"), len(with_it)),
                          "not_kept_rate_without": _rate(sum(1 for r in without if r.get("verdict") != "keep"),
                                                         len(without))})
    with_any = [r for r in judged_checked if found[str(r["cut"])]]
    clean = [r for r in judged_checked if not found[str(r["cut"])]]
    misses = []
    for chip, answers in REASONS.items():
        given = [r for r in judged_checked if str(r.get("reason") or "").strip().lower() == chip]
        if given:
            caught = sum(1 for r in given if found[str(r["cut"])] & set(answers))
            misses.append({"reason": chip, "given": len(given), "flagged": caught, "missed": len(given) - caught})
    return {
        "folder": folder, "jobs": len(jobs), "made": len(done), "hours": round(hours, 2),
        "an_hour": round(len(done) / hours, 1) if hours > 0.01 else None,
        "by_kind": dict(Counter(str(j.get("kind") or "") for j in done).most_common()),
        "not_made": [{"status": status, "why": why, "jobs": n} for (status, why), n in not_made.most_common()],
        "checks": {"checked": checked, "flagged": flagged, "held": held,
                   "by_kind": {kind: kinds[kind] for kind in checking.COSTS if kinds[kind]},
                   "engine": dict(engine.most_common()),
                   "not_checked": [{"check": name, "why": why, "cuts": n} for (name, why), n in unmade.most_common()]},
        "scores": spread,
        "verdicts": {"judged": len(rows), "keep": told["keep"], "maybe": told["maybe"], "kill": told["kill"],
                     "keep_rate": _rate(told["keep"], len(rows)), "kill_rate": _rate(told["kill"], len(rows)),
                     "top": {"of": top, "judged": len(in_top),
                             "keep_rate": _rate(sum(1 for r in in_top if r.get("verdict") == "keep"), len(in_top))}},
        "agreement": {"judged_and_checked": len(judged_checked),
                      "flagged": {"judged": len(with_any),
                                  "keep_rate": _rate(sum(1 for r in with_any if r.get("verdict") == "keep"), len(with_any))},
                      "clean": {"judged": len(clean),
                                "keep_rate": _rate(sum(1 for r in clean if r.get("verdict") == "keep"), len(clean))},
                      "checks": agreement, "reasons": misses},
    }


def _share(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def lines(told: dict[str, Any], *, most: int = 6) -> list[str]:
    """The numbers as a few lines for a person."""
    kinds = ", ".join(f"{n} {kind}" for kind, n in told["by_kind"].items())
    out = [f"{told['made']} cuts made" + (f" ({kinds})" if kinds else "")
           + (f" in {told['hours']:g} h, {told['an_hour']:g} an hour" if told.get("an_hour") else "")
           + f", of {told['jobs']} drawn"]
    if told["not_made"]:
        total = sum(r["jobs"] for r in told["not_made"])
        shown = told["not_made"][:most]
        rest = total - sum(r["jobs"] for r in shown)
        out.append(f"{total} not made: " + "; ".join(f"{r['jobs']} {r['status']}, {r['why']}" for r in shown)
                   + (f"; {rest} for other reasons" if rest else ""))
    checks = told["checks"]
    if checks["checked"]:
        out.append(f"checks: {checks['flagged']} of {checks['checked']} cuts checked have a finding"
                   + (f" ({', '.join(f'{n} {kind}' for kind, n in checks['by_kind'].items())})" if checks["by_kind"] else "")
                   + (f"; {checks['held']} held back" if checks["held"] else ""))
    elif told["made"]:
        out.append("checks: no cut checked yet (`media shorts check` on the run's folder)")
    if checks["engine"]:
        out.append("warned of when made: " + ", ".join(f"{n} {name}" for name, n in checks["engine"].items()))
    for row in checks["not_checked"][:3]:
        out.append(f"not checked, {row['check']}: {row['cuts']} cuts, {row['why']}")
    spread = told["scores"]
    if spread:
        out.append(f"scores: {spread['lowest']:g} to {spread['highest']:g}, half between {spread['quarter']:g} and "
                   f"{spread['three_quarters']:g}, middle {spread['middle']:g}; {spread['at_least_70']} at 70 or more, "
                   f"{spread['at_least_80']} at 80 or more")
    said = told["verdicts"]
    if said["judged"]:
        out.append(f"judged: {said['judged']} cuts, {_share(said['keep_rate'])} kept, {_share(said['kill_rate'])} "
                   f"killed; of the top {said['top']['of']} by score, {_share(said['top']['keep_rate'])} kept of "
                   f"{said['top']['judged']} judged")
        agreed = told["agreement"]
        if agreed["judged_and_checked"]:
            out.append(f"checks and answers: {_share(agreed['flagged']['keep_rate'])} kept of the "
                       f"{agreed['flagged']['judged']} judged with a finding, {_share(agreed['clean']['keep_rate'])} of "
                       f"the {agreed['clean']['judged']} without")
            for row in agreed["checks"]:
                out.append(f"  {row['check']}: {row['not_kept']} of {row['flagged']} flagged were not kept "
                           f"({_share(row['not_kept_rate'])}; {_share(row['not_kept_rate_without'])} of those without it)")
            for row in agreed["reasons"]:
                out.append(f"  \"{row['reason']}\" said of {row['given']}: the checks had flagged {row['flagged']}, "
                           f"missed {row['missed']}")
    elif told["made"]:
        out.append("judged: none yet (`media shorts review` on the run's folder)")
    return out


def section(jobs: list[dict[str, Any]], run: dict[str, Any] | None = None, folder: str | Path | None = None
            ) -> tuple[list[str], str]:
    """The numbers as a part of a run's page: lines of Markdown, and HTML. Nothing when they cannot be worked out."""
    try:
        later = checking.kept(folder) if folder else {}
        said = review.verdicts(folder) if folder else []
        told = lines(of(jobs, run, later=later, said=said))
    except Exception:  # noqa: BLE001 - the page is written all the same
        return [], ""
    if not told:
        return [], ""
    return (["## Numbers", "", *[f"- {line.strip()}" for line in told], ""],
            "<h2>Numbers</h2><ul>" + "".join(f"<li class=meta>{html.escape(line.strip())}</li>" for line in told) + "</ul>")
