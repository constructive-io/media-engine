"""Short films cut from a long recording."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def register(commands: argparse._SubParsersAction) -> None:
    from ..shorts import ASPECTS

    command = commands.add_parser(
        "shorts", help="cut short films from a long recording: picked, framed, captioned, made loud enough",
        description="Cut short films from a long recording, the fast and cheap way: the picks come from what can "
                    "be counted in its script (talk going back and forth, questions, openings that start a thought, "
                    "claims, pace), each short is framed for its size on the faces in it, captioned and made as "
                    "loud as a phone expects, in one pass of ffmpeg. As in `media shorts talk.mp4 out/ --count 3`.",
    )
    command.add_argument("video", help="the recording to cut from; `take:NAME`, a take's cameras and microphones "
                         "(as `media takes` lists them); `render`, to make a short from its script; `frame`, to "
                         "write a short's framing into its script, shot by shot; `edit`, to watch a short's script on a page, "
                         "change its pieces there and say what is wrong with one; `sentences`, to print the "
                         "numbered sentences an editor chooses from; `run`, to make many cuts unattended from a "
                         "plan (PLAN.toml); `review`, to go through a run's cuts on a page and keep what you say "
                         "of each; `check`, to have a machine look a finished cut (or a run's cuts) over for faults; "
                         "`report`, a run's numbers; or `notes`, to write the notes files of a run's cuts made "
                         "before shorts wrote their own (docs/MEDIA-NOTES.md)")
    command.add_argument("folder", help="where the shorts, shorts.json and index.md go; with `render`, a short's "
                         ".conv, or a folder of them; with `frame` and `edit`, a short's .conv; with `sentences`, the "
                         "recording or `take:NAME`; with `run`, the plan (.toml), then where its cuts go (default: "
                         "the plan's `folder`, else beside it); with `review`, `report` and `notes`, the folder a run made; with "
                         "`check`, a cut's .conv (then its video, when it is not beside it by the same name) or the "
                         "folder a run made")
    command.add_argument("more", nargs="*", metavar="target", help="with `render`: the video to write, as in "
                         "`media shorts render short-01.conv short-01.mp4`; or more scripts and folders, each made "
                         "beside its script (short-01.conv makes short-01.mp4)")
    command.add_argument("--video", dest="recording", metavar="FILE", help="with `render`: the recording, in place "
                         "of the script's [source]")
    command.add_argument("--script", metavar="FILE", help="its script (.conv), as media transcript writes; made and "
                         "kept as script.conv in the folder when not given")
    command.add_argument("--count", type=int, default=None, help="how many shorts (default: 3); with `review`, how "
                         "many cuts (60) or pairs (30) to show")
    command.add_argument("--aspect", choices=list(ASPECTS), default="9:16",
                         help="9:16 for TikTok, Reels and Shorts; 1:1; 4:5; or original (default: 9:16)")
    command.add_argument("--shortest", type=float, default=25.0, help="the shortest a short may be, in seconds (25)")
    command.add_argument("--longest", type=float, default=60.0, help="the longest, in seconds (60)")
    command.add_argument("--no-captions", dest="captions", action="store_false", help="no captions")
    command.add_argument("--no-speaker", dest="speaker", action="store_false",
                         help="do not try following whoever is talking (media reframe) as a framing")
    command.add_argument("--font", metavar="FILE", help="a .ttf or .otf for the captions")
    command.add_argument("--words", metavar="FILE", help="the recording's words, with when each was said (as "
                         "`media captions --save-words` keeps them): picks start and end on the edges of sentences "
                         "by them, and `render` times the captions by them; by default RECORDING.words.json beside "
                         "the recording, when there is one")
    command.add_argument("--transcribe", action="store_true", help="with `render`: with no words file, hear the "
                         "recording once for its words and keep them beside it as RECORDING.words.json")
    command.add_argument("--again", action="store_true", help="hear the recording again, though it was heard "
                         "before (a recording is heard once and kept by its content: `media heard`); with `render`, "
                         "the words file beside it is written anew")
    command.add_argument("--shortest-shot", type=float, default=2.0, metavar="SECONDS", help="with `take:NAME`: "
                         "the shortest a camera is held, and is cut to, in seconds (2)")
    command.add_argument("--widen", type=float, default=None, metavar="SECONDS", help="with `take:NAME`: someone "
                         "talking alone this long on the tight camera is cut away to the wide at a sentence's end, and "
                         "back at the next after a few seconds (9; 0 for never)")
    command.add_argument("--loud", type=float, default=-14.0, metavar="LUFS", help="how loud, in LUFS (-14)")
    command.add_argument("--no-screen", dest="screen", action="store_false",
                         help="with `render`: do not read what each line shows on screen for money (a slide's "
                              "figures); with `sentences`, --screen prints it")
    command.add_argument("--screen", dest="screen", action="store_true", default=None,
                         help="with `sentences`: print what is on screen at each sentence, read from one frame")
    command.add_argument("--preview", action="store_true", help="with `render`: also a small copy of each short, "
                         "540 wide, beside it as SHORT.small.mp4, to send to a phone")
    command.add_argument("--all", dest="every", action="store_true", help="with `frame`: frame the lines framed by "
                         "hand too (their zoom:, offset:, follow:); with `review`, every cut not judged yet, best "
                         "first, in place of a sample")
    command.add_argument("--pairs", action="store_true", help="with `review`: two cuts of the same recording side by "
                         "side, to say which is better")
    command.add_argument("--report", action="store_true", help="with `review`: print what was said of the run's "
                         "cuts (the keep rate of the top, by source, aspect and look; the reasons) and serve nothing")
    command.add_argument("--host", default="127.0.0.1", help="with `review` and `edit`: where to listen "
                         "(127.0.0.1, this machine only; 0.0.0.0 lets a phone on the same network in)")
    command.add_argument("--port", type=int, default=None, help="with `review`: the page's port (8793); with `edit`, 8794")
    command.add_argument("--no-open", dest="open_page", action="store_false",
                         help="with `edit`: do not open the page in a browser")
    command.add_argument("--from", dest="start", type=float, metavar="SECONDS", help="pick only from what is "
                         "said after this (take time, for a take)")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="pick only from what is said "
                         "before this")
    command.add_argument("--no-model", dest="model", action="store_false", help="pick by counting, even with a "
                         "text model set (by default the text model, when one is set, chooses each short's sentences)")
    command.add_argument("--no-opening", dest="opening", action="store_false", help="keep each short in the "
                         "order it was said: by default the strongest sentence of a short opens it, then it cuts back "
                         "to how the thought began (asked of the text model, or counted)")
    command.add_argument("--look", metavar="FILE", help="a look file (captions, name cards, overlays, a grade) "
                         "each short's script uses: `[look FILE]`, named from the short's folder")
    command.add_argument("--no-grade", dest="grade", action="store_false", help="do not look for footage shot flat "
                         "(a log profile): by default a camera that is is written with `[grade log]`")
    command.add_argument("--text-model", metavar="NAME", help="this run's editor: the text model to ask, in place "
                         "of CONSTRUCTIVE_MEDIA_MODEL_TEXT")
    command.add_argument("--text-url", metavar="URL", help="where it is, in place of CONSTRUCTIVE_MEDIA_URL_TEXT: "
                         "any server that speaks the chat-completions API, a hosted one only when named")
    command.add_argument("--spans", metavar="NUMBERS", help="the shorts, chosen by number from `media shorts "
                         "sentences` (with the same --from and --to) in place of asking a model: `12-15,3-4; 40-48` "
                         "is two shorts, the first opening on sentences 12 to 15 and cut to 3 to 4")
    command.add_argument("--encoder", metavar="NAME", help="with `render`: the video encoder, libx264 (the default), "
                         "h264_videotoolbox, or auto (the machine's hardware encoder when its ffmpeg has one)")
    command.add_argument("--hardware", action="store_true", help="with `render`: read the recordings through the "
                         "machine's video decoder too (ffmpeg's -hwaccel auto); either falls back to software")
    command.add_argument("--fillers", metavar="LEVEL", choices=("off", "gentle", "standard", "tight"),
                         help="with `render`: take the ums, uhs and stutters out of each line as it is made, as "
                              "`media fillers --level` would (gentle, standard, tight; default: off); the script is "
                              "left as it is. A run's plan says it under [run] (`fillers`, standard there)")
    command.add_argument("--remove", metavar="WORDS[@FROM-TO]", action="append", default=[],
                         help="with `render` and --fillers: also take out these words, as `media fillers --remove` "
                              "does (repeatable)")
    command.add_argument("--workers", type=int, metavar="N", help="with `run`: how many cuts are made at once, in "
                         "place of the plan's")
    command.add_argument("--dry-run", dest="dry", action="store_true", help="with `run`: print the first cuts the "
                         "plan would sample (--count of them) and make nothing")
    command.add_argument("--findings", metavar="FILE", help="with `check` on a run and with `report`: where the "
                         "findings are kept, in place of checks.jsonl in the run's folder")
    command.add_argument("--one", metavar="ID", help=argparse.SUPPRESS)
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run_shorts)


def run_shorts(arguments: argparse.Namespace) -> int | None:
    from .. import shorts

    if arguments.video == "render":
        return run_render(arguments)
    if arguments.video == "frame":
        return run_frame(arguments)
    if arguments.video == "sentences":
        return run_sentences(arguments)
    if arguments.video == "run":
        return run_plan(arguments)
    if arguments.video == "review":
        return run_review(arguments)
    if arguments.video == "edit":
        return run_edit(arguments)
    if arguments.video == "check":
        return run_check(arguments)
    if arguments.video == "report":
        return run_report(arguments)
    if arguments.video == "notes":
        return run_noted(arguments)
    if arguments.count is None:
        arguments.count = 3
    if arguments.more:
        raise shorts.ShortsError("media shorts takes a recording and a folder; to make a short from its script, "
                                 "`media shorts render SHORT.conv OUT.mp4`")
    if arguments.widen is not None and (arguments.widen < 0 or not arguments.video.lower().startswith("take:")):
        raise shorts.ShortsError("--widen is for a take (`take:NAME`): seconds on the tight camera, 0 for never")

    editor = _editor(arguments)
    picking = {"editor": editor, "spans": arguments.spans, "start": arguments.start, "end": arguments.end,
               "opening": arguments.opening, "look": arguments.look, "grade": arguments.grade}
    if arguments.video.lower().startswith("take:"):
        from ..shorts import cameras

        if arguments.words:
            raise shorts.ShortsError("a take's words are each recording's own transcript; --words is for one "
                                     "recording")
        if arguments.again:
            raise shorts.ShortsError("a take's words are each recording's transcript in the database; to hear one "
                                     "again, `media transcribe --force --match NAME`")
        told = cameras.make(arguments.video[5:].strip(), arguments.folder, script_file=arguments.script,
                            count=arguments.count, aspect=arguments.aspect, shortest=arguments.shortest,
                            longest=arguments.longest, captions=arguments.captions, font=arguments.font,
                            loud=arguments.loud, shortest_shot=arguments.shortest_shot,
                            **({"widen": arguments.widen} if arguments.widen is not None else {}),
                            progress=lambda line: print(line, file=sys.stderr), **picking)
    else:
        told = shorts.make(arguments.video, arguments.folder, script=arguments.script, count=arguments.count,
                           aspect=arguments.aspect, shortest=arguments.shortest, longest=arguments.longest,
                           captions=arguments.captions, speaker=arguments.speaker, font=arguments.font,
                           loud=arguments.loud, words=arguments.words, progress=lambda line: print(line, file=sys.stderr),
                           again=arguments.again, **picking)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return
    for number, short in enumerate(told["shorts"], start=1):
        print(f"{number}. {short['file']} ({short['seconds']:.0f} s): {short['title']}")
        print(f"   {'; '.join(short['why'])}")
        # From a take: each line's camera and what it is heard through, and why.
        for line in short.get("lines", []):
            print(f"   {_clock(line['start'])} {line['who']}: {line['camera']} ({line['camera_why']}), heard through "
                  f"{line['sound']} ({line['sound_why']})")
        for note in short.get("notes", []):
            print(f"   {note}")
    for dropped in told["left_out"]:
        print(f"left out {dropped['start']:.0f}-{dropped['end']:.0f} s ({dropped['title']}): {dropped['why']}")
    print(f"{told['folder']}/index.md says what each is and why")


def _editor(arguments: argparse.Namespace) -> Any:
    """The editor this run asks: the text model set, or the one named for this run; none with --no-model or
    --spans, or when none is set, which is said in one line. The picks are then counted."""
    from ..shorts import ShortsError, editor

    if arguments.spans is not None:
        if arguments.text_model or arguments.text_url:
            raise ShortsError("--spans are the shorts chosen by number; no model is asked as well")
        return None
    if not arguments.model:
        if arguments.text_model or arguments.text_url:
            raise ShortsError("--no-model picks by counting; --text-model and --text-url name a model to ask")
        print("picking by counting (--no-model)", file=sys.stderr)
        return None
    found, why = editor.writer(arguments.text_model, arguments.text_url)
    if found is None:
        print(f"no text model to edit with, picking by counting: {why}", file=sys.stderr)
        return None
    print(f"editing with {found.model} {editor.where(found)} (--no-model to pick by counting)", file=sys.stderr)
    return found


def run_plan(arguments: argparse.Namespace) -> int:
    """`media shorts run PLAN.toml [FOLDER]`: many cuts made unattended from a plan, until its budget is spent or a
    STOP file is made in its folder (`shorts.run`)."""
    from ..shorts import run

    if len(arguments.more) > 1:
        raise run.RunError("media shorts run takes a plan, and where its cuts go: `media shorts run plan.toml out/`")
    folder = arguments.more[0] if arguments.more else None
    if arguments.one:
        told = run.one(run.load(arguments.folder, folder), arguments.one)
        return 0 if told.get("status") == "done" else 1
    if arguments.dry:
        told: list[str] = []
        jobs = run.dry(arguments.folder, folder, count=arguments.count if arguments.count is not None else 3,
                       say=told.append)
        # Why a source is left out is always said; with nothing to draw, so is everything else a run would log.
        for line in told:
            if not jobs or " left out" in line or line.startswith("warning"):
                print(line, file=sys.stderr)
        if not jobs:
            print("nothing to draw: no source of the plan can be cut from", file=sys.stderr)
        if arguments.json:
            print(json.dumps(jobs, indent=2, ensure_ascii=False))
            return 0
        for job in jobs:
            vary = job["vary"]
            where = f" {_clock(job['start'])}-{_clock(job['end'])}" if "start" in job else f" to {Path(job['music']).name}" \
                if "music" in job else ""
            print(f"{job['id']} {job['kind']} {job['source']}{where}: {vary['aspect']}, {vary['shortest']:g}-"
                  f"{vary['longest']:g} s" + (f", look {Path(vary['look']).name}" if vary.get("look") else "")
                  + ("" if vary.get("model") else ", counted") + ("" if vary.get("opening") else ", no opening")
                  + (f", {vary['frame']}" if vary.get("frame") else "")
                  + (f", widen {vary['widen']:g}" if job["kind"] == "take" and vary.get("widen") is not None else ""))
        return 0
    told = run.run(arguments.folder, folder, workers=arguments.workers,
                   say=lambda line: print(line, file=sys.stderr, flush=True))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    else:
        print(f"{told['made']} cuts made ({told['why']}); {told['page']} shows them, best first")
        if told.get("not_made"):
            print(f"{sum(told['not_made'].values())} picks not made: "
                  + ", ".join(f"{n} {why}" for why, n in told["not_made"].items()))
    return 0


def run_check(arguments: argparse.Namespace) -> int:
    """`media shorts check CUT.conv [CUT.mp4]` or `media shorts check RUN`: what a machine finds wrong with a
    finished cut (`shorts.checks`): a line a finding, with when and why. A run's cuts not checked yet are each
    checked, and what is found is kept in the run's checks.jsonl (or --findings)."""
    from ..shorts import checks

    target = Path(arguments.folder).expanduser()
    say = lambda line: print(line, file=sys.stderr, flush=True)  # noqa: E731
    if target.is_dir():
        if arguments.more:
            raise checks.CheckError("media shorts check takes a run's folder, or a cut's .conv and its video")
        told = checks.of_run(target, file=arguments.findings, again=arguments.again, count=arguments.count,
                             models=arguments.model, workers=arguments.workers or 1,
                             say=None if arguments.json else lambda line: print(line, flush=True))
        if arguments.json:
            print(json.dumps(told, indent=2, ensure_ascii=False))
        else:
            print(f"{told['checked']} cuts checked, {told['flagged']} with a finding"
                  + (f", {told['left']} left to check" if told["left"] else "") + f"; kept in {told['file']}")
        return 0
    if len(arguments.more) > 1:
        raise checks.CheckError("media shorts check takes a cut's .conv and its video: `media shorts check "
                                "short-01.conv short-01.mp4`")
    if target.suffix.lower() in VIDEOS:
        script, video = None, target                       # a video alone: its sound and picture
    else:
        script = target
        video = Path(arguments.more[0]).expanduser() if arguments.more else checks.video_of(target)
        if video is None:
            raise checks.CheckError(f"{target}: no video made from it is beside it ({target.stem}.mp4); name the video")
    told = checks.check(script, video, models=arguments.model, say=say)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return 0
    print(f"{video} ({told['seconds']:.1f} s): "
          + (f"{len(told['findings'])} finding" + ("s" if len(told["findings"]) != 1 else "") if told["findings"]
             else "nothing found"))
    for line in checks.lines(told["findings"]):
        print(f"  {line}")
    for line in told["not_checked"]:
        print(f"  not checked, {line}")
    return 0


def run_report(arguments: argparse.Namespace) -> int:
    """`media shorts report RUN`: a run's numbers (`shorts.report`): what it made and did not, what the checks found,
    how its scores spread, and how both sit with what was said of its cuts."""
    from ..shorts import report, review

    if arguments.more:
        raise review.ReviewError("media shorts report takes the folder a run made: `media shorts report out/`")
    told = report.numbers(arguments.folder, file=arguments.findings)
    print(json.dumps(told, indent=2, ensure_ascii=False) if arguments.json else "\n".join(report.lines(told)))
    return 0


def run_noted(arguments: argparse.Namespace) -> int:
    """`media shorts notes RUN`: a notes file beside each of a run's cuts that has none, saying what it was made
    from: the spans its render kept, else read from its script and marked approximate."""
    from ..shorts import ShortsError, noted

    if arguments.more:
        raise ShortsError("media shorts notes takes the folder a run made: `media shorts notes out/`")
    if not (Path(arguments.folder).expanduser() / "jobs.json").is_file():
        raise ShortsError(f"{arguments.folder}: no jobs.json here; give the folder `media shorts run` made")
    told = noted.for_run(arguments.folder, say=lambda line: print(line, file=sys.stderr))
    if arguments.json:
        print(json.dumps(told, indent=2))
        return 0
    print(f"{told['written']} cuts given notes ({told['approximate']} read from their scripts, approximate); "
          f"{told['had']} had them; {told['none']} could not be")
    return 0


def run_review(arguments: argparse.Namespace) -> int:
    """`media shorts review RUN`: a run's cuts on a page, one at a time, each answer kept in its verdicts.jsonl;
    with --report, the numbers of what was said."""
    from ..shorts import review

    if arguments.more:
        raise review.ReviewError("media shorts review takes the folder a run made: `media shorts review out/`")
    if arguments.report:
        told = review.report(arguments.folder)
        print(json.dumps(told, indent=2, ensure_ascii=False) if arguments.json else "\n".join(review.report_lines(told)))
        return 0
    count = arguments.count if arguments.count is not None else review.PAIRS if arguments.pairs else review.COUNT
    if arguments.every and arguments.pairs:
        raise review.ReviewError("--all walks every cut; --pairs shows them two at a time: one or the other")
    served = review.Review(arguments.folder, count=count, whole=arguments.every, paired=arguments.pairs,
                           host=arguments.host, port=arguments.port if arguments.port is not None else review.PORT)
    what = "pairs" if arguments.pairs else "cuts"
    print(f"{len(served.queue)} {what} to go through, of {len(served.every)} made ({len(served.answered)} judged "
          f"before); answers go to {served.folder / review.VERDICTS}")
    print(f"serving {served.address}" + (f", and {near} on this network" if (near := served.nearby()) else "")
          + " (Ctrl-C to stop)", flush=True)
    try:
        served.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        served.close()
    return 0


def run_edit(arguments: argparse.Namespace) -> int:
    """`media shorts edit SHORT.conv`: a short's script on a page, before anything is made: its pieces in order,
    played from the recordings; a piece trimmed, dropped or moved there is written into the script, and what is said
    of one is a note on this cut or on its footage (`shorts.cutpage`)."""
    from ..shorts import cutpage

    if arguments.more:
        raise cutpage.CutError("media shorts edit takes one script: `media shorts edit short-01.conv`")
    cutpage.run(arguments.folder, arguments.port if arguments.port is not None else cutpage.PORT,
                host=arguments.host, open_page=arguments.open_page)
    return 0


def run_sentences(arguments: argparse.Namespace) -> int:
    """`media shorts sentences take:NAME` (or a recording, with its --script): the numbered sentences an editor
    chooses each short from, with when each was said and who said it, and the head of a short's script, so any
    editor (an agent, a person, a program) can write a short as a `.conv` for `media shorts render`."""
    from .. import shorts
    from ..shorts import editor

    if arguments.more:
        raise shorts.ShortsError("media shorts sentences takes one recording or take:NAME")
    named = arguments.folder
    if named.lower().startswith("take:"):
        from ..shorts import cameras

        take = named[5:].strip()
        shot = cameras.loaded(take)
        _, cast, lines, heard = cameras.spoken(shot, arguments.script)
        name = cameras.character_name
        head = ["@characters", *(f"{who}: {{ persona: {c['persona']} }}" for who, c in sorted(cast.items())), "---",
                f"[source take:{take}]", "[sound best]"]
        source = f"take:{take}"
    else:
        source = str(Path(named).expanduser())
        if arguments.script is None:
            raise shorts.ShortsError(f"{named}: say its script with --script (as `media transcript` writes it, or "
                                     "the script.conv `media shorts` kept)")
        lines = shorts.lines_of(arguments.script)
        heard, _ = shorts._words(Path(source), arguments.words)
        name = lambda who: who  # noqa: E731
        head = ["@characters", *(f"{who}: {{ persona: {who.lower()} }}" for who in sorted({l["who"] for l in lines})),
                "---", f"[source {source}]"]
    head += [f"[output {arguments.aspect} loud:{arguments.loud:g}]", "[captions pop]", "[frame follow:faces]"]
    # What was said off the record is found in the whole script: what flags it may be said before the stretch.
    secret = shorts.off_record(shorts.sentences(lines, heard or None))
    lines, heard = shorts.within(lines, heard or None, arguments.start, arguments.end)
    found = shorts.sentences(lines, heard)
    secret = shorts._overlapping(secret, lines)
    shown = editor.numbered(found, secret)
    for sentence in shown:
        sentence["who"] = name(sentence["who"])
        sentence["words"] = [{"start": round(a, 2), "end": round(b, 2), "text": w}
                             for _, a, b, w in found[sentence["at"]]["words"]] if heard else []
    withheld = [{"start": o["start"], "end": o["end"], "said": o["said"]} for o in secret]
    screen_said = ""
    if arguments.screen:
        screen_said = _on_screen(shown, source)
    if arguments.json:
        print(editor.as_json(shown, source=source, head=head, withheld=withheld))
        return 0
    from ..conv.written import _clock

    print(f"# {len(shown)} sentences of {source}; a short is one to three spans of them, [cut] between, opening "
          "on a hook. Write it as a .conv that starts as below, a line for each sentence as WHO[start:, end:]: "
          "its words, and make it with `media shorts render SHORT.conv`; or give the numbers to `media shorts "
          f"{source} OUT/ --spans 12-15,3-4`.")
    for o in withheld:
        print(f"# off the record, not shown: {_clock(o['start'])}-{_clock(o['end'])} (\"{o['said']}\")")
    print("\n".join(f"#   {line}" for line in head))
    if screen_said:
        print(f"# {screen_said}")
    before = None
    for s in shown:
        if s.get("screen") and s["screen"] != before:
            print(f"#   on screen: {s['screen']}")
        before = s.get("screen", before)
        print(f"[{s['n']}] {s['who']}[start:{_clock(s['start'])}, end:{_clock(s['end'])}]: {s['text']}"
              + ("" if s["opens"] else "   # no opening"))
    return 0


def _on_screen(shown: list[dict[str, Any]], source: str) -> str:
    """What is on screen at each sentence, read from one frame in its middle, as each sentence's `screen`; or why
    it was not read."""
    if source.startswith("take:"):
        return "on screen: not read for a take; read one camera's recording with --screen"
    from ..reading import frames

    try:
        found = frames.on_screen(source, [(s["start"] + s["end"]) / 2 for s in shown])
    except Exception as error:  # noqa: BLE001 - what is on screen is extra, never a reason to fail
        return f"on screen: not read ({str(error)[:160]})"
    for sentence, got in zip(shown, found):
        sentence["screen"] = " ".join(got.text.split()) if got is not None else ""
    return ""


def run_render(arguments: argparse.Namespace) -> int:
    """`media shorts render A.conv [A.mp4] [B.conv …] [FOLDER …]`: each script made into its video, beside it unless
    a video's name follows it. One line a short; one that fails does not stop the rest."""
    from ..shorts import edit

    jobs = _jobs([arguments.folder, *arguments.more])
    _apart(jobs, arguments.preview, edit)
    if len(jobs) == 1:
        script, target = jobs[0]
        told = _render(script, target, arguments, edit)
        if arguments.json:
            print(json.dumps(told, indent=2, ensure_ascii=False))
        else:
            _say(told, notes=True)
        return 0
    made, failed = [], 0
    for script, target in jobs:
        try:
            told = _render(script, target, arguments, edit)
        except Exception as error:   # noqa: BLE001 - one short that fails does not stop the rest
            failed += 1
            made.append({"script": str(script), "error": str(error)})
            first, _, rest = str(error).partition("\n")
            print(f"{script}: failed: {first}", file=sys.stderr if arguments.json else sys.stdout)
            if rest.strip():
                print(rest.rstrip(), file=sys.stderr)
            continue
        made.append(told)
        if not arguments.json:
            _say(told, notes=False)
            for note in told["notes"]:
                print(f"  {Path(told['output']).name}: {note}", file=sys.stderr)
    if arguments.json:
        print(json.dumps(made, indent=2, ensure_ascii=False))
    if failed:
        print(f"{failed} of {len(jobs)} shorts failed", file=sys.stderr)
    return 1 if failed else 0


def run_frame(arguments: argparse.Namespace) -> int:
    """`media shorts frame SHORT.conv [OUT.conv]`: a short's lines framed shot by shot, written into its script (or
    into OUT.conv), as `media shorts` writes its own."""
    from ..shorts import ShortsError, framing

    if len(arguments.more) > 1:
        raise ShortsError("media shorts frame takes a short's script, and where to write it: "
                          "`media shorts frame short.conv framed.conv`")
    target = arguments.more[0] if arguments.more else None
    if target is not None and not target.lower().endswith(".conv"):
        raise ShortsError(f"{target}: the framed script is a .conv")
    try:
        told = framing.frame(arguments.folder, target, every=arguments.every, words=arguments.words,
                             progress=lambda line: print(line, file=sys.stderr))
    except framing.FrameError as error:
        raise ShortsError(str(error)) from None
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return 0
    print(f"{told['output']}: framed shot by shot")
    for line in told["lines"]:
        print(f"  line {line['line']}: {line['what']}")
    for note in told["notes"]:
        print(f"  {note}")
    if told["before"]:
        print(f"  the script as it was: {Path(told['before']).name}")
    return 0


def _clock(seconds: float) -> str:
    from ..shorts.shoot import clock

    return clock(seconds)


#: The kinds of file a short is written as.
VIDEOS = (".mp4", ".mov", ".m4v")


def _jobs(named: list[str]) -> list[tuple[Path, Path]]:
    """Each script to make, and the video it is made into: a video's name right after a script is its target;
    otherwise it is made beside the script. A folder is the scripts in it (not the `.before.conv` copies)."""
    from ..shorts import ShortsError

    jobs: list[tuple[Path, Path | None]] = []
    for said in named:
        path = Path(said).expanduser()
        if path.suffix.lower() in VIDEOS:
            if not jobs or jobs[-1][1] is not None:
                raise ShortsError(f"{said}: a video's name comes right after the script it is made from, as in "
                                  "`media shorts render short-01.conv short-01.mp4`")
            jobs[-1] = (jobs[-1][0], path)
        elif path.is_dir():
            found = sorted(p for p in path.glob("*.conv") if not p.name.endswith(".before.conv"))
            if not found:
                raise ShortsError(f"{said}: no .conv script in this folder")
            jobs += [(p, p.with_suffix(".mp4")) for p in found]
        else:
            jobs.append((path, None))
    return [(script, target if target is not None else script.with_suffix(".mp4")) for script, target in jobs]


def _apart(jobs: list[tuple[Path, Path]], preview: bool, edit: Any) -> None:
    """Refuse, before making any, shorts that would be written over each other: two to one file, or a small copy
    where another short goes."""
    from ..shorts import ShortsError

    seen: dict[Path, Path] = {}
    for script, target in jobs:
        for path in (target, edit.preview_of(target)) if preview else (target,):
            where = path.resolve()
            if where in seen:
                raise ShortsError(f"{script} and {seen[where]} would both be written to {path}: name another video")
            seen[where] = script


def _render(script: Path, target: Path, arguments: argparse.Namespace, edit: Any) -> dict[str, Any]:
    from ..shorts import ShortsError, money_notes, off_record_notes, screen_notes

    try:
        told = edit.render(script, target, video=arguments.recording, font=arguments.font,
                           captions=arguments.captions, words=arguments.words, transcribe=arguments.transcribe,
                           again=arguments.again, progress=lambda line: print(line, file=sys.stderr),
                           encoder=arguments.encoder, hardware=arguments.hardware,
                           fillers=getattr(arguments, "fillers", None), remove=getattr(arguments, "remove", None) or ())
        if arguments.preview:
            told["preview"] = str(edit.preview(told["output"], encoder=arguments.encoder))
    except edit.EditError as error:
        raise ShortsError(str(error)) from None
    shown = screen_notes(script, video=arguments.recording) if arguments.screen is not False else []
    told["notes"] = off_record_notes(script) + money_notes(script) + shown + told["notes"]
    return told


def grade_said(told: dict[str, Any]) -> str:
    """The grade a short was made with, in a few words, so a grade left out is seen: `grade log`, `grade lut
    show.cube, saturation 1.1`, `grade log on 2 of 5 lines`, or `no grade`."""
    lines = told.get("graded") or []
    if not lines:
        return "no grade"
    said = [", ".join(k if v is True else f"{k} {v}" for k, v in line.items() if k != "line") for line in lines]
    kinds = list(dict.fromkeys(said))
    if len(kinds) == 1:
        every = len(lines) >= told.get("lines", len(lines))
        return f"grade {kinds[0]}" + ("" if every else f" on {len(lines)} of {told['lines']} lines")
    return "grades " + "; ".join(f"{kind} on {said.count(kind)} of {told.get('lines', len(lines))} lines"
                                 for kind in kinds)


def _say(told: dict[str, Any], *, notes: bool) -> None:
    """What was made, in a line; with `notes`, how its captions were timed and what else is worth knowing."""
    joins = ", ".join(j["kind"] + (f" lead {j['lead']:g} s" if "lead" in j else "") + (f" trail {j['trail']:g} s" if "trail" in j else "")
                      for j in told["joins"]) or "none"
    extra = "".join([f"; captions {told['captions']} timed by {told['timed_by']}" if not notes and told["captions"] != "off" else "",
                     f"; {told['overlays']} overlay" + ("s" if told["overlays"] != 1 else "") if told.get("overlays") else "",
                     f"; look {', '.join(Path(look).name for look in told['looks'])}" if told.get("looks") else "",
                     f"; from {len(told['videos'])} recordings" if len(told.get("videos") or []) > 1 else "",
                     f"; {grade_said(told)}",
                     f"; {len(told['settled'])} held to settle" if told.get("settled") else "",
                     f"; small copy {Path(told['preview']).name}" if told.get("preview") else ""])
    print(f"{told['output']} ({told['seconds']:.1f} s, {told['size'][0]}x{told['size'][1]}): {told['lines']} lines, "
          f"{told['keys']} keys; joins: {joins}{extra}")
    if not notes:
        return
    if told["captions"] != "off":
        print(f"  captions {told['captions']}, timed by " + ("when each word was said" if told["timed_by"] == "words"
                                                             else "the letters of each line"))
    for heard in told.get("heard", []):
        print(f"  line {heard['line']} ({heard['who']}): seen through {heard['camera']} ({heard['camera_why']}), "
              f"heard through {heard['sound']} ({heard['sound_why']})")
    for dubbed in told.get("dubbed", []):
        print(f"  line {dubbed['line']} ({dubbed['who']}): heard through {dubbed['sound']}"
              + (f", laid from {_clock(dubbed['at'])}" if dubbed.get("at") and dubbed["at"] > 0 else "")
              + (f", laid from {dubbed['at']:g} s" if dubbed.get("at") and dubbed["at"] < 0 else "")
              + (f", {dubbed.get('own') or 'its own sound'} {-dubbed['under']:g} dB under"
                 if dubbed.get("under") is not None else ""))
    for line in told.get("captioned", []):
        print(f"  line {line['line']}: captions {line['style']}, its own (caption:)")
    for line in told.get("unsaid", []):
        print(f"  line {line['line']}: shown and not said, check it reads right: " + ", ".join(line["words"]))
    for graded in told.get("graded", []):
        print(f"  line {graded['line']} graded: " + ", ".join(k if v is True else f"{k} {v}" for k, v in graded.items()
                                                             if k != "line"))
    for settled in told.get("settled", []):
        print(f"  line {settled['line']}: its first settled frame held {settled['held']:g} s ({settled['how']})")
    for framed in told.get("framed", []):
        print(f"  line {framed['line']} ({framed['follow']}), shot by shot: {framed['told']}")
    for note in told["notes"]:
        print(f"  {note}")
