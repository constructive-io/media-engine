"""Dialogue replacement: a recording's speech said again in clean voices, one stem a person.

A `.conv` placed in a recording (`media transcript` writes one) says who
speaks when. Each line's stretch of the recording is handed to whatever fills
the `voice_conversion` slot, with the voice it is to be said in: a persona's,
or one heard in a clip. What comes back keeps the words, their timing and
their tune, so it still matches the picture. It is laid back at the line's
own time on that person's stem.

Every stem starts at the same moment and runs as long as the stretch asked
for, so an editor lays them all at one point on a timeline and they line up.
Beside each converted stem is the original sound cut on the same lines, to mix
under it or to fall back to a line at a time.

Nothing here is tuned for one recording; every number is a setting:

- `pad`, seconds of the recording kept either side of a line, so the first and
  last sounds are whole;
- `fade`, seconds each piece fades in and out, so pieces do not click;
- `offset`, seconds every line is moved by, for a script whose times are not
  the recording's, or to place the stems on another clock;
- `start` and `end`, the stretch of the recording to make stems for;
- `keep_under`, lines shorter than this many seconds keep the original sound
  on the converted stem too: a converter makes little of a quick "yeah".

How the converter itself runs (its steps, how hard it is pulled to the voice,
and a `length` that makes what is said slower or faster) is the adapter's
own setting, `CONSTRUCTIVE_MEDIA_EXTRA_VOICE_CONVERSION`, or `converter_options`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from ..speech import SpeechError, StoredVoices, Voices
from . import pcm
from .. import scratch

RATE = 48_000
#: The name the stems together are written under, which no character's may be.
MIXED = "mixed"
PAD_S = 0.10
FADE_S = 0.02


@dataclass(frozen=True)
class Cast:
    """Who a character is said as: a persona's voice, or the voice heard in a clip."""

    character: str
    persona: str | None = None
    clip: Path | None = None
    emotion: str | None = None

    @property
    def named(self) -> str:
        return self.persona or (self.clip.name if self.clip else self.character)


def cast(given: str) -> Cast:
    """`CHARACTER=persona` or `CHARACTER=clip.wav`, as typed: a clip is a file that is there."""
    character, sep, who = given.partition("=")
    character, who = character.strip(), who.strip()
    if not sep or not character or not who:
        raise SpeechError(f"{given!r}: say who a character is as CHARACTER=persona or CHARACTER=clip.wav")
    emotion = None
    if ":" in who and not Path(who).expanduser().is_file():
        who, emotion = (part.strip() for part in who.split(":", 1))
    held = Path(who).expanduser()
    if held.is_file():
        return Cast(character, clip=held)
    if any(mark in who for mark in "/\\") or held.suffix.lower() in {".wav", ".flac", ".mp3", ".m4a", ".ogg"}:
        raise SpeechError(f"{who}: no such clip")
    return Cast(character, persona=who, emotion=emotion)


def placed_lines(script: str | Path) -> list[dict[str, Any]]:
    """The lines of a script that say where in the recording they were said: who, start and end."""
    from ..conv import parse

    path = Path(script).expanduser()
    scene = parse(path.read_text(encoding="utf-8"), source=str(path))
    items = scene["items"] if isinstance(scene, dict) else scene.items
    lines = []
    for item in items:
        if item.get("type") != "line":
            continue
        times = item.get("overrides") or {}
        if "start" in times and "end" in times:
            lines.append({"who": item["speaker"], "start": float(times["start"]), "end": float(times["end"]),
                          "text": item.get("text", "")})
    if not lines:
        raise SpeechError(f"{path}: no line in it says where it was said (start: and end:); "
                          "media transcript writes a script that does")
    return lines


def replace_dialogue(
    recording: str | Path,
    script: str | Path,
    folder: str | Path,
    casting: Sequence[Cast],
    *,
    pad: float = PAD_S,
    fade: float = FADE_S,
    offset: float = 0.0,
    start: float | None = None,
    end: float | None = None,
    keep_under: float = 0.0,
    converter: Any = None,
    converter_options: Mapping[str, Any] | None = None,
    voices: Voices | None = None,
    settings: Settings | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write a converted and an original stem for each cast character, and both mixed, into `folder`."""
    import numpy as np

    from .. import conversion
    from ..speakers.names import slug

    source = Path(recording).expanduser()
    if not source.is_file():
        raise SpeechError(f"{source}: no such recording")
    for name, value in (("pad", pad), ("fade", fade), ("keep_under", keep_under)):
        if value < 0:
            raise SpeechError(f"{name} is seconds, 0 or more, not {value}")
    if not casting:
        raise SpeechError("say who at least one character is to be said as")
    lines = placed_lines(script)
    named: dict[str, str] = {}
    for one in casting:
        name = slug(one.character) or one.character
        if name == MIXED or name in named:
            raise SpeechError(f"{one.character}: its stem would be written over "
                              + (f"by {named[name]}'s" if name in named else "by the mix")
                              + ": give it another name in the script")
        named[name] = one.character
    characters = {line["who"] for line in lines}
    unknown = sorted({one.character for one in casting} - characters)
    if unknown:
        raise SpeechError(f"no line in {Path(script).name} is said by {', '.join(unknown)}; "
                          f"its characters are {', '.join(sorted(characters))}")

    sound = pcm.read(source, rate=RATE, stereo=False)
    whole = len(sound) / RATE
    first = 0.0 if start is None else max(0.0, start)
    last = whole if end is None else min(whole, end)
    if last <= first:
        raise SpeechError(f"nothing to make: the stretch asked for, {first:.2f} to {last:.2f} s, is empty")
    length = int(round((last - first) * RATE))

    settings = settings or Settings.from_env()
    if converter_options:
        extras = dict(settings.extras)
        written = json.loads(extras.get("voice_conversion") or "{}")
        extras["voice_conversion"] = json.dumps({**written, **converter_options})
        settings = replace(settings, extras=extras)
    changes = converter if converter is not None else conversion.converter(settings=settings)
    known = voices if voices is not None else StoredVoices()
    clips = {}
    for one in casting:
        clips[one.character] = one.clip if one.clip is not None else \
            conversion.clip(known.find(slug(one.persona), one.emotion))

    stems = {one.character: np.zeros(length, np.float32) for one in casting}
    originals = {one.character: np.zeros(length, np.float32) for one in casting}
    report = []
    edge = int(round(fade * RATE))
    with scratch.folder("adr", settings=settings) as work:
        for number, line in enumerate(lines):
            if line["who"] not in stems:
                continue
            said_from, said_to = line["start"] + offset, line["end"] + offset
            if said_to <= first or said_from >= last:
                continue
            # Where in the recording, and where on the stem, which start at `first`.
            a = max(0, int(round((said_from - pad) * RATE)))
            b = min(len(sound), int(round((said_to + pad) * RATE)))
            at = a - int(round(first * RATE))
            piece = _faded(sound[a:b].copy(), edge)
            short = line["end"] - line["start"] < keep_under
            if short:
                made = piece
            else:
                held, back = Path(work) / f"{number}.wav", Path(work) / f"{number}-made.wav"
                pcm.write(held, piece, RATE)
                out = Path(changes.convert(held, back, like=clips[line["who"]]))
                made = pcm.read(out, rate=RATE, stereo=False)[:len(piece)]
                made = _faded(np.pad(made, (0, len(piece) - len(made))).astype(np.float32), edge)
            _lay(stems[line["who"]], made, at)
            _lay(originals[line["who"]], piece, at)
            report.append({"line": number, "who": line["who"], "start": round(said_from, 3),
                           "end": round(said_to, 3), "kept": short})
            if progress:
                progress(f"{line['who']} {said_from:8.2f}-{said_to:8.2f}" + ("  kept as it was" if short else ""))

    folder = Path(folder).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    written_files = {}
    for one in casting:
        name = slug(one.character) or one.character
        converted, original = folder / f"{name}-converted.wav", folder / f"{name}-original.wav"
        pcm.write(converted, stems[one.character], RATE)
        pcm.write(original, originals[one.character], RATE)
        written_files[one.character] = {"converted": str(converted), "original": str(original),
                                        "voice": one.named}
    together = sum(stems.values())
    top = float(np.abs(together).max()) if len(together) else 0.0
    if top > 0.98:
        together = together * (0.98 / top)
    mixed = pcm.write(folder / f"{MIXED}-converted.wav", together, RATE)
    told = {"recording": str(source), "script": str(script), "folder": str(folder), "start": round(first, 3),
            "end": round(last, 3), "offset": offset, "pad": pad, "fade": fade, "keep_under": keep_under,
            "adapter": getattr(changes, "name", None), "model": getattr(changes, "model", None), "stems": written_files, "mixed": str(mixed),
            "lines": report}
    (folder / "adr.json").write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")
    return told


def preview(video: str | Path, sound: str | Path, target: str | Path, *, start: float = 0.0,
            end: float | None = None) -> Path:
    """The picture of `video` from `start`, with `sound` in place of its own."""
    target = Path(target).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    span = ["-t", f"{end - start:.3f}"] if end is not None else []
    # A copied picture can only start on a key frame, which would put it ahead of the sound: from anywhere
    # but the start, the picture is made again so it starts on the very frame.
    picture = ["-c:v", "copy"] if start <= 0 else ["-c:v", "libx264", "-preset", "fast", "-crf", "20",
                                                   "-pix_fmt", "yuv420p"]
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-i", video,
               "-i", sound, *span, "-map", "0:v:0", "-map", "1:a:0", *picture, "-c:a", "aac", "-b:a", "192k",
               "-shortest", target)
    return target


def _faded(piece: Any, edge: int) -> Any:
    import numpy as np

    edge = min(edge, len(piece) // 2)
    if edge > 0:
        ramp = np.linspace(0.0, 1.0, edge, dtype=np.float32)
        piece[:edge] *= ramp
        piece[-edge:] *= ramp[::-1]
    return piece


def _lay(stem: Any, piece: Any, at: int) -> None:
    """Add `piece` into `stem` from sample `at`, what falls outside it left off."""
    begin, skip = max(0, at), max(0, -at)
    until = min(len(stem), at + len(piece))
    if until > begin:
        stem[begin:until] += piece[skip:skip + until - begin]
