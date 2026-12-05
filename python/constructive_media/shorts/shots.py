"""Framing a recording shot by shot, as a camera operator would.

An edited recording cuts between a slide, a wide shot of a stage and a close-up. One framing for a whole
line fits none of them: a face in the wide shot is too small to follow at the size the close-up wants, and a
slide has no face at all. So the stretch is cut where the recording cuts (`video.cuts`), and each shot is
framed on its own:

- **No face** (a slide, a screen, an empty room), or none that could be made big enough: the whole picture,
  fitted inside the frame over a blur of itself (`fit`).
- **A face too small** (shorter than SMALL of the frame's height): the frame is zoomed in until it is AIM of
  it, but never past MOST_ZOOM, and never so far that fewer than LEAST_WINDOW pixels of the recording are
  left along the frame's long side (a 1080-line recording goes to 2.25x at most, so a 9:16 short at 1920 is
  enlarged at most four times; a 720-line one to 1.5x). A face that would still be under LEAST_FACE at that zoom is not framed on: it is a speck,
  as in a slide's picture-in-picture or a face in the audience.
- **A sliver** at either end of the stretch (a cut a frame or two from its start or end): a shot of its own,
  framed on a glimpse of the faces in it (`glimpse`), or shown whole; never as the shot beside it.
- **A face big enough**: the frame is set on it and held for the shot. It moves only when the face has left
  the frame for `hold` seconds, and then eases there over EASE seconds.

Several faces in one shot: the one talking (whose mouth moves, or else whose head and hands do), else the
biggest; others about as
big that fit in the frame with it are kept in. A move at a cut costs nothing, since the picture changes
there anyway; a move inside a shot is what an operator avoids.

A face beside the one the frame is on is never left cut at the frame's edge: the frame moves by the least that
takes it out, or else in (`_clear`). Following one person told by likeness (`only`, see `likeness`), nobody else is
framed on: where they are out of view the whole picture is shown, and each shot follows them look by look, as a
handheld camera is followed, rather than held.

`frame` does all of it for a stretch of a recording; `plan` does the framing for faces already found, so it
is the same for `media shorts` (which writes what it chose into the short's script) and for
`follow:faces` in `media shorts render` (which chooses as it renders).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from .. import scratch

#: Frames looked at a second: often enough to see a mouth move.
RATE = 4.0
#: The width frames are looked at, at most.
LOOK_WIDTH = 960
#: A face shorter than this share of the frame's height is zoomed in on ...
SMALL = 0.11
#: ... until it is this share of it.
AIM = 0.15
#: The most the frame is zoomed in, whatever the recording's size.
MOST_ZOOM = 2.5
#: The fewest pixels of the recording along the frame's long side when zoomed: past that, it is enlarged too far.
LEAST_WINDOW = 480
#: A face that would be shorter than this share of the frame even zoomed in as far as allowed is not framed on.
LEAST_FACE = 0.10
#: A shot has a face when one is seen in at least this share of its looks.
PRESENT = 0.3
#: A face is in the frame while it is whole inside it with this share of the frame's half-width to spare.
EDGE = 0.1
#: How long the frame takes to ease to someone who walked out of it, in seconds.
EASE = 1.0
#: Where a face sits in a frame set on it: its middle this share of the frame's height above the frame's
#: middle, on the line a third of the way down, as a camera operator frames a head and shoulders.
RAISE = 1 / 6
#: A face whose mouth moves this much more than every other's is the one talking.
TALKING = 1.2
#: A face whose head and shoulders move this much more than every other's is the one talking.
STIRRING = 1.5
#: Another face at least this share of the followed one's height is kept in the frame when it fits.
ALONGSIDE = 0.6
#: The shortest shot: a cut sooner than this after the last is part of the same shot (a flash, a dissolve).
SHORTEST = 0.5
#: A face caught at the frame's edge is moved out of it, or into it, with this share of the picture to spare.
CLEAR = 0.015
#: Following one person by their face (`face:` on a character): how far in the frame may go on a big recording
#: (4K: a face across a stage is 3-5% of the picture's height), while LEAST_WINDOW pixels are left ...
MOST_ZOOM_FOLLOWED = 4.0
#: ... and the stretch they are out of view for (the camera turned to the room) before the whole picture is shown.
AWAY = 2.0
#: How far, in shares of the picture's width or height, the place of a face followed continuously must move
#: before the frame follows it: less is a hand's tremor, not a move.
STILL = 0.01
#: A face this near the picture's own side is cut by it: no frame shows it whole.
SIDE = 0.005
#: The shortest sliver of another shot at the edge of a stretch that is framed on its own: a frame or so.
SLIVER = 0.03


@dataclass
class Shot:
    """How one shot is framed. Times are seconds from the start of the stretch.

    `path` is where the frame is set, (from, x, y) of the middle of whoever it is on, as shares of the
    picture (their middle RAISE above the frame's): the first held from `start`, each later one eased to
    over EASE seconds. `face` is the followed face's height as a share of
    the frame's height before any zoom (0 with none)."""

    start: float
    end: float
    how: str                      # "face", "closer" (zoomed in to a small face) or "fit"
    zoom: float = 1.0
    path: list[tuple[float, float, float]] = field(default_factory=list)
    face: float = 0.0
    why: str = ""
    #: Followed continuously, look by look (a handheld camera, a person on the move), rather than held.
    flow: bool = False

    def told(self) -> dict[str, Any]:
        return {"start": round(float(self.start), 3), "end": round(float(self.end), 3), "how": self.how,
                "zoom": float(self.zoom), "path": [[round(float(a), 3), round(float(x), 4), round(float(y), 4)]
                                                   for a, x, y in self.path],
                "face": round(float(self.face), 4), "why": self.why}


def most_zoom(window: tuple[float, float], most: float = MOST_ZOOM) -> float:
    """How far in the frame may zoom: `most` (MOST_ZOOM), and no further than leaves LEAST_WINDOW pixels of the
    recording along its long side."""
    return max(1.0, min(most, max(window) / LEAST_WINDOW))


def cuts(source: str | Path, first: float, seconds: float) -> list[float]:
    """Where the recording cuts between `first` and `first + seconds`, in seconds from `first`; none when it
    cannot be read or numpy is missing."""
    try:
        from ..video import cuts as finder
        from ..video import pixels
    except ImportError:
        return []
    shown = ffmpeg.probe(source)
    if shown is None or not shown.width or not shown.height:
        return []
    fps = shown.fps if shown.fps and 1.0 <= shown.fps <= 120.0 else 25.0
    width = min(finder.ANALYSIS_WIDTH, int(shown.width))
    height = max(2, round(width * int(shown.height) / int(shown.width) / 2) * 2)
    # Looked at from a little before the stretch: a cut is only seen after a calm, so one a frame or two into the
    # stretch would be missed without the calm before it.
    before = min(first, SHORTEST + 2 / fps)
    stream = (pixels.image(raw, width, height)
              for raw in ffmpeg.frames(source, fps=fps, size=(width, height), start_s=first - before,
                                       seconds=seconds + before))
    starts, _ = finder.cuts(stream, threshold=finder.DEFAULT_THRESHOLD, min_frames=max(1, round(SHORTEST * fps)))
    return [round(s / fps - before, 3) for s in starts if 0 < s / fps - before < seconds]


def edges(cut_at: Sequence[float], seconds: float) -> list[tuple[float, float]]:
    """The shots of a stretch `seconds` long that cuts at `cut_at`: none shorter than SHORTEST inside it (a flash, a
    dissolve), but a sliver at either end, as when a line starts or ends a frame or two from a cut, is a shot of its
    own (SLIVER or longer), so it is not framed as the shot beside it is."""
    inside = [at for at in sorted(cut_at) if SLIVER <= at <= seconds - SLIVER]
    first = [at for at in inside if at < SHORTEST][-1:]
    last = [at for at in inside if at > seconds - SHORTEST][:1]
    kept = [0.0, *first]
    for at in inside:
        if at - kept[-1] >= SHORTEST and seconds - at >= SHORTEST:
            kept.append(at)
    kept += [at for at in last if at > kept[-1]]
    return [(a, b) for a, b in zip(kept, [*kept[1:], seconds])]


def sliver(shot: tuple[float, float]) -> bool:
    """Whether a shot is a sliver at the edge of a stretch, shorter than SHORTEST."""
    return shot[1] - shot[0] < SHORTEST


def look(source: str | Path, first: float, seconds: float, finder: Any, *, rate: float = RATE,
         settings: Settings | None = None, look_width: int | None = None) -> list[list[Any]]:
    """The faces in frames pulled `rate` times a second from a stretch, each told from the others (a track)
    and with how much its mouth moved since that face's last look (`reframe`'s). Frames are looked at `look_width`
    (LOOK_WIDTH) wide at most: a small face in a big picture is only found at its full size."""
    if finder is None:
        return [[] for _ in range(max(1, int(seconds * rate)))]
    from PIL import Image

    from .. import reframe
    from ..video import pixels

    shown = ffmpeg.probe(source)
    if shown is None or not shown.width:
        return []
    from . import _shown_size

    width, height = _shown_size(Path(source), shown)
    look_w = min(width, LOOK_WIDTH if look_width is None else look_width)
    look_h = max(2, round(look_w * height / width / 2) * 2)
    looks, before = [], None
    with scratch.folder("shots", settings=settings) as work:
        for index, raw in enumerate(ffmpeg.frames(source, fps=rate, size=(look_w, look_h), start_s=first,
                                                  seconds=seconds)):
            frame = pixels.image(raw, look_w, look_h)
            grey = frame.mean(axis=2)
            picture = Image.fromarray(frame)
            try:
                if hasattr(finder, "faces"):
                    found = finder.faces(picture)
                else:
                    held = Path(work) / f"{index}.png"
                    picture.save(held)
                    found = finder.find([held])[0]
            except Exception:   # noqa: BLE001 - a frame that cannot be looked at has no one in it
                found = []
            seen = []
            for f in found:
                one = reframe.Seen(f.x, f.y, f.w, f.h, numbers=getattr(f, "embedding", None),
                                   patch=reframe._mouth(frame, f))
                one.stir = _stir(grey, before, f) if before is not None else None
                seen.append(one)
            looks.append(seen)
            before = grey
    reframe._tracks(looks)
    reframe._mouths(looks)
    known: set[int] = set()
    for faces in looks:
        for one in faces:
            # A face's first look has nothing to compare its mouth with: it says nothing of who is talking.
            if one.track not in known:
                one.patch = None
                known.add(one.track)
    return looks


def _stir(grey: Any, before: Any, face: Any) -> float:
    """How much the picture changed since the last look over a face and the shoulders under it: someone
    talking moves their head and hands; someone listening mostly does not, mouth hidden by a microphone or not."""
    height, width = grey.shape
    x0, x1 = int(max(face.x - face.w * 0.5, 0) * width), int(min(face.x + face.w * 1.5, 1) * width)
    y0, y1 = int(max(face.y, 0) * height), int(min(face.y + face.h * 2, 1) * height)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return 0.0
    return float(abs(grey[y0:y1, x0:x1] - before[y0:y1, x0:x1]).mean())


def plan(looks: Sequence[Sequence[Any]], rate: float, shots: Sequence[tuple[float, float]],
         picture: tuple[int, int], window: tuple[float, float], *, subject: Sequence[int] | None = None,
         hold: float = 1.0, talker: bool = True, only: str | None = None,
         glimpses: dict[tuple[float, float], Sequence[Any]] | None = None) -> list[Shot]:
    """Each shot framed from the faces in its looks (look k at k / rate seconds). `window` is the frame's size
    in the picture's pixels before any zoom. With `subject` (tracks), those faces are followed where they are
    seen; elsewhere, as without. Without `talker`, a shot of several faces is on the biggest, not the one
    talking. A sliver no look fell in is framed on its glimpse (`glimpse`), when it has one.

    With `only` (whose face `subject` is, told by likeness), nobody else is framed on: a shot, or a stretch of
    AWAY seconds or more inside one, where they are not seen is the whole picture ("not in view"), and the frame
    may go as far in as MOST_ZOOM_FOLLOWED where the recording is big enough."""
    reach = most_zoom(window, MOST_ZOOM_FOLLOWED if only else MOST_ZOOM)
    settle = max(1, round(hold * rate))
    if only and subject:
        shots = _away(looks, rate, shots, set(subject))
    out = []
    for start, end, away in ((*shot, False) if len(shot) == 2 else shot for shot in shots):
        mine = [(k / rate, look) for k, look in enumerate(looks) if start <= k / rate < end]
        if not mine and sliver((start, end)):
            # A sliver no look fell in: the shot beside it is another camera's, so its faces say nothing here.
            seen = (glimpses or {}).get((start, end))
            if seen is None:
                out.append(Shot(start, end, "fit", why="a sliver of another shot, not looked at"))
                continue
            mine = [(start, seen)]
        if not mine and looks:
            middle = min(len(looks) - 1, max(0, int((start + end) / 2 * rate)))
            mine = [(start, looks[middle])]
        theirs = [s for _, look in mine for s in look if getattr(s, "track", -1) in (subject or ())]
        if only and (away or not theirs):
            out.append(Shot(start, end, "fit", why=f"{only} not in view"))
            continue
        if only and sum(_at_side(s) for s in theirs) * 2 > len(theirs):
            # Their face is cut by the picture's own side, as in a close-up of someone across the table: no frame
            # shows it whole, so the shot is on a face it can show whole, or else the whole picture.
            whole = [(at, [s for s in look if not _at_side(s) and getattr(s, "track", -1) not in subject])
                     for at, look in mine]
            shot = _one(start, end, whole, picture, window, most_zoom(window), settle, None, talker)
            shot.why = f"{only}'s face is cut by the picture's side; " + (shot.why or "the whole picture")
            out.append(shot)
            continue
        out.append(_one(start, end, mine, picture, window, reach, settle, subject, talker, flow=bool(only), only=only))
    return out


def _at_side(seen: Any) -> bool:
    """Whether a face is cut by the picture's own left or right side."""
    return seen.x < SIDE or seen.x + seen.w > 1 - SIDE


def _away(looks: Sequence[Sequence[Any]], rate: float, shots: Sequence[tuple[float, float]],
          subject: set[int]) -> list[tuple[float, float, bool]]:
    """Shots cut again where the one followed is out of view for AWAY seconds or more, each said to be away or not."""
    out: list[tuple[float, float, bool]] = []
    for start, end in shots:
        marks = [(k / rate, any(getattr(s, "track", -1) in subject for s in look))
                 for k, look in enumerate(looks) if start <= k / rate < end]
        pieces: list[list[Any]] = []
        # Each piece is measured inside the shot: a last look's reach past its end is no time out of view.
        for at, there in marks:
            if pieces and pieces[-1][2] == (not there):
                pieces[-1][1] = min(at + 1 / rate, end)
            else:
                pieces.append([at, min(at + 1 / rate, end), not there])
        # Out of view only for a moment (a head turned, a face missed) is still in view.
        kept: list[list[Any]] = []
        for piece in pieces:
            if piece[2] and piece[1] - piece[0] < AWAY and len(pieces) > 1:
                piece[2] = False
            if kept and kept[-1][2] == piece[2]:
                kept[-1][1] = piece[1]
            else:
                kept.append(piece)
        if not kept:
            out.append((start, end, False))
            continue
        kept[0][0], kept[-1][1] = start, end
        for a, b in zip(kept, kept[1:]):
            a[1] = b[0]
        out += [(a, b, away) for a, b, away in kept if b > a]
    return out


def glimpse(source: str | Path, first: float, shots: Sequence[tuple[float, float]], looks: Sequence[Any], rate: float,
            finder: Any, settings: Settings | None = None) -> dict[tuple[float, float], Sequence[Any]]:
    """The faces in one frame from the middle of each sliver (`sliver`) no look fell in, so it is framed on what is
    in it, not shown whole."""
    out: dict[tuple[float, float], Sequence[Any]] = {}
    for start, end in shots:
        if not sliver((start, end)) or any(start <= k / rate < end for k in range(len(looks))):
            continue
        try:
            seen = look(source, first + (start + end) / 2, 1 / 50, finder, rate=50, settings=settings)
        except Exception:   # noqa: BLE001 - a frame that cannot be looked at: the sliver is shown whole
            continue
        if seen:
            out[(start, end)] = seen[0]
    return out


def _size(seen: Any, picture: tuple[int, int], window: tuple[float, float]) -> float:
    """A face's height as a share of the frame's height, before any zoom."""
    return seen.h * picture[1] / window[1]


def _one(start: float, end: float, mine: Sequence[tuple[float, Sequence[Any]]], picture: tuple[int, int],
         window: tuple[float, float], reach: float, settle: int, subject: Sequence[int] | None,
         talker: bool = True, flow: bool = False, only: str | None = None) -> Shot:
    """One shot framed. With `flow`, the one followed (`subject`) is followed look by look, as a camera operator
    follows someone through a handheld shot, rather than held until they leave the frame. With `only` (the one
    followed, told by likeness), a shot where their face is too small to frame on is the whole picture: nobody
    else is framed on in their place."""
    usable = [(at, [s for s in look if _size(s, picture, window) * reach >= LEAST_FACE]) for at, look in mine]
    seen = sum(1 for _, faces in usable if faces)
    if not mine or seen < PRESENT * len(mine):
        small = any(look for _, look in mine)
        return Shot(start, end, "fit", why="faces too small to frame on" if small else "no face")
    tracks: dict[int, list[tuple[float, Any]]] = {}
    for at, faces in usable:
        for s in faces:
            tracks.setdefault(getattr(s, "track", -1), []).append((at, s))
    wanted = [t for t in (subject or ()) if t in tracks]
    if only and subject and not wanted:
        return Shot(start, end, "fit", why=f"{only}'s face too small to frame on")
    if wanted:
        chosen, why = wanted, "the one followed"
    else:
        main, why = _main(tracks, len(mine), talker)
        chosen = [main]
    follow = sorted((pair for t in chosen for pair in tracks[t]), key=lambda pair: pair[0])
    size = float(statistics.median(_size(s, picture, window) for _, s in follow))
    zoom = 1.0
    if size < SMALL:
        # In tenths, so the script reads plainly, and never past what the recording can bear.
        zoom = max(1.0, math.floor(min(AIM / size, reach) * 10) / 10)
    how = "closer" if zoom > 1.0 else "face"
    half_w = window[0] / picture[0] / zoom / 2
    half_h = window[1] / picture[1] / zoom / 2
    # Others about as big, that fit in the frame with whoever it is on, are kept in it.
    others = [t for t in tracks if t not in chosen and len(tracks[t]) >= PRESENT * len(mine)
              and statistics.median(_size(s, picture, window) for _, s in tracks[t]) >= ALONGSIDE * size]
    group = list(chosen)
    for t in others:
        side = [s for t2 in [*group, t] for _, s in tracks[t2]]
        if max(s.x + s.w for s in side) - min(s.x for s in side) <= 2 * half_w * (1 - EDGE):
            group.append(t)
    centres = []
    for at, faces in usable:
        here = [s for s in faces if getattr(s, "track", -1) in group]
        if here:
            left, right = min(s.x for s in here), max(s.x + s.w for s in here)
            lead = max((s for s in here if getattr(s, "track", -1) in chosen), key=lambda s: s.h, default=here[0])
            centres.append((at, (left + right) / 2, lead.y + lead.h / 2, (right - left) / 2, lead.h / 2))
    if flow:
        path = _flowing(centres, half_w, half_h)
        return Shot(start, end, how, zoom, [(max(at, start) if n == 0 else at, x, y) for n, (at, x, y) in enumerate(path)]
                    or [(start, 0.5, 0.5)], size, why + ("; its face " + f"{size:.0%} of the frame's height, so zoomed "
                                                        f"{zoom:g}x" if zoom > 1.0 else "") + ", followed as it moves",
                    flow=True)
    path = _held(centres, half_w, half_h, settle)
    # Anyone else whose face the frame would cut at its edge is moved out of it, or into it.
    beside = [_box(tracks[t]) for t in tracks if t not in group and len(tracks[t]) >= PRESENT * len(mine)]
    kept = [_box(tracks[t]) for t in group]
    path = [(at, _clear(x, half_w, kept, beside), y) for at, x, y in path]
    if len(group) > 1:
        why += f", with {len(group) - 1} more beside"
    if zoom > 1.0:
        why += f"; its face {size:.0%} of the frame's height, so zoomed {zoom:g}x"
    return Shot(start, end, how, zoom, [(max(at, start) if n == 0 else at, x, y) for n, (at, x, y) in enumerate(path)]
                or [(start, 0.5, 0.5)], size, why)


def _box(pairs: Sequence[tuple[float, Any]]) -> tuple[float, float]:
    """Where a face is across a shot, left to right, as shares of the picture's width: the middle of its looks."""
    return (float(statistics.median(s.x for _, s in pairs)), float(statistics.median(s.x + s.w for _, s in pairs)))


def _clear(x: float, half_w: float, kept: Sequence[tuple[float, float]], beside: Sequence[tuple[float, float]]) -> float:
    """Where the frame's middle goes so that no face is cut at its edge: a face `beside` the ones it is on (`kept`)
    that the frame would cut in two is moved out of it, or else into it, by the least that keeps those it is on
    whole inside. Where neither can be done, it stays."""
    if half_w >= 0.499:
        return x
    left = min((a for a, _ in kept), default=x)
    right = max((b for _, b in kept), default=x)
    for _ in range(3):
        cut = [(a, b) for a, b in beside if a < x - half_w < b or a < x + half_w < b]
        if not cut:
            break
        a, b = cut[0]
        moves = [b + CLEAR - (x - half_w), a - CLEAR - (x + half_w)]          # out of it, past its edge
        moves += [a - CLEAR - (x - half_w), b + CLEAR - (x + half_w)]         # into it, with room
        fits = [m for m in moves if half_w <= x + m <= 1 - half_w
                and left >= x + m - half_w + CLEAR and right <= x + m + half_w - CLEAR
                and not any(c < x + m - half_w < d or c < x + m + half_w < d for c, d in beside if (c, d) != (a, b))]
        if not fits:
            break
        x += min(fits, key=abs)
    return x


def _talker(tracks: dict[int, list[tuple[float, Any]]]) -> int | None:
    """The one talking, when it can be told: the face whose mouth moves clearly the most, or else the one
    whose head and shoulders move clearly the most (STIRRING times the next)."""
    # The first look of a shot compares it with the shot before: a cut, not someone moving.
    first = min((at for pairs in tracks.values() for at, _ in pairs), default=0.0)
    tracks = {t: [(at, s) for at, s in pairs if at > first] for t, pairs in tracks.items()}
    for measure, lead in ((lambda s: getattr(s, "mouth", 0.0) if getattr(s, "patch", None) is not None else None,
                           TALKING),
                          (lambda s: getattr(s, "stir", None), STIRRING)):
        moving = []
        for t, pairs in tracks.items():
            values = [v for v in (measure(s) for _, s in pairs) if v is not None]
            if len(values) >= 3:
                moving.append((sum(values) / len(values), t))
        moving.sort(reverse=True)
        if len(moving) > 1 and moving[0][0] > 0 and moving[0][0] >= lead * moving[1][0]:
            return moving[0][1]
    return None


def _main(tracks: dict[int, list[tuple[float, Any]]], looks: int, talker: bool = True) -> tuple[int, str]:
    """Whom a shot is on, and why: the face talking, else the biggest of those seen in much of it."""
    present = {t: pairs for t, pairs in tracks.items() if len(pairs) >= PRESENT * looks} or tracks
    if len(present) == 1:
        return next(iter(present)), "the only face"
    talking = _talker(present) if talker else None
    if talking is not None:
        return talking, "the one talking"
    return (max(present, key=lambda t: statistics.median(s.h for _, s in present[t])),
            "the biggest face (who is talking could not be told)")


def _flowing(centres: Sequence[tuple[float, float, float, float, float]], half_w: float,
             half_h: float) -> list[tuple[float, float, float]]:
    """Where the frame is set through a shot followed look by look: the middle of the three looks around each (so
    a face found off for a look does not jolt it), kept inside the picture, and a new place only when it has moved
    STILL or more. The middle never leaves the face of that look outside the frame: two looks far apart are two
    places, not one between them that holds neither."""
    out: list[tuple[float, float, float]] = []
    for n, (at, cx, cy, wide, tall) in enumerate(centres):
        near = centres[max(0, n - 1):n + 2]
        room_x, room_y = max(half_w * (1 - EDGE) - wide, 0.0), max(half_h * (1 - EDGE) - tall, 0.0)
        x = min(max(float(statistics.median(c[1] for c in near)), cx - room_x), cx + room_x)
        x = min(max(x, half_w), 1 - half_w)
        y = min(max(float(statistics.median(c[2] for c in near)), cy - room_y), cy + room_y)
        # A move under STILL is a tremor, left out, while where the frame already is still holds this look's face.
        if out and abs(x - out[-1][1]) < STILL and abs(y - out[-1][2]) < STILL \
                and abs(out[-1][1] - cx) + wide <= half_w and abs(out[-1][2] - cy) + tall <= half_h:
            continue
        out.append((at, x, y))
    return out


def _held(centres: Sequence[tuple[float, float, float, float, float]], half_w: float, half_h: float,
          settle: int) -> list[tuple[float, float, float]]:
    """Where the frame is set through a shot, as (from, x, y) of whoever it is on: still while they stay whole
    inside it, moved when they have been out of it `settle` looks running. Each hold is the middle of the
    looks it covers, so a sway does not move it."""
    if not centres:
        return []
    across, down = half_w < 0.499, half_h < 0.499

    def framed(stay: Sequence[tuple[float, float, float, float, float]]) -> tuple[float, float]:
        x = float(statistics.median(c[1] for c in stay))
        return min(max(x, half_w), 1 - half_w), float(statistics.median(c[2] for c in stay))

    def inside(c: tuple[float, float, float, float, float], at: tuple[float, float]) -> bool:
        middle = min(max(at[1] + RAISE * 2 * half_h, half_h), 1 - half_h)
        ok_x = not across or abs(c[1] - at[0]) <= half_w * (1 - EDGE) - c[3]
        ok_y = not down or abs(c[2] - middle) <= half_h * (1 - EDGE) - c[4]
        return ok_x and ok_y

    stays: list[list[Any]] = [[centres[0]]]
    held = framed(centres[: max(settle, 2)])
    starts = [centres[0][0]]
    out = 0
    for n, c in enumerate(centres[1:], start=1):
        if inside(c, held):
            out = 0
            stays[-1].append(c)
            continue
        out += 1
        if out >= settle:
            first = n - settle + 1
            stays.append(list(centres[first:n + 1]))
            held = framed(centres[first:first + max(settle, 2)])
            starts.append(centres[first][0])
            out = 0
    # Each hold is where the middle of what it covered was, now that it is known.
    return [(at, *framed(stay)) for at, stay in zip(starts, stays)]


def frame(source: str | Path, first: float, seconds: float, *, picture: tuple[int, int],
          window: tuple[float, float], finder: Any, settings: Settings | None = None,
          hold: float = 1.0, talker: bool = True, glance: bool = False) -> list[Shot]:
    """The shots of a stretch of a recording, each framed: where it cuts, the faces in it, and what each
    shot is framed on. With `glance`, a stretch with no cut is first looked at once a second, and when that
    finds one face big enough, that is the answer (a single `face` shot, roughly placed): enough to know that
    one framing fits it all, for a fraction of the looking."""
    cut_at = cuts(source, first, seconds)
    shots = edges(cut_at, seconds)
    if glance and len(shots) == 1:
        rough = plan(look(source, first, seconds, finder, rate=1.0, settings=settings), 1.0, shots, picture,
                     window, hold=hold, talker=False)
        if rough[0].how in ("face", "fit"):
            return rough
    looks = look(source, first, seconds, finder, settings=settings)
    return plan(looks, RATE, shots, picture, window, hold=hold, talker=talker,
                glimpses=glimpse(source, first, shots, looks, RATE, finder, settings))


def literal(shot: Shot, picture: tuple[int, int], window: tuple[float, float],
            point: tuple[float, float, float] | None = None) -> dict[str, Any]:
    """A shot's framing as a script writes it with nothing left to find: `follow:fit`, or `follow:centre`
    with its zoom and where in the room the frame sits (`x`, `y`, from -1 to 1)."""
    if shot.how == "fit":
        return {"follow": "fit"}
    width, height = picture
    _, cx, cy = point or shot.path[0]
    wr, hr = window[0] / shot.zoom, window[1] / shot.zoom
    cy = cy + RAISE * hr / height

    def room(at: float, side: int, seen: float) -> float:
        spare = (side - seen) / 2
        return 0.0 if spare < 1 else round(min(max((float(at) * side - side / 2) / spare, -1.0), 1.0), 2)

    return {"follow": "centre", "zoom": float(shot.zoom), "x": room(cx, width, wr), "y": room(cy, height, hr)}


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def told(shots: Sequence[Shot], origin: float = 0.0) -> str:
    """Shots in a few words: `fit 0:00.00-0:10.91; closer 1.9x 0:10.91-0:41.15`."""
    out = []
    for s in shots:
        what = f"closer {s.zoom:g}x" if s.how == "closer" else s.how
        out.append(f"{what} {clock(origin + s.start)}-{clock(origin + s.end)}")
    return "; ".join(out)

