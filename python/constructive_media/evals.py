"""Evals: how a step that makes something is checked, how good is good enough, and how many tries it gets.

Every slot that makes something can have evals. An eval looks at one piece of
work and says whether it passed, with a score from 0 to 1 and, when it did not
pass, why. It also carries two numbers:

- `bar`: the share of pieces that must pass before the slot is called good,
  when `media eval` runs it on made-up material.
- `tries`: how many times one piece is made before it is given up on and
  marked for a person to look at. Nothing loops forever.

The engine brings its own evals. A plugin adds more on top of them, never in
place of them, by declaring an entry point in the `constructive_media.evals`
group that resolves to an `Eval`, a list of them, or a function returning
either:

    [project.entry-points."constructive_media.evals"]
    my_eval = "my_plugin:evals"

Each eval's `judge` is given a case, a dict. For speech and transcription
the case holds `meant` (the words given), `heard` (the words a transcriber
heard), `reference` (the words of the voice's own recording, or "") and
`audio` (the take, when there is one). For detection it holds `things` (what
a person marked in a picture), `found` (what the detector gave) and `picture`.

`media eval SLOT` makes material whose words are known, runs every eval of
the slot on it, and writes the scores down with the adapter's and model's
names, so two adapters can be compared on the same lines. Material made by a
voice tests the plumbing more than it measures real accuracy: a transcriber
hears a synthetic voice more easily than a room of people.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

from .adapters import BUILTIN, SLOTS, AdapterError
from .audio import check

ENTRY_POINT_GROUP = "constructive_media.evals"

#: How many times a line of speech is said before it is marked for a person to hear.
SPEECH_TRIES = 5
#: The most wrong words a transcription of a known line may have and still pass.
MOST_WRONG_WORDS = 0.15
#: The most words a page whose words are known may be read wrong and still pass.
MOST_MISREAD_WORDS = 0.05
#: The least a detector's boxes must agree with what is in a picture for the picture to pass.
LEAST_AGREEMENT = 0.6
#: How sure a detector must be of a box for it to count, as in `media detect`.
DETECTION_CONFIDENCE = 0.35


class EvalError(LookupError):
    """There is no eval for what was asked."""


@dataclass(frozen=True)
class Score:
    """What one eval made of one piece of work."""

    ok: bool
    value: float
    reason: str = ""


@dataclass(frozen=True)
class Eval:
    """One way of checking a slot's work."""

    slot: str
    name: str
    judge: Callable[[Mapping[str, Any]], Score]
    bar: float = 0.8
    tries: int = 1
    summary: str = ""
    origin: str = BUILTIN

    def __post_init__(self) -> None:
        if not 0 < self.bar <= 1:
            raise ValueError(f"eval {self.slot}/{self.name}: the bar is a share above 0 and at most 1, not {self.bar}")
        if self.tries < 1:
            raise ValueError(f"eval {self.slot}/{self.name}: tries must be at least 1, not {self.tries}")

    def scored(self, case: Mapping[str, Any]) -> Score:
        """The judge's score, or a failure saying what broke: an eval that breaks never stops a script."""
        try:
            return self.judge(case)
        except Exception as error:  # noqa: BLE001 - a plugin's eval may fail any way it likes
            return Score(False, 0.0, " ".join(str(error).split())[:200] or type(error).__name__)


def _said(case: Mapping[str, Any]) -> Score:
    verdict = check.check(case["meant"], case["heard"], reference=case.get("reference") or "")
    return Score(verdict.ok, round(1 - verdict.word_error, 4), "" if verdict.ok else verdict.reason)


def _words(case: Mapping[str, Any]) -> Score:
    error = check.word_error(case["meant"], case["heard"])
    ok = error <= MOST_WRONG_WORDS
    return Score(ok, round(1 - error, 4), "" if ok else f"{error:.0%} of the words heard wrong")


def _read(case: Mapping[str, Any]) -> Score:
    from .reading.check import misread

    error = misread(case["meant"], case["heard"])
    ok = error <= MOST_MISREAD_WORDS
    return Score(ok, round(1 - error, 4), "" if ok else f"{error:.0%} of the words read wrong")


def _things(case: Mapping[str, Any]) -> Score:
    from .detection.check import agree

    told = agree(case["things"], case["found"])
    ok = told.value >= LEAST_AGREEMENT
    return Score(ok, round(told.value, 4), "" if ok else
                 f"{len(told.found)} of {len(case['things'])} found, {len(told.made_up)} made up")


def builtins() -> Iterator[Eval]:
    yield Eval("speech", "said", _said, bar=0.8, tries=SPEECH_TRIES,
               summary="listened back to: not garbled, and not begun with the end of the voice's recording")
    yield Eval("transcription", "words", _words, bar=0.8, tries=1,
               summary=f"a line whose words are known, heard with at most {MOST_WRONG_WORDS:.0%} of them wrong")
    yield Eval("reading", "words", _read, bar=0.8, tries=1,
               summary=f"a page whose words are known, read with at most {MOST_MISREAD_WORDS:.0%} of them wrong")
    yield Eval("detection", "things", _things, bar=0.8, tries=1,
               summary=f"a picture whose things are known: what is found agrees with what is there at "
                       f"{LEAST_AGREEMENT} or more, counting what is missed and what is made up")


class Evals:
    """The evals one engine has: its own, then each plugin's."""

    def __init__(self) -> None:
        self._evals: dict[str, list[Eval]] = {}
        for one in builtins():
            self.add(one)

    def add(self, one: Eval) -> Eval:
        if one.slot not in SLOTS:
            raise AdapterError(f"unknown slot {one.slot!r}; slots are: {', '.join(SLOTS)}")
        self._evals.setdefault(one.slot, []).append(one)
        return one

    def of(self, slot: str) -> list[Eval]:
        return list(self._evals.get(slot, ()))

    def slots(self) -> list[str]:
        return sorted(slot for slot, evaluations in self._evals.items() if evaluations)

    def discover(self, entry_points: Iterable[Any] | None = None) -> list[Eval]:
        """Add the evals plugins declare. A plugin that cannot be loaded is passed over with a warning."""
        found = metadata.entry_points(group=ENTRY_POINT_GROUP) if entry_points is None else entry_points
        added = []
        for entry_point in found:
            origin = getattr(getattr(entry_point, "dist", None), "name", None) or entry_point.name
            try:
                loaded = entry_point.load()
                for one in _evals_from(loaded):
                    added.append(self.add(replace(one, origin=origin)))
            except Exception as error:  # noqa: BLE001 - one broken plugin never stops the engine
                warnings.warn(f"eval plugin {entry_point.name!r} was passed over: {error}", RuntimeWarning,
                              stacklevel=2)
        return added


def _evals_from(loaded: Any) -> list[Eval]:
    if callable(loaded) and not isinstance(loaded, Eval):
        loaded = loaded()
    found = [loaded] if isinstance(loaded, Eval) else list(loaded) if isinstance(loaded, (list, tuple)) else None
    if found is None or not all(isinstance(one, Eval) for one in found):
        raise TypeError(f"{loaded!r} is not an eval or a list of them")
    return found


_registered: Evals | None = None


def registered() -> Evals:
    """This engine's evals, the plugins' found once."""
    global _registered
    if _registered is None:
        _registered = Evals()
        _registered.discover()
    return _registered


def speech(meant: str, heard: str, *, reference: str = "", audio: Path | None = None,
           kept: Evals | None = None) -> check.Verdict:
    """Judge a take of a line: the engine's check, then every plugin's speech eval on a take that passed it.

    A take that fails a plugin's eval is said again as any failed take is,
    with the eval's name and reason as the reason.
    """
    verdict = check.check(meant, heard, reference=reference)
    if not verdict.ok:
        return verdict
    case = {"meant": meant, "heard": heard, "reference": reference, "audio": audio}
    for one in (kept or registered()).of("speech"):
        if one.origin == BUILTIN:
            continue
        score = one.scored(case)
        if not score.ok:
            return replace(verdict, ok=False, reason=f"{one.name}: {score.reason or 'failed'}")
    return verdict


def run(
    slot: str, *, persona: str, folder: str | Path, emotion: str | None = None, adapter: str | None = None,
    lines: Sequence[str] | None = None, seed: int | None = None, voices: Any = None,
    synthesizer: Callable[[str | None], Any] | None = None, transcriber: Any = None, settings: Any = None,
    record: str | Path | None = None, kept: Evals | None = None, tell: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run every eval of `slot` on made-up lines said in a persona's voice, and write the scores down.

    Each line is said once and heard once, with no second try: a second try
    is what hides an adapter that only works half the time. `adapter` picks
    which adapter of the slot is measured. The run is added as one JSON line
    to `record`, beside the runs before it. The takes are left in `folder`.
    """
    from .audio.voice import LINES, SEED
    from .speech import StoredVoices
    from .speech import synthesizer as speech_adapter
    from .transcription import transcriber as transcription_adapter

    kept = kept or registered()
    evaluations = kept.of(slot)
    if not evaluations:
        raise EvalError(f"no eval for {slot!r}; there are evals for: {', '.join(kept.slots())}")
    lines = [one.strip() for one in (LINES if lines is None else lines) if one.strip()]
    if not lines:
        raise EvalError("an eval needs lines to say")
    voice = (voices if voices is not None else StoredVoices()).find(persona, emotion)
    engine = adapter if slot == "speech" and adapter else voice.engine
    speaks = synthesizer(engine) if synthesizer else speech_adapter(engine, settings=settings)
    listens = transcriber if transcriber is not None else transcription_adapter(
        adapter if slot == "transcription" else None, settings=settings)
    measured = speaks if slot == "speech" else listens
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    first = SEED if seed is None else seed

    cases = []
    for number, words in enumerate(lines, start=1):
        path, heard, error = folder / f"line_{number:02d}.wav", "", None
        try:
            speaks.say(words, path, voice=voice, seed=first + number * 7)
            heard = " ".join(segment.text.strip() for segment in listens.transcribe(path))
        except Exception as failed:  # noqa: BLE001 - one line that breaks is a line that failed
            error = " ".join(str(failed).split())[:200] or type(failed).__name__
        cases.append(({"meant": words, "heard": heard, "reference": voice.reference_text or "",
                       "audio": path if path.is_file() else None}, error))

    results = []
    for one in evaluations:
        scored = [Score(False, 0.0, f"error: {error}") if error else one.scored(case) for case, error in cases]
        good = sum(score.ok for score in scored)
        results.append({"eval": one.name, "origin": one.origin, "bar": one.bar, "good": good, "of": len(scored),
                        "passed": good >= one.bar * len(scored), "scores": scored})
        if tell:
            tell(f"{slot} ({measured.name}, {measured.model}): {one.name}: {good} of {len(scored)} lines passed, "
                 f"bar {one.bar:.0%}: " + ("passed" if results[-1]["passed"] else "failed"))

    first_eval = results[0]
    said = []
    for number, ((case, error), score) in enumerate(zip(cases, first_eval["scores"]), start=1):
        said.append({"line": number, "text": case["meant"], "heard": case["heard"],
                     "file": str(case["audio"]) if case["audio"] else None, "ok": score.ok,
                     "value": score.value, "reason": score.reason,
                     "word_error": round(check.word_error(case["meant"], case["heard"]), 4) if not error else 1.0})
    told = {
        "slot": slot, "eval": first_eval["eval"], "adapter": measured.name, "model": measured.model,
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "persona": voice.persona,
        "folder": str(folder), "good": first_eval["good"], "of": first_eval["of"],
        "word_error": round(sum(one["word_error"] for one in said) / len(said), 4),
        "passed": all(one["passed"] for one in results),
        "evals": [{key: value for key, value in one.items() if key != "scores"} for one in results],
        "lines": said,
    }
    if record is None:
        from .settings import Settings

        record = (settings or Settings.from_env()).home / "evals.jsonl"
    record = Path(record)
    record.parent.mkdir(parents=True, exist_ok=True)
    with record.open("a", encoding="utf-8") as file:
        file.write(json.dumps(told, ensure_ascii=False) + "\n")
    told["record"] = str(record)
    return told


#: The made-up pages a reader is checked on when it is given none of its own: what documents hold that readers get
#: wrong (sums of money, dates, section numbers, a table, small print), with nothing in them that is anyone's.
PAGES: tuple[str, ...] = (
    "SECTION 4.2 Assessments\n"
    "Each member shall pay a monthly fee of $412.50 on the first day of each month.\n"
    "A late charge of $25.00 applies to any payment received after the 15th day.\n"
    "Notice shall be given at least ten days before any change takes effect.",
    "TABLE OF SHARES\n"
    "Room  Area  Share\n"
    "A   250   25.00\n"
    "B   300   30.00\n"
    "C   2,450   45.00\n"
    "TOTAL   3,000   100.00",
    "Minutes of the meeting held on March 3, 2025\n"
    "Present: the chair, the treasurer and four members.\n"
    "The budget of $18,240 for the year was approved by a vote of 5 to 1.\n"
    "The next meeting will be on June 9, 2025 at 7:30 p.m.",
)


def draw_page(text: str, target: Path, *, size: int = 26) -> Path:
    """A page with `text` typed on it, black on white, as a scan of a typed page looks."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=size)
    rows = text.splitlines()
    page = Image.new("RGB", (1400, 160 + 2 * size * len(rows)), "white")
    draw = ImageDraw.Draw(page)
    for k, row in enumerate(rows):
        draw.text((90, 80 + 2 * size * k), row, fill="black", font=font)
    target.parent.mkdir(parents=True, exist_ok=True)
    page.save(target)
    return target


def run_pages(slot: str, *, folder: str | Path, pages: str | Path | None = None, adapter: str | None = None,
              reader: Any = None, settings: Any = None, record: str | Path | None = None,
              kept: Evals | None = None, tell: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Run every eval of the `reading` slot on pages whose words are known, and write the scores down.

    The pages are those in `pages`, a folder of pictures each with a `.txt` of the same name beside it that a
    person has checked; or, with none, made-up pages drawn into `folder`. Each page is read once. `adapter` is the
    reader, as a spec (`onnx`, `http:MODEL@URL`)."""
    from .reading import reader as reader_for

    kept = kept or registered()
    evaluations = kept.of(slot)
    if not evaluations:
        raise EvalError(f"no eval for {slot!r}; there are evals for: {', '.join(kept.slots())}")
    folder = Path(folder)
    if pages is not None:
        found = sorted(p for p in Path(pages).expanduser().iterdir()
                       if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff") and p.with_suffix(".txt").is_file())
        if not found:
            raise EvalError(f"{pages}: no picture there has a .txt of its words beside it")
        known = [(p, p.with_suffix(".txt").read_text(encoding="utf-8")) for p in found]
    else:
        known = [(draw_page(text, folder / f"page_{n:02d}.png"), text) for n, text in enumerate(PAGES, start=1)]
    measured = reader if reader is not None else reader_for(adapter, settings=settings)
    cases = []
    for path, text in known:
        read, error = "", None
        try:
            read = measured.read(path).text
        except Exception as failed:  # noqa: BLE001 - a page that breaks is a page that failed
            error = " ".join(str(failed).split())[:200] or type(failed).__name__
        cases.append(({"meant": text, "heard": read, "picture": path}, error))
    results = []
    for one in evaluations:
        scored = [Score(False, 0.0, f"error: {error}") if error else one.scored(case) for case, error in cases]
        good = sum(score.ok for score in scored)
        results.append({"eval": one.name, "origin": one.origin, "bar": one.bar, "good": good, "of": len(scored),
                        "passed": good >= one.bar * len(scored), "scores": scored})
        if tell:
            tell(f"{slot} ({measured.name}, {measured.model}): {one.name}: {good} of {len(scored)} pages passed, "
                 f"bar {one.bar:.0%}: " + ("passed" if results[-1]["passed"] else "failed"))
    from .reading.check import misread

    first = results[0]
    said = [{"page": n, "file": str(case["picture"]), "text": case["meant"], "read": case["heard"], "ok": score.ok,
             "value": score.value, "reason": score.reason,
             "word_error": round(misread(case["meant"], case["heard"]), 4) if not error else 1.0}
            for n, ((case, error), score) in enumerate(zip(cases, first["scores"]), start=1)]
    told = {
        "slot": slot, "eval": first["eval"], "adapter": measured.name, "model": measured.model,
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "folder": str(folder),
        "pages": str(pages) if pages is not None else "made up", "good": first["good"], "of": first["of"],
        "word_error": round(sum(one["word_error"] for one in said) / len(said), 4),
        "passed": all(one["passed"] for one in results),
        "evals": [{key: value for key, value in one.items() if key != "scores"} for one in results],
        "lines": said,
    }
    if record is None:
        from .settings import Settings

        record = (settings or Settings.from_env()).home / "evals.jsonl"
    record = Path(record)
    record.parent.mkdir(parents=True, exist_ok=True)
    with record.open("a", encoding="utf-8") as file:
        file.write(json.dumps(told, ensure_ascii=False) + "\n")
    told["record"] = str(record)
    return told


def run_pictures(slot: str, *, pictures: str | Path, adapter: str | None = None, detector: Any = None,
                 find: Sequence[str] | None = None, confidence: float = DETECTION_CONFIDENCE, settings: Any = None, record: str | Path | None = None,
                 kept: Evals | None = None, tell: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Run every eval of the `detection` slot on pictures whose things are known, and write the scores down.

    `pictures` is a folder of pictures, each with a `.txt` of the same name beside it that says what is in it
    (`detection/check.py` has the layout). Each picture is looked at once, and a box counts when the detector is
    at least `confidence` sure of it. Beside each eval's count of pictures, the run says, over every picture and
    for each name, how many of the things there were found and how many boxes were made up: the numbers two
    detectors are compared by. No picture is made up for this: a drawing of a thing is not the thing.

    A detector that finds things by name is told to look for `find`, or with none for every name marked in the
    pictures, so the same folder checks it as checks any other. With `find` and no detector named, the detector
    is one that takes names.
    """
    import time

    from .detection import check as boxes
    from .detection import Finder, finder
    from .detection import detector as detector_for

    kept = kept or registered()
    evaluations = kept.of(slot)
    if not evaluations:
        raise EvalError(f"no eval for {slot!r}; there are evals for: {', '.join(kept.slots())}")
    try:
        found = boxes.pictures(pictures)
        if not found:
            raise EvalError(f"{pictures}: no picture there has a .txt of what is in it beside it")
        known = [(picture, boxes.known(labels)) for picture, labels in found]
    except boxes.LabelError as error:
        raise EvalError(str(error)) from error
    if detector is None and find and adapter is None:
        measured = finder(find, settings=settings)
    else:
        measured = detector if detector is not None else detector_for(adapter, settings=settings)
        if isinstance(measured, Finder):
            marked = dict.fromkeys(thing.label for _, things in known for thing in things)
            measured = measured.looking_for(list(find or marked))
        elif find:
            raise EvalError(f"the detection adapter {measured.name!r} finds the classes it was trained on, not "
                            "things by name: leave out what to find, or check `words`")
    cases, seconds = [], 0.0
    for picture, things in known:
        seen, error = [], None
        began = time.perf_counter()
        try:
            (seen,) = measured.detect([picture], confidence)
        except Exception as failed:  # noqa: BLE001 - a picture that breaks is a picture that failed
            error = " ".join(str(failed).split())[:200] or type(failed).__name__
        seconds += time.perf_counter() - began
        cases.append(({"things": things, "found": seen, "picture": picture}, error))
    results = []
    for one in evaluations:
        scored = [Score(False, 0.0, f"error: {error}") if error else one.scored(case) for case, error in cases]
        good = sum(score.ok for score in scored)
        results.append({"eval": one.name, "origin": one.origin, "bar": one.bar, "good": good, "of": len(scored),
                        "passed": good >= one.bar * len(scored), "scores": scored})
        if tell:
            tell(f"{slot} ({measured.name}, {measured.model}): {one.name}: {good} of {len(scored)} pictures passed, "
                 f"bar {one.bar:.0%}: " + ("passed" if results[-1]["passed"] else "failed"))

    names: dict[str, dict[str, int]] = {}
    said = []
    for number, ((case, error), score) in enumerate(zip(cases, results[0]["scores"]), start=1):
        told = boxes.agree(case["things"], case["found"])
        for thing in case["things"]:
            names.setdefault(thing.label, {"there": 0, "found": 0, "made_up": 0})["there"] += 1
        for thing, _ in told.found:
            names[thing.label]["found"] += 1
        for box in told.made_up:
            names.setdefault(boxes.common(box.label), {"there": 0, "found": 0, "made_up": 0})["made_up"] += 1
        said.append({"picture": number, "file": str(case["picture"]), "ok": score.ok, "value": score.value,
                     "reason": score.reason, "there": len(case["things"]), "found": len(told.found),
                     "made_up": len(told.made_up)})
    there = sum(one["there"] for one in names.values())
    got = sum(one["found"] for one in names.values())
    made_up = sum(one["made_up"] for one in names.values())
    told_all = {
        "slot": slot, "eval": results[0]["eval"], "adapter": measured.name, "model": measured.model,
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pictures": str(pictures),
        "confidence": confidence, "looked_for": list(getattr(measured, "things", ()) or ()) or None,
        "good": results[0]["good"], "of": results[0]["of"],
        "there": there, "found": got, "made_up": made_up,
        "found_share": round(got / there, 4) if there else 1.0,
        "made_up_share": round(made_up / (got + made_up), 4) if got + made_up else 0.0,
        "seconds_a_picture": round(seconds / len(cases), 4),
        "names": dict(sorted(names.items(), key=lambda item: (-item[1]["there"], item[0]))),
        "passed": all(one["passed"] for one in results),
        "evals": [{key: value for key, value in one.items() if key != "scores"} for one in results],
        "lines": said,
    }
    if record is None:
        from .settings import Settings

        record = (settings or Settings.from_env()).home / "evals.jsonl"
    record = Path(record)
    record.parent.mkdir(parents=True, exist_ok=True)
    with record.open("a", encoding="utf-8") as file:
        file.write(json.dumps(told_all, ensure_ascii=False) + "\n")
    told_all["record"] = str(record)
    return told_all
