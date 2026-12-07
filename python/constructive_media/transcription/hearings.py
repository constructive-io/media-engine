"""A recording is heard once: every hearing kept, by what was heard and how.

    segments = hearings.hear("talk.mp4")                 # heard now, or found from before
    segments = hearings.hear("talk.mp4", again=True)     # heard again, and kept in place of the old
    hearings.status(["footage/"])                        # what has been heard, and what not

Hearing an hour of speech takes minutes of a graphics card, and the words it
gives are the same each time for the same sound heard the same way. So a
hearing is kept in the engine's database (`media_video.hearings`) under two
keys:

- the recording's **fingerprint**: its size and a hash of its first and last
  megabyte, made as `media.assets.content_hash` is (`ingest.quick_hash`). Two
  megabytes are read whatever the size, so a 40 GB camera file costs what a
  short one does, and a file kept only in the cloud is fingerprinted from two
  ranges without being brought down whole. A camera writes its header (the
  time it was made, the clip's own identity) at the start and its index at the
  end, so two takes never share both. A file moved, renamed or copied into
  another folder has the same fingerprint and is found again; one changed in
  any way that changes its size or either end is heard anew.
- the **recipe**: a digest of everything that changes the words, the adapter,
  its model, the language, the prompt (the names listened for), and whatever
  else the adapter says changes them (`heard_with`).

Where each fingerprint was last seen is kept too (`media_video.sightings`: the
path, size and modification time), so a file not touched since is known
without reading a byte of it.

A transcriber is remembered only when it says it hears the same way every time
(`remembers = True`, as the whisper.cpp adapter does): a stand-in or an
adapter that does not say so is asked every time, as before.

Each recording heard also leaves a **sound copy** in the work folder: its sound
as one channel at 16,000 samples a second, in FLAC (`sound`), about 80 MB an
hour of speech. That is exactly what Whisper listens to, losslessly, so hearing
the copy writes the same words as hearing the original, and everything after
the first hearing (a second hearing, finding the voices, listening to a
stretch) reads the copy and never the original: a recording kept in the cloud
can be let go once it has been heard.

With no database, or `CONSTRUCTIVE_MEDIA_HEARINGS=off`, nothing is kept and
every recording is heard as it was before; that is said in one line.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import Segment, Word

#: The rate and the channels Whisper listens at, and the sound copy is kept at.
SOUND_RATE = 16_000
#: Where sound copies are kept, in the work folder.
SOUNDS = "sound"
#: Kept beside the recipe, so what was stored before a change to it is told apart.
VERSION = 1
#: The flag a file kept only in the cloud carries on a Mac (its bytes are not on this machine).
_DATALESS = getattr(stat, "SF_DATALESS", 0x40000000)

Say = Callable[[str], None]


def _stderr(line: str) -> None:
    print(line, file=sys.stderr)


@dataclass(frozen=True)
class Hearing:
    """One recording heard one way: what by, when, and what was written."""

    fingerprint: str
    recipe: str
    adapter: str
    model: str
    language: str
    prompt: str | None
    settings: dict[str, Any]
    seconds: float | None
    heard_at: Any
    segments: list[Segment]


# Keys


def fingerprint(recording: str | Path, *, store: Any = None) -> str:
    """The recording's content, as `media.assets.content_hash` is made: its size, and a hash of its first and last
    megabyte. A file seen before at this path with the same size and time of change is known without being read."""
    from ..ingest import quick_hash

    path = Path(recording).expanduser().resolve()
    held = path.stat()
    if store is not None:
        known = store.seen(str(path), held.st_size, held.st_mtime)
        if known:
            return known
    found = quick_hash(path)
    if store is not None:
        store.saw(str(path), held.st_size, held.st_mtime, found)
    return found


def recipe(transcriber: Any, language: str = "en", prompt: str | None = None) -> tuple[str, dict[str, Any]]:
    """What changes the words a transcriber writes, and a digest of it: `(digest, what)`."""
    what = {
        "adapter": str(getattr(transcriber, "name", type(transcriber).__name__)),
        "model": str(getattr(transcriber, "model", "")),
        "language": language,
        "prompt": prompt or None,
        "settings": dict(getattr(transcriber, "heard_with", None) or {}),
        "version": VERSION,
    }
    return _digest(what), what


def _digest(what: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(what, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def remembers(transcriber: Any) -> bool:
    """Whether a transcriber hears the same way every time, so a hearing of it may be kept."""
    return bool(getattr(transcriber, "remembers", False))


def online_only(recording: str | Path) -> bool:
    """Whether a file is kept only in the cloud: listed here, its bytes not on this machine."""
    try:
        return bool(getattr(os.lstat(recording), "st_flags", 0) & _DATALESS)
    except OSError:
        return False


# The store


class Store:
    """Hearings in the engine's database (`media_video.hearings`, `media_video.sightings`)."""

    def __init__(self) -> None:
        from .. import db

        self._db = db

    def get(self, fingerprint: str, recipe: str) -> Hearing | None:
        cur = self._db.cursor()
        cur.execute(
            """SELECT fingerprint, recipe, adapter, model, language, prompt, settings, seconds, heard_at, segments
                 FROM media_video.hearings WHERE fingerprint = %s AND recipe = %s""",
            (fingerprint, recipe),
        )
        row = cur.fetchone()
        return _hearing(row) if row else None

    def of(self, fingerprint: str) -> list[Hearing]:
        """Every hearing of one recording, newest first, without its words."""
        cur = self._db.cursor()
        cur.execute(
            """SELECT fingerprint, recipe, adapter, model, language, prompt, settings, seconds, heard_at, '[]'::jsonb
                 FROM media_video.hearings WHERE fingerprint = %s ORDER BY heard_at DESC""",
            (fingerprint,),
        )
        return [_hearing(row) for row in cur.fetchall()]

    def raw(self, fingerprint: str, recipe: str) -> Any:
        """What was kept for one hearing, as it was put."""
        cur = self._db.cursor()
        cur.execute("SELECT segments FROM media_video.hearings WHERE fingerprint = %s AND recipe = %s",
                    (fingerprint, recipe))
        row = cur.fetchone()
        if not row:
            return None
        return json.loads(row[0]) if isinstance(row[0], str) else row[0]

    def put(self, fingerprint: str, recipe: str, what: dict[str, Any], segments: Any, seconds: float | None,
            took: float | None) -> None:
        cur = self._db.cursor()
        cur.execute(
            """INSERT INTO media_video.hearings
                 (fingerprint, recipe, adapter, model, language, prompt, settings, seconds, segments, took_s)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (fingerprint, recipe) DO UPDATE
                 SET segments = EXCLUDED.segments, seconds = EXCLUDED.seconds, took_s = EXCLUDED.took_s,
                     heard_at = now()""",
            (fingerprint, recipe, what["adapter"], what["model"], what["language"], what["prompt"],
             self._db.jsonb(what["settings"]), seconds, self._db.jsonb(segments), took),
        )

    def seen(self, path: str, size: int, mtime: float) -> str | None:
        cur = self._db.cursor()
        cur.execute("SELECT fingerprint FROM media_video.sightings WHERE path = %s AND size = %s AND mtime = %s",
                    (path, size, mtime))
        row = cur.fetchone()
        return row[0] if row else None

    def saw(self, path: str, size: int, mtime: float, fingerprint: str) -> None:
        cur = self._db.cursor()
        cur.execute(
            """INSERT INTO media_video.sightings (path, size, mtime, fingerprint) VALUES (%s, %s, %s, %s)
               ON CONFLICT (path) DO UPDATE SET size = EXCLUDED.size, mtime = EXCLUDED.mtime,
                 fingerprint = EXCLUDED.fingerprint, seen_at = now()""",
            (path, size, mtime, fingerprint),
        )

    def places(self, fingerprint: str) -> list[str]:
        """Where a recording has been seen, most recently first."""
        cur = self._db.cursor()
        cur.execute("SELECT path FROM media_video.sightings WHERE fingerprint = %s ORDER BY seen_at DESC",
                    (fingerprint,))
        return [path for (path,) in cur.fetchall()]

    def every(self, limit: int | None = None) -> list[tuple[Hearing, str | None]]:
        """Every hearing, newest first, with where its recording was last seen."""
        cur = self._db.cursor()
        cur.execute(
            """SELECT h.fingerprint, h.recipe, h.adapter, h.model, h.language, h.prompt, h.settings, h.seconds,
                      h.heard_at, '[]'::jsonb,
                      (SELECT s.path FROM media_video.sightings s WHERE s.fingerprint = h.fingerprint
                        ORDER BY s.seen_at DESC LIMIT 1)
                 FROM media_video.hearings h ORDER BY h.heard_at DESC"""
            + (" LIMIT %s" if limit else ""),
            (limit,) if limit else (),
        )
        return [(_hearing(row[:10]), row[10]) for row in cur.fetchall()]


class MemoryStore:
    """Hearings kept in memory, for a run that has no database, and for tests."""

    def __init__(self) -> None:
        self.hearings: dict[tuple[str, str], Hearing] = {}
        self.raws: dict[tuple[str, str], Any] = {}
        self.sightings: dict[str, tuple[int, float, str, float]] = {}

    def get(self, fingerprint: str, recipe: str) -> Hearing | None:
        held = self.hearings.get((fingerprint, recipe))
        if held is None:
            return None
        from dataclasses import replace

        return replace(held, segments=_segments(self.raws[(fingerprint, recipe)]))

    def of(self, fingerprint: str) -> list[Hearing]:
        return [h for (f, _), h in self.hearings.items() if f == fingerprint]

    def put(self, fingerprint: str, recipe: str, what: dict[str, Any], segments: Any, seconds: float | None,
            took: float | None) -> None:
        self.raws[(fingerprint, recipe)] = json.loads(json.dumps(segments))
        self.hearings[(fingerprint, recipe)] = Hearing(
            fingerprint, recipe, what["adapter"], what["model"], what["language"], what["prompt"],
            dict(what["settings"]), seconds, time.time(), [])

    def raw(self, fingerprint: str, recipe: str) -> Any:
        return self.raws.get((fingerprint, recipe))

    def seen(self, path: str, size: int, mtime: float) -> str | None:
        held = self.sightings.get(path)
        return held[2] if held and held[0] == size and held[1] == mtime else None

    def saw(self, path: str, size: int, mtime: float, fingerprint: str) -> None:
        self.sightings[path] = (size, mtime, fingerprint, time.time())

    def places(self, fingerprint: str) -> list[str]:
        return [p for p, held in sorted(self.sightings.items(), key=lambda kv: -kv[1][3]) if held[2] == fingerprint]

    def every(self, limit: int | None = None) -> list[tuple[Hearing, str | None]]:
        found = [(h, next(iter(self.places(h.fingerprint)), None)) for h in self.hearings.values()]
        return found[:limit] if limit else found


#: Why the database could not keep hearings, once it has been found to: said once, then never asked again.
_unkept: dict[str, str] = {}


def store(settings: Settings | None = None, *, say: Say | None = None) -> Store | None:
    """Where hearings are kept: the engine's database, or None when they are not kept (switched off, or no
    database that has the table), which is said once."""
    settings = settings or Settings.from_env()
    if not settings.hearings:
        return None
    key = repr(settings.database)
    if key in _unkept:
        return None
    from .. import db

    try:
        db.cursor().execute("SELECT 1 FROM media_video.hearings LIMIT 0")
    except Exception as error:  # noqa: BLE001 - no database, or one without the table: heard as before
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        _unkept[key] = reason
        (say or _stderr)(f"hearings are not kept (heard every time, as before): {reason}")
        return None
    return Store()


# Segments as stored


def _stored(segments: Sequence[Segment]) -> list[dict[str, Any]]:
    """Segments as JSON, each word as `[start, end, text, probability]` to keep an hour small."""
    return [
        {"start": s.start, "end": s.end, "text": s.text, "avg_logprob": s.avg_logprob,
         "no_speech_prob": s.no_speech_prob,
         "words": [[w.start, w.end, w.text, w.probability] for w in s.words]}
        for s in segments
    ]


def _segments(stored: Any) -> list[Segment]:
    if isinstance(stored, str):
        stored = json.loads(stored)
    return [
        Segment(float(s["start"]), float(s["end"]), s["text"],
                tuple(Word(float(w[0]), float(w[1]), w[2], None if w[3] is None else float(w[3]))
                      for w in s.get("words") or ()),
                s.get("avg_logprob"), s.get("no_speech_prob"))
        for s in stored or ()
    ]


def _hearing(row: Sequence[Any]) -> Hearing:
    fp, digest, adapter, model, language, prompt, settings, seconds, heard_at, segments = row
    if isinstance(settings, str):
        settings = json.loads(settings)
    return Hearing(fp, digest, adapter, model, language, prompt, dict(settings or {}), seconds, heard_at,
                   _segments(segments))


# The sound copy


def sound_path(fingerprint: str, settings: Settings | None = None) -> Path:
    """Where a recording's sound copy is kept, whether or not it has been made."""
    settings = settings or Settings.from_env()
    return settings.work_dir / SOUNDS / fingerprint[:2] / f"{fingerprint}.flac"


def sound(recording: str | Path, *, settings: Settings | None = None, fingerprint_: str | None = None,
          store_: Any = None) -> Path | None:
    """The recording's sound copy: its sound as one channel at 16,000 samples a second, in FLAC, made once and kept
    in the work folder by the recording's fingerprint. None when it has no sound."""
    from .. import ffmpeg

    settings = settings or Settings.from_env()
    found = fingerprint_ or fingerprint(recording, store=store_)
    kept = sound_path(found, settings)
    if kept.is_file():
        return kept
    kept.parent.mkdir(parents=True, exist_ok=True)
    making = kept.with_name(kept.stem + ".part.flac")
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", Path(recording).expanduser(),
                   "-vn", "-ac", "1", "-ar", str(SOUND_RATE), "-c:a", "flac", "-sample_fmt", "s16", making)
    except ffmpeg.FfmpegError:
        making.unlink(missing_ok=True)
        return None
    if not making.is_file() or making.stat().st_size == 0:
        making.unlink(missing_ok=True)
        return None
    os.replace(making, kept)
    return kept


def copy_of(recording: str | Path, settings: Settings | None = None) -> Path | None:
    """The sound copy already made of a recording, or None; nothing is made, and a recording is read only when it
    has not been seen where it is."""
    settings = settings or Settings.from_env()
    try:
        kept = sound_path(fingerprint(recording, store=store(settings)), settings)
    except Exception:  # noqa: BLE001 - a file or a store that cannot be read: no copy, and the original is used
        return None
    return kept if kept.is_file() else None


#: How far a sound copy's length may be from its recording's and still be all of it, in seconds: lengths are stored
#: rounded, and the copy is cut to whole samples.
WHOLE = 0.05


def standing_in(recording: str | Path, content: str | None, seconds: float | None, *,
                settings: Settings | None = None, store_: Any = None) -> Path | None:
    """The sound copy that is heard in place of a recording kept only in the cloud, or None; not a byte of the
    recording is read, so nothing is brought down. It is the copy kept by the recording's content (`content`, its
    fingerprint as `media.assets.content_hash` holds it), and only when the file where it lies was last seen as that
    content (the same path, size and time of change: `sightings`) and the copy is all of it (as long as `seconds`,
    within `WHOLE`). With no store to ask, a file changed since, or a recording whose length is not known, there is
    none: the recording is not here."""
    if not content or seconds is None:
        return None
    settings = settings or Settings.from_env()
    kept = sound_path(content, settings)
    if not kept.is_file():
        return None
    try:
        keeping = store_ if store_ is not None else store(settings, say=lambda _: None)
        path = Path(recording).expanduser().resolve()
        held = path.stat()
        if keeping is None or keeping.seen(str(path), held.st_size, held.st_mtime) != content:
            return None
    except Exception:  # noqa: BLE001 - a file or a store that cannot be read: no copy to stand in
        return None
    from .. import ffmpeg

    try:
        probed = ffmpeg.probe(kept)
    except ffmpeg.FfmpegError:
        return None
    if probed is None or probed.duration_s is None:
        return None
    if abs(probed.duration_s - float(seconds)) > WHOLE:
        return None
    return kept


# Hearing


def _listen(transcriber: Any, audio: Path, language: str, prompt: str | None) -> list[Segment]:
    # Stand-ins written before prompts were passed take none.
    if prompt:
        return list(transcriber.transcribe(audio, language=language, prompt=prompt))
    return list(transcriber.transcribe(audio, language=language))


def hear(recording: str | Path, *, transcriber: Any = None, language: str = "en", prompt: str | None = None,
         again: bool = False, settings: Settings | None = None, say: Say | None = None,
         store_: Any = None, keep: bool = True) -> list[Segment]:
    """What the recogniser writes for `recording`: found from before, said in one line ("heard before"), or heard
    now and kept. With `again`, heard now whatever was kept, and kept in its place. With `keep` off, heard now and
    nothing is looked up or written: for a hearing that is only being tried.

    A transcriber that hears at 16,000 samples a second (`listens_at`, as Whisper does) is given the recording's
    sound copy, made now when there is none: the same sound it would have taken from the original. The graphics
    card is held while it hears (`gpu.alone`)."""
    from .. import gpu
    from . import transcriber as default_transcriber

    settings = settings or Settings.from_env()
    say = say or _stderr
    listens = transcriber if transcriber is not None else default_transcriber(settings=settings)
    source = Path(recording).expanduser()
    if not keep:
        return _listen(listens, source, language, prompt)
    keeping = store_ if store_ is not None else (store(settings, say=say) if remembers(listens) else None)
    if keeping is None:
        return _listen(listens, source, language, prompt)
    try:
        found = fingerprint(source, store=keeping)
        digest, what = recipe(listens, language, prompt)
        held = None if again else keeping.get(found, digest)
    except Exception as error:  # noqa: BLE001 - a store that fails is no store: heard as before
        say(f"hearings are not kept for {source.name}: {error}")
        return _listen(listens, source, language, prompt)
    if held is not None:
        when = getattr(held.heard_at, "strftime", None)
        say(f"heard before: {source.name} ({what['model'] or what['adapter']}"
            + (f", {held.heard_at.strftime('%Y-%m-%d')}" if when else "") + ")")
        return held.segments
    heard_from = source
    if getattr(listens, "listens_at", None) == SOUND_RATE:
        heard_from = sound(source, settings=settings, fingerprint_=found) or source
    started = time.monotonic()
    with gpu.alone(settings):
        segments = _listen(listens, heard_from, language, prompt)
    took = time.monotonic() - started
    seconds = _length(heard_from)
    say(f"heard {source.name} ({what['model'] or what['adapter']}) in {took:.0f} s; kept, not to be heard again")
    try:
        keeping.put(found, digest, what, _stored(segments), seconds, round(took, 2))
    except Exception as error:  # noqa: BLE001 - heard, and not kept: the words still come back
        say(f"{source.name} was heard but not kept: {error}")
    return segments


def kept(recording: str | Path, *, settings: Settings | None = None, store_: Any = None) -> list[Segment] | None:
    """What was written of a recording the last time it was heard with the time of each word, however it was heard
    then; None when no such hearing is kept, or none can be read. Nothing is heard, and nothing is said: for what
    can do without the words (a check of a finished cut), never a reason to hear an hour of sound."""
    try:
        keeping = store_ if store_ is not None else store(settings, say=lambda line: None)
        if keeping is None:
            return None
        found = fingerprint(Path(recording).expanduser(), store=keeping)
        for heard in sorted(keeping.of(found), key=lambda h: _when(h.heard_at), reverse=True):
            whole = keeping.get(found, heard.recipe)
            if whole is not None and any(segment.words for segment in whole.segments):
                return whole.segments
    except Exception:  # noqa: BLE001 - a recording gone, or a store that fails: nothing kept, as far as can be told
        return None
    return None


def _when(heard_at: Any) -> float:
    stamp = getattr(heard_at, "timestamp", None)
    try:
        return float(stamp() if stamp is not None else heard_at)
    except (TypeError, ValueError):
        return 0.0


def remember(recording: str | Path, what: dict[str, Any], make: Callable[[], Any], *, again: bool = False,
             settings: Settings | None = None, say: Say | None = None, store_: Any = None) -> Any:
    """Anything heard from a recording that is not the transcription slot's own hearing (a pass of fillers, say),
    kept the same way: `what` says how it was heard (an `adapter` and `model` at least), `make` hears it and
    returns something JSON can hold. Found from before unless `again`."""
    settings = settings or Settings.from_env()
    say = say or _stderr
    keeping = store_ if store_ is not None else store(settings, say=say)
    described = {"adapter": str(what.get("adapter", "")), "model": str(what.get("model", "")),
                 "language": str(what.get("language", "en")), "prompt": what.get("prompt") or None,
                 "settings": dict(what.get("settings") or {}), "version": VERSION}
    if keeping is None:
        return make()
    source = Path(recording).expanduser()
    try:
        found = fingerprint(source, store=keeping)
        digest = _digest(described)
        held = None if again else keeping.raw(found, digest)
    except Exception as error:  # noqa: BLE001
        say(f"hearings are not kept for {source.name}: {error}")
        return make()
    if held is not None:
        say(f"heard before: {source.name} ({described['adapter']}, {described['model']})")
        return held
    from .. import gpu

    started = time.monotonic()
    with gpu.alone(settings):
        made = make()
    try:
        keeping.put(found, digest, described, made, None, round(time.monotonic() - started, 2))
    except Exception as error:  # noqa: BLE001
        say(f"{source.name} was heard but not kept: {error}")
    return made


def _length(path: Path) -> float | None:
    from .. import ffmpeg

    try:
        found = ffmpeg.probe(path)
    except Exception:  # noqa: BLE001
        return None
    return found.duration_s if found else None


# What has been heard


MEDIA = (".mp4", ".mov", ".mkv", ".m4v", ".avi", ".mts", ".webm", ".wav", ".m4a", ".mp3", ".aiff", ".flac", ".ogg")


def recordings(paths: Iterable[str | Path], *, skip: Callable[[Path], bool] | None = None) -> list[Path]:
    """Every sound or video file at `paths`: a file itself, or everything under a folder, in order."""
    found: list[Path] = []
    for given in paths:
        root = Path(given).expanduser()
        if root.is_file():
            found.append(root)
            continue
        for folder, names, files in os.walk(root):
            names.sort()
            here = Path(folder)
            if skip is not None:
                names[:] = [name for name in names if not skip(here / name)]
            found += [here / name for name in sorted(files)
                      if name.lower().endswith(MEDIA) and not name.startswith("._")
                      and (skip is None or not skip(here / name))]
    return found


def status(paths: Iterable[str | Path], *, transcriber: Any = None, language: str = "en", prompt: str | None = None,
           read: bool = True, settings: Settings | None = None, store_: Any = None) -> list[dict[str, Any]]:
    """For each recording at `paths`: whether it has been heard the way `transcriber` hears (the configured one
    unless given), and how else it has been heard. With `read` off, a file not seen where it is now is not read to
    find out, and is `unknown`."""
    from . import transcriber as default_transcriber

    settings = settings or Settings.from_env()
    keeping = store_ if store_ is not None else store(settings)
    listens = transcriber
    if listens is None:
        try:
            listens = default_transcriber(settings=settings)
        except Exception:  # noqa: BLE001 - listing needs no recogniser
            listens = None
    digest = recipe(listens, language, prompt)[0] if listens is not None else None
    told: list[dict[str, Any]] = []
    for path in recordings(paths):
        row: dict[str, Any] = {"path": str(path), "online_only": online_only(path), "size": None,
                               "state": "unknown", "fingerprint": None, "hearings": [], "sound": None}
        try:
            held = path.stat()
            row["size"] = held.st_size
            found = keeping.seen(str(path.resolve()), held.st_size, held.st_mtime) if keeping is not None else None
            if found is None and read:
                found = fingerprint(path, store=keeping)
        except OSError as error:
            row["state"] = f"unreadable: {error.strerror or error}"
            told.append(row)
            continue
        if found is None:
            told.append(row)
            continue
        row["fingerprint"] = found
        kept = sound_path(found, settings)
        row["sound"] = str(kept) if kept.is_file() else None
        every = keeping.of(found) if keeping is not None else []
        row["hearings"] = [{"model": h.model, "adapter": h.adapter, "language": h.language,
                            "prompt": bool(h.prompt), "seconds": h.seconds,
                            "heard_at": str(h.heard_at), "this_way": h.recipe == digest} for h in every]
        row["state"] = "heard" if any(h.recipe == digest for h in every) else \
            ("heard another way" if every else "not heard")
        told.append(row)
    return told
