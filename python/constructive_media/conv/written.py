"""Any recording written down as a `.conv` script: who spoke, what they said, and when.

The recording is transcribed, its voices are found as `media diarize` finds
them, and each turn becomes a line of the script (a long one, several), placed in the recording
with `start:` and `end:` (the `source` plugin). A voice is a character named
`VOICE1`, `VOICE2` and so on, whoever speaks most first. A voice that sounds
like a persona in the voice library, or the cast given, is only noted beside
its character as a comment; nothing is named for you.

The script that comes back parses, and its times cut the right stretch: a
line's `start:` and `end:` are where its first and last segments were heard.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .plugins import name_in_source

#: A turn is broken where one person pauses this long, so a line never runs on for minutes.
LONGEST_PAUSE_S = 4.0
#: Nor does one go on past this: someone speaking on is broken between segments, so each line is a stretch you
#: can cut. A single segment longer than this (rare; Whisper's are shorter) stays one line.
LONGEST_LINE_S = 20.0
#: Characters that would be read as markup inside a line: brackets, braces and angle brackets.
_MARKUP = str.maketrans({"[": "(", "]": ")", "{": "(", "}": ")", "<": "(", ">": ")"})


@dataclass(frozen=True)
class Turn:
    """One person speaking without anyone else between."""

    who: str
    start: float
    end: float
    text: str


def turns(segments: Sequence[Any], spoken_by: Sequence[int | None]) -> list[Turn]:
    """Segments put together while one voice keeps speaking. A segment nobody could be told from is UNKNOWN."""
    out: list[Turn] = []
    for segment, voice in zip(segments, spoken_by):
        who = f"VOICE{voice + 1}" if voice is not None else "UNKNOWN"
        text = " ".join(segment.text.split())
        if not text:
            continue
        if (out and out[-1].who == who and segment.start - out[-1].end < LONGEST_PAUSE_S
                and segment.end - out[-1].start <= LONGEST_LINE_S):
            last = out[-1]
            out[-1] = Turn(who, last.start, max(last.end, segment.end), f"{last.text} {text}")
        else:
            out.append(Turn(who, segment.start, segment.end, text))
    return out


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 2), 60)
    return f"{int(minutes)}:{rest:05.2f}" if minutes else f"{rest:.2f}"


def script(recording: str | Path, said: Sequence[Turn], offers: dict[str, Sequence[Any]] | None = None) -> str:
    """The `.conv` text: the cast, the source, and one placed line a turn."""
    offers = offers or {}
    cast = sorted({turn.who for turn in said}, key=lambda who: (who == "UNKNOWN", len(who), who))
    lines = [f"# Written from {Path(recording).name}. Each voice is a character until someone says who it is.",
             "@characters"]
    for who in cast:
        lines.append(f"{who}: {{ persona: {who.lower()} }}")
        offered = offers.get(who) or ()
        if offered:
            lines.append(f"# {who} sounds like " + ", or ".join(f"{offer.who} ({offer.alike:.2f})" for offer in offered))
    lines += ["---", f"[source {name_in_source(Path(recording).name)}]"]
    for turn in said:
        words = re.sub(r"\s+", " ", turn.text.translate(_MARKUP)).strip()
        # A segment the transcriber heard as taking no time still ends after it starts, or the script won't read.
        end = max(round(turn.end, 2), round(turn.start, 2) + 0.01)
        lines.append(f"{turn.who}[start:{_clock(turn.start)}, end:{_clock(end)}]: {words}")
    return "\n".join(lines) + "\n"


#: A sentence of this many words or more, every one of them from the sentence of fillers shown word for word, is
#: that sentence read back over a quiet stretch, not something said.
ECHO_WORDS = 6


def _echoes_fillers(text: str) -> bool:
    from ..transcription.whispercpp import VERBATIM

    shown = set(re.findall(r"[a-z']+", VERBATIM.lower()))
    said = re.findall(r"[a-z']+", text.lower())
    return len(said) >= ECHO_WORDS and all(word in shown for word in said)


def write(
    recording: str | Path, target: str | Path, *, voices: int | None = None, transcriber: Any = None,
    embedder: Any = None, library: Any = None, settings: Any = None, language: str = "en",
    by_word: bool = True, word_settings: dict[str, float] | None = None, glossary: Any = None,
    words: str | Path | None = None, again: bool = False, verbatim: bool = False,
) -> dict[str, Any]:
    """Transcribe `recording`, find its voices, and write the script to `target`.

    A recording heard before the same way is not heard again (`transcription.hearings`), unless `again`; its
    voices are found in its sound copy when there is one, and the original is not read.

    Each word goes to whoever said it (`speakers.voices.by_word`, tuned by
    `word_settings`); `by_word=False` gives each recognised sentence to one voice.

    `library` is the voice library's rows to offer from (`speakers.library.known`); by
    default they are worked out, and a library that cannot be read offers nobody.

    `glossary` (`transcription.glossary`) gives the recogniser names to listen for and mends
    the names it mishears. `words` is a file to keep every word heard in, with when it was
    said, as `media captions --save-words` keeps them.

    `verbatim` writes it down word for word, the ums and uhs and words started over in it, where the transcriber
    can (whisper.cpp's `verbatim`); a transcriber that cannot raises ValueError.
    """
    from ..speakers import embedder as default_embedder
    from ..speakers import library as voice_library
    from ..speakers import voices as found
    from ..transcription import hearings
    from ..transcription import transcriber as default_transcriber
    from .parse import parse

    recording, target = Path(recording), Path(target)
    listens = transcriber if transcriber is not None else default_transcriber(settings=settings)
    if verbatim:
        if not hasattr(listens, "verbatim"):
            raise ValueError(f"the {getattr(listens, 'name', 'chosen')} transcriber cannot write a recording down "
                             "word for word")
        listens.verbatim = True
    prompt = glossary.prompt if glossary is not None and glossary.prompt else None
    heard = hearings.hear(recording, transcriber=listens, language=language, prompt=prompt, again=again,
                          settings=settings)
    if prompt:
        from ..transcription import echoes

        heard = [segment for segment in heard if not echoes(segment.text, prompt)]
    if verbatim:
        heard = [segment for segment in heard if not _echoes_fillers(segment.text)]
    # The voices are found in the sound copy when the hearing left one: the same sound, never the original again.
    sound = hearings.copy_of(recording, settings) if hearings.remembers(listens) else None
    listened = sound or recording
    if glossary is not None:
        heard = glossary.mend_segments(heard)
    segments = [segment for segment in heard if segment.text.strip()]
    hears = embedder if embedder is not None else default_embedder(settings=settings)
    spans = found.lay([(segment.start, segment.end) for segment in segments])
    sounds = found.cuts(listened, [(start, end) for _, start, end in spans[0] + spans[1]])
    telling = found.tell([(segment.start, segment.end) for segment in segments], sounds, spans, hears, voices=voices)
    if library is None:
        try:
            library = voice_library.known(hears, settings=settings)
        except Exception:  # noqa: BLE001 - no library to read only means nobody is offered
            library = []
    offers = {f"VOICE{n + 1}": voice_library.offers(voice.centre, library)
              for n, voice in enumerate(telling.voices)}
    # A segment can hold the end of one person and the start of the next: each word goes to whoever said it.
    if by_word:
        split = [piece for pieces in found.by_word(listened, segments, telling, hears, **(word_settings or {}))
                 for piece in pieces]
    else:
        split = [(voice, segment.start, segment.end, segment.text)
                 for segment, voice in zip(segments, telling.spoken_by)]
    said = turns([SimpleNamespace(start=start, end=end, text=text) for _, start, end, text in split],
                 [voice for voice, _, _, _ in split])
    text = script(recording, said, offers)
    parse(text, source=str(target))  # what is written always reads back
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    if words is not None:
        from ..captions import save_words, words_in

        save_words(words_in(segments), words)
    return {"output": str(target), "lines": len(said), "voices": len(telling.voices),
            "unknown": sum(turn.who == "UNKNOWN" for turn in said),
            "offers": {who: [(offer.who, offer.alike) for offer in offered] for who, offered in offers.items() if offered}}
