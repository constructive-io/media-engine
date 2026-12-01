"""Making the cut: the sound sample by sample, the picture frame by frame, kept in step.

Sound is joined in numpy with an equal-power crossfade centred on each cut, so the cut is
exactly as long as what is kept. The picture can only be cut on a frame, so each picture
cut is put on the frame that keeps the picture's running length nearest the sound's: the
two never drift apart by more than one frame, however many cuts there are.

Each join of the picture is a hard cut or a 3-frame dissolve. A shot can also be shown
closer (a punch-in, `framing`), so a jump reads as a change of camera. A morph cut
(experimental) puts frames made by the engine's `interpolation` slot in place of three
real ones on each side. Long recordings are made in
groups of joins, each group encoded from its own stretch of the source, and the groups
put end to end where nothing was cut.
"""

from __future__ import annotations

import math
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

import numpy as np

from .framing import Punch
from .media import Probe, run, write_wav
from .plan import RING_S, Cut, kept

GROUP = 24
DISSOLVE_FRAMES = 3
#: Real frames a morph cut replaces on each side of a cut.
MORPH_FRAMES = 3


def sound(source: np.ndarray, rate: int, cuts: Sequence[Cut]) -> np.ndarray:
    """The recording with the cuts taken out, crossfaded at every join."""
    spans = kept(cuts, len(source) / rate)
    by_start = {round(c.end, 6): c for c in cuts}
    pieces: list[np.ndarray] = []
    for n, (a, b) in enumerate(spans):
        ia, ib = int(round(a * rate)), int(round(b * rate))
        piece = source[ia:ib].copy()
        if n and pieces:
            cut = by_start.get(round(a, 6))
            half = int((cut.crossfade if cut else 0.02) * rate / 2)
            # The tail of the previous piece runs on `half` samples into the cut, and this
            # piece begins `half` samples early; the two overlap for 2 * half samples.
            prev_end = int(round(spans[n - 1][1] * rate))
            tail = source[prev_end: prev_end + half]
            head = source[max(0, ia - half): ia]
            m = min(len(tail), len(head))
            if cut is not None and cut.ring and not cut.voiced:
                # The word was still sounding: what came after it runs on under the pause, dying
                # away 30 dB over RING_S, as the hall would have let it.
                n_ring = int(RING_S * rate)
                ring = source[prev_end: prev_end + n_ring].astype(np.float64)
                n_ring = min(len(ring), len(piece))
                decay = np.exp(-np.arange(n_ring) / (n_ring / 3.45))[:, None] if piece.ndim > 1 else \
                    np.exp(-np.arange(n_ring) / (n_ring / 3.45))
                piece = piece.astype(np.float64)
                f = min(int(0.005 * rate), n_ring)
                piece[:f] *= np.linspace(0, 1, f, endpoint=False)[:, None] if piece.ndim > 1 else np.linspace(0, 1, f, endpoint=False)
                piece[:n_ring] += ring[:n_ring] * decay
                pieces.append(piece.astype(source.dtype))
                continue
            if cut is not None and cut.voiced:
                # In step: the two waveforms match, so a straight (equal-gain) crossfade, no swell.
                if m and len(pieces[-1]) >= m and len(piece) >= m:
                    x = np.linspace(0, 1, 2 * m, endpoint=False)
                    fade_out, fade_in = (1 - x)[:, None], x[:, None]
                    if piece.ndim == 1:
                        fade_out, fade_in = fade_out[:, 0], fade_in[:, 0]
                    mixed = np.concatenate([pieces[-1][-m:], tail[:m]]) * fade_out + \
                        np.concatenate([head[-m:], piece[:m]]) * fade_in
                    pieces[-1] = np.concatenate([pieces[-1][:-m], mixed[:m]])
                    piece = np.concatenate([mixed[m:], piece[m:]])
                pieces.append(piece)
                continue
            if m and len(pieces[-1]) >= m and len(piece) >= m:
                x = np.linspace(0, math.pi / 2, 2 * m, endpoint=False)
                fade_out, fade_in = np.cos(x)[:, None], np.sin(x)[:, None]
                a_part = np.concatenate([pieces[-1][-m:], tail[:m]])
                b_part = np.concatenate([head[-m:], piece[:m]])
                mixed = a_part * fade_out + b_part * fade_in
                pieces[-1] = np.concatenate([pieces[-1][:-m], mixed[:m]])
                piece = np.concatenate([mixed[m:], piece[m:]])
        pieces.append(piece)
    return np.concatenate(pieces) if pieces else source[:0]


@dataclass
class Shot:
    """A kept stretch of picture, in source frames, and how it joins the one before."""

    first: int
    last: int  # exclusive
    dissolve: bool = False
    #: A clip of made frames that joins the shot before to this one (a morph cut), if any.
    morph: Path | None = None
    #: Shown closer: this crop of the frame, made full size.
    punch: Punch | None = None


def shots(cuts: Sequence[Cut], total: float, fps: Fraction, dissolve_at: set[int] | None = None) -> list[Shot]:
    """Kept stretches on frame boundaries, chosen so the picture keeps time with the sound."""
    spans = kept(cuts, total)
    frame = 1 / float(fps)
    out: list[Shot] = []
    audio_len, video_frames = 0.0, 0
    order = sorted(cuts, key=lambda c: c.start)
    for n, (a, b) in enumerate(spans):
        # From the first frame kept, the first stretch too: a cut at the very start takes its picture with it.
        first = int(round(a / frame))
        audio_len += b - a
        # The last frame of this shot: whichever keeps the running lengths closest.
        want = audio_len / frame - video_frames
        last = first + max(1, int(round(want)))
        video_frames += last - first
        out.append(Shot(first, last, bool(dissolve_at and n and (n - 1) in dissolve_at)))
    return out


def jumps(thumbs: np.ndarray, cuts: Sequence[Cut], fps: Fraction) -> list[float]:
    """How much the picture jumps at each cut, against how much it moves from frame to frame nearby.

    1 is a join no worse than ordinary movement; much above 2 is a visible jump.
    """
    out = []
    for c in sorted(cuts, key=lambda c: c.start):
        i, j = int(c.start * float(fps)) - 1, int(c.end * float(fps))
        if i < 1 or j >= len(thumbs) - 1:
            out.append(1.0)
            continue
        across = np.abs(thumbs[j] - thumbs[i]).mean()
        around = [np.abs(thumbs[k + 1] - thumbs[k]).mean() for k in range(max(0, i - 8), i)]
        around += [np.abs(thumbs[k + 1] - thumbs[k]).mean() for k in range(j, min(len(thumbs) - 1, j + 8))]
        out.append(float(across / (np.median(around) + 0.5)))
    return out


def video(source: str | Path, info: Probe, cuts: Sequence[Cut], audio: np.ndarray, target: str | Path, *,
          dissolve_at: set[int], morphs: dict[int, Path] | None = None,
          punches: dict[int, Punch] | None = None, crf: int = 18) -> Path:
    """The cut picture with the cut sound under it. `punches` maps a shot (0 is the first) to its closer framing."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if info.fps is None:
        # Sound alone: no picture to cut.
        with tempfile.TemporaryDirectory(prefix="fillers-render-") as tmp:
            wav = write_wav(Path(tmp) / "sound.wav", audio, info.rate)
            run("ffmpeg", "-v", "error", "-y", "-i", wav, "-c:a", "aac", "-b:a", "256k", target)
        return target
    fps = info.fps
    frame = 1 / float(fps)
    plan = shots(cuts, info.duration, fps, dissolve_at)
    for n, clip in (morphs or {}).items():
        plan[n + 1].morph = clip
    for n, crop in (punches or {}).items():
        plan[n].punch = crop
    with tempfile.TemporaryDirectory(prefix="fillers-render-") as tmp:
        tmp = Path(tmp)
        wav = write_wav(tmp / "sound.wav", audio, info.rate)
        parts = []
        for g, group in enumerate(_groups(plan)):
            part = tmp / f"part{g:04d}.mp4"
            _render_group(source, group, fps, part, crf, (info.width, info.height))
            parts.append(part)
        listing = tmp / "parts.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        run("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-i", wav,
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
            "-shortest", "-movflags", "+faststart", target)
    return target


def _groups(plan: Sequence[Shot]) -> list[list[Shot]]:
    """Runs of at most GROUP joins, split in the middle of a shot so the seam is invisible."""
    groups, current = [], []
    for shot in plan:
        current.append(shot)
        if len(current) > GROUP and shot.last - shot.first >= 4:
            mid = (shot.first + shot.last) // 2
            current[-1] = replace(shot, last=mid)
            groups.append(current)
            current = [Shot(mid, shot.last, False, punch=shot.punch)]
    if current:
        groups.append(current)
    return groups


def _span(group: Sequence[Shot], n: int, d: int) -> tuple[int, int]:
    """The source frames shot `n` of a group shows, after dissolves and morphs take theirs."""
    shot = group[n]
    a, b = shot.first, shot.last
    after = group[n + 1] if n + 1 < len(group) else None
    # A dissolve borrows frames from the cut on each side, half and half.
    if after is not None and after.dissolve:
        b += d - d // 2
    if shot.dissolve:
        a -= d // 2
    # A morph puts its made frames in place of MORPH_FRAMES real ones on each side.
    if after is not None and after.morph:
        b -= MORPH_FRAMES
    if shot.morph:
        a += MORPH_FRAMES
    return a, b


def _render_group(source: str | Path, group: Sequence[Shot], fps: Fraction, target: Path, crf: int,
                  size: tuple[int | None, int | None] = (None, None)) -> None:
    frame = 1 / float(fps)
    d = DISSOLVE_FRAMES
    first = max(0, group[0].first - d)
    offset = first * frame
    filters, labels, inputs = [], [], []
    for n in range(len(group)):
        a, b = _span(group, n, d)
        closer = ""
        if group[n].punch is not None and size[0]:
            c = group[n].punch
            closer = f",crop={c.width}:{c.height}:{c.x}:{c.y},scale={size[0]}:{size[1]}:flags=lanczos"
        filters.append(f"[0:v]trim=start_frame={a - first}:end_frame={b - first},setpts=PTS-STARTPTS{closer},settb=AVTB[s{n}]")
        labels.append(f"s{n}")
    chain = labels[0]
    length_frames = _span(group, 0, d)[1] - _span(group, 0, d)[0]
    for n in range(1, len(group)):
        out = f"j{n}"
        a, b = _span(group, n, d)
        if group[n].morph:
            inputs += ["-i", str(group[n].morph)]
            m = len(inputs) // 2
            filters.append(f"[{m}:v]setpts=PTS-STARTPTS,settb=AVTB[m{n}]")
            filters.append(f"[{chain}][m{n}][{labels[n]}]concat=n=3:v=1:a=0,settb=AVTB[{out}]")
            length_frames += 2 * MORPH_FRAMES + (b - a)
        elif group[n].dissolve:
            off = (length_frames - d) * frame
            filters.append(f"[{chain}][{labels[n]}]xfade=transition=fade:duration={d * frame:.6f}:offset={off:.6f},settb=AVTB[{out}]")
            length_frames += (b - a) - d
        else:
            filters.append(f"[{chain}][{labels[n]}]concat=n=2:v=1:a=0,settb=AVTB[{out}]")
            length_frames += b - a
        chain = out
    end = group[-1].last + d
    run("ffmpeg", "-v", "error", "-y", "-ss", f"{offset:.6f}", "-t", f"{(end - first) * frame:.6f}", "-i", source,
        *inputs, "-filter_complex", ";".join(filters), "-map", f"[{chain}]", "-an", "-r", str(fps),
        "-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p", target)


def source_frames(source: str | Path, first: int, n: int, fps: Fraction, width: int, height: int) -> list[np.ndarray]:
    """`n` frames of the source from frame `first`, RGB, sought the same way a group is rendered."""
    raw = run("ffmpeg", "-v", "error", "-ss", f"{first / float(fps):.6f}", "-i", source, "-frames:v", str(n),
              "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout
    return list(np.frombuffer(raw, np.uint8).reshape(-1, height, width, 3))


def write_frames(frames: Sequence[np.ndarray], target: str | Path, fps: Fraction) -> Path:
    """Frames as a lossless clip, to be cut into the picture."""
    import subprocess

    height, width = frames[0].shape[:2]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
                          "-r", str(fps), "-i", "-", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(target)],
                         stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    _, err = p.communicate(np.ascontiguousarray(np.stack(frames)).tobytes())
    if p.returncode:
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[-500:]}")
    return Path(target)
