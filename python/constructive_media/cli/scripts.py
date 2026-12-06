"""Commands that read `.conv` scripts."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .listen import people, positive


def register(commands: Any) -> None:
    command = commands.add_parser(
        "conv", help="check .conv scripts, or print one as the scene it describes",
        description="Read each script and report everything wrong in it: the line, what is wrong and "
                    "how to mend it. With --json, print one script as the scene it describes.",
    )
    command.add_argument("scripts", nargs="+", metavar="script", help="a .conv script")
    command.add_argument("--banks", action="append", default=[], metavar="FOLDER",
                         help="where `@include NAME` finds NAME.sounds; give it again for more folders "
                              "(default: a `banks` folder beside the script, then one here)")
    command.add_argument("--json", action="store_true", help="print the scene as JSON")
    command.add_argument("--compact", action="store_true", help="with --json: on one line")
    command.set_defaults(run=run_conv)

    command = commands.add_parser(
        "transcript", help="write any recording down as a .conv script: who spoke, what they said, and when",
        description="Transcribe a recording, find its voices, and write one line for each turn, placed in the "
                    "recording with start: and end:. Each voice is a character, VOICE1 speaking most; one that "
                    "sounds like a persona in the voice library is noted beside it, never named for you. "
                    "The script reads back with media conv.",
    )
    command.add_argument("recording", help="a sound or video file; or, with --glossary, a script (.conv) or words "
                         "file (.json) already written, to mend without hearing it again")
    command.add_argument("output", help="the .conv file to write (with a words file to mend, the .json)")
    command.add_argument("--glossary", metavar="FILE", help="names the recogniser mishears, one a line: "
                         "`heard => written`, or a name alone to listen for; each is mended in what is written")
    command.add_argument("--save-words", metavar="FILE", help="also keep every word heard, with when it was said, "
                         "as `media captions --save-words` does (RECORDING.words.json beside the recording is "
                         "where `media shorts` looks)")
    command.add_argument("--verbatim", action="store_true", help="word for word: the ums, uhs and words started "
                         "over written down, as said, so an editor reading the script sees them (whisper.cpp is shown "
                         "a sentence full of them first); `media shorts` takes them out of what it makes")
    command.add_argument("--voices", type=people, metavar="N", help="how many people speak, when you know")
    command.add_argument("--language", default="en", help="the language spoken (default: en)")
    command.add_argument("--again", action="store_true", help="hear the recording again, though it was heard before "
                         "(a recording is heard once and kept by its content: `media heard`)")
    command.add_argument("--whole-segments", action="store_true",
                         help="give each sentence the recogniser heard to one voice, as before, in place of "
                              "giving each word to whoever said it")
    command.add_argument("--word-step", type=positive, metavar="SECONDS", default=0.25,
                         help="how often the voice is judged within a sentence (default: 0.25)")
    command.add_argument("--word-around", type=positive, metavar="SECONDS", default=0.6,
                         help="how many seconds either side of each moment are heard to judge it (default: 0.6)")
    command.add_argument("--word-margin", type=float, metavar="N", default=0.06,
                         help="how much nearer one voice must sound than the next for a moment to count, "
                              "0 to 1 (default: 0.06)")
    command.add_argument("--shortest-run", type=positive, metavar="SECONDS", default=0.35,
                         help="the shortest run of words taken for someone else's line (default: 0.35); "
                              "shorter, and a quick \"yeah\" gets its own line, but so do more mistakes")
    command.set_defaults(run=run_transcript)

    command = commands.add_parser(
        "hear-again", help="hear a recording a second time and list the words the two hearings disagree on",
        description="Hear a recording, or a stretch of it, a second time: with a bigger model (--model), "
                    "another recogniser (--adapter), or from a cleaner copy of the sound on the same clock "
                    "(--with, such as a voice taken out from under the music). The first hearing is the "
                    "words file given, or the one kept beside the recording (RECORDING.words.json), or "
                    "heard now. Every place the two write different words is listed with its time, to be "
                    "listened to: a name, a number, a word swallowed. Spelling, case, punctuation and how a "
                    "number is written are not differences.",
    )
    command.add_argument("recording", help="a sound or video file")
    command.add_argument("--model", metavar="NAME",
                         help="the model that hears it the second time, such as large-v3 (a bigger one is slower and surer)")
    command.add_argument("--adapter", metavar="NAME", help="the recogniser that hears it the second time")
    command.add_argument("--with", dest="other", metavar="FILE",
                         help="hear this the second time in place of the recording: a cleaner copy of its sound, "
                              "on the same clock")
    command.add_argument("--words", metavar="FILE", help="the first hearing, a words file (default: RECORDING.words.json "
                         "beside the recording, or heard now)")
    command.add_argument("--from", dest="start", type=float, metavar="SECONDS", help="where the stretch starts")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="where it ends")
    command.add_argument("--glossary", metavar="FILE", help="names to listen for and mend, as `media transcript` "
                         "takes them; given to both hearings")
    command.add_argument("--language", default="en", help="the language spoken (default: en)")
    command.add_argument("--save-words", metavar="FILE", help="keep the words of the second hearing here")
    command.add_argument("--json", action="store_true", help="print the two hearings' differences as JSON")
    command.set_defaults(run=run_hear_again)

    command = commands.add_parser(
        "write", help="have a text model write a script as a persona writes, or as several talking together",
        description="Write a .conv script about something, in the manner of a persona whose prose a library "
                    "holds (media library prose): the text model is told who they are and how they write, "
                    "shown passages of their own, and asked for the words. Name several personas, with commas "
                    "between, for a conversation. Nothing is trained and any text model will do. The same "
                    "request with the same --seed is shown the same passages. Read what comes back before it "
                    "is said: it is a draft. A persona with no prose is written from what is said about them, "
                    "and that is noted.")
    command.add_argument("who", help="a persona, or several with commas between: ada or ada,otto")
    command.add_argument("about", help="what to write about")
    command.add_argument("--notes", metavar="FILE", help="a file of what is known, to write it from")
    command.add_argument("--words", type=int, default=None, metavar="N", help="about how many words (default: 300)")
    command.add_argument("--passages", type=int, default=None, metavar="N",
                         help="how many passages of each persona the model is shown (default: 4)")
    command.add_argument("--seed", type=int, default=None, metavar="N", help="which passages are shown")
    command.add_argument("--title", metavar="TEXT", help="a title, written at the top of the script")
    command.add_argument("--out", metavar="FILE", help="where to write the script (default: print it)")
    command.add_argument("--json", action="store_true", help="print what was written, and from what, as JSON")
    command.set_defaults(run=run_write)

    command = commands.add_parser(
        "life", help="read one person's life out of a family tree file (GEDCOM), to tell as a story",
        description="Read a family tree file (.ged, as any family tree program saves one) and write down what "
                    "it says of one person: who they were, where they come from, what happened in order, how "
                    "many records are behind each line, and what the file does not say. Give no name to list "
                    "who is in the file. The sheet is what `media write ... --notes` writes a story from, and "
                    "what a person checks the story against. No model is asked anything: nothing is made up. "
                    "What a family remembers and no record holds is joined on with --with, and kept apart as "
                    "what was told. Somebody with no death written is named as maybe living: a story about a "
                    "living person is theirs to agree to.")
    command.add_argument("file", help="the family tree file (.ged)")
    command.add_argument("who", nargs="?", help="some of a name, with a birth year if several share it, or an id")
    command.add_argument("--generations", type=int, default=None, metavar="N",
                         help="how far back to go: 1 is parents, 2 grandparents (default: 2)")
    command.add_argument("--with", dest="more", action="append", default=[], metavar="FILE",
                         help="a file of what is remembered or was told, joined on as that; give it again for more")
    command.add_argument("--records", action="append", default=[], metavar="FILE",
                         help="a file of what records found since say, each named, that the tree does not have "
                              "yet; give it again for more")
    command.add_argument("--out", metavar="FILE", help="where to write the sheet (default: print it)")
    command.add_argument("--json", action="store_true", help="print it as JSON")
    command.set_defaults(run=run_life)

    command = commands.add_parser(
        "proof", help="read a story as its audience will, and point at every line that is not story",
        description="Read what a script says aloud, and with --page what the page shows, and list every line "
                    "that is the making of the story and not the story: the research talking (\"no record I "
                    "have found says\"), a doubt put in front of the audience (\"where is not settled\"), the "
                    "film talking about itself (\"so there is no pin on the map\"), a stock phrase. Then a "
                    "score of a hundred: the share of lines that are nothing but story. It ends with an error "
                    "when the score is under --pass, so a build can stop on it. No model is asked anything: "
                    "it knows the ways such lines are written and finds those, so a person still reads the "
                    "story before anybody else sees it.")
    command.add_argument("scripts", nargs="+", metavar="script", help="a .conv script")
    command.add_argument("--page", metavar="FOLDER", help="the page the story is shown on, to read as well")
    command.add_argument("--pass", dest="least", type=int, default=100, metavar="N",
                         help="the least score that passes (default: 100, every line)")
    command.add_argument("--json", action="store_true", help="print it as JSON")
    command.set_defaults(run=run_proof)


def run_proof(arguments: argparse.Namespace) -> int:
    from dataclasses import asdict

    from .. import proof

    try:
        result = proof.proof(arguments.scripts, arguments.page)
    except OSError as error:
        print(f"media proof: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps({"score": result.score, "lines": result.lines, "flagged": result.flagged,
                          "findings": [asdict(found) for found in result.findings]}, indent=2))
    else:
        print(proof.report(result))
    return 0 if result.score >= arguments.least else 1


def run_write(arguments: argparse.Namespace) -> int:
    from pathlib import Path

    from .. import libraries, prose
    from ..text import TextError, writer

    kept, known = libraries.prose(), libraries.about()
    writers, bare = [], []
    for who in [one.strip() for one in arguments.who.split(",") if one.strip()]:
        said, has = known.get(who), kept.get(who)
        if said is None and has is None:
            print(f"media: no library added says who {who} is or how they write. See: media library list",
                  file=sys.stderr)
            return 1
        if has is None:
            bare.append(who)
        writers.append(prose.Writing(who, said.name if said else None, said.bio if said else None,
                                     has.card if has else None, has.read() if has else ()))
    try:
        notes = Path(arguments.notes).expanduser().read_text(encoding="utf-8") if arguments.notes else None
        written = prose.write(writer(), writers, arguments.about, words=arguments.words or prose.WORDS,
                              passages=prose.SHOWN if arguments.passages is None else arguments.passages,
                              notes=notes, seed=arguments.seed)
    except (prose.ProseError, TextError, OSError) as error:
        print(f"media: {error}", file=sys.stderr)
        return 1
    script = prose.as_conv(written, writers, title=arguments.title)
    if arguments.out:
        Path(arguments.out).expanduser().write_text(script, encoding="utf-8")
    if arguments.json:
        print(json.dumps({"script": arguments.out, "conv": script, "lines": len(written.lines),
                          "words": written.words, "left_out": written.left_out, "model": written.model,
                          "seed": written.seed, "without_prose": bare}, indent=2, ensure_ascii=False))
        return 0
    told = sys.stderr if not arguments.out else sys.stdout
    if not arguments.out:
        print(script, end="")
    print(f"{'wrote ' + arguments.out if arguments.out else 'written'}: {len(written.lines)} "
          f"line{'' if len(written.lines) == 1 else 's'}, {written.words} words, by {written.model}, "
          f"seed {written.seed}", file=told)
    for who in bare:
        print(f"  note: no library holds prose for {who}, so they were written from what is said about them",
              file=told)
    if written.left_out:
        print(f"  note: {written.left_out} line{'' if written.left_out == 1 else 's'} the model gave to nobody "
              "asked for were left out", file=told)
    if arguments.out:
        print(f"read it, then: media say {arguments.out}")
    return 0


def run_conv(arguments: argparse.Namespace) -> int:
    from .. import conv, libraries

    shared = libraries.banks()
    if arguments.json and len(arguments.scripts) > 1:
        print("media: --json prints one script", file=sys.stderr)
        return 2
    failed = 0
    for script in arguments.scripts:
        if not os.path.isfile(script):
            print(f"{script}: no such file\n", file=sys.stderr)
            failed += 1
            continue
        try:
            scene = conv.load(script, banks=[*conv.bank_folders(script, arguments.banks), *shared])
        except conv.ConvError as error:
            print(conv.report(error.problems, script) + "\n", file=sys.stderr)
            failed += 1
            continue
        if arguments.json:
            print(json.dumps(scene, ensure_ascii=False, indent=None if arguments.compact else 2,
                             separators=(",", ":") if arguments.compact else None))
        else:
            print(f"ok  {script}")
    if len(arguments.scripts) > 1:
        print(f"{len(arguments.scripts) - failed} ok, {failed} with problems")
    return 1 if failed else 0


def run_life(arguments: argparse.Namespace) -> int:
    from pathlib import Path

    from .. import gedcom

    try:
        tree = gedcom.read(arguments.file)
        if not arguments.who:
            people = gedcom.listing(tree)
            if arguments.json:
                print(json.dumps({"file": arguments.file, "people": people}, indent=2, ensure_ascii=False))
                return 0
            for one in people:
                print(f"{one['id']:<16} {one['name']}" + (f" ({one['span']})" if one["span"] else "")
                      + (", may be living" if one["living"] else "")
                      + f": {one['events']} thing{'' if one['events'] == 1 else 's'} written, "
                        f"{one['records']} record{'' if one['records'] == 1 else 's'}")
            print(f"{len(people)} people. Whose life: media life {arguments.file} \"NAME\"")
            return 0
        person = gedcom.find(tree, arguments.who)
        more, found = (tuple((Path(one).stem.replace("-", " ").replace("_", " "),
                              Path(one).expanduser().read_text(encoding="utf-8")) for one in files)
                       for files in (arguments.more, arguments.records))
        sheet = gedcom.sheet(tree, person, more=more, found=found,
                             generations=gedcom.GENERATIONS if arguments.generations is None
                             else arguments.generations)
    except (gedcom.GedcomError, OSError) as error:
        print(f"media: {error}", file=sys.stderr)
        return 1
    if arguments.out:
        Path(arguments.out).expanduser().write_text(sheet, encoding="utf-8")
    if arguments.json:
        print(json.dumps({"person": person.name, "id": person.id.strip("@"), "living": person.living(),
                          "sheet": arguments.out, "markdown": sheet,
                          "events": len(gedcom.timeline(tree, person)), "told": [name for name, _ in more], "recorded": [name for name, _ in found]},
                         indent=2, ensure_ascii=False))
        return 0
    if not arguments.out:
        print(sheet, end="")
        return 0
    print(f"wrote {arguments.out}: the life of {person.name}, {len(gedcom.timeline(tree, person))} things in order")
    if person.living():
        print("  note: the file has no death for them. A story about a living person is theirs to agree to")
    print(f"  a story from it: media write WHO \"the life of {person.name}\" --notes {arguments.out}")
    return 0


def run_transcript(arguments: argparse.Namespace) -> int:
    from ..conv import written
    from ..transcription import glossary as names

    if not os.path.isfile(arguments.recording):
        print(f"media: {arguments.recording}: no such file", file=sys.stderr)
        return 2
    try:
        glossary = names.read(arguments.glossary) if arguments.glossary else None
    except names.GlossaryError as error:
        print(f"media: --glossary {error}", file=sys.stderr)
        return 2
    if arguments.recording.lower().endswith((".conv", ".json")):
        if arguments.save_words:
            print("media: --save-words keeps the words heard; a script or words file being mended is not heard",
                  file=sys.stderr)
            return 2
        return _mend(arguments.recording, arguments.output, glossary)
    if arguments.save_words:
        from pathlib import Path

        kept = Path(arguments.save_words).expanduser().resolve()
        if kept in (Path(arguments.recording).expanduser().resolve(), Path(arguments.output).expanduser().resolve()):
            print(f"media: --save-words {arguments.save_words} is the recording or the script: keep the words "
                  "somewhere else", file=sys.stderr)
            return 2
    from .. import ffmpeg

    found = ffmpeg.probe(arguments.recording)
    if found is None or not found.has_audio:
        print(f"media: {arguments.recording}: " + ("not a recording ffmpeg can read" if found is None else "no sound in it"),
              file=sys.stderr)
        return 2
    try:
        told = written.write(arguments.recording, arguments.output, voices=arguments.voices,
                             language=arguments.language, by_word=not arguments.whole_segments,
                             glossary=glossary, words=arguments.save_words, again=arguments.again,
                             verbatim=arguments.verbatim, word_settings={"step": arguments.word_step, "around": arguments.word_around,
                                            "margin": arguments.word_margin, "shortest": arguments.shortest_run})
    except OSError as error:
        print(f"media: {arguments.output}: {error.strerror or error}", file=sys.stderr)
        return 1
    except ValueError as error:
        if not arguments.verbatim:
            raise
        print(f"media: --verbatim: {error}", file=sys.stderr)
        return 2
    print(f"{told['output']}: {told['lines']} lines, {told['voices']} voices"
          + (f", {told['unknown']} lines nobody could be told from" if told["unknown"] else ""))
    for who, offered in told["offers"].items():
        print(f"  {who} sounds like " + ", or ".join(f"{name} ({alike:.2f})" for name, alike in offered))
    if arguments.save_words:
        print(f"  the words heard are kept in {arguments.save_words}")
    return 0


def run_hear_again(arguments: argparse.Namespace) -> int:
    from pathlib import Path

    from .. import captions
    from ..transcription import TranscriptionError, again
    from ..transcription import glossary as names

    recording = Path(arguments.recording)
    other = Path(arguments.other) if arguments.other else None
    for given in (recording, other):
        if given is not None and not given.is_file():
            print(f"media: {given}: no such file", file=sys.stderr)
            return 2
    if not (arguments.model or arguments.adapter or other):
        print("media: say what hears it the second time: --model NAME (a bigger model), --adapter NAME, or "
              "--with FILE (a cleaner copy of the sound)", file=sys.stderr)
        return 2
    try:
        again.check_range(arguments.start, arguments.end)
        glossary = names.read(arguments.glossary) if arguments.glossary else None
    except (TranscriptionError, names.GlossaryError) as error:
        print(f"media: {error}", file=sys.stderr)
        return 2
    kept = Path(arguments.words) if arguments.words else recording.with_name(recording.stem + ".words.json")
    if arguments.words or kept.is_file():
        try:
            first = again.within(captions.load_words(kept), arguments.start, arguments.end)
        except captions.CaptionError as error:
            print(f"media: {error}", file=sys.stderr)
            return 2
        if glossary is not None:
            first = glossary.mend_words(first)
        told_first = f"{kept.name}, kept before"
    else:
        if not arguments.json:
            print(f"  hearing {recording.name} the first time")
        first = again.heard(recording, start=arguments.start, end=arguments.end, language=arguments.language,
                            glossary=glossary)
        told_first = "heard now"
    hears = again.another(arguments.adapter, model=arguments.model)
    if not arguments.json:
        print(f"  hearing {(other or recording).name} again with {hears.name} {hears.model}")
    second = again.heard(other or recording, transcriber=hears, start=arguments.start, end=arguments.end,
                         language=arguments.language, glossary=glossary)
    if arguments.save_words:
        captions.save_words(second, arguments.save_words)
    places = again.compare(first, second)
    if arguments.json:
        print(json.dumps({"first": {"words": len(first), "from": told_first},
                          "second": {"words": len(second), "file": str((other or recording).resolve()),
                                     "adapter": hears.name, "model": hears.model},
                          "from": arguments.start, "to": arguments.end, "disagree": places}, indent=2))
        return 0
    for place in places:
        print(f"  {_clock(place['start'])}-{_clock(place['end'])}  first: {place['first'] or '(nothing)'}"
              f"  |  second: {place['second'] or '(nothing)'}")
    print(f"{len(places)} place{'' if len(places) == 1 else 's'} the two hearings disagree on; "
          f"{len(first)} words heard first ({told_first}), {len(second)} the second time")
    return 0


def _clock(seconds: float) -> str:
    minutes, rest = divmod(max(0.0, seconds), 60)
    return f"{int(minutes)}:{rest:05.2f}"


def _mend(given: str, output: str, glossary: Any) -> int:
    """A script or words file already written, its names mended by a glossary, written to `output`."""
    from pathlib import Path

    from .. import captions

    if glossary is None:
        print(f"media: {given} is written already: give --glossary to mend its names, or a recording to hear",
              file=sys.stderr)
        return 2
    source, target = Path(given).expanduser(), Path(output).expanduser()
    if target.suffix.lower() != source.suffix.lower():
        print(f"media: {given} is mended into a {source.suffix.lower()} file like itself, not {target.name}",
              file=sys.stderr)
        return 2
    if source.suffix.lower() == ".json":
        try:
            words = captions.load_words(source)
        except (captions.CaptionError, UnicodeDecodeError) as error:
            print(f"media: {given}: not a words file that can be read ({error})", file=sys.stderr)
            return 2
        mended = glossary.mend_words(words)
        try:
            captions.save_words(mended, target)
        except OSError as error:
            print(f"media: {output}: {error.strerror or error}", file=sys.stderr)
            return 1
        heard = {(w["start"], w["end"], w["text"]) for w in words}
        changed = sum(1 for w in mended if (w["start"], w["end"], w["text"]) not in heard)
    else:
        from ..conv import ConvError, parse

        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"media: {given}: not a script that can be read ({error})", file=sys.stderr)
            return 2
        mended_text = glossary.mend_script(text)
        try:
            parse(mended_text, source=str(target), strict=False)
        except ConvError as error:
            print(f"media: the mended script does not read: {error}", file=sys.stderr)
            return 1
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(mended_text, encoding="utf-8")
        except OSError as error:
            print(f"media: {output}: {error.strerror or error}", file=sys.stderr)
            return 1
        changed = sum(1 for a, b in zip(text.splitlines(), mended_text.splitlines()) if a != b)
    print(f"{target}: {changed} {'word' if source.suffix.lower() == '.json' else 'line'}{'' if changed == 1 else 's'} "
          f"mended by the glossary")
    return 0
