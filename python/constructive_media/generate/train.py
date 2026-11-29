"""The picture model taught a face, a thing or a manner, from photographs.

A model that has never seen somebody cannot draw them. Shown twenty or so
photographs of them, each with a few words about it, it can be taught: what
comes out is a small file, kept beside the model and not in it, and a picture
asked for with that file is of them.

    media train ada photos/ada --word adamrsh --about "a woman" --by "Ada Marsh"
    media generate image "adamrsh, a woman at a harbour at dawn" --like ada

[mflux](https://github.com/filipstrand/mflux) (MIT) does the teaching, with
its program `mflux-train`, on Apple silicon. It is run as a separate program
and is not part of this package. The model taught is the one that makes
pictures, `CONSTRUCTIVE_MEDIA_MODEL_IMAGE`: left out, FLUX.2 klein 4B
(Apache-2.0).

**What is taught is the base.** A model made to draw in a few steps, as that
one is, learns badly: taught as it comes, it draws a blur. So its base is
what is taught (FLUX.2 klein base 4B, Apache-2.0, fetched the first time),
and what the base learned the quick model draws with. `base_model` in
`CONSTRUCTIVE_MEDIA_EXTRA_IMAGE` names another model to teach.

**The photographs.** Fifteen to forty, of the one subject, unalike: near and
far, this light and that, other clothes, other rooms. Whatever is the same in
every one of them is taken for part of the subject.

**The words.** Each photograph has words about it: in a file of the same
name ending `.txt` beside it, or, when there is none, the word and what the
subject is, which is the least that works. The *word* is a made-up one the
model has no meaning for, such as `adamrsh`: it comes to mean the subject,
and a picture is of them when the word is in what is asked for.

**Whose they are.** A face is somebody's. Who said it may be learned is asked
for every time, and is written in the notes kept beside what was taught.

What is written is `NAME.safetensors`, and `NAME.json` beside it with the
word, the model, how it was taught and by whose leave. They go under the
engine's home, in `trained/`, or wherever `out` says: a library is a good
place for them.

Teaching takes a while: minutes for each time through the photographs. One
model is taught at a time on a machine. It does not hold the lock that keeps
two models off one graphics processor, or nothing could be said or drawn for
hours: it takes about 8 GB at 768 pixels, and whatever else runs beside it
needs its own on top of that.

Too few times through and a picture is of nobody in particular; too many and
every picture is one of the photographs. `every` keeps what had been learned
along the way as well, as `NAME-10`, `NAME-20` and so on, to choose between
without teaching again.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .. import gpu
from ..settings import Settings
from . import GenerateError
from . import mflux as painted

PROGRAM = "mflux-train"
#: The folder under the engine's home that what was taught goes to.
FOLDER = "trained"
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
#: Fewer photographs than this teach the photographs, not the subject.
FEWEST = 5
#: How a model is taught when nobody says.
EPOCHS, RANK, RATE, SIDE, SEED = 30, 16, 1e-4, 768, 41
#: How many of each kind of block a model has: all of them are taught.
BLOCKS = {"flux2-klein-4b": (5, 20), "flux2-klein-base-4b": (5, 20)}
#: The model a model is taught on, when that is not itself. One made to draw in a few steps learns badly:
#: taught as it comes, it draws a blur. What its base learns, it draws with.
BASES = {"flux2-klein-4b": "flux2-klein-base-4b"}
#: How the program steps while it teaches, by model: steps, guidance, and the steps taught from.
PACES = {"flux2-klein-base-4b": (40, 1.0, (25, 40))}
PACE = (8, 1.0, None)
#: The parts of a block that are taught, by the kind of block.
BOTH = ("attn.to_q", "attn.to_k", "attn.to_v", "attn.to_out", "ff.linear_in", "ff.linear_out")
SINGLE = ("attn.to_qkv_mlp_proj", "attn.to_out")


@dataclass(frozen=True)
class Taught:
    """What a model was taught, as its notes say it."""

    name: str
    file: Path
    word: str
    model: str
    photographs: int
    #: How many photographs the model was shown, one at a time, in all.
    steps: int
    notes: dict[str, Any]


def home(settings: Settings | None = None) -> Path:
    return (settings or Settings.from_env()).home / FOLDER


def photographs(folder: str | Path) -> list[Path]:
    """The photographs in a folder, in the order of their names."""
    here = Path(folder).expanduser()
    if not here.is_dir():
        raise GenerateError(f"there is no folder of photographs at {here}")
    return sorted(one for one in here.iterdir()
                  if one.suffix.lower() in PICTURES and one.is_file() and not one.name.startswith((".", "preview")))


def words_for(photograph: Path, word: str, about: str | None) -> str:
    """What is said of a photograph: the file beside it, or the least that works."""
    beside = photograph.with_suffix(".txt")
    if beside.is_file():
        said = " ".join(beside.read_text(encoding="utf-8").split())
        if said:
            return said if word.lower() in said.lower() else f"{word}, {said}"
    return f"{word}, {about}" if about else word


def plan(model: str, data: Path, out: Path, *, epochs: int = EPOCHS, rank: int = RANK, rate: float = RATE,
         side: int = SIDE, seed: int = SEED, quantize: int | None = 8, every: int = 50) -> dict[str, Any]:
    """What `mflux-train` is told: the model, the photographs and which of its parts are taught."""
    if model not in BLOCKS:
        raise GenerateError(f"{model} cannot be taught here; what can is: {', '.join(BLOCKS)}")
    both, single = BLOCKS[model]

    def parts(prefix: str, names: tuple[str, ...], count: int) -> list[dict[str, Any]]:
        return [{"module_path": f"{prefix}.{{block}}.{name}", "blocks": {"start": 0, "end": count}, "rank": rank}
                for name in names]

    steps, guidance, between = PACES.get(model, PACE)
    loop: dict[str, Any] = {"num_epochs": epochs, "batch_size": 1}
    if between:
        loop.update(timestep_low=between[0], timestep_high=between[1])
    return {
        "model": model, "data": str(data), "seed": seed, "steps": steps, "guidance": guidance, "quantize": quantize,
        "max_resolution": side, "low_ram": True,
        "training_loop": loop,
        "optimizer": {"name": "AdamW", "learning_rate": rate},
        "checkpoint": {"save_frequency": every, "output_path": str(out)},
        "lora_layers": {"targets": parts("transformer_blocks", BOTH, both)
                        + parts("single_transformer_blocks", SINGLE, single)},
    }


def _last(folder: Path) -> Path | None:
    """The latest of what the program kept, wherever under the folder it put it."""
    kept = sorted(folder.rglob("*_checkpoint.zip"), key=lambda one: (one.stat().st_mtime, one.name))
    return kept[-1] if kept else None


def _step(kept: Path) -> int:
    """How many photographs the model had been shown when this was kept."""
    digits = kept.name.split("_")[0]
    return int(digits) if digits.isdigit() else -1


def _weights(kept: Path, target: Path) -> None:
    with zipfile.ZipFile(kept) as packed:
        inside = [name for name in packed.namelist() if name.endswith("_adapter.safetensors")]
        if not inside:
            raise GenerateError(f"{PROGRAM} kept nothing that a picture can be made with")
        target.parent.mkdir(parents=True, exist_ok=True)
        with packed.open(inside[-1]) as source, open(target.with_suffix(".part"), "wb") as written:
            shutil.copyfileobj(source, written)
    target.with_suffix(".part").replace(target)


def train(
    name: str, folder: str | Path, *, word: str, by: str, about: str | None = None, out: str | Path | None = None,
    epochs: int = EPOCHS, rank: int = RANK, rate: float = RATE, side: int = SIDE, seed: int = SEED,
    every: int | None = None, again: bool = False, dry_run: bool = False, settings: Settings | None = None,
) -> Taught:
    """Teach the picture model what is in a folder of photographs, and keep what it learned as `name`.

    `word` is the made-up word that comes to mean the subject, `about` what
    the subject is in a few plain words, and `by` who said the photographs
    may be learned from. `every` also keeps what had been learned every so
    many times through, as `name-N`. `again` teaches over what was kept under
    the name before. A dry run checks everything, says what would be done and
    teaches nothing.
    """
    settings = settings or Settings.from_env()
    if not name or not name.replace("-", "").replace("_", "").isalnum():
        raise GenerateError(f"{name!r} is not a name to keep it under: letters, digits, - and _")
    word, by = word.strip(), by.strip()
    if not word or " " in word:
        raise GenerateError("the word is one made-up word with no spaces in it, such as adamrsh")
    if not by:
        raise GenerateError("say who said these photographs may be learned from")
    for what, value in (("epochs", epochs), ("rank", rank), ("rate", rate), ("side", side), ("every", 1 if every is None else every)):
        if value <= 0:
            raise GenerateError(f"{what} is {value:g}; it should be more than nothing")
    found = photographs(folder)
    if len(found) < FEWEST:
        raise GenerateError(f"{Path(folder).expanduser()} has {len(found)} "
                            f"{'photograph' if len(found) == 1 else 'photographs'}; "
                            f"fewer than {FEWEST} teach the photographs, not what is in them. Fifteen to forty is right")
    maker = painted.Mflux(settings=settings)
    model = str(maker.options.get("base_model") or BASES.get(maker.model, maker.model))
    if model not in BLOCKS:
        raise GenerateError(f"{model} cannot be taught here; what can is: {', '.join(BLOCKS)}")
    target = Path(out).expanduser() if out else home(settings) / f"{name}.safetensors"
    if target.suffix != ".safetensors":
        target = target / f"{name}.safetensors"
    target = target.resolve()
    if target.is_file() and not again and not dry_run:
        raise GenerateError(f"{target} is there already; --again teaches over it")
    steps = epochs * len(found)
    notes: dict[str, Any] = {
        "name": name, "word": word, "about": about, "model": model, "photographs": len(found),
        "epochs": epochs, "steps": steps, "rank": rank, "rate": rate, "side": side, "seed": seed,
        "consent": {"by": by, "on": date.today().isoformat()}, "taught_with": PROGRAM,
    }
    taught = Taught(name, target, word, model, len(found), steps, notes)
    program = maker.program(PROGRAM)
    if dry_run:
        return taught

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"teach-{name}-", dir=target.parent) as place:
        work = Path(place)
        data = work / "photographs"
        data.mkdir()
        for number, photograph in enumerate(found):
            copy = data / f"{number:04d}{photograph.suffix.lower()}"
            shutil.copyfile(photograph, copy)
            copy.with_suffix(".txt").write_text(words_for(photograph, word, about) + "\n", encoding="utf-8")
        told = work / "train.json"
        quantize = maker.options.get("quantize", 8)
        told.write_text(json.dumps(plan(model, data, work / "kept", epochs=epochs, rank=rank, rate=rate, side=side,
                                        seed=seed, quantize=None if quantize is None else int(quantize),
                                        every=every * len(found) if every else min(250, steps)), indent=1))
        began = time.monotonic()
        log = work / "said.txt"
        with gpu.alone(settings, lock=gpu.LONG), open(log, "w") as said:
            done = subprocess.run([program, "--config", str(told)], stdout=said, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, cwd=work)
        kept = _last(work)
        if done.returncode or kept is None:
            lines = log.read_text(errors="replace").replace("\r", "\n").strip().splitlines()
            raise GenerateError(f"{PROGRAM} could not teach it: {lines[-1].strip() if lines else 'it gave no reason'}")
        _weights(kept, target)
        notes["took_s"] = round(time.monotonic() - began, 1)
        for early in work.rglob("*_checkpoint.zip") if every else ():
            times = _step(early) // len(found)
            if 0 < _step(early) < steps and _step(early) == times * len(found):
                on_the_way = target.with_name(f"{target.stem}-{times}.safetensors")
                _weights(early, on_the_way)
                _note(on_the_way, {**notes, "name": on_the_way.stem, "epochs": times, "steps": _step(early),
                                   "on_the_way_to": name})
    _note(target, notes)
    return taught


def _note(target: Path, notes: dict[str, Any]) -> None:
    target.with_suffix(".json").write_text(json.dumps(notes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def find(named: str | Path, settings: Settings | None = None) -> Path:
    """The file a name stands for: a file that is there, or what was kept under the name."""
    here = Path(named).expanduser()
    if here.is_file():
        return here.resolve()
    kept = home(settings) / f"{named}.safetensors"
    if kept.is_file():
        return kept
    raise GenerateError(f"nothing was taught as {named}: there is no such file, and no {kept}")


def listed(settings: Settings | None = None) -> list[Taught]:
    """Everything kept under the engine's home, by name."""
    found = []
    for file in sorted(home(settings).glob("*.safetensors")):
        notes: dict[str, Any] = {}
        beside = file.with_suffix(".json")
        if beside.is_file():
            try:
                notes = json.loads(beside.read_text(encoding="utf-8"))
            except ValueError:
                notes = {}
        found.append(Taught(file.stem, file, str(notes.get("word") or ""), str(notes.get("model") or ""),
                            int(notes.get("photographs") or 0), int(notes.get("steps") or 0), notes))
    return found
