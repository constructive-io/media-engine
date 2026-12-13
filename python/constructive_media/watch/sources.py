"""Where a camera's recordings come from.

A camera's `source` says how its footage is reached:

- `files`    clips are handed to the engine (`media watch add`); nothing is fetched.
- `frigate`  a Frigate recorder (an open-source NVR, MIT) is asked over its
             HTTP API for what it recorded and for a clip of any stretch of it.

How to reach a recorder is kept in the camera's `meta`, in this database:
`url`, the API's address (`http://127.0.0.1:5000` by default), and
optionally `via`, a command that is given the address as its last argument
and prints what is there, for a recorder that is only reachable through
another machine (`["ssh", "a-host", "curl", "-s"]`; for ssh, which hands its
arguments to a shell, the address is quoted). No credentials are
needed for Frigate's internal API, and none are kept here.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from . import Camera, WatchError


@dataclass(frozen=True)
class Event:
    """Something a recorder's own detector saw: what, on which camera, from when to when."""

    id: str
    camera: str
    label: str
    start: datetime
    end: datetime
    score: float = 0.0
    snapshot: bool = False


@dataclass(frozen=True)
class Segment:
    """A stretch a recorder kept, and how much moved in it (0 when it does not say)."""

    start: datetime
    end: datetime
    motion: int = 0


class Source(Protocol):
    def segments(self, camera: Camera, after: datetime, before: datetime) -> list[Segment]:
        """What the recorder kept of this camera between two moments, in order."""
        ...

    def clip(self, camera: Camera, start: datetime, end: datetime, target: Path) -> Path:
        """A clip of the camera from one moment to another, written to `target`."""
        ...

    def frame(self, camera: Camera, moment: datetime, target: Path) -> Path:
        """One full-size picture from the camera's recording at a moment, written to `target`."""
        ...

    def events(self, camera: Camera, after: datetime, before: datetime, label: str = "person") -> list[Event]:
        """What the recorder's own detector saw of `label` on this camera, in order; empty if it detects nothing."""
        ...


class Frigate:
    """A Frigate recorder's HTTP API."""

    def __init__(self, meta: dict[str, Any], *, timeout: float = 300.0) -> None:
        self.url = str(meta.get("url") or "http://127.0.0.1:5000").rstrip("/")
        via = meta.get("via")
        self.via = list(via.split() if isinstance(via, str) else via or [])
        # ssh joins what it is given into one line for a shell on the other machine, where an
        # address's ? and & mean something else; for it, and when `quote` says so, it is quoted.
        self.quote = bool(meta.get("quote", bool(self.via) and Path(self.via[0]).name == "ssh"))
        self.timeout = timeout

    def get(self, path: str) -> bytes:
        address = self.url + path
        if self.via:
            if shutil.which(self.via[0]) is None:
                raise WatchError(f"the program {self.via[0]!r} the recorder is reached through is not installed")
            done = subprocess.run([*self.via, shlex.quote(address) if self.quote else address], capture_output=True, timeout=self.timeout, check=False)
            if done.returncode != 0:
                raise WatchError(f"the recorder did not answer for {path.split('?')[0]}: "
                                 f"{done.stderr.decode(errors='replace').strip()[:300]}")
            return done.stdout
        try:
            with urllib.request.urlopen(address, timeout=self.timeout) as answer:
                return answer.read()
        except OSError as error:
            raise WatchError(f"the recorder did not answer for {path.split('?')[0]}: {error}") from error

    def segments(self, camera: Camera, after: datetime, before: datetime) -> list[Segment]:
        raw = self.get(f"/api/{camera.called}/recordings?after={after.timestamp():.0f}&before={before.timestamp():.0f}")
        try:
            rows = json.loads(raw or b"[]")
        except ValueError as error:
            raise WatchError(f"the recorder's list of recordings for {camera.slug} could not be read") from error
        if isinstance(rows, dict):
            raise WatchError(f"the recorder said: {rows.get('message') or rows}")
        found = [Segment(datetime.fromtimestamp(float(row["start_time"]), UTC),
                         datetime.fromtimestamp(float(row["end_time"]), UTC),
                         int(row.get("motion") or 0)) for row in rows]
        return sorted(found, key=lambda segment: segment.start)

    def clip(self, camera: Camera, start: datetime, end: datetime, target: Path) -> Path:
        data = self.get(f"/api/{camera.called}/start/{start.timestamp():.3f}/end/{end.timestamp():.3f}/clip.mp4")
        if len(data) < 1024 or data[:1] == b"{":
            raise WatchError(f"the recorder had no clip of {camera.slug} from {start:%H:%M:%S} to {end:%H:%M:%S}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def frame(self, camera: Camera, moment: datetime, target: Path) -> Path:
        data = self.get(f"/api/{camera.called}/recordings/{moment.timestamp():.3f}/snapshot.jpg")
        if data[:2] != b"\xff\xd8":
            raise WatchError(f"the recorder had no picture of {camera.slug} at {moment:%H:%M:%S}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def events(self, camera: Camera, after: datetime, before: datetime, label: str = "person") -> list[Event]:
        raw = self.get(f"/api/events?cameras={camera.called}&labels={label}&after={after.timestamp():.0f}"
                       f"&before={before.timestamp():.0f}&limit=10000")
        try:
            rows = json.loads(raw or b"[]")
        except ValueError as error:
            raise WatchError(f"the recorder's events for {camera.slug} could not be read") from error
        if isinstance(rows, dict):
            raise WatchError(f"the recorder said: {rows.get('message') or rows}")
        found = []
        for row in rows:
            start = datetime.fromtimestamp(float(row["start_time"]), UTC)
            end = datetime.fromtimestamp(float(row.get("end_time") or row["start_time"]), UTC)
            found.append(Event(str(row["id"]), camera.slug, str(row.get("label") or label), start, max(end, start),
                               float(row.get("top_score") or row.get("score") or 0.0), bool(row.get("has_snapshot"))))
        return sorted(found, key=lambda event: event.start)


def source(camera: Camera) -> Source:
    """What fetches this camera's recordings."""
    if camera.source == "frigate":
        return Frigate(camera.meta)
    if camera.source == "files":
        raise WatchError(f"{camera.slug}'s clips are handed over as files (`media watch add`); "
                         "there is no recorder to fetch from")
    raise WatchError(f"{camera.slug} is reached through {camera.source!r}, which this engine does not know")


def busiest(segments: list[Segment], count: int) -> list[Segment]:
    """The `count` segments in which the most moved, in time order."""
    chosen = sorted(segments, key=lambda segment: -segment.motion)[:count]
    return sorted(chosen, key=lambda segment: segment.start)
