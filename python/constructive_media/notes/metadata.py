"""What a file says of itself, said in its notes (docs/MEDIA-NOTES.md, `metadata`).

A camera writes how a photograph was taken into it (EXIF), and a recorder writes when and with what into the
container. `read(file)` gathers both into plain fields, and `note_all(target)` writes them as `metadata` notes, so a
reader of the notes needs no library to know them. Where a file was taken (GPS) is left out unless asked for: a
notes file travels with the file it is about.

Photographs are read with Pillow, when it is installed; recordings and videos with `ffprobe`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import cloud
from . import paths, store
from .notice import media_files

BY = "engine:metadata"

#: EXIF tags kept, by the field each is written as. In the base table, then in the camera's own (0x8769).
BASE = {0x010F: "make", 0x0110: "model", 0x0131: "software", 0x0132: "changed", 0x0112: "orientation",
        0x013B: "artist", 0x8298: "copyright", 0x010E: "description"}
CAMERA = {0x9003: "taken", 0x829A: "exposure", 0x829D: "aperture", 0x8827: "iso", 0x920A: "focal_length",
          0xA405: "focal_length_35mm", 0xA434: "lens", 0x9209: "flash", 0x9204: "exposure_bias",
          0xA403: "white_balance", 0x9010: "zone"}
#: Container tags kept, by the field each is written as.
TAGS = {"creation_time": "taken", "make": "make", "model": "model", "encoder": "software", "title": "title",
        "artist": "artist", "album": "album", "comment": "description", "copyright": "copyright",
        "com.apple.quicktime.make": "make", "com.apple.quicktime.model": "model",
        "com.apple.quicktime.software": "software", "com.apple.quicktime.creationdate": "taken"}
#: Container tags that say where: kept only when asked for.
PLACE_TAGS = ("location", "com.apple.quicktime.location.iso6709", "location-eng")


def _plain(value: Any) -> Any:
    """An EXIF value as JSON: a fraction as a number, bytes and nothing left out."""
    if isinstance(value, bytes):
        return None
    if isinstance(value, str):
        return value.strip(" \x00") or None
    if isinstance(value, (tuple, list)):
        kept = [_plain(one) for one in value]
        return kept if kept and all(one is not None for one in kept) else None
    if isinstance(value, bool) or isinstance(value, int):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return int(number) if number.is_integer() else round(number, 6)


def _moment(written: Any) -> Any:
    """An EXIF date (`2005:06:12 14:30:00`) as `2005-06-12T14:30:00`: the camera's own clock, with no zone."""
    text = str(written)
    if len(text) >= 19 and text[4] == text[7] == ":" and text[10] == " ":
        return f"{text[:4]}-{text[5:7]}-{text[8:10]}T{text[11:19]}"
    return written


def _degrees(parts: Any, side: Any) -> float | None:
    try:
        d, m, s = (float(one) for one in parts)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    value = d + m / 60 + s / 3600
    return round(-value if str(side).strip().upper() in ("S", "W") else value, 6)


def exif(path: Path, *, gps: bool = False) -> dict[str, Any] | None:
    """A photograph's EXIF as fields, {} when it has none, or None when Pillow is not installed."""
    try:
        from PIL import Image
    except ImportError:
        return None
    fields: dict[str, Any] = {}
    try:
        with Image.open(path) as image:
            fields["width"], fields["height"] = image.size
            found = image.getexif()
            tables = [(BASE, dict(found)), (CAMERA, dict(found.get_ifd(0x8769)))]
            place = dict(found.get_ifd(0x8825)) if gps else {}
    except Exception:  # noqa: BLE001 - a file Pillow cannot read says nothing of itself
        return {}
    for names, table in tables:
        for tag, name in names.items():
            value = _plain(table.get(tag))
            if value is not None:
                fields[name] = _moment(value) if name in ("taken", "changed") else value
    if place:
        lat, lon = _degrees(place.get(2), place.get(1)), _degrees(place.get(4), place.get(3))
        if lat is not None and lon is not None:
            fields["gps"] = {"lat": lat, "lon": lon}
            high = _plain(place.get(6))
            if isinstance(high, (int, float)):
                fields["gps"]["alt"] = -high if place.get(5) in (1, b"\x01") else high
    return fields


def container(path: Path, *, gps: bool = False) -> dict[str, Any]:
    """What a recording's or a video's container says: its tags, how long it is, and what it holds."""
    import json

    from .. import ffmpeg

    try:
        done = ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams",
                          path)
        described = json.loads(done.stdout)
    except (ffmpeg.FfmpegError, json.JSONDecodeError) as error:
        if "was not found" in str(error):
            raise
        return {}
    fields: dict[str, Any] = {}
    made = described.get("format") or {}
    try:
        fields["seconds"] = round(float(made["duration"]), 3)
    except (KeyError, TypeError, ValueError):
        pass
    if made.get("format_name"):
        fields["format"] = made["format_name"]
    for stream in described.get("streams") or []:
        if stream.get("codec_type") == "video" and "video_codec" not in fields \
                and not (stream.get("disposition") or {}).get("attached_pic"):
            fields["video_codec"] = stream.get("codec_name")
            fields["width"], fields["height"] = stream.get("width"), stream.get("height")
        if stream.get("codec_type") == "audio" and "audio_codec" not in fields:
            fields["audio_codec"] = stream.get("codec_name")
            if stream.get("sample_rate"):
                fields["sample_rate"] = int(stream["sample_rate"])
            if stream.get("channels"):
                fields["channels"] = stream["channels"]
    tags = {str(key).lower(): value for key, value in (made.get("tags") or {}).items()}
    for tag, name in TAGS.items():
        if tags.get(tag) and name not in fields:
            fields[name] = str(tags[tag]).strip()
    if gps:
        where = next((tags[tag] for tag in PLACE_TAGS if tags.get(tag)), None)
        if where:
            fields["gps"] = {"iso6709": str(where).strip()}
    return {name: value for name, value in fields.items() if value is not None}


def read(path: str | Path, *, gps: bool = False) -> tuple[str, dict[str, Any]] | None:
    """Where a file's facts were read from (`exif` or `container`) and the fields; None when nothing can read it."""
    path = Path(path)
    if paths.kind_of(path) == "photo":
        fields = exif(path, gps=gps)
        return None if fields is None else ("exif", fields)
    return "container", container(path, gps=gps)


@dataclass
class Read:
    files: int = 0
    added: int = 0
    written: list[tuple[Path, int]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def note_all(target: str | Path, *, gps: bool = False, dry: bool = False, settings: Any = None,
             say: Callable[[str], None] | None = None) -> Read:
    """Say in the notes of each picture, recording and video at `target` what the file says of itself. Run again,
    it says nothing twice; a file kept only in the cloud is never read."""
    told = Read()
    for media in media_files(target):
        told.files += 1
        if cloud.in_cloud(media):
            told.skipped.append(f"{media}: kept only in the cloud")
            continue
        found = read(media, gps=gps)
        if found is None:
            told.skipped.append(f"{media}: photographs are read with Pillow, which is not installed")
            continue
        source, fields = found
        if not fields:
            told.skipped.append(f"{media}: says nothing of itself")
            continue
        made = store.note(BY, "metadata", value={"source": source, "fields": fields})
        if dry:
            told.written.append((media, 1))
            if say:
                say(f"{media.name}: {len(fields)} fields to say ({source})")
            continue
        try:
            where, create = store.notes_file_for(media, settings=settings)
            where.parent.mkdir(parents=True, exist_ok=True)
            added = store.append_new(where, [made], create=create)
        except store.NotesError as error:
            told.skipped.append(f"{media}: {str(error).splitlines()[-1].strip()[:200]}")
            continue
        told.added += len(added)
        told.written.append((where, len(added)))
        if say:
            say(f"{media.name}: {len(fields)} fields ({source})" + ("" if added else ", already said"))
    return told
