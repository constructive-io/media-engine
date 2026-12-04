"""A reel as plain text: what plays, from where, framed how, over what music. Edit it and make it again.

    # tenki.reel, cut by media reel make. Change a line, then: media reel render tenki.reel
    [reel aspect:9:16 fps:30]
    [music "beds/warm-bed.mp3" from:67.04 fade-in:0.2 fade-out:1.5 loud:-14]
    [footage "~/footage/party"]

    # 0:00.00 for 2.04 s (4 beats): score 0.82; warm light, 3 faces, smooth move
    "clip-0032.mp4" 1:02.40-1:04.44 follow:centre zoom:1.2 x:0.3 y:0
    "clip-0027.mp4" 0:12.00-0:13.02 follow:centre x:-0.5 speed:0.5

A line that starts with `#` is a note, and a blank line is nothing. A word in brackets sets something for the
whole reel:

| Line | Says |
| --- | --- |
| `[reel aspect:9:16 fps:30]` | the reel's shape (9:16, 1:1, 4:5, 16:9) or `size:1080x1920`, and its frame rate |
| `[music FILE from:S fade-in:S fade-out:S loud:LUFS]` | the music, where in it to start, its fades in seconds, how loud the reel is made |
| `[footage FOLDER]` | where a shot's file is looked for when it is not a whole path |

Every other line is a shot, in the order they play: its file (in quotes when it has a space), the stretch
of it to play as `IN-OUT` (`m:ss.ss`, or seconds), then how it is framed and played:

| Key | Does |
| --- | --- |
| `follow:centre` | a window of the reel's shape, `zoom` times closer than the whole height (1 or more), placed by `x` and `y` from -1 (left, top) to 1 (right, bottom); `x:-0.4->0.2` (or `y:`) slides it from one to the other over the shot, as a camera that moves with someone |
| `follow:fit` | the whole picture, fitted inside the frame over a blur of itself |
| `speed:0.5` | plays at that speed: 0.5 is half speed (slow motion), 2 is twice |

A shot lasts `(OUT - IN) / speed` seconds, and the music runs for all of them. Paths, the words `follow`, `zoom`,
`x` and `y`, and `fit` are those of the `.conv` scripts `media shorts` writes, so a framing reads the same in both.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

#: The sizes each shape is made at.
SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}
#: What a shot's line may say, and the reel's and the music's.
SHOT_KEYS = ("follow", "zoom", "x", "y", "speed")
REEL_KEYS = ("aspect", "size", "fps")
MUSIC_KEYS = ("from", "fade-in", "fade-out", "loud")
FOLLOWS = ("centre", "fit")
#: A move, as in `x:-0.5->0.5`: from the first to the second over the shot.
ARROW = re.compile(r"->|→")


class ScriptError(ValueError):
    """A reel's script that cannot be read: each problem with its line."""


@dataclass
class Shot:
    file: str
    start: float
    end: float
    follow: str = "centre"
    zoom: float = 1.0
    x: float = 0.0
    y: float = 0.0
    speed: float = 1.0
    note: str = ""
    x_to: float | None = None
    y_to: float | None = None
    upscale: float = 1.0    # how many times its crop is blown up, as planned; not part of the script

    @property
    def seconds(self) -> float:
        return (self.end - self.start) / self.speed


@dataclass
class Reel:
    shots: list[Shot] = field(default_factory=list)
    size: tuple[int, int] = SIZES["9:16"]
    fps: float = 30.0
    music: str | None = None
    music_from: float = 0.0
    fade_in: float = 0.2
    fade_out: float = 1.5
    loud: float = -14.0
    footage: str | None = None
    header: list[str] = field(default_factory=list)
    advice: str = ""        # a word on the reel's shape from `cut.advice`; not part of the script

    @property
    def seconds(self) -> float:
        return sum(s.seconds for s in self.shots)

    def where(self, file: str, beside: str | Path | None = None) -> Path:
        """Where a shot's file is: as written when it is a whole path, else in `footage`, else beside the
        script."""
        path = Path(file).expanduser()
        if path.is_absolute():
            return path
        for root in (self.footage, beside):
            if root:
                found = Path(root).expanduser() / path
                if found.exists():
                    return found
        return Path(self.footage).expanduser() / path if self.footage else path


def clock(seconds: float) -> str:
    """Seconds as `m:ss.ss`."""
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def seconds(said: str) -> float:
    """`1:02.40`, `1:01:02.4` or `62.4` as seconds."""
    total = 0.0
    for part in said.split(":"):
        total = total * 60 + float(part)
    return total


def write(reel: Reel) -> str:
    """A reel as its script's text."""
    lines = list(reel.header)
    aspect = next((name for name, size in SIZES.items() if size == tuple(reel.size)), None)
    shape = f"aspect:{aspect}" if aspect else f"size:{reel.size[0]}x{reel.size[1]}"
    lines.append(f"[reel {shape} fps:{reel.fps:g}]")
    if reel.music:
        lines.append(f"[music {_quoted(reel.music)} from:{reel.music_from:.2f} fade-in:{reel.fade_in:g} "
                     f"fade-out:{reel.fade_out:g} loud:{reel.loud:g}]")
    if reel.footage:
        lines.append(f"[footage {_quoted(reel.footage)}]")
    for shot in reel.shots:
        lines.append("")
        if shot.note:
            lines += [f"# {line}" for line in shot.note.splitlines()]
        words = [_quoted(shot.file), f"{clock(shot.start)}-{clock(shot.end)}", f"follow:{shot.follow}"]
        if shot.follow == "centre":
            if shot.zoom != 1:
                words.append(f"zoom:{shot.zoom:.2f}".rstrip("0").rstrip("."))
            words += [f"x:{_place(shot.x, shot.x_to)}", f"y:{_place(shot.y, shot.y_to)}"]
        if shot.speed != 1:
            words.append(f"speed:{shot.speed:g}")
        lines.append(" ".join(words))
    return "\n".join(lines) + "\n"


def _place(at: float, to: float | None) -> str:
    return f"{at:.2f}->{to:.2f}" if to is not None and round(to, 2) != round(at, 2) else f"{at:.2f}"


def _quoted(text: str) -> str:
    """A path as a script writes it: bare, or in double quotes (a backslash and a quote escaped) when it has
    anything a shot's line would read otherwise."""
    if text and all(c not in text for c in " \t\"'#[]\\"):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def parse(text: str) -> Reel:
    """A reel's script read, or `ScriptError` naming every line that is wrong."""
    reel = Reel()
    wrong: list[str] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("["):
                _setting(reel, line)
            else:
                reel.shots.append(_shot(line))
        except (ValueError, KeyError) as error:
            wrong.append(f"line {number}: {error}")
    if not reel.shots and not wrong:
        wrong.append("no shots: a shot's line is FILE IN-OUT, as \"clip.mp4\" 0:12.00-0:13.50")
    if wrong:
        raise ScriptError("; ".join(wrong))
    return reel


def _words(text: str) -> list[str]:
    try:
        return shlex.split(text, comments=False, posix=True)
    except ValueError as error:
        raise ValueError(f"cannot read {text!r}: {error}") from None


def _keys(words: list[str], allowed: tuple[str, ...]) -> dict[str, str]:
    keyed = {}
    for word in words:
        key, colon, value = word.partition(":")
        if not colon or key not in allowed:
            raise ValueError(f"{word!r} is not one of {', '.join(k + ':' for k in allowed)}")
        keyed[key] = value
    return keyed


def _setting(reel: Reel, line: str) -> None:
    if not line.endswith("]"):
        raise ValueError(f"{line!r} has no closing ]")
    words = _words(line[1:-1])
    if not words:
        raise ValueError("an empty []")
    name, rest = words[0], words[1:]
    if name == "reel":
        keyed = _keys(rest, REEL_KEYS)
        if "aspect" in keyed:
            if keyed["aspect"] not in SIZES:
                raise ValueError(f"aspect is one of {', '.join(SIZES)}, not {keyed['aspect']!r}")
            reel.size = SIZES[keyed["aspect"]]
        if "size" in keyed:
            width, _, height = keyed["size"].lower().partition("x")
            reel.size = (int(width), int(height))
            if min(reel.size) < 16 or any(n % 2 for n in reel.size):
                raise ValueError(f"size is an even WIDTHxHEIGHT, as 1080x1920, not {keyed['size']!r}")
        if "fps" in keyed:
            reel.fps = float(keyed["fps"])
            if not 1 <= reel.fps <= 120:
                raise ValueError(f"fps is 1 to 120, not {keyed['fps']}")
    elif name == "music":
        if not rest or rest[0].partition(":")[0] in MUSIC_KEYS:
            raise ValueError("[music] names its file first, as [music \"bed.mp3\" from:12]")
        reel.music = rest[0]
        keyed = _keys(rest[1:], MUSIC_KEYS)
        reel.music_from = seconds(keyed.get("from", "0"))
        reel.fade_in = float(keyed.get("fade-in", reel.fade_in))
        reel.fade_out = float(keyed.get("fade-out", reel.fade_out))
        reel.loud = float(keyed.get("loud", reel.loud))
        if reel.fade_in < 0 or reel.fade_out < 0:
            raise ValueError("a fade is 0 seconds or more")
    elif name == "footage":
        if len(rest) != 1:
            raise ValueError("[footage] names one folder")
        reel.footage = rest[0]
    else:
        raise ValueError(f"[{name}] is not one of [reel], [music], [footage]")


def _shot(line: str) -> Shot:
    words = _words(line)
    if len(words) < 2:
        raise ValueError(f"a shot is FILE IN-OUT, not {line!r}")
    file, span, rest = words[0], words[1], words[2:]
    first, dash, last = span.partition("-")
    if not dash:
        raise ValueError(f"the stretch is IN-OUT, as 0:12.00-0:13.50, not {span!r}")
    try:
        start, end = seconds(first), seconds(last)
    except ValueError:
        raise ValueError(f"the stretch is IN-OUT, as 0:12.00-0:13.50, not {span!r}") from None
    if end <= start:
        raise ValueError(f"{span}: it ends before it starts")
    keyed = _keys(rest, SHOT_KEYS)
    shot = Shot(file=file, start=start, end=end)
    if "follow" in keyed:
        if keyed["follow"] not in FOLLOWS:
            raise ValueError(f"follow is one of {', '.join(FOLLOWS)}, not {keyed['follow']!r}")
        shot.follow = keyed["follow"]
    shot.zoom = float(keyed.get("zoom", 1))
    shot.x, shot.x_to = _move(keyed, "x")
    shot.y, shot.y_to = _move(keyed, "y")
    shot.speed = float(keyed.get("speed", 1))
    if not 1 <= shot.zoom <= 8:
        raise ValueError(f"zoom is 1 to 8, not {shot.zoom:g}")
    if not all(-1 <= v <= 1 for v in (shot.x, shot.y, shot.x_to or 0, shot.y_to or 0)):
        raise ValueError("x and y are -1 to 1")
    if not 0.1 <= shot.speed <= 4:
        raise ValueError(f"speed is 0.1 to 4, not {shot.speed:g}")
    return shot


def _move(keyed: dict[str, str], key: str) -> tuple[float, float | None]:
    """A place (`x:0.3`), or a move from one place to another over the shot (`x:-0.5->0.5`)."""
    said = ARROW.split(keyed.get(key, "0"))
    if len(said) > 2:
        raise ValueError(f"{key} is a place from -1 to 1, or a move from one to another ({key}:-0.5->0.5), "
                         f"not {keyed[key]!r}")
    return float(said[0]), (float(said[1]) if len(said) == 2 else None)


def load(path: str | Path) -> Reel:
    where = Path(path).expanduser()
    try:
        text = where.read_text(encoding="utf-8")
    except OSError as error:
        raise ScriptError(f"cannot read {where}: {error}") from error
    try:
        return parse(text)
    except ScriptError as error:
        raise ScriptError(f"{where.name}: {error}") from None
