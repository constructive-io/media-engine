"""Clocks and frames: a note's time and place carried from one file to another (§5, §7, §9.2).

- **A group's clock.** A member's time 0 is at `offset` in the take's clock, so take time `t` is the member's
  `t - offset`, and the member's `t` is the take's `t + offset`.
- **An output's clock.** `origin.from[].spans` pair a stretch of the output (`out`) with the stretch of a source it
  shows (`src`); a time inside one maps straight across, scaled when the two are not the same length.
- **An output's frame.** `origin.from[].frame` is the part of the source picture the output shows, as a box in
  fractions of the source: a box in the output's fractions maps into it. A crop that moves is keyframed by
  output time and read between keys in a straight line.

Mapped times are rounded to the millisecond and places to a millionth.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

Span = tuple[float, float]

#: Two pieces of a source closer than this (in seconds) run on: one stretch.
JOIN = 0.001
#: Two pieces of a source a cut shows one after the other, the second starting no more than this after the first
#: ends (in seconds), are carried back as one stretch: a short of many lines makes a note or two on its footage, not
#: one a line.
NEAR = 3.0


def seconds(text: str) -> float:
    """`1:02:03.5`, `2:10`, `75` or `75.5s` as seconds."""
    said = text.strip().rstrip("s")
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}(?:\.\d+)?", said):
        raise ValueError(f"{text!r} is not a time: write 75, 1:15 or 1:01:15.5")
    total = 0.0
    for part in said.split(":"):
        total = total * 60 + float(part)
    return total


def span(text: str) -> Span:
    """`1:00-2:10` (a stretch) or `1:00` (an instant) as [start, end] in seconds."""
    if "-" in text:
        start, end = text.split("-", 1)
        got = (seconds(start), seconds(end))
        if got[0] > got[1]:
            raise ValueError(f"{text!r} ends before it starts")
        return got
    at = seconds(text)
    return (at, at)


def clock(value: float) -> str:
    """Seconds as `M:SS.s`, or `H:MM:SS.s` past the hour."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    hours, rest = divmod(value, 3600)
    minutes, secs = divmod(rest, 60)
    tenths = f"{secs:04.1f}"
    if tenths == "60.0":
        minutes, tenths = minutes + 1, "00.0"
    if hours:
        return f"{sign}{int(hours)}:{int(minutes):02d}:{tenths}"
    return f"{sign}{int(minutes)}:{tenths}"


def stretch(when: Sequence[float] | None) -> str:
    if when is None:
        return "whole"
    if when[0] == when[1]:
        return clock(when[0])
    return f"{clock(when[0])}-{clock(when[1])}"


def ms(value: float) -> float:
    return round(value * 1000) / 1000


def frac(value: float) -> float:
    return round(value * 1_000_000) / 1_000_000


# Groups

def to_member(when: Span | None, offset: float) -> Span | None:
    """A span in the group's clock, in a member's."""
    return None if when is None else (ms(when[0] - offset), ms(when[1] - offset))


def to_group(when: Span | None, offset: float) -> Span | None:
    """A span in a member's clock, in the group's."""
    return None if when is None else (ms(when[0] + offset), ms(when[1] + offset))


# Outputs

def _pairs(source: dict[str, Any]) -> list[tuple[Span, Span]]:
    return [((float(one["out"][0]), float(one["out"][1])), (float(one["src"][0]), float(one["src"][1])))
            for one in source.get("spans") or []]


def _across(t: float, out: Span, src: Span) -> float:
    length = out[1] - out[0]
    scale = (src[1] - src[0]) / length if length > 0 else 1.0
    return src[0] + (t - out[0]) * scale


def out_to_src(when: Span | None, source: dict[str, Any]) -> list[Span] | None:
    """The stretches of one source a span of the output shows, joined where they run on or one starts within NEAR
    seconds of the end of the one before; [] when it shows none of it, None when the source has no spans (a
    picture, or a source used whole and timeless)."""
    pairs = _pairs(source)
    if not pairs:
        return None
    last_end = max(out[1] for out, _ in pairs)
    pieces: list[Span] = []
    for out, src in pairs:
        if when is None:
            got = src
        elif when[0] == when[1]:
            t = when[0]
            if not (out[0] <= t < out[1] or (t == out[1] == last_end) or (out[0] == out[1] == t)):
                continue
            mapped = _across(t, out, src)
            got = (mapped, mapped)
        else:
            start, end = max(when[0], out[0]), min(when[1], out[1])
            if start >= end:
                continue
            got = (_across(start, out, src), _across(end, out, src))
        pieces.append((ms(got[0]), ms(got[1])))
    if when is not None and when[0] == when[1]:
        pieces = pieces[:1]
    joined: list[Span] = []
    for piece in pieces:
        if joined and piece[0] != piece[1] and joined[-1][0] <= piece[0] <= joined[-1][1] + NEAR:
            joined[-1] = (joined[-1][0], max(joined[-1][1], piece[1]))
        else:
            joined.append(piece)
    return joined


def time_to_src(t: float, source: dict[str, Any]) -> float | None:
    """One time of the output in a source's clock, carried past the ends of the nearest span when it falls outside
    every span ("start two seconds earlier"). None when the source has no spans."""
    pairs = _pairs(source)
    if not pairs:
        return None
    for out, src in pairs:
        if out[0] <= t <= out[1]:
            return ms(_across(t, out, src))
    nearest = min(pairs, key=lambda pair: min(abs(t - pair[0][0]), abs(t - pair[0][1])))
    return ms(_across(t, nearest[0], nearest[1]))


def frame_at(source: dict[str, Any], t: float | None) -> list[float]:
    """The part of the source picture the output shows at output time `t`, as [x, y, w, h]."""
    frame = source.get("frame")
    if not frame:
        return [0.0, 0.0, 1.0, 1.0]
    if not isinstance(frame[0], dict):
        return [float(one) for one in frame]
    keys = frame
    if t is None or t <= keys[0]["out"]:
        return [float(one) for one in keys[0]["box"]]
    if t >= keys[-1]["out"]:
        return [float(one) for one in keys[-1]["box"]]
    for before, after in zip(keys, keys[1:]):
        if before["out"] <= t <= after["out"]:
            length = after["out"] - before["out"]
            share = (t - before["out"]) / length if length > 0 else 0.0
            return [a + (b - a) * share for a, b in zip(before["box"], after["box"])]
    return [float(one) for one in keys[-1]["box"]]


def box_to_src(box: Sequence[float], frame: Sequence[float]) -> list[float]:
    fx, fy, fw, fh = frame
    x, y, w, h = box
    return [frac(fx + x * fw), frac(fy + y * fh), frac(w * fw), frac(h * fh)]


def point_to_src(point: Sequence[float], frame: Sequence[float]) -> list[float]:
    fx, fy, fw, fh = frame
    return [frac(fx + point[0] * fw), frac(fy + point[1] * fh)]


def where_to_src(where: dict[str, Any] | None, source: dict[str, Any], at: float | None) -> dict[str, Any] | None:
    """A place in the output's picture, in a source's; None for one that cannot be carried (a face the engine found
    in the output is the output's own)."""
    if where is None:
        return None
    out: dict[str, Any] = {}
    if "box" in where:
        out["box"] = box_to_src(where["box"], frame_at(source, at))
    elif "point" in where:
        out["point"] = point_to_src(where["point"], frame_at(source, at))
    elif "track" in where:
        track = []
        for key in where["track"]:
            mapped = time_to_src(key["t"], source)
            track.append({"t": key["t"] if mapped is None else mapped,
                          "box": box_to_src(key["box"], frame_at(source, key["t"]))})
        out["track"] = track
    elif "crop" in where:
        out["crop"] = {"aspect": where["crop"]["aspect"],
                       "box": box_to_src(where["crop"]["box"], frame_at(source, at))}
    else:
        return None
    return out


def middle(when: Span | None) -> float | None:
    return None if when is None else (when[0] + when[1]) / 2
