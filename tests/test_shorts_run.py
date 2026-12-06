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


class Sampling(unittest.TestCase):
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
