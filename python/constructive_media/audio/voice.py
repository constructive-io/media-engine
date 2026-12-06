"""A voice, from a recording to a line.

A speech model that clones a voice is given one short recording of it and
the words said in that recording. How good the voice is depends on that one
clip far more than on anything done later, so this module is about the clip:

    measure     how long a recording is, how loud, and what is wrong with it
    cuts        where a long recording could be cut into a clip
    reference   cut a recording into a clip a model can clone from
    audition    have a voice say lines it has never seen, and count what passed
    say         one line in one voice, checked like any line of a script
    blend       a voice between other voices, heard, and kept as a clip of its own

What makes a good clip is short to say. One person, one way of speaking, no
music and no room. Between fifteen and twenty-eight seconds: under twelve
there is too little to copy, and over thirty most models stop listening. One
channel at 24 kHz, with the rumble under 70 Hz taken off, at -19 LUFS with
its peaks under -2 dB. It ends on a calm phrase with a breath of quiet after
it, because a model is apt to say the last words of its clip before a line,
and its words are written down exactly, from the clip as cut, not as it was
before.

Nothing here keeps a recording. A clip is written where it is asked for and
stays the business of whoever owns the voice.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from ..speech import SpeechError, StoredVoices, Synthesizer, Voice, Voices
from ..speech import synthesizer as speech_adapter
from ..transcription import Transcriber
from ..transcription import transcriber as transcription_adapter
from . import check, pcm, scene
from .. import scratch as scratch_

#: What a clip to clone from should be.
GOOD_S = (15.0, 28.0)
LEAST_S = 12.0
MOST_S = 30.0
RATE = 24_000
LOUDNESS = -19.0
TRUE_PEAK = -2.0
HIGHPASS_HZ = 70
#: Quiet at either end of a clip is cut to this, and no closer.
EDGE_S = 0.15
QUIET_DB = -50
#: A stretch this far under full scale, for this long, is a pause; a pause past LONG_PAUSE_S is a hole in a clip.
PAUSE_DB = -40
PAUSE_S = 0.25
LONG_PAUSE_S = 3.0
#: What `tighten` brings a long pause down to when it is not told.
TIGHT_S = 0.8
#: A quiet this long is more often the end of a sentence than a breath in the middle of one.
SENTENCE_S = 0.45
#: How much of the quiet before its first word and after its last a chosen stretch keeps.
LEAD_S = 0.1
TAIL_S = 0.3
#: A clip whose last moments are louder than a pause stops in the middle of a sound.
LAST_S = 0.04

#: An audition passes when this share of its lines did, and none began with the clip's own words.
PASSING = 0.8
SEED = 4100
#: Lines no voice was made from: short and long, a question, a list, numbers, a name.
LINES = (
    "Good morning. I did not expect to see you here so early.",
    "Could you tell me which of these two roads goes down to the harbour?",
    "There were three of them: a red one, a green one, and one nobody could describe.",
    "It costs four pounds fifty, or nine pounds for the pair.",
    "Wait.",
    "If the weather holds until Thursday we will take the long way round, past the mill and over the bridge.",
    "I have told you twice already, and I am not going to say it again.",
    "Thank you. That is everything, I think.",
)
#: What a blended voice says to be heard, and to be kept: long enough to clone from, and it ends calmly.
PASSAGE = (
    "The ferry leaves at seven, and it is never late. From the upper deck you can see the whole of the bay, "
    "the lighthouse on its rock, and the hills behind the town. Bring a coat, because the wind is cold even in "
    "summer. We will be back before dark."
)


def measure(recording: str | Path) -> dict[str, Any]:
    """What a recording is: how long, how many channels at what rate, and how loud."""
    recording = Path(recording)
    if not recording.is_file():
        raise SpeechError(f"{recording}: no such file")
    seconds = pcm.seconds(recording)
    if not seconds:
        raise SpeechError(f"{recording} holds no sound")
    channels, rate = pcm.shape(recording)
    heard = scene.metered(recording)
    return {"file": str(recording), "seconds": round(seconds, 2), "channels": channels, "rate": rate,
            "loudness": heard and round(heard["loudness"], 1), "peak": heard and round(heard["peak"], 1),
            "pause": round(max(pauses(recording), default=0.0), 2), "cut_off": cut_off(recording)}


def cut_off(recording: str | Path) -> bool:
    """Whether a recording stops in the middle of a sound, with no quiet after its last word."""
    import numpy

    samples, rate = pcm.read(Path(recording), stereo=False), pcm.rate(Path(recording))
    last = samples[-max(1, int(LAST_S * rate)):]
    return bool(len(last)) and float(numpy.abs(last).max()) > 10 ** (PAUSE_DB / 20)


def quiets(recording: str | Path) -> list[tuple[float, float]]:
    """Where a recording goes quiet for `PAUSE_S` or longer after it has begun: each as (from, to), in seconds."""
    return [(start, end) for start, end in _quiets(recording) if start > 0.05]


def _quiets(recording: str | Path) -> list[tuple[float, float]]:
    """Every quiet of `PAUSE_S` or longer, the one a recording may begin with among them."""
    said = ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-nostats", "-i", recording, "-vn",
                      "-af", f"silencedetect=noise={PAUSE_DB}dB:d={PAUSE_S}", "-f", "null", "-").stderr
    starts = [float(one) for one in re.findall(r"silence_start: (-?[\d.]+)", said)]
    ends = [float(one) for one in re.findall(r"silence_end: ([\d.]+)", said)]
    return [(max(0.0, start), end) for start, end in zip(starts, ends)]


def pauses(recording: str | Path) -> list[float]:
    """How long each pause in a recording is, in seconds. The quiet it ends in is not one."""
    ends = pcm.seconds(Path(recording)) - 0.05
    return [end - start for start, end in quiets(recording) if end < ends]


def cuts(recording: str | Path, *, most: int = 3) -> list[dict[str, Any]]:
    """Where a long recording could be cut into a clip to clone from, the likeliest first.

    A clip begins where a phrase begins and ends in the quiet after one. Of
    every stretch of a good length that does both, these are the ones with
    the most talk in them, no long pause, and the longest quiet to end in,
    since a sentence ends in a longer quiet than a comma does. No two of
    them share more than half of themselves.

    Each says where it is, `from` and `to` in seconds, how long it is, how
    much `talk` is in it, its longest `pause` and the `quiet` it ends in.
    It is found by loudness alone. Whether it is one person, in one mood,
    and stops at the end of a sentence is for whoever hears it to say.
    """
    from bisect import bisect_left, bisect_right

    recording = Path(recording)
    if not recording.is_file():
        raise SpeechError(f"{recording}: no such file")
    whole = pcm.seconds(recording)
    found = _quiets(recording)
    starts = [start for start, _ in found]
    # Where a phrase begins, and how long the quiet before it is. The start of a recording is as good as a long one.
    begins = [] if found and found[0][0] <= 0.05 else [(0.0, 1.0)]
    begins += [(max(start, end - LEAD_S), end - start) for start, end in found if end < whole - 0.05]
    finishes = [(start + min(end - start, TAIL_S), end - start) for start, end in found
                if start > 0.05 and (end - start >= SENTENCE_S or end >= whole - 0.05)]
    ends = [finish for finish, _ in finishes]
    stretches = []
    for begin, before in begins:
        first, last = bisect_left(ends, begin + GOOD_S[0]), bisect_right(ends, begin + GOOD_S[1])
        for finish, quiet in finishes[first:last]:
            inside = [min(end, finish) - max(start, begin)
                      for start, end in found[bisect_right(starts, begin):bisect_left(starts, finish - TAIL_S)]
                      if end <= finish]
            pause = max(inside, default=0.0)
            talk = finish - begin - sum(inside)
            worth = talk - 3 * max(0.0, pause - 1.0) + 2 * min(quiet, 1.5) + min(before, 1.0)
            stretches.append((worth, begin, finish, talk, pause, quiet))
    chosen: list[tuple[float, ...]] = []
    for stretch in sorted(stretches, key=lambda one: (-one[0], one[1])):
        _, begin, finish = stretch[:3]
        if all(min(finish, other[2]) - max(begin, other[1]) < 0.5 * min(finish - begin, other[2] - other[1])
               for other in chosen):
            chosen.append(stretch)
        if len(chosen) == most:
            break
    return [{"from": round(begin, 2), "to": round(finish, 2), "seconds": round(finish - begin, 2),
             "talk": round(talk, 1), "pause": round(pause, 2), "quiet": round(quiet, 2)}
            for _, begin, finish, talk, pause, quiet in chosen]


def tightened(recording: str | Path, target: str | Path, seconds: float) -> float:
    """Write `recording` as `target` with every pause longer than `seconds` shortened to that. What was taken out.

    The middle of a long pause is what goes: the way the words before it die
    away and the breath before the next are kept, half of `seconds` each, and
    joined over a hundredth of a second so that the join is not heard.
    """
    import numpy

    samples, rate = pcm.read(Path(recording), stereo=False), pcm.rate(Path(recording))
    blend = max(1, int(0.01 * rate))
    kept, at, taken = [], 0, 0.0
    for start, end in quiets(recording):
        if end - start <= seconds or end >= len(samples) / rate - 0.05:      # the quiet it ends in is no pause
            continue
        upto, again = int((start + seconds / 2) * rate), int((end - seconds / 2) * rate)
        if not at <= upto < again <= len(samples):
            continue
        kept.append(samples[at:upto])
        at, taken = again, taken + (again - upto) / rate
    kept.append(samples[at:])
    whole = kept[0]
    for piece in kept[1:]:
        over = min(blend, len(whole), len(piece))
        ramp = numpy.linspace(0.0, 1.0, over, dtype=samples.dtype)
        joined = whole[len(whole) - over:] * (1 - ramp) + piece[:over] * ramp
        whole = numpy.concatenate([whole[:len(whole) - over], joined, piece[over:]])
    pcm.write(Path(target), whole, rate)
    return round(taken, 2)


def fit(measured: dict[str, Any]) -> tuple[list[str], list[str]]:
    """What stops a recording being a clip to clone from, and what is only worth knowing."""
    stops, notes = [], []
    seconds = measured["seconds"]
    if measured["loudness"] is None:
        stops.append("there is nothing to hear in it")
    if seconds > MOST_S:
        stops.append(f"it runs {seconds:.1f} seconds, and past {MOST_S:.0f} most models stop listening: "
                     f"cut {GOOD_S[0]:.0f} to {GOOD_S[1]:.0f} seconds of it with --from and --to")
    elif seconds < LEAST_S:
        notes.append(f"it runs {seconds:.1f} seconds, and under {LEAST_S:.0f} there is too little of a voice to copy")
    elif not GOOD_S[0] <= seconds <= GOOD_S[1]:
        notes.append(f"it runs {seconds:.1f} seconds; {GOOD_S[0]:.0f} to {GOOD_S[1]:.0f} is what clones best")
    if measured.get("pause", 0) > LONG_PAUSE_S:
        notes.append(f"there is a pause of {measured['pause']:.1f} seconds in it. A model copies a clip's pace, "
                     "and may stop where the clip stops: shorten its pauses with --tighten")
    if measured.get("cut_off"):
        notes.append("it stops in the middle of a sound. A model goes on from where its clip stops, and says the "
                     "rest before a line: end it in the quiet after a sentence, with --to")
    if measured["channels"] != 1:
        notes.append(f"it has {measured['channels']} channels; a clip to clone from has one")
    if measured["rate"] < RATE:
        notes.append(f"it is at {measured['rate']} Hz, under the {RATE} a clip is kept at: nothing above "
                     f"{measured['rate'] // 2} Hz is in it")
    return stops, notes


def reference(
    recording: str | Path, target: str | Path, *, start: float | None = None, end: float | None = None,
    said: str | None = None, transcriber: Transcriber | None = None, language: str = "en",
    tighten: float | None = None, choose: bool = False,
) -> dict[str, Any]:
    """Cut `recording` into a clip a voice can be cloned from, written as `target`.

    The part from `start` to `end` is taken, its rumble and the quiet at its
    ends cut off, and it is brought to one channel at the rate and loudness a
    clip is kept at. Its words are `said`; with a `transcriber` and no words
    given they are what the transcriber hears in the clip as it was cut.
    They are written beside the clip, in a file of the same name ending
    `.txt`, for a person to read against the sound and put right.

    With `tighten`, every pause in it longer than that many seconds is
    shortened to that many: for a recording with a hole in it, where a
    passage was cut away or somebody else spoke.

    With `choose`, a recording too long to be a clip, given with neither
    `start` nor `end`, is cut where `cuts` thinks best, and `chosen` says
    where that was.

    A SpeechError when the clip would be too long to clone from; then
    nothing is written.
    """
    recording, target = Path(recording), Path(target)
    before = measure(recording)
    if start is not None and end is not None and end <= start:
        raise SpeechError("--to must be later than --from")
    chosen = None
    if choose and start is None and end is None and before["seconds"] > MOST_S:
        chosen = next(iter(cuts(recording, most=1)), None)
        if chosen is None:
            raise SpeechError(f"{recording} runs {before['seconds']:.1f} seconds, and nowhere in it do "
                              f"{GOOD_S[0]:.0f} to {GOOD_S[1]:.0f} seconds of talk begin after a quiet and end in "
                              "one. Say where to cut it with --from and --to")
        start, end = chosen["from"], chosen["to"]
    part = [*(("-ss", f"{start:g}") if start is not None else ()), *(("-to", f"{end:g}") if end is not None else ())]
    trim = (f"silenceremove=start_periods=1:start_threshold={QUIET_DB}dB:start_silence={EDGE_S}"
            ":detection=peak")
    if tighten is not None and tighten < PAUSE_S:
        raise SpeechError(f"a pause is tightened to {PAUSE_S} seconds or more: less and the words run together")
    with scratch_.folder("reference") as scratch:
        cut = Path(scratch) / "cut.wav"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *part, "-i", recording, "-vn",
                   "-af", f"highpass=f={HIGHPASS_HZ},{trim},areverse,{trim},areverse",
                   "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s24le", cut)
        if tighten is not None:
            whole, cut = cut, Path(scratch) / "tight.wav"
            tightened(whole, cut, tighten)
        made = measure(cut)
        stops, notes = fit(made)
        if stops:
            raise SpeechError(f"{recording} cannot be a clip to clone from: {'; '.join(stops)}")
        target.parent.mkdir(parents=True, exist_ok=True)
        loudness = scene.finish(cut, target, loudness=LOUDNESS, peak=TRUE_PEAK, rate=RATE)
    after = measure(target)
    heard = None
    if said is None and transcriber is not None:
        heard = " ".join(segment.text.strip() for segment in transcriber.transcribe(target, language=language)).strip()
    words = (said if said is not None else heard or "").strip()
    # Only of a listener that writes the ends of sentences at all: one that writes none says nothing by leaving one out.
    ends = (".", "!", "?", "…")
    if heard and said is None and any(end in heard for end in ends) and not heard.rstrip("\"'”’)").endswith(ends):
        notes.append(f"its words, as they were heard, do not end a sentence (“… {' '.join(heard.split()[-4:])}”). A "
                     "clip that stops part of the way through one is heard at the start of every line: move --to "
                     "to the quiet after a sentence")
    written = None
    if words:
        written = target.with_suffix(".txt")
        written.write_text(words + "\n", encoding="utf-8")
    return {"output": str(target), "from": before, "is": after, "chosen": chosen, "notes": notes, "said": words or None,
            "said_file": str(written) if written else None, "heard": heard is not None and said is None,
            "how": loudness["how"] if loudness else None}


def say(
    words: str, target: str | Path, *, persona: str, emotion: str | None = None, seed: int | None = None,
    voices: Voices | None = None, synthesizer: Callable[[str | None], Synthesizer] | None = None,
    transcriber: Transcriber | None = None, settings: Settings | None = None, layers: Any = None, **how: Any,
) -> dict[str, Any]:
    """Say `words` in a persona's voice and write the take that passed as `target`.

    The line is said, listened back to and said again until a take passes,
    as every line of a script is; `how` is passed on to `line.speak`. The
    words are said through `layers` as a script's are (`speech.layers`): the
    defaults unless given, `"none"` for none. A `speed` among `how` is how
    fast they are said against the voice's own pace (`pace`). When
    none passes the best is written all the same, and its status says so.
    `listen` in the answer is what a take that passed is worth a listen for:
    an ending nobody can say of, a pause where nothing is written to pause.
    """
    from ..speech.layers import Layers, chosen
    from . import line

    if not words.strip():
        raise SpeechError("there are no words to say")
    voice = (voices if voices is not None else StoredVoices()).find(persona, emotion)
    speaks = synthesizer(voice.engine) if synthesizer else speech_adapter(voice.engine, settings=settings)
    listens = transcriber if transcriber is not None else transcription_adapter(settings=settings)
    target = Path(target)
    with scratch_.folder("say", settings=settings) as scratch:
        given = (layers if isinstance(layers, Layers) else chosen(layers))(words)
        take = line.speak(given, voice, scratch, synthesizer=speaks, transcriber=listens,
                          seed=SEED if seed is None else seed, settings=settings, **how)
        if take.path is None:
            raise SpeechError(f"nothing could be said: {take.verdict.heard}")
        _write(take.path, target)
    # What a person might listen to in a take that passed (`line.Take.notes`). One that did not is listened to anyway.
    return {"output": str(target), **_told(take, voice),
            "listen": list(take.notes) if take.status != line.NEEDS_REVIEW else []}


def audition(
    persona: str, folder: str | Path, *, emotion: str | None = None, lines: Sequence[str] = LINES,
    seed: int | None = None, voices: Voices | None = None,
    synthesizer: Callable[[str | None], Synthesizer] | None = None, transcriber: Transcriber | None = None,
    settings: Settings | None = None, tell: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Have a voice say lines it was not made from, once each, and say how it did.

    Every line is said with one seed and no second try, since a second try
    is what hides a voice that only works half the time. Each is listened
    back to and compared with its words, and what was heard before the line
    is compared with the end of the voice's recording: a voice that says its
    clip's last words first has a clip that ends badly. The takes are left
    in `folder` to be heard.

    `passed` is true when enough lines passed and none began with the
    clip's words.
    """
    from . import line

    lines = [one.strip() for one in lines if one.strip()]
    if not lines:
        raise SpeechError("an audition needs lines to say")
    voice = (voices if voices is not None else StoredVoices()).find(persona, emotion)
    speaks = synthesizer(voice.engine) if synthesizer else speech_adapter(voice.engine, settings=settings)
    listens = transcriber if transcriber is not None else transcription_adapter(settings=settings)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    first = SEED if seed is None else seed
    said = []
    for number, words in enumerate(lines, start=1):
        take = line.speak(words, voice, folder, synthesizer=speaks, transcriber=listens, seed=first + number * 7,
                          name=f"line_{number:02d}", attempts=1, more_seeds=0, settings=settings)
        kept = None
        if take.path is not None:
            kept = folder / f"line_{number:02d}.wav"
            shutil.move(take.path, kept)
        told = {"line": number, "text": words, "file": str(kept) if kept else None, **_told(take, voice),
                "ok": take.ok}
        said.append(told)
        if tell:
            tell(f"  [{number:02d}] " + ("ok" if take.ok else told["reason"])
                 + (f", began with `{told['bled']}`" if told["bled"] else "")
                 + ("" if take.ok else f": heard `{told['heard']}`"))
    good = sum(one["ok"] for one in said)
    bled = [one["line"] for one in said if one["reason"] == check.REFERENCE_BLEED]
    return {"persona": voice.persona, "emotion": voice.emotion, "engine": voice.engine, "profile": voice.profile,
            "folder": str(folder), "lines": said, "good": good, "of": len(said), "bled": bled,
            "passed": not bled and good >= PASSING * len(said)}


def blend(
    sources: Sequence[tuple[str, float]], target: str | Path, *, words: str | None = None,
    emotion: str | None = None, seed: int | None = None, keep: str | None = None, engine: str | None = None,
    voices: Voices | None = None, synthesizer: Callable[[str | None], Synthesizer] | None = None,
    transcriber: Transcriber | None = None, embedder: Any = None, score: bool = True,
    store: Callable[..., Any] | None = None, settings: Settings | None = None, **how: Any,
) -> dict[str, Any]:
    """Say `words` in a voice that is so much of each of `sources`, and write it as `target`.

    A source is `(who, share)`: a persona whose voice was cloned from a
    clip, or a recording, and how much of it is wanted. The blend is said
    and checked as any line is, with `how` passed on to `line.speak`.
    `alike` in the answer is how like each source it came out, as the
    speaker model hears it, or None where there is no speaker model to ask.

    With `keep`, what was said is cut as a clip to clone from, its words
    written beside it and what it is made of beside that, and the persona of
    that name is given it as a voice: a clone like any other, which every
    adapter that clones can speak. Nothing is kept of a blend no take of
    which passed.
    """
    from ..speakers.names import slug
    from ..speech import NEUTRAL
    from ..speech import blend as blending
    from ..speech import keep as write_down
    from . import line

    words = (PASSAGE if words is None else words).strip()
    if not words:
        raise SpeechError("there are no words to say")
    if sum(1 for _, share in sources if share) < 2:
        raise SpeechError("a blend is of two voices or more, each with a share")
    known = voices if voices is not None else StoredVoices()
    found = []
    for who, share in sources:
        if Path(who).expanduser().is_file():
            found.append((who, Path(who).expanduser(), share))
            continue
        voice = known.find(slug(who), emotion)
        clip = Path(voice.reference_audio).expanduser() if voice.reference_audio else None
        if clip is None:
            raise SpeechError(f"the {voice.emotion} voice of {voice.persona!r} is one a server has of its own. "
                              "A blend is made of voices cloned from clips, or of recordings")
        if not clip.is_file():
            raise SpeechError(f"the clip the {voice.emotion} voice of {voice.persona!r} was made from is not "
                              f"there: {clip}")
        found.append((voice.persona, clip, share))
    speaks = blending.able(synthesizer(engine) if synthesizer else speech_adapter(engine, settings=settings))
    listens = transcriber if transcriber is not None else transcription_adapter(settings=settings)
    mixed = blending.mix([(clip, share) for _, clip, share in found], speaks)
    parts = blending.shares([share for _, _, share in found])
    target = Path(target)
    name = slug(keep) if keep else "blend"
    said_by = Voice(name, emotion or NEUTRAL, speaks.name, name)
    cut = None
    with scratch_.folder("blend", settings=settings) as scratch:
        take = line.speak(words, said_by, scratch, synthesizer=blending.Blended(speaks, mixed), transcriber=listens,
                          seed=SEED if seed is None else seed, settings=settings, **how)
        if take.path is None:
            raise SpeechError(f"nothing could be said: {take.verdict.heard}")
        if not keep:
            _write(take.path, target)
        elif take.ok:
            cut = reference(take.path, target, said=take.spoken)
        like = _likeness(take.path, [clip for _, clip, _ in found], embedder, settings) if score else None
    told = {
        "output": str(target) if cut or not keep else None, **_told(take, said_by), "model": speaks.model,
        "of": [{"who": who, "clip": str(clip), "share": round(part, 4), "alike": round(like[n], 3) if like else None}
               for n, ((who, clip, _), part) in enumerate(zip(found, parts))],
        "words": take.spoken, "kept": None, "notes": cut["notes"] if cut else [],
    }
    if cut:
        recipe = target.with_suffix(".blend.json")
        recipe.write_text(json.dumps({key: told[key] for key in ("of", "seed", "model", "words")}, indent=2) + "\n",
                          encoding="utf-8")
        kept = Voice(name, said_by.emotion, engine, name, str(target.resolve()), take.spoken)
        (store or write_down)(kept, new=True)
        told["kept"] = {"persona": name, "emotion": kept.emotion, "said_file": cut["said_file"], "recipe": str(recipe)}
    return told


def mimic(
    who: str, target: str | Path, *, words: str | None = None, emotion: str | None = None, seed: int | None = None,
    keep: str | None = None, engine: str | None = None, of: int | None = None, rounds: int | None = None,
    voices: Voices | None = None, synthesizer: Callable[[str | None], Synthesizer] | None = None,
    transcriber: Transcriber | None = None, embedder: Any = None, store: Callable[..., Any] | None = None,
    settings: Settings | None = None, progress: Callable[[str], None] | None = None, **how: Any,
) -> dict[str, Any]:
    """Mix a small model's own voices until they lean towards `who`, and write the mix as `target`.

    `who` is a recording, or a persona whose voice was cloned from a clip.
    `target` is the table the model speaks from. Beside it go `words` said
    in the new voice, checked as any line is with `how` passed on to
    `line.speak`, and what the voice is a mix of. `alike` in the answer is
    how like `who` those words came out, as the speaker model hears them:
    words the mix was not found with. `nearest` is the one voice of the
    model's own that was most like `who`, and how like it the same words
    are in that voice, so that it can be seen what the mixing was worth.

    With `keep`, the persona of that name is given the table as a voice,
    which the adapter that made it speaks. Nothing is kept of a voice no
    take of which passed.
    """
    from ..speakers import embedder as speaker_adapter
    from ..speakers.names import slug
    from ..speech import NEUTRAL
    from ..speech import keep as write_down
    from ..speech import mimic as mimicking
    from . import line

    words = (PASSAGE if words is None else words).strip()
    if not words:
        raise SpeechError("there are no words to say")
    if Path(who).expanduser().is_file():
        clip = Path(who).expanduser()
        who = clip.name
    else:
        known = voices if voices is not None else StoredVoices()
        voice = known.find(slug(who), emotion)
        if not voice.reference_audio:
            raise SpeechError(f"the {voice.emotion} voice of {voice.persona!r} was not made from a clip, so there "
                              "is nothing to hear it by. A voice is mimicked from a recording")
        clip = Path(voice.reference_audio).expanduser()
        if not clip.is_file():
            raise SpeechError(f"the clip the {voice.emotion} voice of {voice.persona!r} was made from is not "
                              f"there: {clip}")
        who = voice.persona
    engine = engine or "kokoro"
    speaks = mimicking.able(synthesizer(engine) if synthesizer else speech_adapter(engine, settings=settings))
    listens = transcriber if transcriber is not None else transcription_adapter(settings=settings)
    hears = embedder if embedder is not None else speaker_adapter(settings=settings)
    target = Path(target)
    if target.suffix != speaks.suffix:
        raise SpeechError(f"the {speaks.name} speech adapter writes a voice as a {speaks.suffix} file, which "
                          f"{target.name} is not")
    sample, recipe = target.with_suffix(".wav"), target.with_suffix(".mimic.json")
    name = slug(keep) if keep else "mimic"
    seed = SEED if seed is None else seed
    wanted = {key: value for key, value in (("of", of), ("rounds", rounds)) if value is not None}
    with scratch_.folder("mimic", settings=settings) as scratch:
        found = mimicking.mimic(clip, speaks, embedder=hears, folder=Path(scratch) / "tried", seed=seed,
                                progress=progress, **wanted)
        written = speaks.write(found.table, target, of=found.of)
        said_by = Voice(name, emotion or NEUTRAL, speaks.name, str(written.resolve()))
        take = line.speak(words, said_by, scratch, synthesizer=speaks, transcriber=listens, seed=seed,
                          settings=settings, **how)
        if take.path is None:
            raise SpeechError(f"nothing could be said: {take.verdict.heard}")
        _write(take.path, sample)
        # The same words in the nearest voice there was to begin with, to say what the mixing was worth.
        nearest = found.heard[0][0]
        alone = speaks.say(take.spoken, Path(scratch) / "nearest.wav", voice=Voice(name, profile=nearest),
                           seed=take.seed)
        nearest_alike = alike(alone, clip, embedder=hears)
    told = {
        "output": str(written), "sample": str(sample), **_told(take, said_by), "engine": speaks.name,
        "model": speaks.model, "like": who, "recording": str(clip),
        "alike": round(alike(sample, clip, embedder=hears), 3), "found_at": round(found.alike, 3),
        "of": [{"voice": voice, "share": round(share, 4)} for voice, share in mimicking.told(found.of)],
        "nearest": {"voice": nearest, "alike": round(nearest_alike, 3)},
        "voices": len(found.heard), "tried": found.tried, "words": take.spoken, "kept": None,
    }
    recipe.write_text(json.dumps({key: told[key] for key in ("like", "of", "alike", "nearest", "seed", "model")},
                                 indent=2) + "\n", encoding="utf-8")
    told["recipe"] = str(recipe)
    if keep and take.ok:
        (store or write_down)(said_by, new=True)
        told["kept"] = {"persona": name, "emotion": said_by.emotion}
    return told


def revoice(
    recording: str | Path, target: str | Path, *, who: str | None = None, like: str | Path | None = None,
    emotion: str | None = None, voices: Voices | None = None, converter: Any = None, embedder: Any = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Write what is said in `recording` again, in another voice, as `target`.

    The voice is a persona's, `who`, when it was cloned from a clip, or the
    one heard in a recording, `like`. Whatever fills the `voice_conversion`
    slot does it. `before` and `alike` in the answer are how like that voice
    the recording was and how like it what was written is, as the speaker
    model hears them: a conversion that worked moves the second well over
    the first.
    """
    import time

    from .. import conversion
    from ..speakers import embedder as speaker_adapter
    from ..speakers.names import slug

    source = Path(recording).expanduser()
    if not source.is_file():
        raise SpeechError(f"{source}: no such recording")
    if (who is None) == (like is None):
        raise SpeechError("a recording is said again in a persona's voice or like a clip: give one of them")
    if like is not None:
        clip = Path(like).expanduser()
        if not clip.is_file():
            raise SpeechError(f"{clip}: no such clip")
        name = clip.name
    else:
        voice = (voices if voices is not None else StoredVoices()).find(slug(str(who)), emotion)
        clip, name = conversion.clip(voice), voice.persona
    target = Path(target)
    changes = converter if converter is not None else conversion.converter(settings=settings)
    hears = embedder if embedder is not None else speaker_adapter(settings=settings)
    # Heard first, so that a speaker model that is not there is found out before the work and not after it.
    before = alike(source, clip, embedder=hears)
    with scratch_.folder("revoice", settings=settings) as folder:
        began = time.perf_counter()
        made = Path(changes.convert(source, Path(folder) / "made.wav", like=clip))
        took = time.perf_counter() - began
        if not made.is_file() or not pcm.seconds(made):
            raise conversion.ConversionError(f"the {changes.name} adapter wrote nothing for {source.name}")
        seconds = pcm.seconds(made)
        after = alike(made, clip, embedder=hears)
        _write(made, target)
    return {
        "output": str(target), "recording": source.name, "like": name, "adapter": changes.name,
        "model": changes.model, "seconds": round(float(seconds or 0), 2), "took": round(took, 2),
        "before": round(before, 3), "alike": round(after, 3),
    }


def _likeness(made: Path, clips: Sequence[Path], embedder: Any, settings: Settings | None) -> list[float] | None:
    """How like each clip a recording is, or None when there is nothing here to hear that with."""
    from ..adapters import AdapterError
    from ..models import ModelError

    try:
        return [alike(made, clip, embedder=embedder, settings=settings) for clip in clips]
    except (ImportError, AdapterError, ModelError, ValueError):
        return None


def _told(take: Any, voice: Voice) -> dict[str, Any]:
    verdict = take.verdict
    return {"persona": voice.persona, "emotion": voice.emotion, "profile": voice.profile, "seed": take.seed,
            "attempts": take.attempts, "status": take.status, "reason": verdict.reason,
            "word_error": round(verdict.word_error, 3), "heard": verdict.heard, "bled": verdict.bled}


def _write(take: Path, target: Path) -> None:
    """A take, as the kind of file the target's name asks for."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".wav":
        shutil.copyfile(take, target)
    else:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", take, "-vn", target)


def alike(one: str | Path, other: str | Path, *, embedder: Any = None, settings: Settings | None = None) -> float:
    """How alike the voices in two recordings are, from -1 to 1, as the speaker model hears them.

    Each recording is heard whole, as one voice. What counts as the same
    person depends on the model: with the default, two clips of one person
    come out near 0.7 or over, and two people under 0.4.
    """
    from ..speakers import RATE as HEARD_AT
    from ..speakers import embedder as speaker_adapter

    hears = embedder if embedder is not None else speaker_adapter(settings=settings)
    rows = hears.embed([pcm.read(Path(sound), rate=HEARD_AT, stereo=False) for sound in (one, other)])
    return float(sum(float(a) * float(b) for a, b in zip(rows[0], rows[1])))
