"""Commands for speech: who there is, who can speak, what speaks them, and a script said aloud."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

from .. import spaces


def register(commands: Any) -> None:
    command = commands.add_parser(
        "persona", help="write down who somebody is, or show what is known of them",
        description="Say what kind of persona somebody is, a real person or an invented character, and a "
                    "few words about them. What is not given is left as it was. With neither, show what "
                    "is known of them. Voices are given with `media voice` and `media name`.",
    )
    command.add_argument("who", help="the persona's name, or their slug")
    command.add_argument("--kind", choices=("person", "character"),
                         help="a real person, or an invented character (default for somebody new: person)")
    command.add_argument("--bio", metavar="TEXT", help="a few words about them; \"\" takes them away")
    command.add_argument("--new", action="store_true", help="add this persona if they are not known yet")
    command.set_defaults(run=run_persona)

    command = commands.add_parser(
        "personas", help="list everybody, with how many voices each has",
        description="List every persona: their name, what kind they are, how many voices found in recordings "
                    "were named as theirs, how many voices can speak as them, and their slug.",
    )
    command.set_defaults(run=run_personas)

    command = commands.add_parser(
        "voices", help="list the voices that can speak",
        description="List every voice: whose it is, the emotion it speaks in, the adapter that speaks it "
                    "and what that adapter knows it by.",
    )
    command.set_defaults(run=run_voices)

    command = commands.add_parser(
        "voice", help="give somebody a voice, or take one away",
        description="Write down a voice for a persona: the adapter that speaks it and what that adapter "
                    "knows it by. A persona has one voice for each emotion; a second for the same emotion "
                    "takes the place of the first. No sound is kept: a voice is a name, and where its "
                    "reference recording is when it has one.",
    )
    command.add_argument("who", help="the persona's name, or their slug")
    command.add_argument("profile", nargs="?", help="what the adapter knows the voice by")
    command.add_argument("--emotion", metavar="NAME", help="the emotion this voice speaks in (default: neutral)")
    command.add_argument("--engine", metavar="NAME", help="the speech adapter that speaks it (default: the configured one)")
    command.add_argument("--seed", type=int, metavar="N", help="always say this voice's lines with this seed")
    command.add_argument("--reference", metavar="FILE", help="the recording the voice was made from")
    command.add_argument("--said", metavar="TEXT",
                         help="the words said in that recording (default: what is in the .txt beside it)")
    command.add_argument("--provisional", action="store_true", help="mark it as not settled yet")
    command.add_argument("--new", action="store_true", help="add the persona if they are not there yet")
    command.add_argument("--drop", action="store_true",
                         help="take the voice away: the one for --emotion, or all of the persona's")
    command.set_defaults(run=run_voice)

    command = commands.add_parser(
        "purge", help="take away the lines and stems a finished render kept",
        description="A render keeps every line as it was said, and each track on its own with --stems, so a "
                    "line can be said again and the mix made again without the rest. Once it is done they "
                    "are only weight. This shows what each render under the places given kept and how much "
                    "it weighs, and with --yes takes it away. The rendered file and its manifest stay. A "
                    "render whose output is gone is left alone, and so is one with a line still waiting to "
                    "be listened to, unless --unreviewed. Afterwards, saying the script again says every "
                    "line again.",
    )
    command.add_argument("paths", nargs="+", metavar="path",
                         help="a rendered file, its manifest, or a folder to look through for renders")
    command.add_argument("--yes", action="store_true", help="take them away; without it, only show what would go")
    command.add_argument("--unreviewed", action="store_true",
                         help="also from a render with a line that still wants listening to")
    command.set_defaults(run=run_purge)

    command = commands.add_parser(
        "say", help="render a .conv script as sound, or say a few words in one voice",
        description="Say every line of a script in its persona's voice, listen back to each and say it again "
                    "until a take passes, put every sound in its place, and mix it all into one file. Beside "
                    "the output are kept every line as it was said, a manifest of how each was judged and "
                    "where everything landed, every word with when it was said (OUTPUT.words.json, as heard "
                    "when each line was checked and spelt as the script spells it), and each track on its own "
                    "with --stems. The render is written "
                    "down, and so is every line that should be listened to. With --voice there is no script: "
                    "the words are given, said in that persona's voice, checked the same way and written as "
                    "the output, as in `media say --voice ada \"The lantern is lit.\" out.wav`.",
    )
    command.add_argument("script", help="a .conv script; with --voice, the words to say")
    command.add_argument("output", nargs="?",
                         help="the file to write; its ending says what kind, such as .flac or .wav")
    command.add_argument("--layers", metavar="LIST",
                         help="how the words are said, laid over what they say, with commas between: numbers, "
                              "web and acronyms (on unless taken away), tech-words, fillers, a word list's "
                              ".json, `default`, `-NAME` to take one away (on its own, from the defaults), or `none` (default: default)")
    command.add_argument("--dry-run", action="store_true",
                         help="print every line the layers say differently from how it is written, and say nothing")
    command.add_argument("--voice", metavar="WHO", help="say the words given, in this persona's voice, "
                                                        "instead of rendering a script")
    command.add_argument("--emotion", metavar="NAME", help="with --voice: the emotion to say them in "
                                                           "(default: neutral)")
    command.add_argument("--seed", type=int, metavar="N", help="with --voice: the seed of the first take")
    command.add_argument("--speed", type=float, metavar="N",
                         help="how fast the words are said against the voice's own pace, from 0.5 to 2: 0.9 is a "
                              "tenth slower. In a script it is for every line whose character, line or span "
                              "names no `speed:` of its own (default: 1, the voice's own pace)")
    command.add_argument("--sentences", type=int, nargs="?", const=True, metavar="WORDS",
                         help="say a line of several sentences a few sentences at a time, each piece gathered "
                              "to this many words (default: 25), so a long line keeps the pace of a short one; "
                              "`--sentences 1` says every sentence by itself")
    command.add_argument("--banks", action="append", default=[], metavar="FOLDER",
                         help="where `@include NAME` finds NAME.sounds; give it again for more folders "
                              "(default: a `banks` folder beside the script, then one here; the banks of "
                              "libraries added with `media library add` are looked in after either)")
    command.add_argument("--sounds", action="append", default=[], metavar="FOLDER",
                         help="where sound files are looked for before the script's own folder; "
                              "give it again for more folders")
    command.add_argument("--stems", action="store_true", help="also write each track on its own")
    command.add_argument("--only", metavar="WHO", help="say again only these, personas or lines by number with "
                                                       "commas between, and keep every other line as it was")
    command.add_argument("--keep", action="store_true",
                         help="say nothing again that was said here before with the same words: for a change to "
                              "the music or the sounds. A line that is new or has changed is still said")
    command.add_argument("--attempts", type=int, metavar="N", help="how many times a line is tried before more is done")
    command.add_argument("--reword", action="store_true",
                         help="when no take of a line passes, have the text model reword it and say that. "
                              "This changes what the script says")
    command.add_argument("--gap", type=float, metavar="SECONDS", help="the quiet after every line (default: 0.45)")
    command.add_argument("--loudness", type=float, metavar="LUFS", help="how loud the whole is (default: -16)")
    command.add_argument("--as-mixed", action="store_true", help="leave the loudness as the mix came out")
    command.add_argument("--without-generated", action="store_true",
                         help="leave out the sounds that are made from a prompt instead of stopping at them")
    command.add_argument("--label", metavar="NAME", help="the name the render is written down under "
                                                         "(default: the output's name)")
    command.set_defaults(run=run_say)


    command = commands.add_parser(
        "reference", help="measure a recording of a voice, or cut it into a clip a voice can be cloned from",
        description="With only a recording: say how long it is, how loud, and what would make it a poor clip to "
                    "clone a voice from. With an output as well: cut the recording into such a clip, with the "
                    "rumble and the quiet at its ends taken off, as one channel at 24 kHz and -19 LUFS, and "
                    "write its words beside it in a .txt file. The words are the ones given with --said, or "
                    "with --listen the ones a transcriber hears in the clip as cut, for you to read against "
                    "the sound and put right. A clip is best between 15 and 28 seconds, of one person "
                    "speaking one way, ending in the quiet after a calm sentence: a model goes on from where "
                    "its clip stops, so one that stops mid-word, or whose words say more than its sound, is "
                    "heard at the start of every line. --tighten takes the middle out of long pauses. A "
                    "recording too long to be a clip is measured with the stretches of it that would make one, "
                    "and cut at the likeliest of them when --from and --to do not say where.",
    )
    command.add_argument("recording", help="a recording of the voice")
    command.add_argument("output", nargs="?", help="the clip to write, such as voices/ada/neutral.flac")
    command.add_argument("--from", dest="start", type=float, metavar="SECONDS", help="where the clip starts")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="where the clip ends")
    command.add_argument("--said", metavar="TEXT", help="the words said in the clip")
    command.add_argument("--listen", action="store_true",
                         help="have the transcriber write down the words, when --said does not give them")
    command.add_argument("--tighten", type=float, nargs="?", const=0.8, metavar="SECONDS",
                         help="shorten every pause longer than this to this (0.8 when no number is given), for "
                              "a recording with a hole in it")
    command.add_argument("--json", action="store_true", help="print what was measured as JSON")
    command.set_defaults(run=run_reference)

    command = commands.add_parser(
        "clean", help="measure the noise in a recording of a voice, or take it off",
        description="With only a recording: listen to the quiet between its phrases and say how far the voice "
                    "stands over it, what the noise is made of, and what is worth doing about it. With an "
                    "output as well: do that, and say what was gained and what the voice lost to it. Rumble "
                    "goes to a high-pass filter and a mains hum to notches, neither of which a voice minds; "
                    "hiss, and noise where the voice sits, go to the denoiser, which takes a little of the "
                    "voice too. A recording that is clean enough is left alone and nothing is written. Clean "
                    "a recording before a clip is cut from it with `media reference`: a clone copies the noise.",
    )
    command.add_argument("recording", help="a recording of a voice")
    command.add_argument("output", nargs="?", help="the cleaned recording to write, such as clean.wav")
    command.add_argument("--steps", metavar="LIST", help="what to do, in place of what the measuring advises: "
                         "any of highpass, notch and denoise, with commas between")
    command.add_argument("--hum", type=int, choices=(50, 60), help="the mains to notch out, when it is not heard")
    command.add_argument("--json", action="store_true", help="print what was measured and done as JSON")
    command.set_defaults(run=run_clean)

    command = commands.add_parser(
        "audition", help="have a voice say lines it has never seen, and count what passed",
        description="Say a set of lines in a persona's voice, once each with no second try, listen back to "
                    "every one, and say how many came out as written and whether any began with the last "
                    "words of the recording the voice was made from. The takes are left in a folder to be "
                    "heard. A voice that fails here will cost takes on every script it speaks in.",
    )
    command.add_argument("who", help="the persona's name, or their slug")
    command.add_argument("--emotion", metavar="NAME", help="the emotion to audition (default: neutral)")
    command.add_argument("--lines", metavar="FILE", help="a text file of lines to say, one to a line "
                                                         "(default: eight of the engine's own)")
    command.add_argument("--out", metavar="FOLDER", help="where the takes are left (default: audition/WHO-EMOTION)")
    command.add_argument("--seed", type=int, metavar="N", help="the seed the takes start from")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_audition)

    command = commands.add_parser(
        "blend", help="say something in a voice between other voices, and keep it as a voice",
        description="Make a voice that is so much of each of two voices or more, as in `media blend ada:0.35 "
                    "grace:0.65 out.wav`, say a passage in it, check what was said as any line is, and say how "
                    "like each of them it came out. A voice is a persona whose voice was cloned from a clip, or "
                    "a recording; a share is in proportion to the others, and left out it is a whole one. With "
                    "--keep the passage is cut as a clip to clone from and given to a persona as a voice of "
                    "their own, which any adapter that clones can then speak. It takes a speech adapter that "
                    "hears a voice as numbers, which the mlx adapter does.",
    )
    command.add_argument("voices", nargs="+", metavar="VOICE[:SHARE]",
                         help="a persona or a recording, and how much of it: ada:0.35")
    command.add_argument("output", help="the file to write; with --keep, the clip the new voice is cloned from")
    command.add_argument("--words", metavar="TEXT", help="what to say (default: a passage of about twenty seconds)")
    command.add_argument("--keep", metavar="NAME", help="give the blend to this persona as a voice, added if new")
    command.add_argument("--emotion", metavar="NAME",
                         help="which voice of each persona to blend, and the emotion a kept one speaks in")
    command.add_argument("--engine", metavar="NAME", help="the speech adapter that blends (default: the configured one)")
    command.add_argument("--seed", type=int, metavar="N", help="the seed the first take is said with")
    command.add_argument("--attempts", type=int, metavar="N", help="how many takes before giving up")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_blend)

    command = commands.add_parser(
        "mimic", help="mix a quick model's own voices until they lean towards a recording",
        description="A small speech model that says a sentence in a tenth of a second does not clone: it has "
                    "voices of its own. This says a few sentences in each of them, asks the speaker model which "
                    "are most like a recording, and tries mixes of the nearest few, keeping each that comes out "
                    "nearer, as in `media mimic ada.flac ada.safetensors`. It writes the mix as a table the "
                    "model speaks from, a passage said in it beside that, and what it is a mix of. What comes "
                    "out is the same sort of voice and not a clone. With --keep the table is given to a persona "
                    "as a voice. It takes a speech adapter with voices of its own to mix, which the kokoro "
                    "adapter has.",
    )
    command.add_argument("who", help="a recording of the voice, or a persona whose voice was cloned from a clip")
    command.add_argument("output", help="the table to write, a .safetensors file; what was said goes beside it")
    command.add_argument("--words", metavar="TEXT", help="what to say in it (default: a passage of about twenty seconds)")
    command.add_argument("--keep", metavar="NAME", help="give the table to this persona as a voice, added if new")
    command.add_argument("--emotion", metavar="NAME",
                         help="which voice of the persona to mimic, and the emotion a kept one speaks in")
    command.add_argument("--engine", metavar="NAME", help="the speech adapter whose voices are mixed (default: kokoro)")
    command.add_argument("--of", type=int, metavar="N", help="how many of the nearest voices to mix (default: 6)")
    command.add_argument("--rounds", type=int, metavar="N", help="how many mixes to try (default: 120)")
    command.add_argument("--seed", type=int, metavar="N", help="the seed everything is said with; the same finds the same")
    command.add_argument("--attempts", type=int, metavar="N", help="how many takes of the passage before giving up")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_mimic)

    command = commands.add_parser(
        "revoice", help="say a recording again in another voice",
        description="Write what is said in a recording again in somebody else's voice: the same words at the "
                    "same pace, in a persona's voice (--voice) or the one heard in a clip (--like), as in "
                    "`media revoice take.wav out/as-ada.wav --voice ada`. It prints how like that voice the "
                    "recording was and how like it what was written is, as the speaker model hears them. "
                    "Whatever fills the voice_conversion slot does it, and nothing built in does: an adapter "
                    "for one is a plugin.",
    )
    command.add_argument("recording", help="a recording of somebody speaking")
    command.add_argument("output", help="where to write it; the name says what kind of file")
    command.add_argument("--voice", metavar="WHO", help="a persona whose voice was cloned from a clip")
    command.add_argument("--emotion", metavar="NAME", help="with --voice: which of the persona's voices")
    command.add_argument("--like", metavar="CLIP", help="a recording of the voice to say it in, in place of --voice")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_revoice)

    command = commands.add_parser(
        "adr", help="replace a recording's dialogue with clean voices, one stem a person, in time with the picture",
        description="Dialogue replacement. Each line of a script placed in a recording (media transcript writes "
                    "one) is said again by the voice_conversion adapter in the voice cast for its character: the "
                    "words, timing and tune stay the recording's, so it still matches the picture. Writes "
                    "character-converted.wav and character-original.wav (voice1-converted.wav) for each one cast, mixed-converted.wav, "
                    "adr.json, and preview.mp4 when the recording has a picture. Every stem starts at --from and "
                    "is as long as the stretch asked for: lay them all at one point on a timeline. As in "
                    "`media adr talk.mp4 talk.conv adr --voice VOICE1=dan --voice VOICE2=guest.wav`.",
    )
    command.add_argument("recording", help="the recording the script was written from: sound or video")
    command.add_argument("script", help="a .conv whose lines say where they were said (start: and end:)")
    command.add_argument("folder", help="where to write the stems")
    command.add_argument("--voice", action="append", default=[], metavar="CHARACTER=WHO", required=True,
                         help="who a character is said as: a persona (VOICE1=dan, or VOICE1=dan:warm for one of "
                              "their voices) or a clip of the voice (VOICE2=guest.wav); give it for each one")
    command.add_argument("--from", dest="start", type=float, metavar="SECONDS",
                         help="make stems from here in the recording (default: its start); stems start here")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS",
                         help="make stems up to here (default: its end)")
    command.add_argument("--offset", type=float, default=0.0, metavar="SECONDS",
                         help="move every line by this much, later when more than 0: for a script whose times "
                              "are not the recording's (default: 0)")
    command.add_argument("--pad", type=float, default=0.10, metavar="SECONDS",
                         help="the recording kept either side of each line, so first and last sounds are whole "
                              "(default: 0.1)")
    command.add_argument("--fade", type=float, default=0.02, metavar="SECONDS",
                         help="how long each piece fades in and out, so pieces do not click (default: 0.02)")
    command.add_argument("--keep-under", type=float, default=0.0, metavar="SECONDS",
                         help="lines shorter than this keep their original sound on the converted stem too; a "
                              "converter makes little of a quick \"yeah\" (default: 0, every line converted)")
    command.add_argument("--converter-options", metavar="JSON",
                         help="how the converter runs, over CONSTRUCTIVE_MEDIA_EXTRA_VOICE_CONVERSION, such as "
                              "'{\"steps\": 30, \"guidance\": 0.7, \"length\": 1.0}' for seedvc: length above 1 "
                              "says it slower, below 1 faster")
    command.add_argument("--no-preview", action="store_true", help="do not write preview.mp4")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_adr)

    command = commands.add_parser(
        "separate", help="pull a recording apart into the voice and what was under it",
        description="Write the voice in a recording and what was under it as files of their own, as in "
                    "`media separate song.wav parts`: parts/voice.wav, and parts/rest.wav or a file for each "
                    "thing the model keeps apart. It prints how loud each part is beside the recording. It is "
                    "what comes before `media clean` and `media reference` when a voice was only ever recorded "
                    "over music. Whatever fills the separation slot does it, and nothing built in does: an "
                    "adapter for one is a plugin.",
    )
    command.add_argument("recording", help="a recording of a voice with something under it")
    command.add_argument("folder", help="where the parts are written, one WAV file each")
    command.add_argument("--adapter", metavar="NAME", help="which separator pulls it apart, when there is more than one")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_separate)


def _voices(one: Any) -> str:
    return (f"{one.found} found voice{'' if one.found == 1 else 's'}, "
            f"{one.speaking} speaking voice{'' if one.speaking == 1 else 's'}")


def run_persona(arguments: argparse.Namespace) -> None:
    from .. import personas

    one, done = personas.keep(arguments.who, kind=arguments.kind, bio=arguments.bio, new=arguments.new)
    print(("" if done == "unchanged" else f"{done} ")
          + f"{one.name} ({one.slug}), a {one.kind}: {_voices(one)}")
    if one.bio:
        print(f"  {one.bio}")


def run_personas(arguments: argparse.Namespace) -> None:
    from .. import personas

    everybody = personas.listing()
    for one in everybody:
        print(f"  {one.name:<24} {one.kind:<10} {one.found:>3} found {one.speaking:>3} speaking  {one.slug}")
    silent = sum(not (one.found or one.speaking) for one in everybody)
    print(f"{len(everybody)} persona{'' if len(everybody) == 1 else 's'}"
          + (f", {silent} with no voice yet" if silent else ""))


def run_voices(arguments: argparse.Namespace) -> None:
    from .. import speech

    kept = speech.kept()
    for one in kept:
        voice = one.voice
        notes = [f"seed {voice.seed}"] if voice.seed is not None else []
        notes += ["from a recording"] if voice.reference_audio else []
        notes += [one.status] if one.status != "ready" else []
        print(f"  {voice.persona:<20} {voice.emotion:<10} {voice.engine:<12} {voice.profile}"
              + (f"  ({', '.join(notes)})" if notes else ""))
    people = len({one.voice.persona for one in kept})
    print(f"{len(kept)} voices for {people} personas")


def run_voice(arguments: argparse.Namespace) -> int | None:
    from .. import adapters, speech
    from ..speakers.names import slug

    if arguments.drop:
        if arguments.profile:
            print("media: --drop takes a voice away; it does not take a profile", file=sys.stderr)
            return 2
        gone = speech.drop(slug(arguments.who), arguments.emotion)
        print(f"{gone} voices of {arguments.who} taken away")
        return None if gone else 1
    if not arguments.profile:
        print("media: give the profile, what the adapter knows the voice by, or --drop to take a voice away",
              file=sys.stderr)
        return 2
    if arguments.engine:
        adapters.registry().describe("speech", arguments.engine)  # a name nothing answers to is said now
    emotion = arguments.emotion or speech.NEUTRAL
    reference = arguments.reference
    if reference and os.path.isfile(reference):
        reference = os.path.abspath(reference)   # found again from wherever the next command is run
    said = arguments.said
    beside = os.path.splitext(reference)[0] + ".txt" if reference else None
    if said is None and beside and os.path.isfile(beside):   # where `media reference` writes a clip's words
        with open(beside, encoding="utf-8") as written:
            said = written.read().strip() or None
    voice = speech.Voice(arguments.who, emotion, arguments.engine, arguments.profile, reference, said,
                         arguments.seed)
    replaced = speech.keep(voice, new=arguments.new, status="provisional" if arguments.provisional else "ready")
    print(f"{arguments.who} {'has a new' if replaced else 'now has a'} {emotion} voice: {arguments.profile}")
    return None


_OF_A_SCRIPT = ("banks", "sounds", "stems", "only", "keep", "reword", "gap", "loudness", "as_mixed", "without_generated",
                "label", "sentences")


def _weight(size: int) -> str:
    for unit in ("bytes", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def run_purge(arguments: argparse.Namespace) -> int | None:
    from ..audio import purge

    missing = [path for path in arguments.paths if not os.path.exists(path)
               and not os.path.exists(f"{os.path.splitext(path)[0]}{purge.MANIFEST}")]
    if missing:
        print(f"media: {missing[0]}: no such file or folder", file=sys.stderr)
        return 2
    found = purge.find(arguments.paths)
    if not found:
        print("no render is here: a render is known by the NAME.manifest.json beside it")
        return None
    go = [one for one in found
          if one.state == purge.DONE or (arguments.unreviewed and one.state == purge.NEEDS_REVIEW)]
    for one in found:
        if one in go:
            kept = ", ".join(folder.name for folder in one.kept)
            print(f"  {one.output}: {kept} ({_weight(one.size)})")
        elif one.state == purge.NO_OUTPUT:
            print(f"  {one.output}: left alone, the rendered file is gone and this is all there is of it "
                  f"({_weight(one.size)})")
        elif one.state == purge.NEEDS_REVIEW:
            print(f"  {one.output}: left alone, {one.needs_review} of its lines still want listening to "
                  f"({_weight(one.size)}); --unreviewed takes it too")
    weight = _weight(sum(one.size for one in go))
    if not go:
        print("nothing to take away")
    elif arguments.yes:
        purge.clear(found, unreviewed=arguments.unreviewed)
        print(f"took away what {len(go)} render{'s' if len(go) != 1 else ''} kept: {weight}")
    else:
        print(f"{len(go)} render{'s' if len(go) != 1 else ''} kept {weight}; --yes takes it away")
    return None


def run_say(arguments: argparse.Namespace) -> int | None:
    from ..speech.layers import LayerError

    if arguments.dry_run:
        return _layered(arguments)
    if not arguments.output:
        print("media: give the file to write, or --dry-run to only see how the words would be said", file=sys.stderr)
        return 2
    from ..audio import pace

    if arguments.speed is not None and not pace.SLOWEST <= arguments.speed <= pace.FASTEST:
        print(f"media: --speed is from {pace.SLOWEST:g} to {pace.FASTEST:g}, where 1 is the voice's own pace and "
              f"0.9 a tenth slower; it is {arguments.speed:g}", file=sys.stderr)
        return 2
    if arguments.sentences is True:
        arguments.sentences = pace.WORDS         # asked for, with nothing to say how many words
    elif arguments.sentences is not None and arguments.sentences < 1:
        print(f"media: --sentences is how many words a piece is gathered to, 1 or more; it is "
              f"{arguments.sentences}", file=sys.stderr)
        return 2
    try:
        if arguments.voice:
            return _say_words(arguments)
        return _say_script(arguments)
    except LayerError as error:
        print(f"media: {error}", file=sys.stderr)
        return 2


def _layered(arguments: argparse.Namespace) -> int | None:
    """What `--dry-run` prints: each line the layers change, as written and as it would be said."""
    from ..speech.layers import LayerError, chosen

    try:
        if arguments.voice:
            layers = chosen(arguments.layers)
            print(layers(arguments.script))
            return None
        if not os.path.isfile(arguments.script):
            print(f"media: {arguments.script}: no such file", file=sys.stderr)
            return 2
        from .. import conv, libraries
        from ..audio import scene

        layers = chosen(arguments.layers, here=Path(arguments.script).parent)
        found = scene.layered(arguments.script, layers,
                              banks=[*conv.bank_folders(arguments.script, arguments.banks), *libraries.banks()])
    except LayerError as error:
        print(f"media: {error}", file=sys.stderr)
        return 2
    for one in found:
        print(f"[{one['line']:03d}] {one['speaker']}  ({', '.join(one['layers'])})")
        print(f"      {one['text']}")
        print(f"   -> {one['spoken']}")
    print(f"{len(found)} line{'' if len(found) == 1 else 's'} said differently from how "
          f"{'it is' if len(found) == 1 else 'they are'} written; layers: {', '.join(layers.names) or 'none'}")
    return None


def _say_script(arguments: argparse.Namespace) -> int | None:
    if arguments.emotion or arguments.seed is not None:
        print("media: --emotion and --seed go with --voice; in a script they are written on the line",
              file=sys.stderr)
        return 2
    if not os.path.isfile(arguments.script):
        print(f"media: {arguments.script}: no such file", file=sys.stderr)
        return 2
    if arguments.as_mixed and arguments.loudness is not None:
        print("media: --loudness and --as-mixed cannot both be given", file=sys.stderr)
        return 2
    from .. import conv, libraries, text
    from ..audio import line, scene

    how: dict[str, Any] = {}
    if arguments.attempts is not None:
        how["attempts"] = arguments.attempts
    if arguments.reword:
        how["reword"] = line.rewording(text.writer())
    report = scene.render(
        arguments.script, arguments.output, banks=[*conv.bank_folders(arguments.script, arguments.banks), *libraries.banks()],
        layers=arguments.layers,
        sounds=arguments.sounds, shared=libraries.sounds(), stems=arguments.stems,
        only=arguments.only, keep=arguments.keep, gap=scene.GAP if arguments.gap is None else arguments.gap,
        loudness=None if arguments.as_mixed else scene.LOUDNESS if arguments.loudness is None else arguments.loudness,
        label=arguments.label, without_generated=arguments.without_generated, tell=print,
        speed=arguments.speed, sentences=arguments.sentences, **how,
    )
    scene.record(report)
    said = report["lines"]
    print(f"{len(said)} lines, {report['seconds']:.1f} seconds: {arguments.output}")
    print(f"  every word, with when it was said: {report['words']}")
    paced = report["pace"]
    if paced["median"]:
        far = ", ".join(f"{one['line']} ({one['wpm']}" + (f" at speed {one['speed']:g})" if one.get("speed") else ")")
                        for one in paced["far"])
        print(f"  pace: {paced['median']} words a minute in the middle" + (f"; far from it: {far}" if far else ""))
    if report["sound"]["left_out"]:
        print(f"left out, having no file: {', '.join(report['sound']['left_out'])}")
    listen = [str(one["line"]) for one in said if one["status"] == line.NEEDS_REVIEW]
    if listen:
        print(f"{len(listen)} need a listen: {', '.join(listen)}")
    worth = [str(one["line"]) for one in said if one.get("listen")]
    if worth:
        print(f"{len(worth)} passed, worth a listen for an ending or a pause: {', '.join(worth)}")
    return None


def _say_words(arguments: argparse.Namespace) -> int | None:
    given = [name for name in _OF_A_SCRIPT if getattr(arguments, name) not in (None, False, [])]
    if given:
        print(f"media: --{given[0].replace('_', '-')} is for a script; --voice says the words it is given",
              file=sys.stderr)
        return 2
    from ..audio import line, voice
    from ..speakers.names import slug

    how = {"attempts": arguments.attempts} if arguments.attempts is not None else {}
    if arguments.speed is not None:
        how["speed"] = arguments.speed
    told = voice.say(arguments.script, arguments.output, persona=slug(arguments.voice), emotion=arguments.emotion,
                     seed=arguments.seed, layers=arguments.layers, **how)
    takes = "1 take" if told["attempts"] == 1 else f"{told['attempts']} takes"
    print(f"{told['persona']}/{told['emotion']} seed {told['seed']}, {takes}, {told['status']}: {arguments.output}")
    if told["status"] == line.NEEDS_REVIEW:
        print(f"no take passed; this is the best of them. It was heard as: {told['heard']}")
        return 1
    if told["listen"]:
        from ..audio import scene

        print(f"  worth a listen ({', '.join(scene.heard_in(note) for note in told['listen'])})")
    return None


def run_reference(arguments: argparse.Namespace) -> int | None:
    import json

    from ..audio import voice

    if not arguments.output:
        if (arguments.start is not None or arguments.end is not None or arguments.said or arguments.listen
                or arguments.tighten is not None):
            print("media: give the clip to write as well; with only a recording it is measured and nothing is cut",
                  file=sys.stderr)
            return 2
        measured = voice.measure(arguments.recording)
        stops, notes = voice.fit(measured)
        cuts = voice.cuts(arguments.recording) if measured["seconds"] > voice.MOST_S else []
        if arguments.json:
            print(json.dumps({**measured, "stops": stops, "notes": notes, "cuts": cuts}, indent=2))
        else:
            print(_measured(measured))
            for said in (*stops, *notes):
                print(f"  {said}")
            if cuts:
                print("where it could be cut, the likeliest first:")
                for cut in cuts:
                    print(f"  --from {cut['from']:g} --to {cut['to']:g}    {_cut(cut)}")
                print("  found by loudness alone: hear that it is one person, in one mood, and stops at the end of "
                      "a sentence")
            elif measured["seconds"] > voice.MOST_S:
                print(f"  nowhere in it do {voice.GOOD_S[0]:.0f} to {voice.GOOD_S[1]:.0f} seconds of talk begin "
                      "after a quiet and end in one: choose --from and --to by ear")
            if not stops and not notes:
                print("  fit to clone a voice from, by its length and shape. Whether it is one person, speaking "
                      "one way, in a quiet room, is for you to hear")
        return 1 if stops else None
    listens = None
    if arguments.listen and not arguments.said:
        from ..transcription import transcriber

        listens = transcriber()
    told = voice.reference(arguments.recording, arguments.output, start=arguments.start, end=arguments.end,
                           said=arguments.said, transcriber=listens, tighten=arguments.tighten, choose=True)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    if told["chosen"]:
        print(f"cut from {told['chosen']['from']:g} to {told['chosen']['to']:g}: {_cut(told['chosen'])}. "
              "--from and --to choose another stretch")
    print(_measured(told["is"]))
    for said in told["notes"]:
        print(f"  {said}")
    if told["said_file"]:
        print(f"its words{', as they were heard,' if told['heard'] else ''} are in {told['said_file']}"
              + (": read them against the clip and put right what was misheard" if told["heard"] else ""))
    else:
        print("its words are not written down yet: give them with --said, or have them heard with --listen")
    return None


def run_clean(arguments: argparse.Namespace) -> int | None:
    import json

    from ..audio import clean

    steps = None
    if arguments.steps is not None:
        steps = [step.strip() for step in arguments.steps.split(",") if step.strip()]
    if not arguments.output:
        if steps is not None or arguments.hum:
            print("media: give the recording to write as well; with only a recording it is measured and nothing "
                  "is cleaned", file=sys.stderr)
            return 2
        noise = clean.measure(arguments.recording)
        advised, why = clean.advise(noise)
        if arguments.json:
            print(json.dumps({"input": arguments.recording, **noise.told(), "steps": advised, "why": why}, indent=2))
            return None
        print(f"{arguments.recording}: {_noise(noise.told())}")
        for said in why:
            print(f"  {said}")
        if advised:
            print(f"  to do it: media clean {arguments.recording} CLEANED.wav")
        return None
    told = clean.clean(arguments.recording, arguments.output, steps=steps, hum=arguments.hum)
    if arguments.json:
        print(json.dumps(told, indent=2))
        return None
    if not told["output"]:
        print(f"{arguments.recording}: {_noise(told['before'])}")
        for said in told["why"]:
            print(f"  {said}")
        print("nothing was written")
        return None
    done = ", ".join(f"{step} ({told['denoiser']})" if step == "denoise" else step for step in told["steps"])
    print(f"{told['output']}: {done}")
    print(f"  was: {_noise(told['before'])}")
    print(f"  is:  {_noise(told['after'])}")
    if told["gained"] is not None:
        print(f"  its noise is {told['gained']:g} dB further under the voice, and the voice lost "
              f"{max(0.0, told['voice_lost']):g} dB")
    if told["damaged"]:
        print("  the voice lost more than a cleaning should cost: listen to it against the recording, and do "
              "less with --steps")
    elif told["worth_it"] is False:
        print("  that is little gained: the recording may be as good left as it was")
    return None


def _noise(told: dict[str, Any]) -> str:
    if told["voice"] is None:
        return f"{told['seconds']:.1f} seconds, with nothing to hear"
    if told["floor"] is None:
        return f"{told['seconds']:.1f} seconds, the voice at {told['voice']:g} dB, and no quiet between its phrases"
    return (f"{told['seconds']:.1f} seconds, the voice at {told['voice']:g} dB and the quiet between its phrases "
            f"at {told['floor']:g} dB: {told['snr']:g} dB between them"
            + (f", with a hum at {told['hum']} Hz" if told["hum"] else ""))


def _cut(cut: dict[str, Any]) -> str:
    return (f"{cut['seconds']:.1f} seconds, {cut['talk']:.0f} of them talk, "
            + (f"its longest pause {cut['pause']:.1f}, " if cut["pause"] >= 0.5 else "")
            + f"ending in {cut['quiet']:.1f} of quiet")


def _measured(measured: dict[str, Any]) -> str:
    loud = "silent" if measured["loudness"] is None else f"{measured['loudness']:g} LUFS, peak {measured['peak']:g} dB"
    channels = "1 channel" if measured["channels"] == 1 else f"{measured['channels']} channels"
    return f"{measured['file']}: {measured['seconds']:.1f} seconds, {channels} at {measured['rate']} Hz, {loud}"


def run_audition(arguments: argparse.Namespace) -> int | None:
    import json

    from .. import speech
    from ..audio import voice
    from ..speakers.names import slug

    lines = voice.LINES
    if arguments.lines:
        if not os.path.isfile(arguments.lines):
            print(f"media: {arguments.lines}: no such file", file=sys.stderr)
            return 2
        with open(arguments.lines, encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip() and not line.lstrip().startswith("#")]
    who = slug(arguments.who)
    folder = arguments.out or str(spaces.out(os.path.join("audition", f"{who}-{arguments.emotion or speech.NEUTRAL}")))
    told = voice.audition(who, folder, emotion=arguments.emotion, lines=lines, seed=arguments.seed,
                          tell=None if arguments.json else print)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    else:
        print(f"{told['persona']}/{told['emotion']}: {told['good']} of {told['of']} lines came out as written; "
              f"the takes are in {told['folder']}")
        if told["bled"]:
            print(f"{len(told['bled'])} began with the end of the voice's recording: cut the clip so that it "
                  "ends on a calm phrase with quiet after it, and write its words down exactly")
    return None if told["passed"] else 1


def run_revoice(arguments: argparse.Namespace) -> int | None:
    import json

    from ..audio import voice

    if bool(arguments.voice) == bool(arguments.like):
        print("media: say whose voice: --voice for a persona, or --like for a clip", file=sys.stderr)
        return 2
    if arguments.emotion and not arguments.voice:
        print("media: --emotion goes with --voice", file=sys.stderr)
        return 2
    told = voice.revoice(arguments.recording, arguments.output, who=arguments.voice, like=arguments.like,
                         emotion=arguments.emotion)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    print(f"{told['output']}: {told['alike']:.2f} alike {told['like']}, where {told['recording']} was "
          f"{told['before']:.2f}")
    print(f"  {told['seconds']:.1f} s said again in {told['took']:.1f} s by {told['adapter']} {told['model']}".rstrip())
    if told["alike"] <= told["before"]:
        print("  it is no more like that voice than it was: listen before it is used")
    return None


def run_adr(arguments: argparse.Namespace) -> int | None:
    import json

    from .. import ffmpeg
    from ..audio import adr

    options = None
    if arguments.converter_options:
        try:
            options = json.loads(arguments.converter_options)
        except ValueError as error:
            print(f"media: --converter-options is not JSON: {error}", file=sys.stderr)
            return 2
        if not isinstance(options, dict):
            print('media: --converter-options is a JSON object, such as {"steps": 30}', file=sys.stderr)
            return 2
    for path in (arguments.recording, arguments.script):
        if not os.path.isfile(os.path.expanduser(path)):
            print(f"media: {path}: no such file", file=sys.stderr)
            return 2
    casting = [adr.cast(given) for given in arguments.voice]
    progress = None if arguments.json else (lambda said: print(f"  {said}", file=sys.stderr, flush=True))
    told = adr.replace_dialogue(arguments.recording, arguments.script, arguments.folder, casting,
                                pad=arguments.pad, fade=arguments.fade, offset=arguments.offset,
                                start=arguments.start, end=arguments.end, keep_under=arguments.keep_under,
                                converter_options=options, progress=progress)
    found = ffmpeg.probe(os.path.expanduser(arguments.recording))
    if not arguments.no_preview and found is not None and found.medium == "video":
        told["preview"] = str(adr.preview(os.path.expanduser(arguments.recording), told["mixed"],
                                          os.path.join(told["folder"], "preview.mp4"), start=told["start"],
                                          end=told["end"]))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    kept = sum(line["kept"] for line in told["lines"])
    print(f"{told['folder']}: {len(told['lines'])} lines said again"
          + (f", {kept} short ones kept as they were" if kept else "")
          + f", {told['start']:.2f} to {told['end']:.2f} s, by {told['adapter']} {told['model'] or ''}".rstrip())
    for character, files in told["stems"].items():
        print(f"  {character} as {files['voice']}: {files['converted']}")
    print(f"  all together: {told['mixed']}" + (f"; on the picture: {told['preview']}" if "preview" in told else ""))
    return None


def run_separate(arguments: argparse.Namespace) -> int | None:
    import json

    from .. import separation

    told = separation.apart(arguments.recording, arguments.folder, adapter=arguments.adapter)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    print(f"{told['recording']}: {told['level']:.1f} dB, pulled apart in {told['took']:.1f} s by "
          f"{told['adapter']} {told['model']}".rstrip())
    wide = max(len(one["part"]) for one in told["parts"])
    for one in told["parts"]:
        print(f"  {one['part']:<{wide}}  {one['level']:6.1f} dB  {one['seconds']:.1f} s  {one['file']}")
    for note in told["notes"]:
        print(f"  {note}")
    return None


def run_mimic(arguments: argparse.Namespace) -> int | None:
    import json

    from ..audio import line, voice

    how = {"attempts": arguments.attempts} if arguments.attempts is not None else {}
    progress = None if arguments.json else (lambda said: print(f"  {said}", file=sys.stderr, flush=True))
    told = voice.mimic(arguments.who, arguments.output, words=arguments.words, emotion=arguments.emotion,
                       seed=arguments.seed, keep=arguments.keep, engine=arguments.engine, of=arguments.of,
                       rounds=arguments.rounds, progress=progress, **how)
    passed = told["status"] != line.NEEDS_REVIEW
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None if passed else 1
    nearest = told["nearest"]
    print(f"{told['output']}: {told['alike']:.2f} alike {told['like']}; the nearest of the model's own voices "
          f"alone, {nearest['voice']}, is {nearest['alike']:.2f}")
    widest = max(len(one["voice"]) for one in told["of"])
    for one in told["of"]:
        print(f"  {one['voice']:<{widest}}  {one['share']:>4.0%}")
    takes = "1 take" if told["attempts"] == 1 else f"{told['attempts']} takes"
    print(f"said in it: {told['sample']} (seed {told['seed']}, {takes}, {told['status']})")
    if not passed:
        print(f"no take passed; it was heard as: {told['heard']}")
        if arguments.keep:
            print("nothing was kept. Other --words may say it, or another --seed")
        return 1
    if told["alike"] <= nearest["alike"] and len(told["of"]) > 1:
        print(f"over words it was not found with, the mix is no nearer than {nearest['voice']} alone, which the "
              f"{told['engine']} adapter speaks by that name")
    if told["kept"]:
        kept = told["kept"]
        print(f"{kept['persona']} now has a {kept['emotion']} voice that the {told['engine']} adapter speaks")
        print(f"talk with it: media talk --voice {kept['persona']}")
    return None


def run_blend(arguments: argparse.Namespace) -> int | None:
    import json

    from ..audio import line, voice
    from ..speech import blend

    how = {"attempts": arguments.attempts} if arguments.attempts is not None else {}
    told = voice.blend([blend.part(one) for one in arguments.voices], arguments.output, words=arguments.words,
                       emotion=arguments.emotion, seed=arguments.seed, keep=arguments.keep, engine=arguments.engine,
                       **how)
    passed = told["status"] != line.NEEDS_REVIEW
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None if passed else 1
    takes = "1 take" if told["attempts"] == 1 else f"{told['attempts']} takes"
    print(f"seed {told['seed']}, {takes}, {told['status']}" + (f": {told['output']}" if told["output"] else ""))
    widest = max(len(one["who"]) for one in told["of"])
    for one in told["of"]:
        like = f"   {one['alike']:.2f} alike" if one["alike"] is not None else ""
        print(f"  {one['who']:<{widest}}  {one['share']:>4.0%}{like}")
    for note in told["notes"]:
        print(f"  {note}")
    if not passed:
        print(f"no take passed; it was heard as: {told['heard']}")
        if arguments.keep:
            print("nothing was kept. Another --seed may say it, or shares nearer one voice")
        return 1
    if told["kept"]:
        kept = told["kept"]
        print(f"{kept['persona']} now has a {kept['emotion']} voice, cloned from {told['output']}")
        print(f"hear it say lines it was not made from: media audition {kept['persona']}")
    return None
