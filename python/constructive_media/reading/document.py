"""A document read into Markdown, every page by several readers, and checked.

`read` takes a picture or a PDF. A page of a PDF with text of its own is taken
as it is. Every other page is read by each reader in turn, the main reader
first, then the second, then any witnesses, and each reading is kept
(`store`), so reading the document again reads only what was not read
before. Then the readings of each page are checked against each other
(`check`): the main reader's text is written out, unless it looped or lost
words and another did not, and everything the checks found is written beside
it as a report, each disagreement with a crop of the page.

With only the built-in reader there is nothing to compare against: the
document is still read, counted and checked for loops, and the report says
each page was read once.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import Reader, Reading, ReadingError, Spec, check, pages, reader, spec
from .store import store as open_store

#: Where the crops of a report go, beside it.
CROPS = "crops"


@dataclass
class PageDone:
    """One page: where its text came from and what the checks found."""

    page: pages.Page
    text: str
    by: str
    readings: dict[str, Reading] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    checked: check.Checked | None = None
    crops: list[str | None] = field(default_factory=list)
    #: Where each crop's disagreement is in it (`check.boxed`), or None where there is no crop.
    boxes: list[tuple[float, float, float, float] | None] = field(default_factory=list)
    unsure_crops: list[str] = field(default_factory=list)

    @property
    def flags(self) -> list[str]:
        """Why the page is worth a look, in a few words each."""
        out = []
        c = self.checked
        if c is None:
            return out
        for name, why in c.loops.items():
            out.append(f"{name} looped: {why}")
        for name, why in c.apart.items():
            out.append(f"{name}: {why}")
        if c.to_look_at:
            out.append(_many(len(c.to_look_at), "disagreement") + " to look at")
        for found in c.sums:
            if not found.right:
                out.append(f"{found.reader}: a total that does not add up")
        for name, why in self.failed.items():
            out.append(f"{name} failed: {why}")
        if self.by and self.readings and self.by != next(iter(self.readings)):
            out.append(f"kept {self.by}'s reading, not the main reader's")
        return out


def readers_for(chosen: Sequence[str] | None, settings: Settings) -> list[Spec]:
    """The readers to read with, the main reader first: those named, else the settings' `READERS`, else a model on
    a server when the reading slot names one, and the built-in reader."""
    named = list(chosen or ()) or list(settings.readers)
    if named:
        return [spec(name) for name in named]
    out = []
    if settings.url("reading") and settings.model("reading"):
        out.append(Spec("http"))
    out.append(Spec("onnx"))
    return out


def label(chosen: Spec, built: Reader) -> str:
    """A reader's name in a report: its adapter and model, shortened to the model's last part."""
    model = (built.model or "").rstrip("/").split("/")[-1]
    name = getattr(built, "name", "") or chosen.adapter
    return f"{name}:{model}" if model else name


def read(source: str | Path, out: str | Path | None = None, *, readers: Sequence[str] | None = None,
         chosen: str | None = None, dpi: int = pages.DPI, own_text: bool = True, redo: bool = False,
         settings: Settings | None = None, progress: Callable[[str], None] | None = None,
         built: Sequence[Reader] | None = None, kept: Any = None) -> dict[str, Any]:
    """Read `source` into `out` (Markdown), with the report beside it (`OUT.checks/`), and say what was done.
    `built` and `kept` stand in for the readers and the store, for a test."""
    settings = settings or Settings.from_env()
    source = Path(source).expanduser()
    specs = readers_for(readers, settings)
    work = settings.work_dir / "reading"
    found = list(pages.pages(source, work / "pages", chosen=chosen, dpi=dpi, own_text=own_text))
    to_read = [p for p in found if p.picture is not None]
    the_readers: list[tuple[str, Reader]] = []
    notes: list[str] = []
    if to_read:
        for k, one in enumerate(specs):
            try:
                made = built[k] if built is not None else reader(one, settings=settings)
            except Exception as error:  # noqa: BLE001 - a reader that cannot be built is left out, and said
                notes.append(f"{one} was left out: {error}")
                continue
            name = label(one, made)
            while name in dict(the_readers):
                name += "'"
            the_readers.append((name, made))
        if not the_readers:
            raise ReadingError("no reader could be built: " + "; ".join(notes))
    kept = kept if kept is not None else open_store(work, database=True)
    done: list[PageDone] = []
    for page in found:
        if page.text is not None:
            done.append(PageDone(page, page.text, "the PDF's own text"))
            continue
        readings: dict[str, Reading] = {}
        failed: dict[str, str] = {}
        for name, made in the_readers:
            recipe = getattr(made, "recipe", "") or ""
            got = None if redo else kept.get(page.key, made.name, made.model, recipe)
            if got is None:
                try:
                    got = made.read(page.picture)          # type: ignore[arg-type]
                except Exception as error:  # noqa: BLE001 - one reader failing never fails the run
                    failed[name] = str(error)[:200]
                    if progress:
                        progress(f"page {page.number}: {name} failed: {error}")
                    continue
                kept.put(page.key, got, recipe)
                if progress:
                    progress(f"page {page.number} ({to_read.index(page) + 1} of {len(to_read)}): {name} "
                             f"{got.seconds:.1f} s, "
                             f"{len(got.words)} words" + (", cut off" if got.cut_off else ""))
            readings[name] = got
        if not readings:
            done.append(PageDone(page, "", "", failed=failed))
            continue
        order = [name for name, _ in the_readers if name in readings]
        checked = check.check(readings, order)
        by = check.chosen(checked, order)
        text = readings[by].text
        if by == order[0]:
            text = _settled(text, checked, kept.choices(page.key), notes, page.number)
        done.append(PageDone(page, text, by, readings, failed, checked))
    told = {"source": str(source), "pages": len(found), "readers": [name for name, _ in the_readers],
            "own_text": sum(1 for d in done if d.page.text is not None), "kept_in": kept.where, "notes": notes}
    told.update(_summary(done))
    if out is not None:
        out = Path(out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown(done), encoding="utf-8")
        report = _report_folder(out)
        try:
            _crops(done, report)
        except ModuleNotFoundError as error:
            told["notes"].append(f"no crops of the pages: {error.name} is not installed")
        (report / "report.md").write_text(report_markdown(done, told, out), encoding="utf-8")
        (report / "report.json").write_text(json.dumps(report_json(done, told), indent=1, ensure_ascii=False),
                                            encoding="utf-8")
        told.update(output=str(out), report=str(report / "report.md"))
    told["done"] = done
    return told


def _settled(text: str, checked: check.Checked, chosen: Sequence[dict[str, Any]], notes: list[str],
             number: int) -> str:
    """The main reader's text of a page with what people settled put in, each disagreement marked with who."""
    for difference in checked.differences:
        told = difference.told
        found = next((c for c in chosen if all(c[k] == told[k] for k in told)), None)
        if found is None:
            continue
        difference.chosen, difference.chosen_by = found["chosen"], found["by"]
        if found["chosen"] == difference.main:
            continue
        put = check.settle(text, difference, found["chosen"])
        if put is None:
            notes.append(f"page {number}: \"{found['chosen']}\", as {found['by']} settled it, could not be placed "
                         "in the text: put it in by hand")
            continue
        text = put
    return text


def _report_folder(out: Path) -> Path:
    folder = out.with_name(out.stem + ".checks")
    if (folder / CROPS).is_dir():
        for old in (folder / CROPS).glob("*.png"):
            old.unlink()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _summary(done: Sequence[PageDone]) -> dict[str, Any]:
    checked = [d.checked for d in done if d.checked is not None]
    return {
        "read": sum(1 for d in done if d.readings),
        "read_once": sum(1 for d in done if len(d.readings) == 1),
        "differences": sum(len(c.differences) for c in checked),
        "to_look_at": sum(len(c.to_look_at) for c in checked),
        "chosen": sum(1 for c in checked for d in c.differences if d.chosen is not None),
        "loops": sum(len(c.loops) for c in checked),
        "apart": sum(len(c.apart) for c in checked),
        "sums": sum(len(c.sums) for c in checked),
        "sums_wrong": sum(1 for c in checked for s in c.sums if not s.right),
        "unsure": sum(len(c.unsure) for c in checked),
        "flagged": [d.page.number for d in done if d.flags],
        "unread": [d.page.number for d in done if not d.readings and d.page.text is None],
    }


def markdown(done: Sequence[PageDone]) -> str:
    """The document: each page's text, with a comment saying where each page begins."""
    parts = []
    for d in done:
        parts.append(f"<!-- page {d.page.number} -->\n\n{d.text.strip()}\n" if d.text.strip()
                     else f"<!-- page {d.page.number}: nothing read -->\n")
    return "\n".join(parts)


def _crops(done: Sequence[PageDone], report: Path) -> None:
    for d in done:
        if d.checked is None or d.page.picture is None:
            continue
        lines = next((r.lines for r in d.readings.values() if any(line.box for line in r.lines)), ())
        d.crops, d.boxes = [], []
        tall = 0
        for k, difference in enumerate(d.checked.to_look_at, start=1):
            where = check.place(difference, lines)
            if where is None or where.box is None:
                d.crops.append(None)
                d.boxes.append(None)
                continue
            if not tall:
                from PIL import Image

                with Image.open(d.page.picture) as opened:
                    tall = opened.size[1]
            d.boxes.append(check.boxed(where.box, tall))
            target = report / CROPS / f"p{d.page.number:03d}-{k:02d}.png"
            check.crop(d.page.picture, where.box, target,
                       f"page {d.page.number}, #{k}: main [{difference.main[:50]}]  second [{difference.second[:50]}]")
            d.crops.append(f"{CROPS}/{target.name}")
        d.unsure_crops = []
        for k, line in enumerate(d.checked.unsure, start=1):
            if line.box is None:
                continue
            target = report / CROPS / f"p{d.page.number:03d}-unsure-{k:02d}.png"
            check.crop(d.page.picture, line.box, target,
                       f"page {d.page.number}: read as [{line.text[:60]}] at {line.confidence:.2f}")
            d.unsure_crops.append(f"{CROPS}/{target.name}")


def report_markdown(done: Sequence[PageDone], told: dict[str, Any], out: Path) -> str:
    """The report a person reads: what was read with what, the pages to look at and why, and every disagreement
    with its crop."""
    lines = [f"# Checks of {out.name}", "",
             f"Read from `{Path(told['source']).name}` on {date.today().isoformat()}: {told['pages']} pages, "
             f"{told['own_text']} taken from the PDF's own text, {told['read']} read.", ""]
    if told["readers"]:
        roles = ["main", "second"] + ["witness"] * max(0, len(told["readers"]) - 2)
        lines += ["Readers: " + ", ".join(f"{name} ({role})" for name, role in zip(told["readers"], roles)) + ".", ""]
    if told["read"] and len(told["readers"]) < 2:
        lines += ["**Each page was read by one reader only, so nothing was compared.** Its words were counted and "
                  "looked at for loops; set a second reader (`--reader`) to have every word checked.", ""]
    for note in told["notes"]:
        lines += [f"- {note}"]
    lines += [f"- {_many(told['differences'], 'disagreement')} between the main and the second reader, "
              f"{told['to_look_at']} of them to look at (the rest the witnesses settled).",
              f"- {_many(told['loops'], 'loop')}, {_many(told['apart'], 'reading')} far from the others' count of words.",
              f"- {_many(told['sums'], 'total')} added up, {told['sums_wrong']} of them wrong.",
              f"- {_many(told['unsure'], 'line')} read unsurely (handwriting, stamps, smudges: read them by eye).",
              f"- Readings kept in {told['kept_in']}.", ""]
    flagged = [d for d in done if d.flags]
    if flagged:
        lines += ["## Pages to look at", "", "| Page | Why |", "| --- | --- |"]
        lines += [f"| {d.page.number} | {'; '.join(d.flags)} |" for d in flagged]
        lines += [""]
    for d in done:
        c = d.checked
        if c is None or not (c.differences or c.sums or c.unsure):
            continue
        lines += [f"## Page {d.page.number}", "",
                  "Words: " + ", ".join(f"{name} {count}" for name, count in c.counts.items()) + ".", ""]
        for k, difference in enumerate(c.to_look_at, start=1):
            crop = d.crops[k - 1] if k - 1 < len(d.crops) else None
            lines += [f"{k}. … {difference.before} **[{difference.main or '—'}]** {difference.after} …  ",
                      f"   main `{difference.main or '(nothing)'}`, second `{difference.second or '(nothing)'}`: "
                      f"{difference.why}"
                      + (f" (with the main: {', '.join(difference.for_main)})" if difference.for_main else "")
                      + (f" (with the second: {', '.join(difference.for_second)})" if difference.for_second else "")]
            if crop:
                lines += ["", f"   ![page {d.page.number}, #{k}]({crop})"]
            lines += [""]
        people = [d for d in c.differences if d.chosen is not None]
        if people:
            lines += ["Settled by people: " + "; ".join(
                f"`{d.chosen or '(nothing)'}` where the main read `{d.main or '(nothing)'}` and the second "
                f"`{d.second or '(nothing)'}` ({d.chosen_by})" for d in people) + ".", ""]
        settled = [d for d in c.differences if d.settled]
        if settled:
            lines += ["Settled by the witnesses, who read what the main reader read: "
                      + "; ".join(f"`{d.main or '(nothing)'}` where the second read `{d.second or '(nothing)'}`"
                                  for d in settled[:20]) + ("; …" if len(settled) > 20 else "") + ".", ""]
        for found in c.sums:
            verdict = "adds up" if found.right else (
                "does not add up: " + ", ".join(f"says {t:g}, the {found.rows} rows above add to {a:g}"
                                                for t, a in zip(found.told, found.added) if not check._same(t, a))
                + "".join(f"; the row \"{row[:60]}\" has more numbers than the others" for row in found.odd))
            lines += [f"- {found.reader}: \"{found.row[:80]}\" {verdict}."]
        if c.sums:
            lines += [""]
        if c.unsure:
            lines += ["Read unsurely: " + "; ".join(f"\"{line.text[:60]}\" ({line.confidence:.2f})" for line in c.unsure),
                      ""]
            lines += [f"![page {d.page.number}, unsure]({crop})" for crop in d.unsure_crops[:6]]
            lines += [""]
    return "\n".join(lines).rstrip() + "\n"


def _many(count: int, thing: str) -> str:
    return f"{count} {thing}" + ("" if count == 1 else "s")


def report_json(done: Sequence[PageDone], told: dict[str, Any]) -> dict[str, Any]:
    """The report for an agent: the same, as data."""
    return {**{k: v for k, v in told.items() if k != "done"},
            "pages_done": [{"page": d.page.number, "key": d.page.key, "by": d.by, "flags": d.flags,
                            "failed": d.failed, "crops": d.crops, "boxes": d.boxes,
                            "checks": d.checked.as_dict() if d.checked else None} for d in done]}
