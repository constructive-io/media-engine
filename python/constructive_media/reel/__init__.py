"""Reels: short films, led by music, of the best-looking moments of a folder of footage.

    media reel scout footage/ picks/                                  # which moments are good, and a contact sheet
    media reel make footage/ reel.mp4 --music bed.mp3 --length 30     # a 30 s 9:16 reel, and reel.reel beside it
    media reel render reel.reel                                       # the reel made again from its edited script

Footage from an evening (a party, a launch, a trip) is mostly unusable: blurred, dark, shaking, the floor,
the inside of a pocket. A reel is the few seconds of it that look good, one after another on the beat.

- `scout`  every clip graded half a second at a time, against the rest of its event, on how it looks, its
           light and colour, how the camera moves (shaking and jolts, not what moves in the picture), who is
           in it and how lively it is, with cheap measures of pixels, motion and sound, and faces; moments
           of 1.5 to 5 s ranked with variety weighed in, and a contact sheet of them.
- `sound`  whether someone is talking, from a clip's sound: a talk is for a short, not a reel.
- `hdr`    a phone's HDR clip brought down to ordinary video, with a look-up table every ffmpeg can apply.
- `beats`  where the music's beats fall (set on where its sound rises), its tempo, its bars and its drops.
- `cut`    the moments laid on the beats: two bars before a drop, the best on the drop, two-beat cuts and a
           long last shot under the fade, each framed for the reel's shape the way `media shorts` frames a
           shot (or whole over a blur when a crop would cut someone off), made into the film under the music.
- `script` the reel as plain text: each shot's file, in and out, framing and speed. Edit it and make it again.

No model is needed but the faces slot's, and that only to grade people and to frame on faces: without it
the reel is made all the same.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .cut import ReelError, plan, render
from .script import Reel, ScriptError, Shot, load, parse, write
from .scouting import ScoutError, scout

__all__ = ["Reel", "ReelError", "ScoutError", "ScriptError", "Shot", "load", "make", "parse", "plan", "remake",
           "render", "scout", "write"]


def make(sources: Sequence[str | Path], target: str | Path, *, music: str | Path, length: float = 30.0,
         aspect: str = "9:16", music_from: float | None = None, faces: bool = True, made: bool = True,
         preview: bool = False, settings: Any = None,
         progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """A reel at `target` (a .mp4), and its script beside it (the same name, .reel).

    `sources` are footage folders or files, which are scouted first (the findings kept in a folder beside
    the reel, TARGET-scout), or a scout's folder or `scout.json`, whose moments are used as they are. With
    `made` false, only the script is written."""
    from . import scouting

    say = progress or (lambda line: None)
    target = Path(target).expanduser()
    if target.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise ReelError(f"the reel is a video: name it .mp4, not {target.name}")
    if not Path(music).expanduser().is_file():
        raise ReelError(f"the music {music} is not there")
    if len(sources) == 1 and scouting.is_scouted(sources[0]):
        found = scouting.load(sources[0])
        say(f"using the scout's {len(found['moments'])} moments in {sources[0]}")
    else:
        folder = target.with_name(target.stem + "-scout")
        say(f"scouting into {folder}")
        found = scout(sources, folder, faces=faces, settings=settings, progress=say)
    finder = scouting._finder(settings) if faces else None
    say(f"cutting to {Path(music).name}")
    reel = plan(found, music, length=length, aspect=aspect, music_from=music_from, finder=finder, progress=say)
    script = target.with_suffix(".reel")
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(write(reel), encoding="utf-8")
    told: dict[str, Any] = {"script": str(script), "seconds": round(reel.seconds, 3), "shots": len(reel.shots),
                            "advice": reel.advice}
    if reel.advice:
        say(reel.advice)
    if made:
        told.update(render(reel, target, beside=script.parent, preview=preview, progress=say))
    return told


def remake(script: str | Path, target: str | Path | None = None, *, preview: bool = False,
           progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """A reel made again from its script: beside it with the same name, .mp4, unless `target` says where."""
    where = Path(script).expanduser()
    reel = load(where)
    return render(reel, target or where.with_suffix(".mp4"), beside=where.parent, preview=preview,
                  progress=progress)
