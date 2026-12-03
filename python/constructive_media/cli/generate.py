"""Commands for pictures, video and sounds a model makes: ask for one, see what has been asked for, and make a face speak."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from .. import visuals as visuals_defaults

#: How often `media collect --wait` asks again.
EVERY_S = 10.0


def register(commands: Any) -> None:
    from ..generate import KINDS, MEDIUMS, STATUSES

    command = commands.add_parser(
        "generate", help="make a picture, a piece of video, a sound or music from a description",
        description="Hand a description to the model that fills the `image`, the `video`, the `audio` or the `music` "
                    "slot, and put what it makes on record as generated: the words, the model, the settings and "
                    "the seed. Music is on record as a sound. The "
                    "same request is made once: asked again, this prints the file it has. --again makes "
                    "another. What a maker that asks a service was handed is brought in by `media collect`.",
    )
    command.add_argument("medium", choices=tuple(KINDS), help="what to make")
    command.add_argument("prompt", help="what it should show, or sound like, in words")
    command.add_argument("--from", dest="image", type=Path, metavar="PICTURE", help="a picture to start from")
    command.add_argument("--like", metavar="NAME[:WEIGHT]",
                         help="make a picture with what `media train` taught the model: the name it was kept under, "
                              "or the file. The made-up word it was taught goes in the description. A weight under "
                              "1, as in ada:0.8, puts less of it in")
    command.add_argument("--size", type=_size, metavar="WxH", help="how wide and how tall, such as 1280x720")
    command.add_argument("--seconds", type=float, metavar="S", help="how long a piece of video or a sound is to run")
    command.add_argument("--steps", type=int, metavar="N",
                         help="how many passes the model makes: more is slower, and up to a point better")
    command.add_argument("--seed", type=int, metavar="N", help="the same request with the same seed is made the same")
    command.add_argument("--out", type=Path, metavar="FILE",
                         help="where to write it (default: the work folder, under generated/)")
    command.add_argument("--adapter", metavar="NAME", help="which maker to ask, in place of the configured one")
    command.add_argument("--project", help="a label that groups it with other assets")
    command.add_argument("--again", action="store_true",
                         help="make another: with a new seed, or in place of the first when --seed is given")
    command.add_argument("--max-usd", type=float, metavar="X", help="refuse a request its maker prices above this")
    command.add_argument("--dry-run", action="store_true", help="show what would be made and make nothing")
    command.set_defaults(run=run_generate)

    command = commands.add_parser(
        "train", help="teach the picture model a face, a thing or a manner from photographs",
        description="Teach the model that makes pictures what is in a folder of photographs: fifteen to forty of "
                    "the one subject, unalike. Each has words about it in a .txt of the same name, or is given the "
                    "word and --about. What is learned is kept under the name, and `media generate image ... "
                    "--like NAME` makes a picture with it, when the word is in the description. It takes a while: "
                    "minutes for each time through the photographs. A face is somebody's: --by says who said it "
                    "may be learned. With no name, list what has been taught.",
    )
    command.add_argument("name", nargs="?", help="what to keep it under, such as ada")
    command.add_argument("photographs", nargs="?", type=Path, help="the folder of photographs")
    command.add_argument("--word", help="a made-up word that comes to mean the subject, such as adamrsh")
    command.add_argument("--about", metavar="TEXT", help='what the subject is, in a few plain words: "a woman"')
    command.add_argument("--by", metavar="WHO", help="who said these photographs may be learned from")
    command.add_argument("--epochs", type=int, metavar="N",
                         help="how many times through the photographs (default 30). More learns the subject "
                              "harder, and past a point learns the photographs instead")
    command.add_argument("--every", type=int, metavar="N",
                         help="also keep what it had learned every N times through, as NAME-N, NAME-2N and so on, "
                              "to choose between without teaching again")
    command.add_argument("--rank", type=int, metavar="N", help="how much room it is given to learn in (default 16)")
    command.add_argument("--rate", type=float, metavar="X", help="how big each correction is (default 0.0001)")
    command.add_argument("--side", type=int, metavar="PIXELS",
                         help="the longest side a photograph is shown at (default 768). Larger wants more memory")
    command.add_argument("--seed", type=int, metavar="N", help="the same teaching with the same seed is the same")
    command.add_argument("--out", type=Path, metavar="WHERE",
                         help="where to keep it: a folder, or a file ending .safetensors (default: the engine's "
                              "home, under trained/)")
    command.add_argument("--again", action="store_true", help="teach over what was kept under the name before")
    command.add_argument("--dry-run", action="store_true", help="check everything, say what would be done, teach nothing")
    command.set_defaults(run=run_train)

    command = commands.add_parser(
        "generations", help="list what models have been asked to make, and what it came to",
        description="List every request for a picture, a piece of video or a sound, the latest first: how it came "
                    "out, the model, the file and the words. --spend adds them up by model instead.",
    )
    command.add_argument("--medium", choices=tuple(MEDIUMS), help="list only this")
    command.add_argument("--status", choices=STATUSES, help="list only requests that stand here")
    command.add_argument("--limit", type=int, default=20, metavar="N", help="how many to list (default %(default)s)")
    command.add_argument("--spend", action="store_true", help="add up the requests by model, in place of listing them")
    command.set_defaults(run=run_generations)

    command = commands.add_parser(
        "collect", help="bring in what a service has finished making",
        description="Ask every service that was handed a request whether it has finished. What is finished "
                    "is written where `media generate` said it would go and put on record; what failed is "
                    "marked failed, with the reason.",
    )
    command.add_argument("--wait", type=float, metavar="SECONDS", default=0.0,
                         help="keep asking, every ten seconds, until nothing is still to come or this long has "
                              "passed (default: ask once)")
    command.set_defaults(run=run_collect)

    command = commands.add_parser(
        "synthetic", help="list the clips of a cut that nobody filmed",
        description="List every clip whose picture or sound a model made, in one cut or in every cut. The "
                    "question to ask before a cut is shown as a record of what happened. Returns 1 when "
                    "there are any.",
    )
    command.add_argument("timeline", nargs="?", help="the cut's name (default: every cut)")
    command.set_defaults(run=run_synthetic)

    command = commands.add_parser(
        "lipsync", help="make the face in a video say a recording",
        description="Write a piece of video again with the mouth of the face in it moved to say a recording, "
                    "as in `media lipsync face.mp4 line.wav out/face-says-line.mp4`. What is written runs as "
                    "long as the speech, with the recording under it as it was handed over. Whatever fills the "
                    "lip_sync slot does it, and nothing built in does: an adapter for one is a plugin. The face "
                    "is somebody's: use one that is yours to use.",
    )
    command.add_argument("video", help="a piece of video with a face in it")
    command.add_argument("speech", help="a recording of what the face is to say")
    command.add_argument("output", help="where to write it: an .mp4 or a .mov")
    command.add_argument("--adapter", metavar="NAME", help="which syncer moves the mouth, when there is more than one")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_lipsync)

    command = commands.add_parser(
        "visualize", help="draw a moving picture in time with a recording",
        description="Listen to a recording and draw a picture that moves with it, with the recording under it, "
                    "as in `media visualize song.wav out/song.mp4 --scene stage.vim3d`. The engine hands the "
                    "adapter channels, one value a frame: loudness, bass, mid, treble, onset and travel. Whatever "
                    "fills the visuals slot draws with them: vim3d, built in, draws a Vim3D scene with the vim3d "
                    "program, which is installed separately.",
    )
    command.add_argument("recording", help="a recording, or a video with sound")
    command.add_argument("output", help="where to write it: an .mp4 or a .mov")
    command.add_argument("--scene", metavar="FILE", help="what to draw, in the adapter's own words (default: its own)")
    command.add_argument("--fps", type=int, default=visuals_defaults.FPS, help="frames, and channel values, a second (default: 30)")
    command.add_argument("--size", type=_size, default=(visuals_defaults.WIDTH, visuals_defaults.HEIGHT), metavar="WxH",
                         help="the picture's size in pixels, two even numbers (default: 1280x720)")
    command.add_argument("--from", dest="start", type=float, default=0.0, metavar="SECONDS",
                         help="where in the recording to start (default: its start)")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="where to stop (default: its end)")
    command.add_argument("--floor", type=float, default=visuals_defaults.FLOOR_DB, metavar="DB",
                         help="decibels under the loudest moment that count as silence (default: 50)")
    command.add_argument("--attack", type=float, default=visuals_defaults.ATTACK_S, metavar="SECONDS",
                         help="how quickly a channel rises to a louder sound (default: 0.03)")
    command.add_argument("--release", type=float, default=visuals_defaults.RELEASE_S, metavar="SECONDS",
                         help="how slowly it falls back (default: 0.25)")
    command.add_argument("--bands", type=_bands, default=visuals_defaults.BANDS, metavar="LOW,HIGH",
                         help="the frequencies in Hz between bass, mid and treble (default: 250,2000)")
    command.add_argument("--features", metavar="FILE", help="also write the channels to this JSON file")
    command.add_argument("--adapter", metavar="NAME", help="which visualizer draws, when there is more than one")
    command.add_argument("--renderer", metavar="NAME", help="have a renderer draw it instead, as `blender`: the "
                         "scene and the channels go to it as a render job, motion worked out by Vim3D")
    command.add_argument("--engine", help="with --renderer: its engine, as blender's cycles or eevee")
    command.add_argument("--samples", type=int, metavar="N", help="with --renderer: samples a pixel")
    command.add_argument("--keep", metavar="FOLDER", help="with --renderer: keep the render job's frames and "
                         "result.json here")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_visualize)

    command = commands.add_parser(
        "draw", help="render a scene into numbered frames, with the renderer the job names",
        description="Render a scene file into numbered frames in a folder, with `result.json` beside them saying "
                    "what was made, how long it took and what went wrong. `vim3d` (built in) draws Vim3D scenes "
                    "in OpenGL for quick previews; `blender` (a plugin) renders glTF or USD with Cycles or EEVEE "
                    "for final frames, and renders a Vim3D scene by exporting it to glTF first. As in "
                    "`media draw stage.vim3d out/ --frames 0-89 --video`, or `media draw job.json`.",
    )
    command.add_argument("scene", help="the scene (.vim3d, .glb, .gltf, .usda, ...), or a job file (.json); with "
                         "--encode, a folder of frames")
    command.add_argument("folder", nargs="?", help="where the frames and result.json go (a job file says its own)")
    command.add_argument("--renderer", metavar="NAME", help="vim3d, blender, ...: which renders it (default: as "
                         "configured, else the one installed renderer that reads the scene)")
    command.add_argument("--engine", help="the renderer's engine: blender's cycles or eevee; vim3d's opengl")
    command.add_argument("--size", type=_size, metavar="WxH", help="the frames' size in pixels (default: 1280x720)")
    command.add_argument("--frames", type=_frames, metavar="N|FIRST-LAST",
                         help="one frame, or a range with both ends rendered (default: the scene's own)")
    command.add_argument("--samples", type=int, metavar="N", help="samples a pixel (default: the renderer's)")
    command.add_argument("--format", choices=("png", "exr"), help="what each frame is written as (default: png)")
    command.add_argument("--fps", type=int, help="frames a second, for animation and the video (default: 30)")
    command.add_argument("--video", action="store_true", default=None, help="also encode video.mp4 from PNG frames")
    command.add_argument("--encode", action="store_true", help="render nothing: encode FOLDER/frames, as poured "
                         "together from machines that each rendered a part, into FOLDER/video.mp4")
    command.add_argument("--json", action="store_true", help="print the whole result as JSON")
    command.set_defaults(run=run_render)

    command = commands.add_parser(
        "scene", help="write a Vim3D scene from a prompt, checked by Vim3D",
        description="Have the engine's text model write a Vim3D scene for a prompt, grounded in Vim3D's own command "
                    "table and the library's scenes most like it, and checked: vim3d --check names each mistake and "
                    "the camera must see the scene, and the model fixes what is wrong until it is clean. As in "
                    "`media scene \"an orb climbs a spiral staircase\" stairs.vim3d`, then `media draw stairs.vim3d out/ "
                    "--frames 0-149 --video`.",
    )
    command.add_argument("prompt", help="what the scene is to be, in words")
    command.add_argument("output", help="where to write the scene (.vim3d)")
    command.add_argument("--frames", type=int, default=150, help="how many frames it runs (default: 150)")
    command.add_argument("--fps", type=int, default=30, help="frames a second (default: 30)")
    command.add_argument("--attempts", type=int, default=4, help="how many times the model may try (default: 4)")
    command.add_argument("--examples", type=int, default=3, help="library scenes shown to it (default: 3)")
    command.add_argument("--library", action="append", default=[], metavar="FOLDER",
                         help="a folder of .vim3d scenes to add to the library (more than once for more)")
    command.add_argument("--music", action="store_true", help="the scene is to be moved by a recording's channels, "
                         "for media visualize")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_scene)


def _size(said: str) -> tuple[int, int]:
    wide, _, tall = said.lower().partition("x")
    if not (wide.isdigit() and tall.isdigit() and int(wide) and int(tall)):
        raise argparse.ArgumentTypeError(f"{said!r} is not a size; give a width and a height, such as 1280x720")
    return int(wide), int(tall)


def _short(words: str, most: int = 72) -> str:
    return words if len(words) <= most else words[: most - 1].rstrip() + "…"


def run_generate(arguments: argparse.Namespace) -> None:
    from .. import generate

    width, height = arguments.size or (None, None)
    like = weight = None
    if arguments.like:
        from ..generate import train

        named, _, much = arguments.like.rpartition(":")
        try:
            named, weight = (named, float(much)) if named else (much, None)
        except ValueError:
            named, weight = arguments.like, None
        like = train.find(named)
    medium = generate.KINDS[arguments.medium]
    # Music is a sound made by a slot of its own: the maker is that slot's, and the request a sound's.
    maker = generate.maker_for(arguments.medium, arguments.adapter) if medium != arguments.medium else None
    done = generate.make(
        generate.Request(
            medium, arguments.prompt, width=width, height=height, seconds=arguments.seconds,
            steps=arguments.steps, seed=arguments.seed, image=arguments.image, like=like, like_weight=weight,
        ),
        maker=maker, adapter=None if maker else arguments.adapter, out=arguments.out, project=arguments.project, again=arguments.again,
        max_usd=arguments.max_usd, dry_run=arguments.dry_run,
    )
    price = "" if done.price is None else f", priced at ${done.price:.2f}"
    how = f"{done.model} through {done.backend}{price}"
    if done.state == generate.WOULD:
        print(f"would make {done.file}\n  with {how}")
    elif done.state == generate.HAD:
        print(f"had   {done.file}\n  made before with {how}; --again makes another")
    elif done.state == generate.WAITING:
        print(f"asked {how} for {done.file.name}\n  `media collect` brings it in when it is made")
    else:
        took = done.generation.params.get("took_s") if done.generation else None
        print(f"made  {done.file}\n  with {how}" + ("" if took is None else f", in {took:.0f} s"))


def run_train(arguments: argparse.Namespace) -> None:
    from ..generate import GenerateError, train

    if arguments.name is None:
        found = train.listed()
        if not found:
            print("the picture model has been taught nothing yet")
            return
        wide = max(len(one.name) for one in found)
        for one in found:
            by = (one.notes.get("consent") or {}).get("by")
            print(f"  {one.name:<{wide}}  {one.word or '?':<12}  {one.photographs:>3} photographs  {one.model}"
                  + (f"  by leave of {by}" if by else ""))
            print(f"  {'':<{wide}}  {one.file}")
        return
    if arguments.photographs is None or not arguments.word or not arguments.by:
        raise GenerateError("to teach, give a name, the folder of photographs, --word and --by, as in: "
                            'media train ada photos/ada --word adamrsh --about "a woman" --by "Ada Marsh"')
    how = {name: getattr(arguments, name) for name in ("epochs", "every", "rank", "rate", "side", "seed")
           if getattr(arguments, name) is not None}
    if not arguments.dry_run:
        print(f"teaching {arguments.name}: this takes a while", flush=True)
    done = train.train(arguments.name, arguments.photographs, word=arguments.word, by=arguments.by,
                       about=arguments.about, out=arguments.out, again=arguments.again, dry_run=arguments.dry_run,
                       **how)
    shown = f"{done.photographs} photographs, {done.notes['epochs']} times through, {done.steps} steps, on {done.model}"
    if arguments.dry_run:
        print(f"would teach {done.file}\n  {shown}")
        return
    print(f"taught {done.file}\n  {shown}, in {done.notes.get('took_s', 0) / 60:.0f} min")
    print(f'  media generate image "{done.word}, ..." --like {done.name if arguments.out is None else done.file}')


def run_generations(arguments: argparse.Namespace) -> None:
    from .. import generate

    if arguments.spend:
        spent = generate.spend()
        if not spent:
            print("nothing has been asked for yet")
            return
        wide = max(len(one.model) for one in spent)
        through = max(len(one.backend) for one in spent)
        for one in spent:
            print(f"  {one.model:<{wide}}  {one.backend:<{through}}  {one.status:<9}  {one.runs:>4} "
                  f"{'request' if one.runs == 1 else 'requests'}  ${one.usd:>8.2f}  {one.seconds:>7.1f} s made")
        print(f"${sum(one.usd for one in spent):.2f} in all")
        return
    found = generate.listed(arguments.medium, arguments.status, limit=arguments.limit)
    if not found:
        print("nothing has been asked for yet" if arguments.medium is None and arguments.status is None
              else "nothing asked for matches")
        return
    for one in found:
        when = "" if one.created_at is None else f"{one.created_at:%Y-%m-%d %H:%M}  "
        print(f"  {when}{one.status:<9}  {one.medium:<5}  {one.model} through {one.backend}")
        print(f"      {_short(one.prompt)}")
        if one.status == "failed":
            print(f"      failed: {_short((one.error or 'no reason was given').splitlines()[-1], 100)}")
        elif one.file is not None:
            gone = "" if one.status != "succeeded" or one.file.is_file() else "  (the file is gone)"
            print(f"      {one.file}{gone}")
    print(f"{len(found)} {'request' if len(found) == 1 else 'requests'}")


def run_collect(arguments: argparse.Namespace) -> int:
    from .. import generate

    found = generate.collect()
    until = time.monotonic() + arguments.wait
    while found.waiting and time.monotonic() < until:
        time.sleep(min(EVERY_S, max(0.0, until - time.monotonic())))
        again = generate.collect()
        found = generate.Collected(found.made + again.made, found.failed + again.failed, again.waiting, again.lost)
    if not (found.made or found.failed or found.waiting or found.lost):
        print("no service has been handed anything that is still to come")
        return 0
    for one in found.made:
        print(f"  made     {one.file}")
    for one in found.failed:
        print(f"  failed   {_short(one.prompt, 48)}: {_short((one.error or 'no reason was given').splitlines()[-1], 100)}",
              file=sys.stderr)
    for one in found.waiting:
        print(f"  waiting  {_short(one.prompt, 48)}  ({one.backend})")
    for one in found.lost:
        print(f"  lost     {_short(one.prompt, 48)}: the {one.backend!r} adapter that was asked is not installed here",
              file=sys.stderr)
    return 1 if found.failed or found.lost else 0


def run_synthetic(arguments: argparse.Namespace) -> int:
    from .. import generate
    from ..edit import timelines

    if arguments.timeline is not None:
        timelines.load(arguments.timeline)
    found = generate.synthetic(arguments.timeline)
    where = arguments.timeline or "any cut"
    if not found:
        print(f"every clip of {where} was filmed" if arguments.timeline else "no cut holds a clip a model made")
        return 0
    wide = max(len(one.timeline) for one in found)
    for one in found:
        print(f"  {one.timeline:<{wide}}  clip {one.number:>3}  {one.track:<7}  {one.file}  "
              f"({one.model}: {_short(one.prompt, 48)})")
    clips = len({(one.timeline, one.number) for one in found})
    print(f"{clips} {'clip' if clips == 1 else 'clips'} that nobody filmed")
    return 1


def _size(given: str) -> tuple[int, int]:
    """WIDTHxHEIGHT, two even numbers of pixels."""
    try:
        width, height = (int(n) for n in given.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"WIDTHxHEIGHT, as 1280x720, not {given!r}") from None
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise argparse.ArgumentTypeError(f"two even numbers of pixels, not {given!r}")
    return width, height


def _bands(given: str) -> tuple[float, float]:
    """LOW,HIGH in Hz, the lower first."""
    try:
        low, high = (float(n) for n in given.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"two frequencies in Hz, as 250,2000, not {given!r}") from None
    if not 0 < low < high:
        raise argparse.ArgumentTypeError(f"two frequencies in Hz, the lower first, not {given!r}")
    return low, high


def run_visualize(arguments: argparse.Namespace) -> None:
    import json

    from .. import visuals

    width, height = arguments.size
    bands = arguments.bands
    told = visuals.visualize(
        arguments.recording, arguments.output, scene=arguments.scene, fps=arguments.fps, width=width,
        height=height, start=arguments.start, end=arguments.end, floor=arguments.floor, attack=arguments.attack,
        release=arguments.release, bands=bands, features=arguments.features, adapter=arguments.adapter,
        renderer=arguments.renderer, engine=arguments.engine, samples=arguments.samples, keep=arguments.keep,
    )
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    wide, tall = told["size"]
    print(f"{told['output']}: {told['seconds']:.1f} s at {wide}x{tall}, {told['frames']} frames moved by "
          f"{told['recording']}")
    print(f"  drawn in {told['took']:.1f} s by {told['adapter']} {told['model']}".rstrip())
    if told["features"]:
        print(f"  channels in {told['features']}")
    if told.get("render"):
        print(f"  frames and result.json in {told['render']}")


def _frames(given: str) -> tuple[int, int]:
    """N, or FIRST-LAST."""
    first, _, last = given.partition("-")
    try:
        span = (int(first), int(last or first))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a frame or two, as 12 or 1-240, not {given!r}") from None
    if span[0] < 0 or span[1] < span[0]:
        raise argparse.ArgumentTypeError(f"the first frame is 0 or more and the last no earlier, not {given!r}")
    return span


def run_render(arguments: argparse.Namespace) -> int:
    import json
    from dataclasses import replace

    from .. import render

    given = Path(arguments.scene)
    if arguments.encode:
        made = render.encode(given, fps=arguments.fps or 30)
        if arguments.json:
            print(json.dumps(made, indent=2))
        else:
            print(f"{made['video']}: {made['frames']} frames ({made['start']} to {made['end']}) at {made['fps']} fps")
        return 0
    if given.suffix.lower() == ".json" and arguments.folder is None:
        job = render.load(given)
    elif arguments.folder is None:
        raise render.RenderError("settings", "say where the frames go: media draw SCENE FOLDER, or a job file")
    else:
        job = render.RenderJob(scene=given, folder=Path(arguments.folder))
    changes: dict[str, Any] = {k: getattr(arguments, k) for k in ("engine", "samples", "format", "fps", "video")
                               if getattr(arguments, k) is not None}
    if arguments.size:
        changes["width"], changes["height"] = arguments.size
    if arguments.frames:
        changes["start"], changes["end"] = arguments.frames
    job = replace(job, settings=replace(job.settings, **changes), renderer=arguments.renderer or job.renderer)
    told = render.run(job, progress=lambda line: print(line, file=sys.stderr))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    else:
        frames = told["frames"]
        if frames:
            print(f"{told['folder']}: {len(frames)} frames ({frames[0]['frame']} to {frames[-1]['frame']}) by "
                  f"{told['renderer']} ({told['engine']}) in {told['timings']['total']:.1f} s")
        if told["bridge"]:
            print(f"  exported from {told['bridge']['from']} to {told['bridge']['scene']} first")
        if told["video"]:
            print(f"  {told['video']}")
        for note in told["notes"] + (told["bridge"] or {}).get("notes", []):
            print(f"  {note}")
        for error in told["errors"]:
            where = f" (frame {error['frame']})" if error["frame"] is not None else ""
            print(f"media: {error['code']}: {error['message']}{where}", file=sys.stderr)
    return 0 if told["status"] == "done" else 1


def run_scene(arguments: argparse.Namespace) -> int:
    import json

    from ..vim3d import writing

    told = writing.write(arguments.prompt, arguments.output, frames=arguments.frames, fps=arguments.fps,
                         attempts=arguments.attempts, examples=arguments.examples,
                         folders=[Path(f) for f in arguments.library], music=arguments.music,
                         progress=lambda line: print(line, file=sys.stderr))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    elif told["status"] == "done":
        tries = len(told["attempts"])
        print(f"{told['scene']}: written by {told['model']} in {tries} attempt{'s' if tries != 1 else ''}, "
              f"from {', '.join(told['examples'])}")
    else:
        print(f"media: no clean scene in {len(told['attempts'])} attempts; the last is at {told.get('kept')}",
              file=sys.stderr)
    return 0 if told["status"] == "done" else 1


def run_lipsync(arguments: argparse.Namespace) -> None:
    import json

    from .. import lipsync

    told = lipsync.sync(arguments.video, arguments.speech, arguments.output, adapter=arguments.adapter)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    wide, tall = told["size"]
    print(f"{told['output']}: {told['seconds']:.1f} s at {wide}x{tall}, {told['video']} saying {told['speech']}")
    print(f"  {told['speech_seconds']:.1f} s of speech over {told['video_seconds']:.1f} s of video, in "
          f"{told['took']:.1f} s by {told['adapter']} {told['model']}".rstrip())
    for note in told["notes"]:
        print(f"  {note}")
