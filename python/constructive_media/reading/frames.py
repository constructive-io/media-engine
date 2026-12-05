"""The words on the screen at moments of a video: a slide, a title, a caption burned in.

A frame is taken at each moment asked for and read with the reading slot's
reader (the built-in one unless another is chosen). What was read is kept in
the work folder, by the video (its path, size and when it last changed), the
moment and the reader, so asking again costs nothing. One frame a line or a
shot is enough to know a slide: this is cheap on purpose.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from . import Reading
from .. import scratch


def _key(video: Path, at: float, reader: Any) -> str:
    found = video.stat()
    told = "\0".join((str(video.resolve()), str(found.st_size), str(found.st_mtime_ns), f"{at:.2f}",
                      reader.name, reader.model, getattr(reader, "recipe", "") or ""))
    return hashlib.sha256(told.encode()).hexdigest()


def on_screen(video: str | Path, moments: Sequence[float], *, reader: Any = None,
              settings: Settings | None = None, kept_only: bool = False) -> list[Reading | None]:
    """What is written on the screen at each moment of `video`, in seconds: a reading for each, or None where the
    video has no frame then. With `kept_only`, only what was read before and kept: None for the rest."""
    from . import reader as reader_for

    reader = reader if reader is not None else reader_for(settings=settings)
    settings = settings or Settings.from_env()
    video = Path(video).expanduser()
    kept = settings.work_dir / "reading" / "frames"
    out: list[Reading | None] = []
    with scratch.folder("frames", settings=settings) as work:
        for k, at in enumerate(moments):
            path = kept / f"{_key(video, at, reader)}.json"
            try:
                out.append(Reading.from_dict(json.loads(path.read_text(encoding="utf-8"))))
                continue
            except (OSError, ValueError):
                pass
            if kept_only:
                out.append(None)
                continue
            still = Path(work) / f"frame-{k}.png"
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, at):.3f}",
                       "-i", video, "-frames:v", "1", "-update", "1", still)
            if not still.is_file():
                out.append(None)
                continue
            got = reader.read(still)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(got.as_dict(), ensure_ascii=False), encoding="utf-8")
            out.append(got)
    return out
