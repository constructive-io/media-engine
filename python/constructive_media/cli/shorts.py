"""Short films cut from a long recording."""

from __future__ import annotations

import argparse
import json
import sys


def register(commands: argparse._SubParsersAction) -> None:
    from ..shorts import ASPECTS

    command = commands.add_parser(
        "shorts", help="cut short films from a long recording: picked, framed, captioned, made loud enough",
        description="Cut short films from a long recording, the fast and cheap way: the picks come from what can "
                    "be counted in its script (talk going back and forth, questions, openings that start a thought, "
                    "claims, pace), each short is framed for its size on the faces in it, captioned and made as "
                    "loud as a phone expects, in one pass of ffmpeg. As in `media shorts talk.mp4 out/ --count 3`.",
    )
    command.add_argument("video", help="the recording to cut from; or `render`, to make a short from its script")
    command.add_argument("folder", help="where the shorts, shorts.json and index.md go; with `render`, the short's "
                         ".conv")
    command.add_argument("target", nargs="?", help="with `render`: the video to write, as in "
                         "`media shorts render short-01.conv short-01.mp4`")
    command.add_argument("--video", dest="recording", metavar="FILE", help="with `render`: the recording, in place "
                         "of the script's [source]")
    command.add_argument("--script", metavar="FILE", help="its script (.conv), as media transcript writes; made and "
                         "kept as script.conv in the folder when not given")
    command.add_argument("--count", type=int, default=3, help="how many shorts (default: 3)")
    command.add_argument("--aspect", choices=list(ASPECTS), default="9:16",
                         help="9:16 for TikTok, Reels and Shorts; 1:1; 4:5; or original (default: 9:16)")
    command.add_argument("--shortest", type=float, default=25.0, help="the shortest a short may be, in seconds (25)")
    command.add_argument("--longest", type=float, default=60.0, help="the longest, in seconds (60)")
    command.add_argument("--no-captions", dest="captions", action="store_false", help="no captions")
    command.add_argument("--no-speaker", dest="speaker", action="store_false",
                         help="do not try following whoever is talking (media reframe) as a framing")
    command.add_argument("--font", metavar="FILE", help="a .ttf or .otf for the captions")
    command.add_argument("--words", metavar="FILE", help="with `render`: the recording's words, with when each was "
                         "said (as `media captions --save-words` keeps them), to time the captions by; by default "
                         "RECORDING.words.json beside the recording, when there is one")
    command.add_argument("--transcribe", action="store_true", help="with `render`: with no words file, hear the "
                         "recording once for its words and keep them beside it as RECORDING.words.json")
    command.add_argument("--loud", type=float, default=-14.0, metavar="LUFS", help="how loud, in LUFS (-14)")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_shorts)


def run_shorts(arguments: argparse.Namespace) -> None:
    from .. import shorts

    if arguments.video == "render":
        run_render(arguments)
        return
    if arguments.target is not None:
        raise shorts.ShortsError("media shorts takes a recording and a folder; to make a short from its script, "
                                 "`media shorts render SHORT.conv OUT.mp4`")

    told = shorts.make(arguments.video, arguments.folder, script=arguments.script, count=arguments.count,
                       aspect=arguments.aspect, shortest=arguments.shortest, longest=arguments.longest,
                       captions=arguments.captions, speaker=arguments.speaker, font=arguments.font, loud=arguments.loud,
                       progress=lambda line: print(line, file=sys.stderr))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    for number, short in enumerate(told["shorts"], start=1):
        print(f"{number}. {short['file']} ({short['seconds']:.0f} s): {short['title']}")
        print(f"   {'; '.join(short['why'])}")
    print(f"{told['folder']}/index.md says what each is and why")


def run_render(arguments: argparse.Namespace) -> None:
    from ..shorts import ShortsError, edit

    if arguments.target is None:
        raise ShortsError("media shorts render SHORT.conv OUT.mp4: say where the short goes")
    try:
        told = edit.render(arguments.folder, arguments.target, video=arguments.recording, font=arguments.font,
                           captions=arguments.captions, words=arguments.words, transcribe=arguments.transcribe,
                           progress=lambda line: print(line, file=sys.stderr))
    except edit.EditError as error:
        raise ShortsError(str(error)) from None
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    joins = ", ".join(j["kind"] + (f" lead {j['lead']:g} s" if "lead" in j else "") + (f" trail {j['trail']:g} s" if "trail" in j else "")
                      for j in told["joins"]) or "none"
    print(f"{told['output']} ({told['seconds']:.1f} s, {told['size'][0]}x{told['size'][1]}): {told['lines']} lines, "
          f"{told['keys']} keys; joins: {joins}")
    if told["captions"] != "off":
        print(f"  captions {told['captions']}, timed by " + ("when each word was said" if told["timed_by"] == "words"
                                                             else "the letters of each line"))
    for note in told["notes"]:
        print(f"  {note}")
