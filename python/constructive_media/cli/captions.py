"""Captions: the words said, drawn on a video as they are said."""

from __future__ import annotations

import argparse
import json
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "captions", help="draw the words said in a video on it, as they are said",
        description="Write a video again with its words drawn on it as they are said: a few big words at a time, the "
                    "one being said highlighted (pop, for short vertical videos), or one or two lines of subtitles "
                    "(lines), or up to three words on a box (card) or with the said one on a chip (chip). It transcribes the video unless given a words file, and can keep the words for next "
                    "time. As in `media captions talk.mp4 short.mp4 --from 61 --to 105 --upper`.",
    )
    command.add_argument("video", help="the video to caption")
    command.add_argument("output", help="where to write it: an .mp4, .mov or .m4v")
    command.add_argument("--words", metavar="FILE", help="a words file (from --save-words) instead of transcribing")
    command.add_argument("--again", action="store_true", help="hear the video again, though it was heard before (a "
                         "recording is heard once and kept by its content: `media heard`)")
    command.add_argument("--save-words", metavar="FILE", help="keep the words heard here, to caption again quickly")
    command.add_argument("--glossary", metavar="FILE", help="names misheard, one a line (`heard => written`, or a "
                         "name alone to listen for), mended in the words, as `media transcript --glossary`")
    command.add_argument("--style", choices=("pop", "lines", "card", "chip"), default="pop",
                         help="pop (default), lines, card (capitals on a box, an accent block behind) or chip (the "
                              "word being said on a chip of the accent colour)")
    command.add_argument("--from", dest="start", type=float, default=0.0, metavar="SECONDS",
                         help="where in the video to start (default: its start)")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="where to stop (default: its end)")
    command.add_argument("--font", help="a font file, or a font's name on this machine (default: a bold sans)")
    command.add_argument("--size", type=int, help="the words' height in pixels (default: from the picture's size)")
    command.add_argument("--colour", metavar="HEX", help="the words' colour (default: white; dark on a card)")
    command.add_argument("--highlight", "--accent", dest="highlight", default="#FFD60A", metavar="HEX",
                         help="the accent: the word being said, a card's block, a chip (default: yellow)")
    command.add_argument("--box", default="#FFFFFF", metavar="HEX", help="the box behind a card (default: white)")
    command.add_argument("--at", type=float, metavar="SHARE", help="where the captions' middle is, as a share of the "
                         "height from the top; wins over --position (default: from --position, else lower, or 0.70 "
                         "for card and chip)")
    command.add_argument("--shade", type=float, metavar="0-1", help="darken the bottom half of the picture behind the "
                         "captions this much (default: 0.65 for chip, none for the rest)")
    command.add_argument("--no-shade", dest="shade", action="store_const", const=0.0, help="no shade, even for chip")
    command.add_argument("--outline", default="#000000", metavar="HEX", help="the outline round them (default: black)")
    command.add_argument("--position", choices=("lower", "middle", "upper"),
                         help="where on the picture (default: lower; 0.70 of the height for card and chip)")
    command.add_argument("--max-words", type=int, default=3, help="words at a time, in pop (default: 3)")
    command.add_argument("--upper", action="store_true", default=None, help="in capitals (the default for card)")
    command.add_argument("--no-upper", dest="upper", action="store_false", help="as written, even on a card")
    command.add_argument("--ass", metavar="FILE", help="also write the captions as an .ass file for an editing program")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_captions)


def run_captions(arguments: argparse.Namespace) -> None:
    from pathlib import Path

    from .. import captions

    if arguments.save_words:
        kept = Path(arguments.save_words).expanduser().resolve()
        if kept in (Path(arguments.video).expanduser().resolve(), Path(arguments.output).expanduser().resolve()):
            raise captions.CaptionError(f"{arguments.save_words} is a video here: keep the words somewhere else")
    glossary = None
    if arguments.glossary:
        from ..transcription.glossary import GlossaryError, read

        try:
            glossary = read(arguments.glossary)
        except GlossaryError as error:
            raise captions.CaptionError(f"--glossary {error}") from None
    if arguments.words:
        words = captions.load_words(arguments.words)
        words = glossary.mend_words(words) if glossary is not None else words
    else:
        words = captions.words_of(arguments.video, glossary=glossary, again=arguments.again)
    if arguments.save_words:
        captions.save_words(words, arguments.save_words)
    told = captions.burn(arguments.video, words, arguments.output, style=arguments.style, start=arguments.start,
                         end=arguments.end, font=arguments.font, size=arguments.size, colour=arguments.colour,
                         highlight=arguments.highlight, outline=arguments.outline, position=arguments.position,
                         max_words=arguments.max_words, uppercase=arguments.upper, box=arguments.box,
                         at=arguments.at, shade=arguments.shade, ass=arguments.ass)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    print(f"{told['output']}: {told['captions']} captions of {told['words']} words, {told['style']}, "
          f"{told['end'] - told['start']:.1f} s at {told['size'][0]}x{told['size'][1]}")
    print(f"  in {told['font']}, {told['font_size']} px" + (f"; also {told['ass']}" if told["ass"] else ""))
