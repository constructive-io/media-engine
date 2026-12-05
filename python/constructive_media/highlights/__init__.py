"""The moments in a recording worth cutting out on their own: a hook, a claim, a laugh, an exchange.

    media highlights talk.mp4 --count 5
    media highlights talk.mp4 --brief "the strongest claims about testing" --out picks.json

The recording is written down word by word, each word with who said it (as `media transcript` does), and
cut into sentences: a sentence ends at a full stop, a question mark, a change of speaker or a long pause.
What can be measured cheaply is measured on each: where people laugh (`audio.laughter`), how loud it is
against the rest of the recording, whether it asks a question someone else answers, and how many fillers
it has.

Then the `text` model reads the transcript a stretch at a time, with speakers and those signs marked, and
names the moments that would hold up cut out alone: what grabs in the first three seconds, a surprising
claim, a story, tension, a joke that lands. For each it gives the sentences it runs over, a title, the
hook in one line, why, a score and the mood. A `brief` says what to look for. A last pass sets the best of
them against each other, says who the people are and how they come across, and orders them.

Each moment is a whole number of sentences, from `shortest` to `longest` seconds: one that is too short
takes in the sentences after it (an answer after its question), one that is too long ends at an earlier
sentence. Moments that overlap keep the better. What is returned:

    {"recording", "model", "brief", "characters": {"VOICE1": "..."}, "highlights": [
        {"start", "end", "title", "hook", "why", "score", "sentiment", "speakers", "text", "signals"}]}

Words are `{"start", "end", "text", "speaker"}`, seconds from the start of the recording; `save_words`
keeps them, so a second look at the same recording need not write it down again. The model is any
chat-completions server: a small local one will do, and a larger one is a setting.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..settings import Settings

#: A pause this long ends a sentence, whatever the words say.
PAUSE_S = 1.2
#: Sentences the model reads at once.
STRETCH = 40
#: How often a slow model is said to be still going, in seconds.
EVERY_S = 10.0
#: The most moments carried from the stretches into the last pass.
FINALISTS = 20
#: Sentences after one that asks not to be used ("off the record") that are held back with it.
HELD_AFTER = 3


class HighlightError(RuntimeError):
    """The highlights of a recording could not be found."""


@dataclass
class Sentence:
    number: int
    start: float
    end: float
    speaker: str
    text: str
    signals: dict[str, Any] = field(default_factory=dict)
    words: list[Mapping[str, Any]] = field(default_factory=list)


# Words.

def save_words(words: Sequence[Mapping[str, Any]], path: str | Path) -> Path:
    """Keep a recording's words, as `{"words": [...]}`."""
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"words": [dict(w) for w in words]}, indent=1), encoding="utf-8")
    return target


def load_words(path: str | Path) -> list[dict[str, Any]]:
    """Words kept by `save_words`, or a plain list of them."""
    try:
        held = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise HighlightError(f"{path}: {error}") from None
    words = held.get("words") if isinstance(held, dict) else held
    if not isinstance(words, list) or not all(isinstance(w, dict) and {"start", "end", "text"} <= set(w)
                                              for w in words):
        raise HighlightError(f"{path}: not a list of words with start, end and text")
    return words


def transcribe_words(recording: str | Path, *, voices: int | None = None, transcriber: Any = None,
                     embedder: Any = None, settings: Settings | None = None,
                     language: str = "en") -> list[dict[str, Any]]:
    """Every word of `recording`, timed, with who said it: VOICE1, VOICE2... as `media transcript` names them."""
    from ..speakers import embedder as default_embedder
    from ..speakers import voices as found
    from ..transcription import hearings
    from ..transcription import transcriber as default_transcriber

    recording = Path(recording)
    listens = transcriber if transcriber is not None else default_transcriber(settings=settings)
    segments = [s for s in hearings.hear(recording, transcriber=listens, language=language, settings=settings)
                if s.text.strip()]
    sound = hearings.copy_of(recording, settings) if hearings.remembers(listens) else None
    listened = sound or recording
    if not segments:
        return []
    hears = embedder if embedder is not None else default_embedder(settings=settings)
    spans = found.lay([(s.start, s.end) for s in segments])
    sounds = found.cuts(listened, [(start, end) for _, start, end in spans[0] + spans[1]])
    telling = found.tell([(s.start, s.end) for s in segments], sounds, spans, hears, voices=voices)
    pieces = found.by_word(listened, segments, telling, hears)
    named = lambda voice: f"VOICE{voice + 1}" if voice is not None else "UNKNOWN"  # noqa: E731
    words: list[dict[str, Any]] = []
    for segment, runs in zip(segments, pieces):
        timed = [w for w in segment.words if w.text.strip()]
        if not timed:
            voice = runs[0][0] if runs else None
            words.append({"start": round(segment.start, 3), "end": round(segment.end, 3),
                          "text": " ".join(segment.text.split()), "speaker": named(voice)})
            continue
        for word in timed:
            voice = next((who for who, start, end, _ in runs if start - 0.05 <= word.start <= end + 0.05), runs[0][0])
            words.append({"start": round(word.start, 3), "end": round(word.end, 3), "text": word.text.strip(),
                          "speaker": named(voice)})
    return words


# Sentences and what can be measured on them.

def sentences(words: Sequence[Mapping[str, Any]]) -> list[Sentence]:
    """The words as sentences: ended by . ? !, a change of speaker, or a pause of `PAUSE_S`."""
    said: list[Sentence] = []
    run: list[Mapping[str, Any]] = []

    def close() -> None:
        if run:
            said.append(Sentence(len(said) + 1, float(run[0]["start"]), float(run[-1]["end"]),
                                 str(run[0].get("speaker") or "UNKNOWN"),
                                 " ".join(str(w["text"]).strip() for w in run), words=list(run)))
            run.clear()

    for word in words:
        if run and (word.get("speaker") != run[-1].get("speaker")
                    or float(word["start"]) - float(run[-1]["end"]) > PAUSE_S):
            close()
        run.append(word)
        if re.search(r"[.?!][\"')\]]*$", str(word["text"]).strip()):
            close()
    close()
    return said


def measure(said: Sequence[Sentence], recording: str | Path | None) -> None:
    """Mark each sentence with what can be measured cheaply: laughter, loudness, questions answered, fillers.

    A sentence in which someone asks for it not to be used ("off the record", "don't use that", as
    `edit.flags` hears them), and the `HELD_AFTER` after it, are marked `held`: never sent to a model,
    never picked.
    """
    from ..edit.flags import OFF_RECORD, _has
    from ..edit.said import tokens
    from ..fillers.words import FILLERS

    for n, sentence in enumerate(said):
        if any(_has(tokens(sentence.text), phrase) for phrase in OFF_RECORD):
            for k in range(n, min(len(said), n + 1 + HELD_AFTER)):
                said[k].signals["held"] = True
    for n, sentence in enumerate(said):
        tokens = re.findall(r"[a-z']+", sentence.text.lower())
        sentence.signals["fillers"] = sum(t in FILLERS for t in tokens) / max(len(tokens), 1)
        asks = sentence.text.rstrip().endswith("?")
        sentence.signals["answered"] = bool(asks and n + 1 < len(said) and said[n + 1].speaker != sentence.speaker)
    if recording is None:
        return
    try:
        _sound(said, Path(recording))
    except Exception:  # what cannot be heard is left unmeasured; the words still count
        pass


def _sound(said: Sequence[Sentence], recording: Path) -> None:
    import numpy as np

    from ..audio import laughter, pcm

    samples = pcm.read(recording, rate=laughter.RATE, stereo=False)
    rate = laughter.RATE
    levels = []
    for sentence in said:
        piece = samples[int(sentence.start * rate):max(int(sentence.end * rate), int(sentence.start * rate) + 1)]
        levels.append(float(np.sqrt(np.mean(np.square(piece.astype(np.float64))))) if len(piece) else 0.0)
    middle = float(np.median([v for v in levels if v > 0])) if any(levels) else 0.0
    for sentence, level in zip(said, levels):
        sentence.signals["loud"] = round(20 * math.log10(level / middle), 1) if level > 0 and middle > 0 else 0.0
    laughs = laughter.find(samples, rate) if len(samples) >= laughter.MIN_LENGTH_S * rate else []
    for sentence in said:
        # A laugh in the sentence, or in the three seconds after it: it landed.
        sentence.signals["laughs"] = sum(1 for laugh in laughs
                                         if sentence.start <= laugh.start_s <= sentence.end + 3.0)


def _line(sentence: Sentence) -> str:
    if sentence.signals.get("held"):
        return f"[{sentence.number}] {_clock(sentence.start)} {sentence.speaker}: (held back: someone asked for this not to be used)"
    marks = []
    if sentence.signals.get("laughs"):
        marks.append("laughter")
    if sentence.signals.get("loud", 0) >= 3:
        marks.append("loud")
    if sentence.signals.get("answered"):
        marks.append("question, answered")
    tail = f"  [{', '.join(marks)}]" if marks else ""
    return f"[{sentence.number}] {_clock(sentence.start)} {sentence.speaker}: {sentence.text}{tail}"


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


# The model.

PICK = """\
You are a sharp short-form video editor. Below is part of a transcript of a recording, one numbered sentence a
line: [number] time SPEAKER: words, with [laughter], [loud] and [question, answered] where the sound shows it.
{brief}
Find the moments in it that would make a great clip on their own, {shortest:.0f} to {longest:.0f} seconds long.
What makes people stop scrolling, best first:
- a line quotable on its own: blunt, funny or wise ("I won't get promoted for doing it well, I'll get fired for
  doing it wrong");
- a vivid comparison or analogy; a striking number; a contrarian or bold claim, with its reason;
- relatable pain: the thing everyone in the field suffers, said so they laugh because it is true;
- a short story with a payoff; an insight the speaker learned the hard way; real disagreement.
Rules: the first sentence must grab a stranger in three seconds, so never start on "so", "and", "yeah", "like",
a reply to something not shown, or a fragment. It must make sense with no context and land. Skip greetings,
logistics, thank-yous, praise of each other, and garbled lines that make no sense as written.
Answer with JSON only:
{{"moments": [{{"from": first sentence number, "to": last sentence number, "title": "a short title",
  "hook": "the opening line or idea that grabs, in one line", "why": "why it works, one sentence",
  "score": 1 to 10, "sentiment": "one or two words for the mood"}}]}}
Give at most {most} moments, only ones that truly hold up; none is a fine answer.

{transcript}
"""

FINAL = """\
You are choosing which clips to post from one recording. {brief}
What makes people stop scrolling, best first: a line quotable on its own (blunt, funny or wise); a vivid
comparison; a striking number; a bold claim with its reason; relatable pain said so people laugh because it is
true; a short story with a payoff. Clips whose words are garbled or make no sense as written score low.
Here are candidate clips, each with its title, hook, why, score and transcript:

{clips}

1. Score each again from 1 to 10, comparing them with each other{brief_rule}. Use the whole scale: no more than
   three may score 9 or 10, and the dull ones 5 or below.
2. Say who the speakers are and how each comes across, in a few words each (from what they say).
Answer with JSON only:
{{"scores": {{"<clip number>": score, ...}}, "characters": {{"<SPEAKER>": "who they seem to be and how they come across"}}}}
"""


def _ask(writer: Any, prompt: str, what: str, progress: Callable[[str], None] | None) -> dict[str, Any] | None:
    """One answer from the model, as JSON, with a clock beside it while it thinks."""
    from .. import text

    pieces: list[str] = []
    stop = threading.Event()
    began = time.perf_counter()

    def going() -> None:
        while not stop.wait(EVERY_S):
            written = sum(len(p) for p in pieces)
            progress(f"{what}: {round(time.perf_counter() - began)} s, "  # type: ignore[misc]
                     + (f"{written} characters written" if written else "the model is thinking"))

    clock = threading.Thread(target=going, daemon=True) if progress else None
    if clock:
        clock.start()
    try:
        for piece in text.reply(writer, [{"role": "user", "content": prompt}], limit=12000):
            pieces.append(piece)
    finally:
        stop.set()
    return text.read("".join(pieces))


def _weak(sentence: Sentence) -> bool:
    """A sentence a clip should not open on: a backchannel, a word or two ("Yeah.", "Memory leaks.")."""
    return len(re.findall(r"[a-z0-9']+", sentence.text.lower())) <= 2


def _fit(said: Sequence[Sentence], first: int, last: int, shortest: float, longest: float) -> tuple[int, int]:
    """Sentence indexes widened or cut to last from `shortest` to `longest` seconds, whole sentences only.

    A sentence of a word or two at the start ("Yeah.") is passed over, as long as one comes after it.
    """
    first, last = max(0, first), min(len(said) - 1, max(first, last))
    while first < last and _weak(said[first]):
        first += 1
    while said[last].end - said[first].start < shortest and last + 1 < len(said):
        if said[last + 1].end - said[first].start > longest:
            break
        last += 1
    while said[last].end - said[first].start > longest and last > first:
        last -= 1
    return first, last


def _within(said: Sequence[Sentence], first: int, last: int, begins: float | None, shortest: float,
            longest: float) -> tuple[int, float | None] | None:
    """The moment's last sentence, and where it ends when that is inside it, so it runs `shortest` to `longest`.

    Once the start has moved to the hook, the end is moved again: on by whole sentences to reach `shortest`,
    back by whole sentences to keep to `longest`, and inside its last sentence, at a word, when that one
    sentence alone runs too long. None when it cannot be made long enough.
    """
    start = begins if begins is not None else said[first].start
    while (said[last].end - start < shortest and last + 1 < len(said) and said[last + 1].end - start <= longest
           and not said[last + 1].signals.get("held")):
        last += 1
    while said[last].end - start > longest and last > first:
        last -= 1
    ends = None
    if said[last].end - start > longest:
        inside = [w for w in said[last].words if float(w["end"]) - start <= longest and float(w["end"]) > start]
        if not inside:
            return None
        ends = float(inside[-1]["end"])
    if (ends if ends is not None else said[last].end) - start < shortest:
        return None
    return last, ends


def _hooked(said: Sequence[Sentence], first: int, hook: str, last: int | None = None) -> float | None:
    """Where in the moment's first sentences the model's hook begins, to the word: the clip starts there.

    The hook is the model's quote of the opening line. Its first words are looked for among the words of the
    moment's first two sentences; where at least three of five match, that word is the start. None when the
    hook is not a quote of them.
    """
    quoted = re.findall(r"[a-z0-9']+", hook.lower())[:5]
    if len(quoted) < 3:
        return None
    until = first + 2 if last is None else min(first + 2, last + 1)
    words = [w for s in said[first:until] for w in s.words]
    plain = [re.sub(r"[^a-z0-9']", "", str(w["text"]).lower()) for w in words]
    best, at = 0, None
    for k in range(len(words)):
        same = sum(1 for a, b in zip(plain[k:k + len(quoted)], quoted) if a == b)
        if same > best:
            best, at = same, k
    return float(words[at]["start"]) if at is not None and best >= 3 else None


def find(
    recording: str | Path | None, *, count: int = 5, shortest: float = 20.0, longest: float = 60.0,
    brief: str | None = None, words: Sequence[Mapping[str, Any]] | None = None, writer: Any = None,
    settings: Settings | None = None, progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """The `count` moments of `recording` most worth cutting out on their own: see the module."""
    from .. import text

    if count <= 0 or shortest <= 0 or longest < shortest:
        raise HighlightError("count is above 0, and shortest above 0 and no longer than longest")
    settings = settings or Settings.from_env()
    if words is None:
        if recording is None:
            raise HighlightError("give a recording, or its words")
        if progress:
            progress("writing the recording down, word by word, with who said each")
        words = transcribe_words(recording, settings=settings)
    said = sentences(words)
    if not said:
        raise HighlightError("there are no words in it to find highlights in")
    measure(said, recording)
    writer = writer if writer is not None else text.writer(settings=settings)
    asked = (f"Look for this above all: {brief.strip()}\n" if brief else "")
    found: list[dict[str, Any]] = []
    stretches = [said[k:k + STRETCH] for k in range(0, len(said), STRETCH - 5)]
    for n, stretch in enumerate(stretches, start=1):
        what = f"reading {n} of {len(stretches)}"
        if progress:
            progress(f"{what}: sentences {stretch[0].number} to {stretch[-1].number}")
        answer = _ask(writer, PICK.format(brief=asked, shortest=shortest, longest=longest,
                                          most=max(2, count), transcript="\n".join(_line(s) for s in stretch)),
                      what, progress) or {}
        for moment in answer.get("moments") or []:
            try:
                first, last = int(moment["from"]) - 1, int(moment["to"]) - 1
            except (KeyError, TypeError, ValueError):
                continue
            if not 0 <= first < len(said):
                continue
            first, last = _fit(said, first, last, shortest, longest)
            if any(s.signals.get("held") for s in said[first:last + 1]):
                continue
            hook = str(moment.get("hook") or "").strip()
            begins = _hooked(said, first, hook, last)
            # A hook said in the next sentence starts the moment there.
            while begins is not None and first < last and said[first].end < begins:
                first += 1
            kept = _within(said, first, last, begins, shortest, longest)
            if kept is None:
                continue
            last, ends = kept
            # Whatever it was widened to, nothing held back may be in it.
            if any(s.signals.get("held") for s in said[first:last + 1]):
                continue
            found.append({"first": first, "last": last, "begins": begins, "ends": ends,
                          "title": str(moment.get("title") or "").strip(),
                          "hook": str(moment.get("hook") or "").strip(), "why": str(moment.get("why") or "").strip(),
                          "score": _number(moment.get("score")), "sentiment": str(moment.get("sentiment") or "")})
    found = _apart(sorted(found, key=lambda m: -(m["score"] + _bonus(said, m))), said)[:FINALISTS]
    characters: dict[str, str] = {}
    if found:
        if progress:
            progress(f"weighing the best {len(found)} against each other")
        clips = "\n\n".join(
            f"Clip {k}: {m['title']} ({_clock(said[m['first']].start)}-{_clock(said[m['last']].end)})\n"
            f"Hook: {m['hook']}\nWhy: {m['why']}\nScore: {m['score']}\n"
            + "\n".join(_clipped(said, m)) for k, m in enumerate(found, start=1))
        final = _ask(writer, FINAL.format(brief=asked, clips=clips,
                                          brief_rule=", and how well it fits what to look for" if brief else ""),
                     "weighing", progress) or {}
        scores = final.get("scores") if isinstance(final.get("scores"), dict) else {}
        for k, moment in enumerate(found, start=1):
            again = _number(scores.get(str(k), scores.get(k)))
            if again:
                moment["score"] = round((moment["score"] + 2 * again) / 3, 2)
        if isinstance(final.get("characters"), dict):
            characters = {str(k): str(v) for k, v in final["characters"].items()}
    ordered = sorted(found, key=lambda m: -(m["score"] + _bonus(said, m)))
    return {
        "recording": str(recording) if recording is not None else None, "model": getattr(writer, "model", None),
        "brief": brief, "sentences": len(said), "characters": characters,
        "highlights": [_shown(said, m) for m in ordered[:count]],
        # Every moment weighed in the last pass, for a person to see what else was in the running.
        "considered": [{k: v for k, v in _shown(said, m).items() if k != "text"} for m in ordered],
    }


def _number(value: Any) -> float:
    try:
        return max(0.0, min(10.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _bonus(said: Sequence[Sentence], moment: Mapping[str, Any]) -> float:
    """A little more for what the sound says landed: a laugh, an answered question; a little less for fillers."""
    span = said[moment["first"]:moment["last"] + 1]
    laughs = sum(s.signals.get("laughs", 0) for s in span)
    answered = any(s.signals.get("answered") for s in span)
    fillers = sum(s.signals.get("fillers", 0.0) for s in span) / max(len(span), 1)
    return min(laughs, 2) * 0.5 + (0.3 if answered else 0.0) - min(fillers * 10, 1.0)


def _apart(moments: Sequence[dict[str, Any]], said: Sequence[Sentence] | None = None) -> list[dict[str, Any]]:
    """The moments, best first, without any that overlap a better one by more than a third of the shorter, in time."""
    def span(m: Mapping[str, Any]) -> tuple[float, float]:
        if said is None:
            return float(m["first"]), float(m["last"] + 1)
        begins = m.get("begins")
        return (begins if begins is not None else said[m["first"]].start), (m.get("ends") or said[m["last"]].end)

    kept: list[dict[str, Any]] = []
    for moment in moments:
        a, b = span(moment)
        clear = True
        for other in kept:
            c, d = span(other)
            if max(0.0, min(b, d) - max(a, c)) > min(b - a, d - c) / 3:
                clear = False
                break
        if clear:
            kept.append(moment)
    return kept


def _shown(said: Sequence[Sentence], moment: Mapping[str, Any]) -> dict[str, Any]:
    span = said[moment["first"]:moment["last"] + 1]
    begins = moment.get("begins")
    speakers: list[str] = []
    for s in span:
        if s.speaker not in speakers:
            speakers.append(s.speaker)
    return {
        "start": round(begins if begins is not None else span[0].start, 2),
        "end": round(moment.get("ends") or span[-1].end, 2),
        "title": moment["title"],
        "hook": moment["hook"], "why": moment["why"], "score": round(moment["score"], 2),
        "sentiment": moment["sentiment"], "speakers": speakers,
        "text": " ".join(f"{s.speaker}: {_said(s, moment, k, len(span))}"
                         if k == 0 or s.speaker != span[k - 1].speaker else _said(s, moment, k, len(span))
                         for k, s in enumerate(span)),
        "signals": {"laughs": sum(s.signals.get("laughs", 0) for s in span),
                    "answered": any(s.signals.get("answered") for s in span),
                    "fillers": round(sum(s.signals.get("fillers", 0.0) for s in span) / len(span), 3)},
    }


def _from(sentence: Sentence, begins: float | None) -> str:
    """A sentence's words from `begins` on, when the clip starts inside it."""
    if begins is None or not sentence.words or begins <= sentence.start:
        return sentence.text
    return " ".join(str(w["text"]).strip() for w in sentence.words if float(w["start"]) >= begins - 1e-6).strip()


def _said(sentence: Sentence, moment: Mapping[str, Any], k: int, of: int) -> str:
    """A sentence of a moment as far as the moment has it: from its start in the first, to its end in the last."""
    begins = moment.get("begins") if k == 0 else None
    ends = moment.get("ends") if k == of - 1 else None
    if (begins is None or begins <= sentence.start) and ends is None:
        return sentence.text
    if not sentence.words:
        return sentence.text
    return " ".join(str(w["text"]).strip() for w in sentence.words
                    if (begins is None or float(w["start"]) >= begins - 1e-6)
                    and (ends is None or float(w["end"]) <= ends + 1e-6)).strip()


def _clipped(said: Sequence[Sentence], moment: Mapping[str, Any]) -> list[str]:
    """The moment's lines as the model is shown them, cut where the moment starts and ends."""
    span = said[moment["first"]:moment["last"] + 1]
    lines = []
    for k, s in enumerate(span):
        line = _line(s)
        if not s.signals.get("held") and (k == 0 or k == len(span) - 1):
            line = line.replace(s.text, _said(s, moment, k, len(span)), 1)
        lines.append(line)
    return lines
