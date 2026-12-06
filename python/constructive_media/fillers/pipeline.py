"""From a clip to a clean cut: listen, decide, cut, listen back, mend, report.

    analysis.json            what was heard, kept so a changed script is cut without listening again
    clip_clean.mp4           the cut
    edl.json                 every edit, its ruling and why, and every cut with its timing
    script.txt               the transcript to edit (see `script`)
    transcript_before.txt    every word and filler, as said
    transcript_after.txt     what the cut says
    report.md                what came out, what was checked, and what needs a person's ear
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import __version__, acoustic, asr, decide, plan, qa, render, script
from .media import listenable, pcm, probe, thumbnails
from .media import run as call
from .transcript import Token, build
from .. import scratch

ROUNDS = 3
#: A "filler" this long is not an um: it is the room laughing or clapping, or a long breath
#: before an answer. Kept, whatever the level or the script says.
LONG_FILLER_S = 0.8
#: Nothing is cut this close to the room laughing: a laugh dies away after it is heard.
ROOM_MARGIN_S = 0.5
#: Above this the picture visibly jumps at a cut, and a short dissolve softens it.
JUMP = 2.0
#: Above this the camera itself moved: a dissolve would ghost two framings, so it is a hard cut.
CAMERA_MOVED = 8.0
#: The shortest a framing is held before it may change again, in seconds. At 1.5 s, a talk with a join every two
#: or three seconds still changed framing at nearly every join, and looked jittery.
MIN_FRAMING_S = 3.0
#: Edits a person asked for, by name (`--remove`) or in the script: never put back to make a shot longer.
ASKED = ("asked", "script")


def analyse(clip: Path, out: Path, *, model: str, say=print) -> list[Token]:
    cache = out / "analysis.json"
    stamp = {"clip": str(clip), "size": clip.stat().st_size, "mtime": int(clip.stat().st_mtime), "model": model,
             "version": __version__}
    if cache.is_file():
        saved = json.loads(cache.read_text())
        if saved.get("stamp") == stamp:
            say("listening: kept from before (analysis.json)")
            return [Token(**{**t, "votes": set(t["votes"])}) for t in saved["tokens"]]
    t0 = time.time()
    x = listenable(clip)
    parts = asr.pieces(x)
    say(f"listening: {len(x) / 16000:.0f}s in {len(parts)} pieces")
    plain = _heard(clip, x, parts, model, None, say)
    say(f"  plain Whisper: {len(plain)} words ({time.time() - t0:.0f}s)")
    verbatim = _heard(clip, x, parts, model, asr.VERBATIM_PROMPT, say)
    say(f"  verbatim Whisper: {len(verbatim)} words, {sum(w.is_filler for w in verbatim)} fillers "
        f"({time.time() - t0:.0f}s)")
    heard = acoustic.listen(x)
    say(f"  acoustic model: {heard.frames} frames ({time.time() - t0:.0f}s)")
    tokens = build(heard, parts, plain, verbatim)
    say(f"  aligned: {sum(t.kind == 'word' for t in tokens)} words, "
        f"{sum(t.recovered for t in tokens)} recovered, {sum(t.kind == 'filler' for t in tokens)} filler candidates")
    out.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"stamp": stamp, "tokens": [{**asdict(t), "votes": sorted(t.votes)} for t in tokens]}))
    return tokens


def _heard(clip: Path, x: np.ndarray, parts: Sequence[asr.Piece], model: str, prompt: str | None, say) -> list:
    """One pass of Whisper over the pieces, kept by the clip's content (`transcription.hearings`): a clip heard this
    way before is not heard again."""
    from ..transcription import hearings
    from .words import Word

    what = {"adapter": "fillers-whisper", "model": model, "prompt": prompt,
            "settings": {"pieces": [[p.start, p.end] for p in parts], "version": __version__}}
    kept = hearings.remember(
        clip, what, lambda: [{**asdict(w), "heard_by": sorted(w.heard_by)}
                             for w in asr.transcribe(x, list(parts), model=model, prompt=prompt)],
        say=lambda line: say(f"  {line}"))
    return [Word(**{**w, "heard_by": set(w.get("heard_by") or ())}) for w in kept]


def _spare_the_room(clip, tokens, edits, chosen, say) -> tuple[list[int], list[dict]]:
    """Never cut the room: a laugh or applause is often heard as a long um (the letter model
    has no other name for it), and the engine's laughter finder catches the clearer ones."""
    laughs = []
    try:
        from ..audio import laughter

        laughs = [(l.start_s, l.end_s) for l in laughter.find(listenable(clip), 16000)]
    except Exception as e:  # pragma: no cover - the engine, or numpy, is missing
        say(f"laughter not looked for: {e}")
    # A long "filler" is the room too: add it to what is protected, so its tail is not cut either.
    laughs += [(t.start, t.end) for t in tokens if t.kind == "filler" and t.end - t.start >= LONG_FILLER_S]
    keep, spared = [], []
    for n in chosen:
        e = edits[n]
        long = [tokens[i] for i in e.tokens if tokens[i].kind == "filler" and tokens[i].end - tokens[i].start >= LONG_FILLER_S]
        laughed = e.kind in ("filler", "pause") and any(a - ROOM_MARGIN_S < e.end and b + ROOM_MARGIN_S > e.start
                                                        for a, b in laughs)
        if long or laughed:
            why = f"{max(t.end - t.start for t in long):.1f}s long" if long else "laughter heard"
            spared.append({"start": round(e.start, 2), "end": round(e.end, 2), "edit": n, "text": e.text, "why": why})
            continue
        keep.append(n)
    if spared:
        say(f"kept {len(spared)} for the room (laughter, applause, or too long to be an um)")
    return keep, spared


def run(clip: str | Path, out: str | Path, *, level: str = "standard", gap: float | None = None,
        crossfade: float = 0.020, picture: str = "auto", punch_zoom: float = 1.15, model: str = "large-v3-turbo", dry_run: bool = False,
        script_file: str | Path | None = None, apply: str | Path | None = None, remove: Sequence[str] = (),
        shortest_shot: float = plan.SHORTEST_SHOT, pictured: bool = False, say=print) -> dict:
    """Fillers taken out of `clip`, into `out`: the cut, edl.json, the transcripts and report.md. `pictured`: the
    sound is a picture's (cut elsewhere, as `holes` is used), so no shot is left shorter than `shortest_shot`."""
    clip, out = Path(clip).expanduser().resolve(), Path(out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    info = probe(clip)
    tokens = analyse(clip, out, model=model, say=say)
    requests = [decide.Request.parse(r) for r in remove]
    edits = decide.decide(tokens, level, requests)
    for asked in decide.unheard(requests, tokens):
        say(f"asked to remove {' '.join(asked.phrase)!r} ({asked.where()}): not heard there, so nothing is taken out for it")
    chosen = [n for n, e in enumerate(edits) if e.ruling == decide.CUT]
    if apply:
        saved = json.loads(Path(apply).read_text())
        edits = [decide.Edit(**{**e, "tokens": tuple(e["tokens"])}) for e in saved["edits"]]
        # What was chosen last time, which a script or a put-back cut may have made differ from the rulings;
        # the rulings only for a file written before `chosen` was kept.
        if isinstance(saved.get("chosen"), list):
            chosen = sorted({n for n in saved["chosen"] if type(n) is int and 0 <= n < len(edits)})
        else:
            chosen = [n for n, e in enumerate(edits) if e.ruling == decide.CUT]
        say(f"from {apply}: {len(chosen)} edits to make")
    if script_file:
        edits, chosen = script.read(Path(script_file).read_text(), tokens, edits)
        say(f"from {script_file}: {len(chosen)} edits to make")
    chosen, kept_for_room = _spare_the_room(clip, tokens, edits, chosen, say)
    removed = {i for n in chosen for i in edits[n].tokens}

    source = pcm(clip, rate=info.rate, channels=info.channels)
    cuts = plan.plan(tokens, edits, chosen, source, info.rate, gap=gap, crossfade=crossfade)
    say(f"deciding ({level}): {len(chosen)} to cut, "
        f"{sum(e.ruling == decide.REVIEW and n not in chosen for n, e in enumerate(edits))} to review; "
        f"{len(cuts)} cuts, {sum(c.length for c in cuts):.1f}s")
    shots_before = plan.shot_lengths(cuts, info.duration)
    steadied: list[dict] = []
    asked = lambda c: any(edits[n].kind in ASKED for n in c.edits)  # noqa: E731
    # The room (laughter, applause) and anything heard in a gap are never cut to make a shot longer.
    room = [(k["start"] - ROOM_MARGIN_S, k["end"] + ROOM_MARGIN_S) for k in kept_for_room]
    loud = _loud(source, info.rate)
    stuck: set = set()      # a shot left short is told once, though it is looked at again after listening

    def steady(join: bool) -> bool:
        """No shot shorter than `shortest_shot` (a picture only: a sound file has no shots)."""
        nonlocal chosen, removed
        if not (info.has_video or pictured) or shortest_shot <= 0 or not cuts:
            return False
        done = plan.steady(cuts, tokens, info.duration, shortest_shot, keep=asked, join=join, room=room, loud=loud,
                           stuck=stuck)
        steadied.extend(done)
        back = {n for d in done for n in d.get("edits", [])}
        if back:
            chosen = [n for n in chosen if n not in back]
            removed = {i for n in chosen for i in edits[n].tokens}
        return any("put_back" in d or "cut with" in d["how"] for d in done)

    if steady(join=True):
        after_ = plan.shot_lengths(cuts, info.duration)
        seconds = lambda s: "-" if s is None else f"{s:.2f}s"  # noqa: E731
        say(f"shots: {shots_before['joins']} joins, the shortest {seconds(shots_before['shortest'])}; at least "
            f"{shortest_shot:g}s: {after_['joins']} joins, the shortest {seconds(after_['shortest'])}")
    for found in _off_record(tokens, removed):
        say(f"note: at {_clock(found.start)} someone says \"{found.text}\": what follows may be off the record")

    fillers = {i for e in edits if e.kind == "filler" for i in e.tokens}
    (out / "transcript_before.txt").write_text(_lines(tokens, set(), fillers))

    rounds: list[dict] = []
    verdict = qa.Verdict()
    put_back: list = []
    source16 = qa.to_listen(source, info.rate)
    heard_inside: dict = {}

    def check_inside() -> None:
        nonlocal removed, chosen
        gone = qa.put_back(cuts, source16, tokens, heard_inside,
                           trusted=lambda c: any(edits[n].kind == "script" for n in c.edits))
        for c, inside, bad in gone:
            put_back.append({"start": round(c.start, 3), "end": round(c.end, 3), "edits": c.edits,
                             "heard": inside, "not_meant": bad})
            say(f"put back {c.start:.2f}-{c.end:.2f}s: it would take {', '.join(bad)} with it")
        if gone:
            back = {n for c, _, _ in gone for n in c.edits}
            chosen = [n for n in chosen if n not in back]
            removed = {i for n in chosen for i in edits[n].tokens}

    if not dry_run and cuts:
        check_inside()
    cut_sound = render.sound(source, info.rate, cuts)
    if not dry_run and cuts:
        for r in range(1, ROUNDS + 1):
            verdict = qa.check(cut_sound, info.rate, cuts, tokens, removed, source, model=model)
            counts = {k: sum(p.kind == k for p in verdict.problems) for k in ("chopped", "residual", "click")}
            rounds.append({"round": r, **counts})
            say(f"listening back, round {r}: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
            if not verdict.problems or r == ROUNDS:
                break
            if not qa.mend(cuts, verdict, tokens):
                break
            check_inside()
            cut_sound = render.sound(source, info.rate, cuts)
        # A cut moved or put back while listening can leave a shot short again: only put back now, as what is
        # put back is the recording as it was, and needs no listening to.
        if steady(join=False):
            cut_sound = render.sound(source, info.rate, cuts)

    # Written once listening back is over, so a cut put back is shown as kept.
    (out / "script.txt").write_text(script.write(tokens, edits, chosen))
    (out / "transcript_after.txt").write_text(_lines(tokens, removed, fillers))

    cuts.sort(key=lambda c: c.start)
    jumps: list[float] = []
    dissolve_at: set[int] = set()
    morphs: dict[int, Path] = {}
    punches: dict = {}
    judged: dict[int, str] = {}
    if info.has_video and cuts:
        thumbs = thumbnails(clip, info.fps)
        jumps = render.jumps(thumbs, cuts, info.fps)
        if picture == "dissolve":
            dissolve_at = set(range(len(cuts)))
        elif picture == "auto":
            # A short dissolve, except where the camera was moved: there a dissolve ghosts, so a cut.
            # Morph cuts are not the default: on a full-size watch they looked bad (2026-11-29).
            dissolve_at = {n for n, j in enumerate(jumps) if j <= CAMERA_MOVED}
        elif picture == "punch":
            punches = _punches(clip, info, cuts, jumps, punch_zoom, say)
            # A dissolve only where the framing stays the same: a change of size is a cut, like a second camera.
            dissolve_at = {n for n, j in enumerate(jumps)
                           if (n in punches) == (n + 1 in punches) and j <= CAMERA_MOVED}
        elif picture == "morph" and not dry_run:
            wanted = [n for n, j in enumerate(jumps) if j > JUMP]
            morphs, judged = _morph(clip, info, cuts, wanted, out, say)
    target = out / (clip.stem + "_clean" + (clip.suffix if info.has_video else ".m4a"))
    word_error = None
    if not dry_run:
        render.video(clip, info, cuts, cut_sound, target, dissolve_at=dissolve_at, morphs=morphs, punches=punches)
        say(f"made {target}")
        word_error, heard_text = _whole(cut_sound, info.rate, tokens, removed, model)
        verdict.word_error, verdict.heard = word_error, heard_text
        (out / "transcript_heard.txt").write_text(heard_text + "\n")

    order = sorted(cuts, key=lambda c: c.start)
    edl = {
        "clip": str(clip), "level": level, "version": __version__, "remove": list(remove),
        "edits": [e.json() for e in edits],
        "chosen": chosen,
        "put_back": put_back,
        "kept_for_room": kept_for_room,
        "shots": {"shortest_allowed": shortest_shot if info.has_video else None, "before": shots_before,
                  "after": plan.shot_lengths(order, info.duration), "changed": steadied},
        "off_record": [found.__dict__ for found in _off_record(tokens, removed)],
        "cuts": [{**c.json(), "at_in_cut": round(plan.to_output(c.start, order), 3),
                  "jump": round(jumps[n], 2) if jumps else None,
                  "picture": ("morph" if n in morphs else "punch in" if n + 1 in punches and n not in punches
                              else "punch out" if n in punches and n + 1 not in punches
                              else "dissolve" if n in dissolve_at else "cut"),
                  "morph": judged.get(n),
                  "problems": [p.__dict__ for p in verdict.at(n)]} for n, c in enumerate(order)],
    }
    (out / "edl.json").write_text(json.dumps(edl, indent=2))
    report = _report(clip, info, tokens, edits, chosen, order, verdict, rounds, jumps, dissolve_at, level, remove,
                     morphs, judged, punches)
    if info.has_video:
        now = edl["shots"]["after"]
        report += (f"\n## Shots\n\nNo shot shorter than {shortest_shot:g}s (`--shortest-shot`): a flash in the picture "
                   f"looks jittery.\n\n| | Joins | Shortest shot | Shots under a second |\n| --- | --- | --- | --- |\n"
                   + "".join(f"| {name} | {s['joins']} | " + (f"{s['shortest']:.2f}s" if s["shortest"] is not None else "-")
                             + f" | {s['under_a_second']} |\n"
                             for name, s in (("Before", shots_before), ("After", now))))
        if steadied:
            report += "\n" + "".join(f"- {_clock(d['at'])} in the recording, a {d['shot']:.2f}s shot: {d['how']}\n"
                                     for d in steadied)
    if edl["off_record"]:
        report += ("\n## Off the record?\n\nSaid as not for everyone; the cut keeps it, so listen before it is "
                   "shared:\n\n" + "".join(f"- {_clock(f['start'])} in the recording: \"{f['text']}\"\n"
                                           for f in edl["off_record"]))
    if kept_for_room:
        report += "\n## Kept: the room\n\nNot cut, because it may be laughter or applause:\n\n" + "".join(
            f"- {k['start']:.2f}s in the recording ({k['why']}): {k['text']}\n" for k in kept_for_room)
    if put_back:
        report += "\n## Put back\n\nCuts that would have taken a kept word with them, left out of the edit:\n\n" + "".join(
            f"- {p['start']:.2f}s in the recording: heard \"{p['heard']}\"; not meant to go: {', '.join(p['not_meant'])}\n"
            for p in put_back)
    (out / "report.md").write_text(report)
    return edl


#: Room heard either side of a stretch `holes` listens to, in seconds: a filler at its very start or end is heard
#: whole, and the pauses round it are the speaker's own.
AROUND_S = 0.4


def holes(recording: str | Path, start: float, end: float, work: str | Path, *, level: str = "standard",
          remove: Sequence[str] = (), model: str = "large-v3-turbo", shortest_shot: float = plan.SHORTEST_SHOT,
          say=print) -> list[dict]:
    """What `run` would take out of a stretch of a recording, `start` to `end` in its own seconds, when the stretch
    is cut elsewhere (a short made from its lines): each cut as `{start, end, crossfade, what}`, in the recording's
    seconds, its ends found in the sound and listened back to as `run` does. The stretch is heard with a little room
    either side (AROUND_S), and what `run` writes goes in `work`."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    first = max(0.0, start - AROUND_S)
    stretch = work / "stretch.wav"
    call("ffmpeg", "-v", "error", "-y", "-ss", f"{first:.3f}", "-t", f"{end + AROUND_S - first:.3f}", "-i", recording,
         "-vn", "-ac", "1", "-c:a", "pcm_f32le", stretch)
    edl = run(stretch, work / "fillers", level=level, remove=remove, model=model, shortest_shot=shortest_shot,
              pictured=True, say=say)
    edits = edl["edits"]
    return [{"start": round(first + c["start"], 4), "end": round(first + c["end"], 4), "crossfade": c["crossfade"],
             "what": [f"{edits[n]['kind']} {edits[n]['text']!r}" for n in c["edits"]]}
            for c in edl["cuts"] if first + c["end"] > start and first + c["start"] < end]


#: Something is heard in a gap when this much of it, and at least LOUD_LEAST seconds, is as loud as a voice.
LOUD_SHARE, LOUD_LEAST = 0.3, 0.1


def _loud(sound: np.ndarray, rate: int):
    """Whether something can be heard between two times of a recording: a tenth of a second or more of it as
    loud above the room as a voice is (`plan.VOICE_DB`), not one click."""
    mono = sound.mean(1) if sound.ndim > 1 else sound
    db = 10 * np.log10(plan._level(mono, rate) + 1e-12)
    floor = float(np.percentile(db, 10)) if len(db) else 0.0
    above = db - floor > plan.VOICE_DB

    def heard(a: float, b: float) -> bool:
        part = above[max(0, int(a * 1000)): max(0, int(b * 1000))]
        return bool(len(part)) and int(part.sum()) >= max(LOUD_LEAST * 1000, LOUD_SHARE * len(part))

    return heard


def _off_record(tokens: Sequence[Token], removed: set[int]) -> list:
    """Where the words kept say what follows is not for everyone (`constructive_media.offrecord`)."""
    from .. import offrecord

    return offrecord.found_in_words([{"start": t.start, "end": t.end, "text": t.text}
                                     for i, t in enumerate(tokens) if t.kind == "word" and i not in removed])


def closer_shots(lengths: Sequence[float], jumps: Sequence[float], hold: float = MIN_FRAMING_S) -> set[int]:
    """Which shots are shown closer, given each shot's length in seconds and how much the picture jumps at each
    join: in at a join that jumps, out at the next one that jumps, each framing held at least `hold` seconds. A
    change of framing that comes back sooner reads as a flicker, not as a second camera."""
    closer, inside = set(), False
    since = float("inf")  # seconds shown since the framing last changed
    for n in range(1, len(lengths)):
        since += lengths[n - 1]
        if jumps[n - 1] > JUMP and since >= hold:
            inside, since = not inside, 0.0
        if inside:
            closer.add(n)
    return closer


def _punches(clip: Path, info, cuts, jumps: Sequence[float], zoom: float, say) -> dict:
    """The shots to show closer: in at a join that jumps, out at the next one that jumps."""
    from . import framing

    plan_ = render.shots(cuts, info.duration, info.fps)
    fps = float(info.fps)
    closer = closer_shots([(shot.last - shot.first) / fps for shot in plan_], jumps)
    out = {}
    finder = None
    with scratch.folder("fillers-faces") as tmp:
        for n in sorted(closer):
            middle = (plan_[n].first + plan_[n].last) // 2
            still = Path(tmp) / f"shot{n:04d}.png"
            call("ffmpeg", "-v", "error", "-y", "-ss", f"{middle / fps:.3f}", "-i", clip, "-frames:v", "1", still)
            if finder is None:
                from ..faces import finder as faces_finder

                finder = faces_finder()
            eyes = framing.speaker(still, info.width, info.height, finder) if still.is_file() else None
            out[n] = framing.punch(info.width, info.height, eyes, zoom)
    say(f"punch-ins: {len(out)} of {len(plan_)} shots shown {zoom:g}x closer, "
        f"{sum((n in out) != (n + 1 in out) for n in range(len(jumps)))} of {sum(j > JUMP for j in jumps)} joins that jump "
        f"hidden as a change of camera")
    return out


def _morph(clip: Path, info, cuts, wanted: Sequence[int], out: Path, say) -> tuple[dict[int, Path], dict[int, str]]:
    """Made frames for each join wanted, through the engine's interpolation slot, kept only where judged good."""
    try:
        from ..interpolation import interpolator
        from ..interpolation.morph import make
    except ImportError:
        say("morph cuts need the engine's interpolation slot (constructive-media with `interpolation`): cutting instead")
        return {}, {}
    k = render.MORPH_FRAMES
    plan_ = render.shots(cuts, info.duration, info.fps)
    folder = out / "morph"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("join*.mp4"):
        old.unlink()
    using = interpolator()
    morphs, judged = {}, {}
    for n in wanted:
        before, after = plan_[n], plan_[n + 1]
        if before.last - before.first < k + 2 or after.last - after.first < k + 2:
            judged[n] = "too short a shot either side to morph"
            continue
        frames_before = render.source_frames(clip, before.last - k - 1, k + 1, info.fps, info.width, info.height)
        frames_after = render.source_frames(clip, after.first, k + 1, info.fps, info.width, info.height)
        m = make(frames_before, frames_after, frames_each_side=k, using=using)
        judged[n] = m.judgement.reason
        if m.judgement.ok:
            morphs[n] = render.write_frames(m.frames, folder / f"join{n:03d}.mp4", info.fps)
    say(f"morph cuts: {len(morphs)} of {len(wanted)} joins that jump bridged with made frames, "
        f"{len(wanted) - len(morphs)} refused by the face check")
    return morphs, judged


def _whole(cut_sound: np.ndarray, rate: int, tokens: Sequence[Token], removed: set[int], model: str):
    """Whisper on the whole cut, against what it should say."""
    try:
        from ..audio.check import word_error
    except Exception:  # pragma: no cover
        return None, ""
    x = qa.to_listen(cut_sound, rate)
    heard = asr.transcribe(x, asr.pieces(x), model=model, prompt=None)
    meant = " ".join(t.text for i, t in enumerate(tokens) if t.kind == "word" and i not in removed)
    text = " ".join(w.text for w in heard)
    return word_error(meant, text), text


def _lines(tokens: Sequence[Token], removed: set[int], fillers: set[int]) -> str:
    """One sentence a line. Fillers are in (round brackets)."""
    out, line, start = [], [], None
    for i, t in enumerate(tokens):
        if i in removed or (t.kind == "filler" and i not in fillers):
            continue
        start = t.start if start is None else start
        line.append(t.text if t.kind == "word" else f"({t.text or 'uh'})")
        if t.kind == "word" and t.text.rstrip().endswith((".", "?", "!")):
            out.append(f"[{start:7.2f}] " + " ".join(line))
            line, start = [], None
    if line:
        out.append(f"[{start:7.2f}] " + " ".join(line))
    return "\n".join(out) + "\n"


def _report(clip, info, tokens, edits, chosen, cuts, verdict, rounds, jumps, dissolve_at, level, remove=(),
            morphs=None, judged=None, punches=None) -> str:
    morphs, judged, punches = morphs or {}, judged or {}, punches or {}
    cut_edits = [edits[n] for n in chosen]
    review = [e for n, e in enumerate(edits) if n not in chosen and e.ruling == decide.REVIEW]
    removed_s = sum(c.length for c in cuts)
    kinds = {}
    for e in cut_edits:
        kinds[e.kind] = kinds.get(e.kind, 0) + 1
    lines = [f"# {clip.name}: fillers out", "",
             f"Level `{level}`. {len(cut_edits)} edits made in {len(cuts)} cuts: "
             + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())) + ".",
             f"{removed_s:.1f}s taken out of {info.duration:.1f}s ({100 * removed_s / info.duration:.1f}%).", ""]
    if remove:
        lines += ["Asked to remove: " + ", ".join(f"`{r}`" for r in remove) + ".", ""]
    words = sum(t.kind == "word" for t in tokens)
    lines += ["## Listening", "",
              f"- {words} words; {sum(t.recovered for t in tokens)} of them only verbatim Whisper wrote down, "
              "kept because the acoustic model heard them too.",
              f"- {sum(t.kind == 'filler' for t in tokens)} places something like a filler was heard.", ""]
    lines += ["## Listening back", ""]
    if rounds:
        for r in rounds:
            lines.append(f"- Round {r['round']}: {r['chopped']} chopped, {r['residual']} residual, {r['click']} click")
    if verdict.word_error is not None:
        lines.append(f"- Whisper on the whole cut, against what it should say: word error {verdict.word_error:.1%}")
    lines.append("")
    if morphs:
        lines += [f"## Morph cuts", "", f"{len(morphs)} joins where the picture jumped were bridged with made frames "
                  f"(FILM, {render.MORPH_FRAMES} frames a side), each judged by the faces in it:", ""]
        for n in sorted(morphs):
            lines.append(f"- {_clock(plan.to_output(cuts[n].start, cuts))} ({jumps[n]:.1f}x): {judged.get(n, '')}")
        lines.append("")
    hidden = {n for n in range(len(jumps)) if (n in punches) != (n + 1 in punches)}
    if hidden:
        lines += ["## Punch-ins", "", f"{len(hidden)} joins where the picture jumped are a change of framing "
                  f"({len(punches)} shots shown closer):", ""]
        for n in sorted(hidden):
            way = "in" if n + 1 in punches else "out"
            lines.append(f"- {_clock(plan.to_output(cuts[n].start, cuts))} ({jumps[n]:.1f}x): punch {way}")
        lines.append("")
    if verdict.problems or (jumps and any(j > JUMP and n not in morphs and n not in hidden for n, j in enumerate(jumps))):
        lines += ["## Needs a listen", ""]
        for p in verdict.problems:
            lines.append(f"- {_clock(p.at)} in the cut: {p.kind} ({p.side}): {p.detail}")
        for n, j in enumerate(jumps):
            if j > JUMP and n not in morphs and n not in hidden:
                how = "dissolved" if n in dissolve_at else "hard cut"
                if n in judged:
                    how += f"; a morph was refused ({judged[n]}): a cutaway (`media cutaways`) would hide it"
                elif j > CAMERA_MOVED:
                    how += ": the camera moved here; a cutaway (`media cutaways`) or a punch-in would hide it"
                lines.append(f"- {_clock(plan.to_output(cuts[n].start, cuts))} in the cut: the picture jumps "
                             f"({j:.1f}x ordinary movement), {how}")
        lines.append("")
    if review:
        lines += ["## For you to decide", "",
                  "Not cut. In `script.txt` they are in {braces}: put them in [brackets] to cut.", ""]
        for e in review:
            lines.append(f"- {_clock(e.start)} {e.kind} {e.text!r}: {e.why}")
        lines.append("")
    lines += ["## Cuts", "", "| In the cut | From the clip | Out | What | Joined | Jump |", "| --- | --- | --- | --- | --- | --- |"]
    for n, c in enumerate(cuts):
        what = "; ".join(f"{edits[i].kind} {edits[i].text!r}" for i in c.edits)
        joined = ("morph" if n in morphs else "dissolve" if n in dissolve_at else "cut") + f", {c.crossfade * 1000:.0f} ms fade"
        if c.notes:
            joined += " (" + "; ".join(re.sub(r" \[\w+:\w+\]", "", n) for n in c.notes) + ")"
        jump = f"{jumps[n]:.1f}" if jumps else ""
        lines.append(f"| {_clock(plan.to_output(c.start, cuts))} | {_clock(c.start)} | {c.length:.2f}s | {what} | {joined} | {jump} |")
    return "\n".join(lines) + "\n"


def _clock(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:05.2f}"
