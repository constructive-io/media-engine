"""`media shorts run PLAN.toml`: many cuts made unattended from a plan.

No model runs here: the editor is a small server on this machine that answers as a model would (`test_text`), and
the footage is made by the tests. Nothing is fetched from the network.
"""

import json
import os
import re
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from .support import HAVE_FFMPEG, make_video
from .test_shorts_editor import HAVE_PIL, TALK

PLAN = """seed = 7
folder = "out"

[budget]
hours = 1
outputs = {outputs}

[run]
workers = 2
lock = "gpu.lock"
timeout_min = 5
encoder = "auto"
hardware = true

[text]
model = "made-up-editor"
url = "{url}"
extra = {{ keep_alive = "5m" }}

[vary]
aspect = {{ "9:16" = 3, "4:5" = 1 }}
seconds = [10, 30]
model = {{ true = 3, false = 1 }}

[[source]]
name = "talk"
file = "talk.mp4"
script = "talk.conv"
weight = 2

[[source]]
name = "written"
convs = "written"
skip = ["draft"]
"""


def plan_in(folder, url="http://127.0.0.1:9/v1", outputs=2, more=""):
    path = Path(folder) / "plan.toml"
    path.write_text(PLAN.format(url=url, outputs=outputs) + more, encoding="utf-8")
    return path


def script_in(folder):
    path = Path(folder) / "talk.conv"
    path.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n[source talk.mp4]\n"
                    + "\n".join(f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}" for l in TALK)
                    + "\n", encoding="utf-8")
    return path


class Editor(BaseHTTPRequestHandler):
    """A model on this machine: it picks the first two sentences it is shown, and rates every cut 7."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        prompt = body["messages"][0]["content"]
        self.server.asked.append(body)
        if "Rate it from 1 to 10" in prompt:
            said = {"score": 7, "why": "opens on a number"}
        else:
            numbers = [int(n) for n in re.findall(r"^\[(\d+)\]", prompt, re.M)]
            said = {"shorts": [{"title": "The servers", "why": "a cost, then what was done",
                                "spans": [[numbers[0], numbers[min(2, len(numbers) - 1)]]]}]} if numbers else {}
        out = json.dumps({"choices": [{"message": {"content": json.dumps(said)}, "finish_reason": "stop"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *arguments):
        pass


class Plans(unittest.TestCase):
    def test_a_plan_is_read_with_its_paths_made_whole(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            plan = run.load(plan_in(folder))
            root = Path(folder).resolve()
            self.assertEqual((plan.seed, plan.workers, plan.folder, plan.lock), (7, 2, root / "out", root / "gpu.lock"))
            talk, written = plan.sources
            self.assertEqual((talk.kind, Path(talk.target), talk.script), ("file", root / "talk.mp4", root / "talk.conv"))
            self.assertEqual(written.kind, "convs")
            self.assertEqual(plan.text["extra"], {"keep_alive": "5m"})
            self.assertTrue(plan.local_only and plan.judge and plan.hardware)

    def test_a_plan_that_says_something_unknown_is_refused(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            for wrong, said in (("colour = 1\n", "nothing called colour"),
                                ('[[reel]]\nname = "r"\nmusic = "bed.mp3"\n', "names a scout's folder or footage"),
                                ('[[source]]\nname = "x"\nfile = "a.mp4"\ntake = "b"\n', "names one of file")):
                with self.subTest(wrong=wrong):
                    path = Path(folder) / "plan.toml"
                    path.write_text(wrong if not wrong.startswith("[[") else PLAN.format(url="u", outputs=1) + wrong,
                                    encoding="utf-8")
                    with self.assertRaises(run.RunError) as raised:
                        run.load(path)
                    self.assertIn(said, str(raised.exception))

    def test_ranges_are_read_as_seconds_or_clock_times(self):
        from constructive_media.shorts import run

        self.assertEqual(run._ranges(["1:00-2:30", "3700-3800"], "x"), [(60.0, 150.0), (3700.0, 3800.0)])
        with self.assertRaises(run.RunError):
            run._ranges(["2:00-1:00"], "x")


class DryPlans(unittest.TestCase):
    def test_how_much_a_cut_is_checked_is_the_plans_to_say(self):
        from constructive_media.shorts import checks, run

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(run.load(plan_in(folder)).checks, "all")
            path = plan_in(folder)
            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace("workers = 2", 'workers = 2\nchecks = "quick"'), encoding="utf-8")
            plan = run.load(path)
            self.assertEqual((plan.checks, checks.mode(plan)), ("quick", "quick"))
            path.write_text(text.replace("workers = 2", 'workers = 2\nchecks = "sometimes"'), encoding="utf-8")
            with self.assertRaises(run.RunError) as raised:
                run.load(path)
            self.assertIn("checks is all or quick or off, not 'sometimes'", str(raised.exception))

    def test_when_a_run_is_dry_and_what_it_does_then_are_the_plans_to_say(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(run.load(plan_in(folder)).dry,
                             {"recent": 40, "share": 0.8, "widen": 2.0, "rounds": 1, "stop": True})
            said = run.load(plan_in(folder, more="\n[dry]\nrecent = 12\nshare = 0.5\nrounds = 0\nstop = false\n")).dry
            self.assertEqual(said, {"recent": 12, "share": 0.5, "widen": 2.0, "rounds": 0, "stop": False})
            for wrong, why in (("often = 3", "nothing called often"), ("recent = 0", "recent of 1 or more"),
                               ("share = 1.5", "share over 0 and up to 1"), ("widen = 0.5", "widen of 1 or more"),
                               ('recent = "many"', "takes numbers"), ('stop = "yes"', "stop is true or false")):
                with self.subTest(wrong=wrong):
                    with self.assertRaises(run.RunError) as raised:
                        run.load(plan_in(folder, more=f"\n[dry]\n{wrong}\n"))
                    self.assertIn(why, str(raised.exception))


def long_talk(folder, lines=60):
    """A recording of `lines` sentences, ten seconds apart, with its script; and a plan of it alone."""
    root = Path(folder)
    (root / "talk.mp4").write_bytes(b"x")
    (root / "talk.conv").write_text(
        "@characters\nGUEST: { persona: guest }\n---\n[source talk.mp4]\n"
        + "\n".join(f"GUEST[start:{10.0 * k:.2f}, end:{10.0 * k + 9:.2f}]: Point number {k} is a claim that stands "
                    "up on its own." for k in range(lines)) + "\n", encoding="utf-8")
    return root


def cut(ident, spans, status="done", **more):
    """A job that cut `spans` from the talk in round 0, as jobs.json keeps one."""
    return {"id": ident, "kind": "file", "source": "talk", "epoch": 0, "status": status, "start": 0.0, "end": 600.0,
            "vary": {"shortest": 10.0, "longest": 30.0}, "pick": {"spans": [list(s) for s in spans]}, **more}


class Sampling(unittest.TestCase):
    def test_what_is_left_of_a_source_leaves_out_what_is_cut_and_counts_what_was_tried_for_less(self):
        from constructive_media.shorts import run

        lines = [{"start": 10.0 * k, "end": 10.0 * k + 9} for k in range(6)]
        free = run.left(lines, [(9.5, 21.0), (20.0, 25.0)])                # stretches that touch are one
        self.assertEqual([(a, b) for a, b, *_ in free], [(0.0, 9.0), (30.0, 39.0), (40.0, 49.0), (50.0, 59.0)])
        self.assertEqual({(worth, opens) for _, _, worth, opens in free}, {(9.0, True)})
        # Read before for a cut of 20 s, of which nothing came: it counts for little for a cut as long or longer,
        # and in full for a shorter one, which may yet be found there.
        tried = [(25.0, 50.0, 20.0)]
        self.assertEqual([round(w, 1) for _, _, w, _ in run.left(lines, [], tried, shortest=30.0)],
                         [9.0, 9.0, 9.0, 0.9, 0.9, 9.0])
        self.assertEqual({w for _, _, w, _ in run.left(lines, [], tried, shortest=12.0)}, {9.0})

    def test_a_stretch_is_drawn_where_enough_is_left_and_none_when_nowhere_is(self):
        import random

        from constructive_media.shorts import run

        lines = [{"start": 10.0 * k, "end": 10.0 * k + 9} for k in range(60)]
        taken = [(0.0, 400.0)]
        rng = random.Random(3)
        free = run.left(lines, taken)
        drawn = [run.window(rng, [(0.0, 600.0)], 120.0, taken, free=free, least=40.0) for _ in range(300)]
        self.assertEqual(min(b for _, b in drawn) > 440, True)             # never a stretch with under 40 s left
        self.assertGreater(len(set(drawn)), 5)
        # The old draw, which this replaces, came back to what was cut already now and then.
        old = [run.window(rng, [(0.0, 600.0)], 120.0, taken) for _ in range(3000)]
        self.assertTrue(any(b <= 400 for _, b in old))
        # What was read before and came to nothing is drawn less often than what was not.
        within = lambda drawn: sum(1 for _, b in drawn if b <= 500) / len(drawn)  # noqa: E731
        drawn = [run.window(rng, [(0.0, 600.0)], 60.0, taken, free=free, least=16.0) for _ in range(400)]
        self.assertGreater(within(drawn), 0.25)
        tried = run.left(lines, taken, [(400.0, 500.0, 20.0)], shortest=20.0)
        drawn = [run.window(rng, [(0.0, 600.0)], 60.0, taken, free=tried, least=16.0) for _ in range(400)]
        self.assertLess(within(drawn), 0.2)
        # Nowhere with enough left: none, not a stretch to find a repeat in.
        self.assertIsNone(run.window(rng, [(0.0, 600.0)], 120.0, taken, free=run.left(lines, [(0.0, 585.0)]),
                                     least=16.0))
        self.assertIsNone(run.window(rng, [(0.0, 600.0)], 120.0, taken, free=[], least=0.0))
        # What is left in pieces is enough for an editor's cut, of up to three runs, and not for a counted one,
        # which is one run: measured as a cut is, from a run's first word to its last.
        pieces = run.left([{"start": 70.0 * k, "end": 70.0 * k + 9} for k in range(8)], [])
        cut = [(70.0 * k + 10, 70.0 * k + 69) for k in range(8)]              # what lay between is cut already
        self.assertIsNotNone(run.window(rng, [(0.0, 600.0)], 240.0, cut, free=pieces, least=16.0, runs=3))
        self.assertIsNone(run.window(rng, [(0.0, 600.0)], 240.0, cut, free=pieces, least=16.0, runs=1))
        # With nothing cut between them they are one run, pauses and all: a span plays through a pause.
        self.assertIsNotNone(run.window(rng, [(0.0, 600.0)], 240.0, [], free=pieces, least=16.0, runs=1))
        whole = run.left([{"start": 3.0 * k, "end": 3.0 * k + 2} for k in range(6)], [])      # 12 s said in 17 s
        self.assertIsNotNone(run.window(rng, [(0.0, 60.0)], 60.0, [], free=whole, least=16.0, runs=1))
        # Nor a stretch where nothing left is a sentence to open on.
        replies = run.left([{**line, "opens": line["start"] < 300} for line in lines], [(0.0, 200.0)])
        drawn = [run.window(rng, [(0.0, 600.0)], 60.0, taken, free=replies, least=16.0) for _ in range(200)]
        self.assertTrue(all(a < 300 for a, _ in drawn))

    def test_a_cut_is_sampled_away_from_what_the_round_has_cut(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            long_talk(folder)
            path = plan_in(folder)
            path.write_text(path.read_text(encoding="utf-8").replace('[[source]]\nname = "written"\nconvs = "written"'
                                                                     '\nskip = ["draft"]\n', ""), encoding="utf-8")
            runner = run.Runner(run.load(path))
            runner.state.add(cut("c00000", [(0.0, 300.0)]))
            runner.state.add(cut("c00001", [(330.0, 600.0)], status="picked"))
            jobs = [runner.sample(n, 0) for n in range(40)]
            for job in jobs:                       # each stretch read holds enough of the 30 s left, 300 to 330 s
                inside = sum(9.0 for k in (30, 31, 32) if job["start"] <= 10.0 * k and 10.0 * k + 9 <= job["end"])
                self.assertGreaterEqual(inside, 0.8 * job["vary"]["shortest"], job)
            # A draw for a cut longer than what is left is given the shortest the plan allows; the rest are as drawn.
            self.assertIn(10.0, {job["vary"]["shortest"] for job in jobs})
            self.assertTrue(any(10.0 < job["vary"]["shortest"] <= 33.75 for job in jobs))
            # Another round is another matter: what an earlier round cut may be cut again, in other variations.
            self.assertTrue(any(job["end"] < 300.0 or job["start"] > 330.0
                                for job in (runner.sample(n, 1) for n in range(40))))
            # Before a source is picked over, the longest stretch the plan reads is tried: six times its longest
            # cut here, and twice that when the run has widened.
            entry = next(s for s in runner.plan.sources if s.name == "talk")
            self.assertEqual(runner.widest(entry), 180.0)
            runner.widened = True
            self.assertEqual(runner.widest(entry), 360.0)
            runner.widened = False
            # Nothing left that the shortest cut fits in: the source is picked over, said once, and nothing is drawn.
            runner.state.add(cut("c00002", [(300.0, 325.0)]))
            self.assertIsNone(runner.sample(41, 0))
            self.assertEqual(runner.saturated, {"talk"})
            log = (runner.plan.folder / "run.log").read_text(encoding="utf-8")
            self.assertEqual(log.count("talk: picked over for round 0: no stretch of it has 8 s left to cut, with a "
                                       "sentence to open on"), 1)

    def test_widened_the_stretch_read_is_longer_and_the_sources_used_least_come_up_most(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            long_talk(folder, lines=120)
            path = plan_in(folder, more="\n[dry]\nwiden = 3\n")
            path.write_text(path.read_text(encoding="utf-8").replace('convs = "written"\nskip = ["draft"]',
                                                                     'file = "talk.mp4"\nscript = "talk.conv"'),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            usual = [runner.sample(n, 0) for n in range(30)]
            runner.widened = True
            wide = [runner.sample(n, 0) for n in range(30)]
            for a, b in zip(usual, wide):
                self.assertAlmostEqual(b["end"] - b["start"], 3 * (a["end"] - a["start"]), delta=0.1)
            # "talk" weighs twice "written"; with nearly all of it cut, widened, "written" comes up far more.
            runner.state.add(cut("c00000", [(0.0, 1100.0)]))
            self.assertAlmostEqual(runner.share_left(runner.plan.sources[0], 0), 10 / 120, places=2)
            self.assertEqual(runner.share_left(runner.plan.sources[1], 0), 1.0)
            wide = [runner.sample(n, 0)["source"] for n in range(60)]
            self.assertGreater(wide.count("written"), 45)
            runner.widened = False
            self.assertLess([runner.sample(n, 0)["source"] for n in range(60)].count("written"), 35)

    def test_nobody_is_asked_about_a_stretch_with_less_left_than_a_cut(self):
        from constructive_media.shorts import editor, run

        class Never:
            model = "made-up-editor"

            def write(self, prompt, **_):
                raise AssertionError("the editor was asked")

        with tempfile.TemporaryDirectory() as folder:
            long_talk(folder)
            runner = run.Runner(run.load(plan_in(folder)))
            runner.by = Never()
            runner.state.add(cut("c00000", [(0.0, 300.0)]))
            runner.state.add(cut("c00001", [(310.0, 600.0)]))
            job = {"id": "c00002", "kind": "file", "source": "talk", "epoch": 0, "status": "new", "start": 240.0,
                   "end": 420.0, "vary": {"shortest": 20.0, "longest": 30.0, "model": True, "opening": True}}
            told = runner.pick(job)
            self.assertEqual((told["status"], told["reason"]), ("skipped", editor.TOO_LITTLE))
            self.assertIn("not asked: 9.0 s to cut from in 1 sentence, under the 16.0 s", told["why"])
            self.assertFalse((Path(folder) / "gpu.lock").exists())
            self.assertNotIn("lock taken", (runner.plan.folder / "run.log").read_text(encoding="utf-8")
                             if (runner.plan.folder / "run.log").exists() else "")
            # With nothing left at all it is a repeat, as before.
            told = runner.pick({**job, "start": 100.0, "end": 280.0})
            self.assertEqual((told["status"], told["reason"]), ("duplicate", run.CUT_ALREADY))

    def test_what_a_model_may_not_open_on_is_still_cut_by_counting_and_the_model_not_asked(self):
        from constructive_media.shorts import run

        class Never:
            model = "made-up-editor"

            def write(self, prompt, **_):
                raise AssertionError("the editor was asked")

        with tempfile.TemporaryDirectory() as folder:
            root = long_talk(folder)
            script = root / "talk.conv"                     # every sentence points back: none a model may open on
            script.write_text(script.read_text(encoding="utf-8").replace("]: Point number", "]: So that's where point"),
                              encoding="utf-8")
            path = plan_in(folder)
            path.write_text(path.read_text(encoding="utf-8").replace("workers = 2", "workers = 2\njudge = false"),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            runner.by = Never()
            job = runner.sample(0, 0)                      # it is drawn all the same: counting may open on it
            self.assertIsNotNone(job)
            told = runner.pick({**job, "vary": {**job["vary"], "model": True}})
            self.assertEqual(told["status"], "picked", told)
            self.assertTrue(told["pick"]["picked_by"].startswith("counting"))
            self.assertIn("made-up-editor not asked: none of its", " ".join(told["pick"]["notes"]))
            self.assertFalse((root / "gpu.lock").exists())

    def test_the_same_plan_and_seed_sample_the_same_cuts(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            script_in(folder)
            make_video(Path(folder) / "talk.mp4", seconds=0.5) if HAVE_FFMPEG else (Path(folder) / "talk.mp4").touch()
            first = run.dry(plan_in(folder), count=6)
            again = run.dry(plan_in(folder), count=6)
            self.assertEqual(first, again)
            self.assertEqual({j["kind"] for j in first}, {"file"})     # a folder of scripts is not sampled
            for job in first:
                self.assertIn(job["vary"]["aspect"], ("9:16", "4:5"))
                self.assertTrue(10 <= job["vary"]["shortest"] < job["vary"]["longest"] <= 30)
                self.assertIsInstance(job["vary"]["model"], bool)      # `{ true = 3, false = 1 }` draws booleans
            other = Path(folder) / "plan.toml"
            other.write_text(other.read_text(encoding="utf-8").replace("seed = 7", "seed = 8"), encoding="utf-8")
            self.assertNotEqual([j["vary"] for j in run.dry(other, count=6)], [j["vary"] for j in first])

    def test_a_source_that_cannot_be_read_is_left_out_and_the_draw_goes_on(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            script_in(folder)
            (Path(folder) / "talk.mp4").write_bytes(b"x")
            path = plan_in(folder, more='\n[[source]]\nname = "gone"\nfile = "gone.mp4"\nscript = "gone.conv"\n'
                                       'weight = 50\n')
            jobs = run.dry(path, count=4)
            self.assertEqual({j["source"] for j in jobs}, {"talk"})

    def test_a_trial_reads_a_take_says_why_one_is_left_out_and_keeps_nothing(self):
        from constructive_media.shorts import run, shoot

        board = shoot.Recording("BOARD", Path("/nowhere/board.wav"), 0.0, 100.0, sound=True, role="board",
                                primary=True, here=False)
        camera = shoot.Recording("CAM", Path("/nowhere/cam.mov"), 0.0, 100.0, picture=True, sound=True)
        made = lambda *_, **__: shoot.Shoot("made-up", [board, camera])  # noqa: E731

        def unread(*_, **__):
            raise run.RunError("take made-up: nothing heard in it yet")

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(shoot.Shoot, "load", made), \
                mock.patch.object(run.Said, "__init__", unread), \
                mock.patch("constructive_media.cloud.fetch") as fetched:
            path = Path(folder) / "plan.toml"
            path.write_text('seed = 7\n[run]\nfetch_cloud = true\n[[source]]\ntake = "made-up"\n', encoding="utf-8")
            told: list[str] = []
            self.assertEqual(run.dry(path, Path(folder) / "out", count=3, say=told.append), [])
            fetched.assert_not_called()
            self.assertFalse((Path(folder) / "out").exists())
            said = " ".join(told)
            self.assertIn("a run would bring BOARD down from the cloud", said)
            self.assertIn("left out: take made-up: nothing heard in it yet", said)      # its own reason, not a crash
            self.assertNotIn("has no attribute", said)

    def test_a_stretch_already_taken_is_drawn_less_often(self):
        import random

        from constructive_media.shorts import run

        rng = random.Random(1)
        drawn = [run.window(rng, [(0.0, 600.0)], 120.0, [(0.0, 300.0)]) for _ in range(200)]
        self.assertGreater(sum(1 for a, _ in drawn if a >= 300) / len(drawn), 0.8)

    def test_what_earlier_cuts_used_is_hidden_and_a_span_is_split_around_it(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            script_in(folder)
            (Path(folder) / "talk.mp4").write_bytes(b"x")
            said = run.Said(run.load(plan_in(folder)).sources[0], local_only=False)
            lines, heard = said.within(0, 66)
            taken = [(14.2, 22.0)]                                    # "So we turned half of them off..."
            left, _ = said.untaken(lines, heard, taken)
            self.assertNotIn("So we turned half of them off in one weekend.", [l["text"] for l in left])
            whole = {"start": 6.2, "end": 40.0}
            self.assertEqual(said.numbers(whole, 0, 66), "1-3")        # the off-the-record line is never numbered
            self.assertEqual(said.numbers(whole, 0, 66, taken), "1-1,3-3")

    def test_how_much_two_picks_share(self):
        from constructive_media.shorts import run

        self.assertEqual(run.overlap([(0, 10)], [(5, 25)]), 0.5)
        self.assertEqual(run.overlap([(0, 10), (20, 30)], [(0, 10)]), 1.0)
        self.assertEqual(run.overlap([(0, 10)], [(10, 20)]), 0.0)


class Dry(unittest.TestCase):
    def runner(self, folder, dry="recent = 5\nrounds = 1\n"):
        from constructive_media.shorts import run

        long_talk(folder)
        return run.Runner(run.load(plan_in(folder, more=f"\n[dry]\n{dry}")))

    def log(self, runner):
        return (runner.plan.folder / "run.log").read_text(encoding="utf-8")

    def test_dry_it_widens_then_starts_a_new_round_then_stops_picking(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder)
            runner.state.add(cut("c00000", [(0.0, 20.0)]))
            for fresh in (True, True, False, False, False):          # three of five came to nothing: not dry
                self.assertFalse(runner.dry(fresh))
            self.assertFalse(runner.widened)
            self.assertFalse(runner.dry(False))                      # now four of the last five
            self.assertTrue(runner.widened)
            self.assertIn("running dry: 4 of the last 5 picks were repeats or had nothing to cut; widening: "
                          "stretches 2 times as long are read", self.log(runner))
            # The count starts again: only when the next five are dry too does it go on to a new round.
            self.assertEqual([runner.dry(False) for _ in range(4)], [False] * 4)
            self.assertEqual((runner.state.run["epoch"], runner.widened), (0, True))
            self.assertFalse(runner.dry(False))
            self.assertEqual((runner.state.run["epoch"], runner.widened, runner.rounds), (1, False, 1))
            self.assertIn("round 1 begins, with a new seed: 5 of the last 5 picks were repeats or had nothing to "
                          "cut, after widening", self.log(runner))
            # The new round picks something, runs dry, widens, and is dry still: the plan's one new round is used.
            runner.state.add({**cut("c0100000", [(40.0, 60.0)]), "epoch": 1})
            self.assertEqual([runner.dry(False) for _ in range(9)], [False] * 9)
            self.assertTrue(runner.widened)
            self.assertTrue(runner.dry(False))
            self.assertEqual(runner.ran_dry, "it ran dry: 5 of the last 5 picks were repeats or had nothing to cut, "
                                             "after widening, and the 1 new round the plan allows is used")
            self.assertEqual(runner.state.run["epoch"], 1)
            self.assertIn("picking stops, and the run when the 0 cuts that wait are made", self.log(runner))
            self.assertEqual(json.loads(runner.state.file.read_text(encoding="utf-8"))["run"]["dry"], runner.ran_dry)

    def test_it_stops_only_when_the_cuts_that_wait_are_made_and_scripts_looked_for_once_more(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder, "recent = 2\nrounds = 0\n")
            runner.state.add(cut("c00000", [(0.0, 20.0)], status="picked"))
            self.assertEqual([runner.dry(False) for _ in range(4)], [False, False, False, True])
            self.assertIn("and the plan allows no new round", runner.ran_dry)
            self.assertEqual(runner.over(), "")                        # scripts written elsewhere not looked for yet
            runner.scan()
            self.assertEqual(runner.over(), "")                        # a cut waits to be made
            runner.state.update("c00000", status="rendering")
            self.assertEqual(runner.over(), "")
            runner.state.update("c00000", status="done")
            self.assertEqual(runner.over(), runner.ran_dry)

    def test_a_round_that_picks_nothing_new_or_the_last_round_allowed_ends_the_picking(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder)
            self.assertTrue(runner.new_round("every source is picked over or left out"))
            self.assertEqual(runner.ran_dry, "it ran dry: round 0 picked nothing new")
        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder)
            runner.state.add(cut("c00000", [(0.0, 20.0)]))
            self.assertFalse(runner.new_round("every source is picked over or left out"))
            runner.state.add({**cut("c0100000", [(0.0, 20.0)]), "epoch": 1})
            self.assertTrue(runner.new_round("every source is picked over or left out"))
            self.assertEqual(runner.ran_dry, "it ran dry: every source is picked over or left out, and the 1 new "
                                             "round the plan allows is used")
        # `stop = false`: it rests and picks on, as a run that waits for more to cut from wants.
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(run, "RESTED", 0.0):
            runner = self.runner(folder, "recent = 2\nrounds = 0\nstop = false\n")
            self.assertFalse(runner.new_round("every source is picked over or left out"))
            self.assertEqual((runner.ran_dry, runner.state.run["epoch"]), ("", 1))
            self.assertIn("ran dry: round 0 picked nothing new; waiting 0 s before picking on", self.log(runner))
        # A round that made only reels made something: a reel has no pick of sentences to count.
        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder)
            runner.state.add({"id": "c00000", "kind": "reel", "source": "party", "epoch": 0, "status": "done",
                              "music": "bed.mp3", "vary": {"aspect": "9:16", "longest": 30.0}})
            self.assertFalse(runner.new_round("every source is picked over or left out"))
            self.assertEqual((runner.ran_dry, runner.state.run["epoch"], runner.rounds), ("", 1, 1))
        # A plan of scripts written elsewhere only has nothing to run dry of: it waits for more of them.
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(run, "RESTED", 0.0):
            path = Path(folder) / "plan.toml"
            path.write_text('[[source]]\nname = "written"\nconvs = "written"\n', encoding="utf-8")
            runner = run.Runner(run.load(path))
            self.assertIsNone(runner.sample(0, 0))
            self.assertFalse(runner.new_round("every source is picked over or left out"))
            self.assertEqual(runner.ran_dry, "")

    def test_picks_that_keep_coming_to_nothing_end_the_picking_and_not_the_hours(self):
        from constructive_media.shorts import editor, run

        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder, "recent = 14\n")
            drawn = []

            def sample(n, epoch):
                drawn.append(n)
                return {"id": f"c{n:05d}", "n": n, "epoch": epoch, "kind": "file", "source": "talk",
                        "status": "new", "start": 0.0, "end": 120.0, "vary": {"shortest": 20.0, "longest": 30.0}}

            def pick(job):
                return {**job, "status": "skipped", "why": "made-up-editor answered nothing usable for 0:00.0-2:00.0: "
                        "it chose no short", "reason": editor.CHOSE_NONE}

            with mock.patch.object(runner, "sample", sample), mock.patch.object(runner, "pick", pick):
                runner.picker()                                         # comes back by itself: it is not stopped
            self.assertFalse(runner.stop.is_set())
            self.assertEqual(len(drawn), 28)                # fourteen to widen, as many again and no round to try
            self.assertEqual(runner.ran_dry, "it ran dry: round 0 picked nothing new")
            log = self.log(runner)
            self.assertIn("talk: picked over for round 0", log)         # skips count against a source, as repeats do
            self.assertEqual(run.not_made(list(runner.state.jobs.values())), {editor.CHOSE_NONE: 28})

    def test_why_picks_were_not_made_is_counted_for_the_summary(self):
        from constructive_media.shorts import editor, run

        jobs = [{"status": "done"}, {"status": "skipped", "reason": editor.TOO_LITTLE},
                {"status": "skipped", "reason": editor.TOO_LITTLE}, {"status": "duplicate", "reason": run.CUT_ALREADY},
                # Kept by a run before reasons were: read from what each says.
                {"status": "duplicate", "why": "everything in its stretch is used already"},
                {"status": "duplicate", "why": "83% the same as c00012"},
                {"status": "duplicate", "why": "the same reel as c00003"},
                {"status": "skipped", "why": "made-up-editor answered nothing usable for 1:00.0-3:00.0; nothing "
                                             "made-up-editor chose could be used; picked by counting"},
                {"status": "skipped", "why": "made-up-editor's \"A title\" not used: it runs 4 s, under 20 s"},
                {"status": "skipped", "why": "nothing to pick"}, {"status": "skipped", "why": "source left out"},
                {"status": "skipped", "why": "in the cloud: a.mp4"}, {"status": "skipped", "why": "odd"}]
        self.assertEqual(run.not_made(jobs), {
            editor.TOO_LITTLE: 2, run.CUT_ALREADY: 2, "another reason": 1, run.COUNTED_NONE: 1, run.NOT_HERE: 1,
            run.LEFT_OUT: 1, run.SAME: 1, run.UNUSABLE: 1, editor.REFUSED: 1, run.SAME_REEL: 1})
        self.assertTrue(run.not_made_told(jobs).startswith(
            "12 not made: 2 its stretch is cut already, 2 too little left to ask about, 1 another reason"))
        self.assertEqual(run.not_made_told([{"status": "done"}]), "")

    def test_the_page_says_it_ran_dry_and_why_picks_were_not_made(self):
        from constructive_media.shorts import editor, run

        with tempfile.TemporaryDirectory() as folder:
            runner = self.runner(folder)
            runner.state.add({**cut("c00000", [(0.0, 20.0)], status="skipped"), "reason": editor.TOO_LITTLE})
            runner.state.add({**cut("c00001", [(0.0, 20.0)], status="duplicate"), "reason": run.CUT_ALREADY})
            run.write_page(runner.plan, runner.state, 60.0, "it ran dry: round 0 picked nothing new")
            for name in ("index.md", "index.html"):
                page = (runner.plan.folder / name).read_text(encoding="utf-8")
                self.assertIn("stopped: it ran dry: round 0 picked nothing new", page)
                self.assertIn("2 not made: 1 its stretch is cut already, 1 too little left to ask about", page)
            # While the cuts that waited are still being made, the page says picking has stopped and why.
            runner.dried("round 0 picked nothing new")
            run.write_page(runner.plan, runner.state, 60.0)
            self.assertIn("running, picking stopped (it ran dry: round 0 picked nothing new), the cuts that wait "
                          "being made;", (runner.plan.folder / "index.md").read_text(encoding="utf-8"))


class Locked(unittest.TestCase):
    def test_the_lock_is_a_folder_held_for_one_job_and_let_go(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gpu.lock"
            said = []
            lock = run.Lock(path, poll=0.01, say=said.append)
            with lock("job 1") as held:
                self.assertTrue(held and path.is_dir())
            self.assertFalse(path.exists())
            self.assertTrue(said[0].startswith("lock taken for job 1") and said[1].startswith("lock freed"))

    def test_it_waits_for_another_holder_and_gives_up_when_stopped(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gpu.lock"
            path.mkdir()                                   # someone else holds it
            lock = run.Lock(path, poll=0.01)
            got = []

            def wait():
                with lock("job") as held:
                    got.append(held)

            thread = threading.Thread(target=wait)
            thread.start()
            time.sleep(0.1)
            self.assertEqual(got, [])
            path.rmdir()
            thread.join(2)
            self.assertEqual(got, [True])
            path.mkdir()
            stop = threading.Event()
            stop.set()
            with lock("job", stop) as held:
                self.assertFalse(held)
            self.assertTrue(path.is_dir())                 # not ours to let go

    def test_no_lock_named_is_no_lock(self):
        from constructive_media.shorts import run

        with run.Lock(None)("job") as held:
            self.assertTrue(held)


class InTheCloud(unittest.TestCase):
    def test_a_large_file_with_nothing_on_the_disk_is_a_placeholder(self):
        from constructive_media import cloud

        with tempfile.TemporaryDirectory() as folder:
            hollow, whole = Path(folder) / "hollow.mov", Path(folder) / "whole.mov"
            with open(hollow, "wb") as out:
                out.truncate(64 << 20)                     # a sparse file: its size, and no blocks
            whole.write_bytes(os.urandom(2 << 20))
            if os.stat(hollow).st_blocks * 512 >= 32 << 20:
                self.skipTest("this file system does not keep sparse files")
            self.assertTrue(cloud.in_cloud(hollow))
            self.assertFalse(cloud.in_cloud(whole))
            self.assertFalse(cloud.in_cloud(Path(folder) / "not-there.mov"))

    def test_a_recording_that_is_not_here_keeps_its_words_and_is_never_heard_or_seen(self):
        from constructive_media.shorts import shoot

        board = shoot.Recording("BOARD", Path("/nowhere/board.wav"), 0.0, 100.0, sound=True, role="board",
                                primary=True, here=False)
        camera = shoot.Recording("CAM", Path("/nowhere/cam.mov"), 0.0, 100.0, picture=True, sound=True)
        far = shoot.Recording("FAR", Path("/nowhere/far.mov"), 0.0, 100.0, picture=True, sound=True, here=False)
        shot = shoot.Shoot("made-up", [board, camera, far], words=lambda r: [{"start": 1, "end": 2, "text": "hi"}])
        self.assertEqual((shot.cameras, shot.microphones, shot.away), ([camera], [], [board]))
        # Its only microphone is not here: the camera's own sound is refused, not fallen back to in silence.
        with self.assertRaisesRegex(shoot.ShootError, "BOARD kept only in the cloud"):
            shoot.sound(shot, "best", 10, 12, 1, "HOST", {}, camera)
        allowed = shoot.Shoot("made-up", [board, camera, far], camera_sound="allow")
        heard, why, notes = shoot.sound(allowed, "best", 10, 12, 1, "HOST", {}, camera)
        self.assertEqual((heard, why), (camera, "the camera's own sound"))
        self.assertEqual(notes, ["warning: line 1: heard through the camera's own sound (CAM): no microphone of take "
                                 "made-up could be heard at 0:10.0-0:12.0 (BOARD kept only in the cloud)"])
        self.assertIsNone(shot.level_of(board))
        self.assertEqual(shot.words_of(board), [{"start": 1.0, "end": 2.0, "text": "hi"}])
        self.assertEqual(shoot.camera(shot, None, 10, 12, 1)[0], camera)
        self.assertEqual(shoot.sound(shot, "BOARD", 10, 12, 1, "HOST", {}, camera)[0], board)   # named: as asked


    def test_a_file_is_brought_down_only_with_room_to_spare(self):
        from constructive_media import cloud

        with tempfile.TemporaryDirectory() as folder:
            hollow, whole = Path(folder) / "hollow.wav", Path(folder) / "whole.wav"
            with open(hollow, "wb") as out:
                out.truncate(64 << 20)
            whole.write_bytes(b"made up")
            self.assertEqual(cloud.fetch(whole), (True, cloud.ALREADY))     # here already: not ours to give back
            self.assertFalse(cloud.fetch(Path(folder) / "not-there.wav")[0])
            if not cloud.in_cloud(hollow):
                self.skipTest("this file system does not keep sparse files")
            done, why = cloud.fetch(hollow, keep_free=1e18)
            self.assertFalse(done)
            self.assertIn("would leave", why)

    def test_a_take_whose_microphone_is_in_the_cloud_is_left_out_brought_down_or_allowed(self):
        from constructive_media.shorts import run, shoot

        board = shoot.Recording("BOARD", Path("/nowhere/board.wav"), 0.0, 100.0, sound=True, role="board",
                                primary=True, here=False)
        camera = shoot.Recording("CAM", Path("/nowhere/cam.mov"), 0.0, 100.0, picture=True, sound=True)
        made = lambda *_, **__: shoot.Shoot("made-up", [board, camera], unplaced=("LAV9",),  # noqa: E731
                                            unplaced_microphones=("LAV9",))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(shoot.Shoot, "load", made):
            path = plan_in(folder)
            runner = run.Runner(run.load(path))
            why = runner.microphones("made-up")
            self.assertIn("take made-up: its microphone BOARD (kept only in the cloud) cannot be heard; left out", why)
            self.assertEqual(runner.microphones("made-up"), why)              # looked at once
            log = (runner.plan.folder / "run.log").read_text(encoding="utf-8")
            self.assertIn("warning: take made-up: its microphone LAV9 is not placed", log)
            run.write_page(runner.plan, runner.state, 60.0)
            page = (runner.plan.folder / "index.md").read_text(encoding="utf-8")
            self.assertIn("## Sound", page)
            self.assertIn("left out rather than heard through the cameras' own sound", page)
            runner.scanned = -1e9
            runner.scan()                                     # a refusal is looked at again on the next scan
            self.assertNotIn("made-up", runner.ready)

            path.write_text(path.read_text(encoding="utf-8").replace("[run]", '[run]\ncamera_sound = "allow"'),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            self.assertEqual(runner.microphones("made-up"), "")
            self.assertIn("heard through the cameras' own sound, as the plan allows",
                          " ".join(runner.state.run["sound"]["made-up"]))

            path.write_text(path.read_text(encoding="utf-8").replace('camera_sound = "allow"', "fetch_cloud = true"),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            with mock.patch("constructive_media.cloud.fetch", return_value=(True, "")) as fetched:
                self.assertEqual(runner.microphones("made-up"), "")
            fetched.assert_called_once()
            self.assertEqual(runner.state.run["fetched"], [str(board.file)])
            # One that something else brought down first is not the run's to give back.
            other = run.Runner(run.load(path))
            other.state.run["fetched"] = []
            with mock.patch("constructive_media.cloud.fetch", return_value=(True, "it was on this disk already")):
                self.assertEqual(other.microphones("made-up"), "")
            self.assertEqual(other.state.run["fetched"], [])
            with mock.patch("constructive_media.cloud.evict", return_value=(True, "")) as given:
                runner.give_back()
            given.assert_called_once_with(str(board.file))
            self.assertEqual(runner.state.run["fetched"], [])
            with self.assertRaisesRegex(run.RunError, "camera_sound is refuse or allow"):
                path.write_text(path.read_text(encoding="utf-8").replace("[run]", '[run]\ncamera_sound = "maybe"'),
                                encoding="utf-8")
                run.load(path)


class Scripts(unittest.TestCase):
    def test_what_a_script_reads(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a.conv"
            script.write_text("@characters\nA: { persona: a }\n---\n[source take:panel]\n[sound best]\n"
                              "[sound ../room.wav under:-12]\nA[start:1, end:2, camera:WIDE, sound:LAV1]: Hi.\n"
                              "A[start:3, end:4, source:other.mp4]: There.\n[source /a folder/b c.mov]\n",
                              encoding="utf-8")
            files, take, labels = run.script_reads(script)
            self.assertEqual(take, "panel")
            self.assertEqual(files, [Path(folder) / "../room.wav", Path("/a folder/b c.mov"), Path(folder) / "other.mp4"])
            self.assertEqual(labels, ["WIDE", "LAV1"])

    def test_a_short_is_given_the_jobs_framing_and_where_it_came_from(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a.conv"
            text = ("# A short.\n@characters\nHOST: { persona: host }\n---\n[source talk.mp4]\n[output 9:16]\n"
                    "[captions pop]\n[frame follow:faces]\nHOST[start:1, end:2, follow:centre, zoom:1.2]: Hi.\n")
            job = {"id": "c00001", "seed": 7, "epoch": 0, "n": 1, "start": 0, "end": 60,
                   "vary": {"frame": "follow:HOST", "captions": "lines"},
                   "pick": {"numbers": "0-1", "picked_by": "a model", "why": ["a hook"]}, "judge": {"score": 7.0,
                                                                                                "why": "clear"}}
            script.write_text(text, encoding="utf-8")
            run._edited(script, job)
            written = script.read_text(encoding="utf-8")
            self.assertIn("[frame follow:HOST]", written)
            self.assertIn("HOST[start:1, end:2]: Hi.", written)
            self.assertIn("[captions lines]", written)
            self.assertIn("# cut c00001: seed 7, round 0, draw 1", written)
            self.assertIn("# rated 7/10: clear", written)
            script.write_text(text, encoding="utf-8")
            run._edited(script, {**job, "vary": {"frame": "follow:SOMEONE_ELSE"}})
            self.assertIn("[frame follow:faces]", script.read_text(encoding="utf-8"))   # not in it: left as written


    def test_a_cut_of_one_recording_is_timed_by_the_words_file_the_plan_names(self):
        from types import SimpleNamespace

        from constructive_media.shorts import edit, run

        plan = SimpleNamespace(encoder=None, hardware=False, fillers="off", remove=(), keep_full=False)
        told = {"seconds": 2.0, "size": [1080, 1920], "notes": []}
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a.conv"
            script.write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\nA[start:1, end:2]: Hi.\n",
                              encoding="utf-8")
            with mock.patch.object(edit, "render", return_value=told) as made, \
                    mock.patch.object(edit, "preview", return_value=script.with_suffix(".small.mp4")), \
                    mock.patch.object(run, "stills", return_value=None):
                run._render(script, plan, lambda line: None, words=Path(folder) / "talk.verbatim.words.json")
                run._render(script, plan, lambda line: None)
            self.assertEqual(made.call_args_list[0].kwargs["words"], str(Path(folder) / "talk.verbatim.words.json"))
            self.assertNotIn("words", made.call_args_list[1].kwargs)

class Scored(unittest.TestCase):
    def test_warnings_take_from_the_editors_rating(self):
        from constructive_media.shorts import run

        job = {"kind": "file", "judge": {"score": 8}, "pick": {"picked_by": "made-up-editor (a text model)"}}
        clean = run.score(job, {"seconds": 30, "notes": []})
        warned = run.score(job, {"seconds": 30, "notes": [
            "warning: HOST at 0:12.0 says \"$40,000\": money (a sum of money); is the short for this audience?",
            "warning: line 3's zoom 1.3 is carried into a new framing"]})
        self.assertEqual(clean, (83, []))
        camera = run.score(job, {"seconds": 30, "notes": [
            "warning: line 4: heard through the camera's own sound (CAM): no microphone of take t could be heard"]})
        self.assertEqual(camera, (83 - 30, ["camera sound"]))
        self.assertEqual(warned, (83 - 25 - 8, ["money", "carried zoom"]))
        self.assertEqual(run.score({"kind": "file", "pick": {"picked_by": "counting (no model)"}},
                                   {"seconds": 70, "notes": ["warning: A says \"x\": what follows may be off the "
                                                             "record"]}), (5, ["off the record", "picked by counting"]))


class Floor(unittest.TestCase):
    def test_under_the_disks_floor_nothing_new_starts_and_it_stops_only_when_that_lasts(self):
        from collections import namedtuple

        from constructive_media.shorts import run

        Usage = namedtuple("Usage", "total used free")
        with tempfile.TemporaryDirectory() as folder:
            path = plan_in(folder)
            path.write_text(path.read_text(encoding="utf-8").replace("outputs = 2", "outputs = 2\nfree_gb = 10\n"
                                                                     "floor_wait_min = 1"), encoding="utf-8")
            runner = run.Runner(run.load(path))
            free = {"bytes": 5e9}
            with mock.patch.object(run.shutil, "disk_usage", lambda _: Usage(0, 0, free["bytes"])), \
                    mock.patch.object(run.time, "monotonic") as now:
                now.return_value = 100.0
                self.assertEqual(runner.over(), "")                   # under: held back, not stopped
                self.assertEqual(runner.held_back(), "disk")
                self.assertIsNone(runner.next_job())
                free["bytes"] = 20e9
                now.return_value = 130.0
                self.assertEqual((runner.over(), runner.held_back()), ("", ""))   # back over: going on
                free["bytes"] = 5e9
                runner.over()
                now.return_value = 200.0
                self.assertIn("for 1 min", runner.over())             # under for the whole wait: stopped
            log = (runner.plan.folder / "run.log").read_text(encoding="utf-8")
            self.assertIn("nothing new is started", log)
            self.assertIn("GB free again: going on", log)

    def test_with_too_little_memory_free_the_next_cut_waits(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            path = plan_in(folder)
            path.write_text(path.read_text(encoding="utf-8").replace("workers = 2", "workers = 2\nmemory_gb = 8"),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            with mock.patch.object(run, "available_memory", return_value=2e9):
                self.assertEqual(runner.held_back(), "memory")
            with mock.patch.object(run, "available_memory", return_value=20e9):
                self.assertEqual(runner.held_back(), "")
        self.assertTrue(run.available_memory() is None or run.available_memory() > 0)


class Large(unittest.TestCase):
    def test_only_so_many_cuts_of_footage_larger_than_4k_are_made_at_once(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            path = plan_in(folder)
            path.write_text(path.read_text(encoding="utf-8").replace("workers = 2", "workers = 2\nlarge_at_once = 1"),
                            encoding="utf-8")
            runner = run.Runner(run.load(path))
            big, small = Path(folder) / "big.mov", Path(folder) / "small.mp4"
            big.write_bytes(b"x")
            small.write_bytes(b"x")
            sizes = {str(big): 6240 * 4160, str(small): 1920 * 1080}
            for k, file in enumerate([big, big, small]):
                runner.state.add({"id": f"c{k}", "kind": "file", "target": str(file), "status": "picked",
                                  "source": "talk", "n": k, "judge": {"score": 9 - k}})
            with mock.patch.object(runner, "pixels", lambda f: sizes[str(f)]):
                first, second = runner.next_job(), runner.next_job()
            self.assertEqual((first["id"], second["id"]), ("c0", "c2"))     # the second large one waits
            self.assertIsNone(runner.next_job())


class Reread(unittest.TestCase):
    def test_a_plan_changed_while_it_runs_is_read_again(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            path = plan_in(folder)
            runner = run.Runner(run.load(path))
            runner.reread()
            self.assertEqual(runner.plan.sources[0].weight, 2.0)
            path.write_text(path.read_text(encoding="utf-8").replace("weight = 2", "weight = 5"), encoding="utf-8")
            os.utime(path, (time.time() + 5, time.time() + 5))
            runner.reread()
            self.assertEqual((runner.plan.sources[0].weight, runner.plan.workers), (5.0, 2))
            path.write_text("seed = [", encoding="utf-8")
            os.utime(path, (time.time() + 10, time.time() + 10))
            runner.reread()
            self.assertEqual(runner.plan.sources[0].weight, 5.0)          # a plan that does not read is not used
            log = (runner.plan.folder / "run.log").read_text(encoding="utf-8")
            self.assertIn("read again", log)
            self.assertIn("cannot be read", log)


class Encoding(unittest.TestCase):
    def test_an_encoder_is_named_or_found(self):
        from constructive_media.shorts import edit

        self.assertEqual(edit.encoder_of(None), "libx264")
        with mock.patch.object(edit.ffmpeg, "encoders", return_value=frozenset({"libx264", "h264_videotoolbox"})):
            self.assertEqual(edit.encoder_of("auto"), "h264_videotoolbox")
            self.assertEqual(edit.encoder_of("h264_videotoolbox"), "h264_videotoolbox")
        with mock.patch.object(edit.ffmpeg, "encoders", return_value=frozenset({"libx264"})):
            self.assertEqual(edit.encoder_of("auto"), "libx264")
            with self.assertRaises(edit.EditError):
                edit.encoder_of("h264_videotoolbox")
        with self.assertRaises(edit.EditError):
            edit.encoder_of("made-up")

    def test_a_run_can_have_every_look_at_the_footage_read_by_the_video_decoder(self):
        from constructive_media import ffmpeg

        asked = []

        class Stopped(Exception):
            pass

        def popen(command, **_):
            asked.append(command)
            raise Stopped

        self.addCleanup(ffmpeg.decode_in_hardware, ffmpeg.HARDWARE)
        with mock.patch.object(ffmpeg.shutil, "which", return_value="/bin/ffmpeg"), \
                mock.patch.object(ffmpeg.subprocess, "Popen", popen):
            for on in (False, True):
                ffmpeg.decode_in_hardware(on)
                with self.assertRaises(Stopped):
                    next(ffmpeg.frames("a.mov", fps=1, size=(16, 9)))
                with self.assertRaises(Stopped):
                    next(ffmpeg.frames("a.mov", fps=1, size=(16, 9), hardware=False))
        self.assertEqual(["-hwaccel" in c for c in asked], [False, False, True, False])

    def test_only_pictures_are_read_through_the_video_decoder(self):
        from constructive_media.shorts import edit

        inputs = ["-ss", "1", "-i", Path("a.MOV"), "-i", "b.wav", "-f", "concat", "-i", "captions.txt"]
        self.assertEqual(edit._decoded(inputs), ["-ss", "1", "-hwaccel", "auto", "-i", Path("a.MOV"), "-i", "b.wav",
                                                 "-f", "concat", "-i", "captions.txt"])


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL, "ffmpeg and Pillow are needed")
class Runs(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Editor)
        self.server.asked = []
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def setUp_faces(self):
        """No face finder: none is fetched or run here (a short at the recording's own shape needs none). No
        transcriber either: a finished cut's checks say what they could not check, and hear nothing."""
        patch = mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_ADAPTER_FACES": "none-here",
                                             "CONSTRUCTIVE_MEDIA_ADAPTER_TRANSCRIPTION": "none-here"})
        patch.start()
        self.addCleanup(patch.stop)

    def plan(self, folder, url, outputs):
        path = plan_in(folder, url, outputs=outputs)
        path.write_text(path.read_text(encoding="utf-8").replace('aspect = { "9:16" = 3, "4:5" = 1 }',
                                                                  'aspect = ["original"]'), encoding="utf-8")
        return path

    def footage(self, folder):
        self.setUp_faces()
        root = Path(folder)
        make_video(root / "talk.mp4", colours=("0x305080",), seconds=66.0, size="640x360")
        script_in(folder)
        (root / "written").mkdir()
        good = (root / "written" / "by-hand.conv")
        good.write_text("# By hand.\n@characters\nHOST: { persona: host }\n---\n[source ../talk.mp4]\n"
                        "[output 9:16 size:540x960]\n[captions off]\n[frame follow:centre]\n"
                        "HOST[start:0, end:6]: Thanks so much for having me here today.\n", encoding="utf-8")
        (root / "written" / "broken.conv").write_text("# Broken.\n---\n[source ../talk.mp4]\nNOBODY: oops\n",
                                                      encoding="utf-8")
        (root / "written" / "elsewhere.conv").write_text("---\n[source ../not-here.mp4]\nA[start:0, end:2]: Hi.\n",
                                                         encoding="utf-8")
        (root / "written" / "a-draft.conv").write_text(good.read_text(encoding="utf-8"), encoding="utf-8")
        return root

    def test_a_plan_is_run_to_its_budget_and_its_page_shows_the_best_first(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            root = self.footage(folder)
            told = run.run(self.plan(folder, self.url, outputs=3))
            out = root / "out"
            jobs = {j["id"]: j for j in json.loads((out / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
            done = [j for j in jobs.values() if j["status"] == "done"]
            self.assertGreaterEqual(told["made"], 3, (out / "run.log").read_text(encoding="utf-8"))
            self.assertEqual(told["why"], "3 cuts are made")
            self.assertFalse((root / "gpu.lock").exists())                 # let go after each job
            log = (out / "run.log").read_text(encoding="utf-8")
            self.assertEqual(log.count("lock taken"), log.count("lock freed"))
            by_kind = {j["kind"] for j in done}
            self.assertIn("conv", by_kind)
            for job in done:
                made = job["made"]
                self.assertTrue(Path(made["small"]).is_file() and Path(made["sheet"]).is_file())
                self.assertFalse(Path(made["small"].replace(".small.mp4", ".mp4")).exists())   # the small copy only
                # Each cut was looked over when it was made: what was found, and what no model was set for.
                self.assertIsInstance(made["findings"], list)
                self.assertTrue(any(line.startswith("faces: no face finder") for line in made["not_checked"]), made)
                if job["kind"] == "file":
                    self.assertTrue(job["pick"]["numbers"])
                    self.assertIn("# cut", Path(made["conv"]).read_text(encoding="utf-8"))
            failed = [j for j in jobs.values() if j["status"] == "failed"]
            skipped = [j for j in jobs.values() if j["status"] == "skipped" and j["kind"] == "conv"]
            self.assertEqual([Path(j["script"]).name for j in failed], ["broken.conv"])   # told of, run went on
            self.assertEqual([Path(j["script"]).name for j in skipped], ["elsewhere.conv"])   # looked at again later
            self.assertNotIn("a-draft.conv", json.dumps(list(jobs.values())))                # `skip` leaves it alone
            asked = self.server.asked
            self.assertTrue(asked and all(a["keep_alive"] == "5m" and a["model"] == "made-up-editor" for a in asked))
            page = (out / "index.html").read_text(encoding="utf-8")
            scores = [int(s) for s in re.findall(r"<div class=score>(\d+)</div>", page)]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertIn("rated 7", page)
            self.assertIn("broken.conv", page)
            self.assertTrue((out / "index.md").is_file())
            self.assertIn("<h2>Numbers</h2>", page)                      # the run's numbers, on its page and in its log
            self.assertRegex(log, r"numbers: \d+ cuts made \(")
            self.assertIn("numbers: checks: ", log)

            # Run again: it goes on from where it was, and a STOP file stops it before it starts anything new.
            (out / "STOP").touch()
            again = run.run(self.plan(folder, self.url, outputs=10))
            self.assertEqual(again["why"], "a STOP file was made")
            self.assertFalse((out / "STOP").exists())
            after = json.loads((out / "jobs.json").read_text(encoding="utf-8"))
            self.assertEqual(after["run"]["runs"], 2)
            self.assertEqual(len([j for j in after["jobs"] if j["status"] == "done"]), told["made"])

    def test_a_run_with_no_more_to_cut_stops_by_itself_and_says_it_ran_dry(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            root = self.footage(folder)
            path = self.plan(folder, self.url, outputs=50)             # far more than a minute of talk holds
            path.write_text(path.read_text(encoding="utf-8") + "\n[dry]\nrounds = 0\n", encoding="utf-8")
            began = time.monotonic()
            told = run.run(path)
            self.assertLess(time.monotonic() - began, 300)             # not its hour
            out = root / "out"
            log = (out / "run.log").read_text(encoding="utf-8")
            self.assertEqual(told["why"], "it ran dry: every source is picked over or left out, and the plan allows "
                                          "no new round", log)
            jobs = json.loads((out / "jobs.json").read_text(encoding="utf-8"))["jobs"]
            sampled = [j for j in jobs if j["kind"] == "file"]
            made = [j for j in sampled if j["status"] == "done"]
            self.assertTrue(1 <= len(made) < 10, log)
            self.assertFalse([j for j in jobs if j["status"] in ("picked", "rendering")])    # what waited was made
            self.assertTrue(any(j["kind"] == "conv" and j["status"] == "done" for j in jobs))
            # No stretch was read twice for the same cut: nothing sampled was a repeat found afterwards.
            self.assertFalse([j for j in sampled if j["status"] == "duplicate"], log)
            self.assertIn("talk: picked over for round 0: no stretch of it has 8 s left to cut", log)
            self.assertIn("ran dry: every source is picked over or left out", log)
            self.assertIn("stopped: it ran dry", (out / "index.md").read_text(encoding="utf-8"))
            self.assertEqual(told["not_made"], run.not_made(jobs))

    def test_a_cut_being_made_when_a_run_stopped_is_made_again(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            plan = run.load(plan_in(folder, self.url))
            state = run.State(plan.folder)
            state.add({"id": "c00000", "kind": "file", "status": "rendering", "attempts": 1, "source": "talk"})
            state.add({"id": "c00001", "kind": "file", "status": "rendering", "attempts": 2, "source": "talk"})
            (plan.folder / "STOP").touch()
            run.Runner(plan).go()
            jobs = {j["id"]: j["status"] for j in json.loads(state.file.read_text(encoding="utf-8"))["jobs"]}
            self.assertEqual(jobs, {"c00000": "picked", "c00001": "failed"})

    def test_cuts_made_before_are_checked_again_when_a_run_starts(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            plan = run.load(plan_in(folder, self.url))
            script = Path(folder) / "made.conv"
            script.write_text("---\n[source talk.mp4]\nHOST[start:0, end:4]: We give a 40k matching grant.\n",
                              encoding="utf-8")
            state = run.State(plan.folder)
            state.add({"id": "c00000", "kind": "file", "status": "done", "source": "talk", "judge": {"score": 8},
                       "pick": {"picked_by": "a model"}, "made": {"conv": str(script), "small": str(script.with_suffix(".small.mp4")),
                                                                   "title": "A grant", "seconds": 30, "notes": [],
                                                                   "score": 83, "checks": []}})
            (plan.folder / "STOP").touch()
            run.Runner(plan).go()
            made = json.loads(state.file.read_text(encoding="utf-8"))["jobs"][0]["made"]
            self.assertEqual((made["score"], made["checks"]), (58, ["money"]))

    def test_with_no_model_it_still_runs_by_counting(self):
        from constructive_media.shorts import run

        with tempfile.TemporaryDirectory() as folder:
            self.footage(folder)
            path = self.plan(folder, "http://127.0.0.1:9/v1", outputs=1)
            path.write_text(re.sub(r"\[text\][^\[]*", "", path.read_text(encoding="utf-8")), encoding="utf-8")
            with mock.patch("constructive_media.shorts.editor.writer", return_value=(None, "no text model is set")):
                told = run.run(path)
            self.assertGreaterEqual(told["made"], 1)
            log = (Path(folder) / "out" / "run.log").read_text(encoding="utf-8")
            self.assertIn("editor none (no text model is set): picked by counting", log)
            self.assertNotIn("lock taken", log)                              # nothing asked, nothing locked


if __name__ == "__main__":
    unittest.main()
