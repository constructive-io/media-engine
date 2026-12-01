"""Voices recognised as faces are: a voice found in a recording, offered the library persona it sounds like.

Every persona whose voice was cloned from a clip has that clip. Each clip is
heard once, in windows as a recording is, and its windows made into one row of
numbers. A voice found in a recording is then compared with every clip, and
the closest few are offered with how alike they are.

Nothing is applied: an offer is a question for a person, who answers it with
`media name`. A voice nobody recognises stays unknown, and once named (a new
person or a character) is offered wherever it is heard again.

The rows are kept in the work folder, one file for each speaker model, and a
clip is heard again only when it changes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import Embedder
from . import voices as found_voices

#: A clip this alike, or more, is worth offering. The same as a voice named in another recording.
LIKE = found_voices.LIKE
#: How many offers a voice is given at most.
OFFERS = 3


@dataclass(frozen=True)
class Offer:
    """Whose a voice may be, and how alike it is to them, from 0 to 1."""

    who: str
    alike: float
    #: Where the offer comes from: `library` (a voice's clip) or `named` (a voice named in another recording).
    source: str = "library"


def clips(voices: Any = None) -> list[tuple[str, Path]]:
    """Every persona's clip in the voice library, as `(persona, clip)`, once each."""
    if voices is None:
        from ..speech import StoredVoices

        voices = StoredVoices()
    out, seen = [], set()
    for persona, emotions in sorted(voices.emotions().items()):
        for emotion in sorted(emotions, key=lambda emotion: (emotion != "neutral", emotion)):
            voice = voices.find(persona, emotion)
            reference = getattr(voice, "reference_audio", None)
            # One clip may be two people's (a shared reading): each is offered.
            if reference and Path(reference).is_file() and (persona, str(reference)) not in seen:
                seen.add((persona, str(reference)))
                out.append((persona, Path(reference)))
    return out


def _kept(model: str, settings: Settings | None) -> Path:
    settings = settings or Settings.from_env()
    # A hash, not the name made safe: two model names that differ only in their slashes are two models.
    return settings.work_dir / "speakers" / f"library-{hashlib.sha256(model.encode()).hexdigest()[:16]}.json"


def cached(model: str, *, settings: Settings | None = None) -> list[tuple[str, None, list[float]]]:
    """The library's rows already worked out for this model, as `(persona, None, centre)`; none worked out is none."""
    path = _kept(model, settings)
    if not path.is_file():
        return []
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if kept.get("model") != model:
        return []
    # A clip changed or gone since it was heard is not offered from what it was.
    return [(row["persona"], None, row["centre"]) for row in kept.get("clips", []) if _unchanged(row)]


def _unchanged(row: dict[str, Any]) -> bool:
    try:
        return Path(row["clip"]).stat().st_mtime_ns == row.get("stamp")
    except (OSError, KeyError, TypeError):
        return False


def known(embedder: Embedder, *, voices: Any = None, settings: Settings | None = None) -> list[tuple[str, None, list[float]]]:
    """Every library clip as one row of numbers in `embedder`'s model, as `(persona, None, centre)`.

    Shaped as `voices.named` returns voices named in recordings, so the two are compared alike.
    """
    import numpy as np

    path = _kept(embedder.model, settings)
    before: dict[str, Any] = {}
    if path.is_file():
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            before = {(row["persona"], row["clip"]): row for row in kept.get("clips", [])} if kept.get("model") == embedder.model else {}
        except (OSError, ValueError):
            before = {}
    rows = []
    for persona, clip in clips(voices):
        stamp = clip.stat().st_mtime_ns
        old = before.get((persona, str(clip)))
        if old and old.get("stamp") == stamp:
            rows.append(old)
            continue
        centre = _centre(clip, embedder)
        if centre is None:
            continue
        rows.append({"persona": persona, "clip": str(clip), "stamp": stamp,
                     "centre": [float(value) for value in centre / max(np.linalg.norm(centre), 1e-12)]})
    if rows or before:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": embedder.model, "clips": rows}), encoding="utf-8")
    return [(row["persona"], None, row["centre"]) for row in rows]


def _centre(clip: Path, embedder: Embedder) -> Any:
    """The middle of a clip's windows, or None when it is too short to hear a voice in."""
    import numpy as np

    from .. import ffmpeg

    probed = ffmpeg.probe(clip)
    length = probed.duration_s if probed and probed.duration_s else 0.0
    windows, remarks = found_voices.lay([(0.0, length)])
    spans = [(start, end) for _, start, end in windows] or [(start, end) for _, start, end in remarks]
    if not spans:
        return None
    rows = [row for row in found_voices._embedded(found_voices.cuts(clip, spans), len(spans), embedder) if row]
    if not rows:
        return None
    return np.stack([row for row, _ in rows]).astype(np.float64).sum(axis=0)


def offers(centre: Sequence[float], library: Sequence[tuple[str, Any, Any]] = (),
           named: Sequence[tuple[str, Any, Any]] = (), *, least: float = LIKE, most: int = OFFERS) -> list[Offer]:
    """Whose a voice may be: the closest library clips and named voices, best first, each person once."""
    best: dict[str, Offer] = {}
    for source, known_voices in (("named", named), ("library", library)):
        for who, _, other in known_voices:
            if other is None or len(other) != len(centre):
                continue
            alike = round(float(sum(a * b for a, b in zip(centre, other))), 3)
            if alike >= least and (who not in best or alike > best[who].alike):
                best[who] = Offer(who, alike, source)
    return sorted(best.values(), key=lambda offer: -offer.alike)[:most]
