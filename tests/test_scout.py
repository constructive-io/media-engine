"""Scouting a folder tree: every recording heard once, candidates picked, written and ranked."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from constructive_media import scout
from constructive_media.transcription import Segment, Word, hearings

from .support import make_video, needs_ffmpeg, settings_in

#: What the made-up recording says, a sentence every three seconds.
SAID = [
    "We cut our cloud bill in half last spring.",
    "Nobody had looked at the servers in years.",
    "So we turned half of them off in one weekend.",
    "The bill dropped by forty thousand dollars a month.",
    "Every team thought another team owned the servers.",
    "That is the whole story, and it still surprises people.",
]


class Listener:
    """A stand-in recogniser: the same made-up talk, whatever it is given."""

    name, model, remembers, listens_at = "stand-in", "made-up-small", True, hearings.SOUND_RATE

    said = SAID

    def __init__(self):
        self.heard, self.prompts = [], []

    def transcribe(self, audio, *, language="en", prompt=None):
        self.heard.append(Path(audio))
        self.prompts.append(prompt)
        out = []
        for k, sentence in enumerate(self.said):
            words = sentence.split()
            step = 2.6 / len(words)
            out.append(Segment(3.0 * k, 3.0 * k + 2.6, sentence, tuple(
                Word(3.0 * k + step * n, 3.0 * k + step * (n + 1), w, 0.9) for n, w in enumerate(words))))
        return out


def script_of(recording, target, **_):
    """In place of `conv.written.write`: the made-up talk as a script, with no voices to find."""
    lines = "\n".join(f"VOICE1[start:{3.0 * k:.2f}, end:{3.0 * k + 2.6:.2f}]: {s}" for k, s in enumerate(SAID))
    Path(target).write_text(f"@characters\nVOICE1: {{ persona: voice1 }}\n---\n[source {Path(recording).name}]\n"
                            f"{lines}\n", encoding="utf-8")
    return {"output": str(target)}


class Mishearing(Listener):
    """A recogniser that writes a name it does not know as two other words."""

    said = ["We tried bi coding and cut our cloud bill in half last spring.", *SAID[1:]]


def mended_script_of(recording, target, glossary=None, **_):
    """`script_of`, with what the recogniser wrote and the glossary mended, as `conv.written.write` does."""
    said = Mishearing.said
    lines = "\n".join(f"VOICE1[start:{3.0 * k:.2f}, end:{3.0 * k + 2.6:.2f}]: {s}" for k, s in enumerate(said))
    text = f"@characters\nVOICE1: {{ persona: voice1 }}\n---\n[source {Path(recording).name}]\n{lines}\n"
    Path(target).write_text(glossary.mend_script(text) if glossary else text, encoding="utf-8")
    return {"output": str(target)}


class TextServer:
    """A stand-in text model on 127.0.0.1, answering chat completions with one short of sentences 0 to 3."""

    def __init__(self, title="The bill dropped by half"):
        asked = self.asked = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                answer = {"shorts": [{"title": title, "spans": [[0, 3]], "hook": 0,
                                      "why": "a number and a turn", "strength": 8}]}
                body = json.dumps({"choices": [{"message": {"content": json.dumps(answer)},
                                                "finish_reason": "stop"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Found(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def touch(self, name):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        return path

    def test_what_the_engine_made_and_what_is_skipped_is_left_out(self):
        kept = [self.touch("event/cam-a.MOV"), self.touch("event/sub/cam-b.mp4")]
        for name in ("event/shorts-2026-01-01/short-01.mp4", "event/renders/cut.mp4", "event/teasers-x/t.mp4",
                     "event/clip.small.mp4", "event/made.mp4", "event/made.conv", "Archive/old.mp4",
                     "event/notes.txt", "event/sound.wav"):
            self.touch(name)
        self.assertEqual(scout.found([self.folder], skip=["archive"]), kept)

    def test_how_many_candidates_a_recording_is_asked_for(self):
        self.assertEqual([scout.count_for(s) for s in (60, 600, 3600, 36000)], [1, 2, 10, 10])

    def test_a_recording_has_one_name_every_run(self):
        path = self.folder / "Event One" / "Cam A.MOV"
        self.assertEqual(scout.slug(path, [self.folder]), scout.slug(path, [self.folder]))
        self.assertRegex(scout.slug(path, [self.folder]), r"-event-one-cam-a-[0-9a-f]{6}$")

    def test_the_lock_folder_is_taken_and_given_back_and_waited_for(self):
        lock = self.folder / "gpu.lock"
        with scout.folder_lock(lock):
            self.assertTrue(lock.is_dir())
        self.assertFalse(lock.exists())
        lock.mkdir()
        said = []
        threading.Timer(0.2, lock.rmdir).start()
        with mock.patch.object(scout, "LOCK_WAIT", 0.05), scout.folder_lock(lock, said.append):
            self.assertTrue(lock.is_dir())
        self.assertIn("waiting", said[0])


@needs_ffmpeg
class Run(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = settings_in(self.folder / "home", hearings=True)
        self.footage = self.folder / "footage"
        make_video(self.footage / "event" / "talk.mp4", colours=("red", "0x103818", "0xd0d8ff"), seconds=6.0)
        make_video(self.footage / "updates" / "update.mp4", colours=("0x202020", "white", "red"), seconds=6.0)
        self.out = self.folder / "scouted"
        self.listener = Listener()
        self.store = hearings.MemoryStore()
        for patch in (mock.patch("constructive_media.transcription.transcriber", return_value=self.listener),
                      mock.patch.object(hearings, "store", return_value=self.store),
                      mock.patch("constructive_media.conv.written.write", side_effect=script_of)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_scout(self, **more):
        said: list[str] = []
        told = scout.run([self.footage], self.out, shortest=5.0, longest=13.0, shortest_recording=1.0,
                         not_for_posting=["*/updates/*"], floor_gb=0.0, stop_below_gb=0.0, settings=self.settings,
                         say=said.append,
                         **more)
        return told, said

    def test_every_recording_is_heard_once_picked_written_and_ranked(self):
        server = TextServer()
        self.addCleanup(server.close)
        from constructive_media.shorts import editor

        writer, _ = editor.writer(model="made-up-editor", url=server.url, settings=self.settings)
        told, said = self.run_scout(editor=writer)
        self.assertEqual((told["done"], told["recordings"]), (2, 2))
        self.assertEqual(len(self.listener.heard), 2)
        self.assertTrue(all(path.suffix == ".flac" for path in self.listener.heard))   # the sound copy, not the video
        self.assertTrue(server.asked)
        lines = [json.loads(line) for line in (self.out / "candidates.jsonl").read_text().splitlines()]
        self.assertTrue(lines)
        for candidate in lines:
            conv = Path(candidate["conv"])
            self.assertTrue(conv.is_file())
            self.assertEqual(conv.parent, self.out / "candidates")
            self.assertIn(f"[source {candidate['source']}]", conv.read_text())   # the original, by its whole path
            self.assertEqual(len(candidate["stills"]), scout.STILLS)
            self.assertTrue(all((self.out / "candidates" / s).is_file() for s in candidate["stills"]))
            self.assertFalse(candidate["online_only"])
        update = [c for c in lines if "updates" in c["source"]]
        self.assertTrue(update and all(c["warnings"][0].startswith("not for posting") for c in update))
        self.assertTrue(any("money" in w for c in lines for w in c["warnings"]))   # "forty thousand dollars"
        page = (self.out / "index.html").read_text()
        self.assertIn("The bill dropped by half", page)
        self.assertIn("not for posting", page)

        # Started again: nothing is done twice.
        told, _ = self.run_scout(editor=writer)
        self.assertEqual(told["done"], 0)
        self.assertEqual(len(self.listener.heard), 2)

    def test_with_no_model_the_picks_are_counted_and_a_moved_copy_is_heard_before(self):
        told, said = self.run_scout(model=False)
        self.assertEqual(told["done"], 2)
        shutil.copy(self.footage / "event" / "talk.mp4", self.footage / "event" / "talk-copy.mp4")
        told, said = self.run_scout(model=False)
        self.assertEqual(told["done"], 1)
        self.assertEqual(len(self.listener.heard), 2)
        self.assertTrue(any(line.startswith("heard before: talk-copy.mp4") for line in said))
        picked = {json.loads(line)["picked_by"] for line in (self.out / "candidates.jsonl").read_text().splitlines()}
        self.assertEqual(picked, {"counting (no model)"})

    def test_it_stops_on_a_stop_file_and_below_its_floor(self):
        self.out.mkdir()
        (self.out / "STOP").touch()
        told, said = self.run_scout(model=False)
        self.assertEqual((told["stopped"], told["done"]), ("STOP", 0))
        (self.out / "STOP").unlink()
        with mock.patch.object(scout, "free", return_value=0):
            told = scout.run([self.footage], self.out, stop_below_gb=1.0, model=False, settings=self.settings,
                             say=said.append)
        self.assertEqual(told["stopped"], "floor")

    def test_a_recording_kept_only_in_the_cloud_is_brought_down_and_given_back(self):
        released = self.folder / "released.txt"
        tool = self.folder / "release.sh"
        tool.write_text(f"#!/bin/sh\necho \"$1\" >> {released}\n")
        tool.chmod(0o755)
        cloud = str(self.footage / "updates" / "update.mp4")
        states = iter([True] * 3 + [False] * 100)   # before the run, as it is reached, then once given back
        with mock.patch.object(hearings, "online_only", side_effect=lambda path: str(path) == cloud and next(states)):
            told, said = self.run_scout(model=False, release=[str(tool)])
        self.assertEqual(told["done"], 2)
        self.assertEqual(released.read_text().split("\n")[0], cloud)
        state = json.loads((self.out / "state.json").read_text())
        self.assertTrue(state["online_at_start"][cloud])
        self.assertFalse(state["online_at_start"][str(self.footage / "event" / "talk.mp4")])

    def test_with_evict_after_the_engine_gives_back_only_what_it_brought_down(self):
        from constructive_media import cloud

        cloud_file = str(self.footage / "updates" / "update.mp4")
        states = iter([True] * 3 + [False] * 100)
        given = []
        with mock.patch.object(hearings, "online_only",
                               side_effect=lambda path: str(path) == cloud_file and next(states)), \
                mock.patch.object(cloud, "evicting", return_value=(["stand-in-swift"], "")), \
                mock.patch.object(cloud, "evict", side_effect=lambda path, runner: (given.append(
                    (str(path), runner)) or (True, ""))):
            told, said = self.run_scout(model=False, evict_after=True)
        self.assertEqual(told["done"], 2)
        self.assertEqual(given, [(cloud_file, ["stand-in-swift"])])   # the one already here is never given back
        state = json.loads((self.out / "state.json").read_text())
        self.assertTrue(state["recordings"][cloud_file]["released"])
        self.assertNotIn("released", state["recordings"][str(self.footage / "event" / "talk.mp4")])

    def test_where_files_cannot_be_given_back_it_says_so_once_and_keeps_them(self):
        from constructive_media import cloud

        cloud_file = str(self.footage / "updates" / "update.mp4")
        with mock.patch.object(hearings, "online_only", side_effect=lambda path: str(path) == cloud_file), \
                mock.patch.object(cloud, "evicting", return_value=(None, "not on this machine")), \
                mock.patch.object(cloud, "evict") as evict:
            told, said = self.run_scout(model=False, evict_after=True)
        self.assertEqual(told["done"], 2)
        evict.assert_not_called()
        self.assertEqual([line for line in said if "brought down" in line],
                         ["recordings brought down from the cloud are kept: not on this machine"])
        with self.assertRaises(scout.ScoutingError):
            self.run_scout(model=False, evict_after=True, release=["true"])

    def test_a_glossary_is_listened_for_and_mends_words_scripts_and_titles(self):
        from constructive_media.shorts import editor
        from constructive_media.transcription import glossary

        self.listener = Mishearing()
        server = TextServer(title="Why bi-coding paid off")
        self.addCleanup(server.close)
        names = glossary.parse("bi coding => vibe coding\n")
        writer, _ = editor.writer(model="made-up-editor", url=server.url, settings=self.settings)
        with mock.patch("constructive_media.transcription.transcriber", return_value=self.listener), \
                mock.patch("constructive_media.conv.written.write", side_effect=mended_script_of) as written:
            told, _ = self.run_scout(editor=writer, glossary=names, limit=1)
        self.assertEqual(told["done"], 1)
        self.assertEqual(self.listener.prompts, ["vibe coding"])
        self.assertIs(written.call_args.kwargs["glossary"], names)
        candidate = json.loads((self.out / "candidates.jsonl").read_text().splitlines()[0])
        self.assertEqual(candidate["title"], "Why vibe coding paid off")
        self.assertIn("We tried vibe coding", candidate["text"])
        folder = self.out / "recordings" / candidate["recording"]
        words = " ".join(word["text"].strip() for word in json.loads((folder / "words.json").read_text())["words"])
        self.assertIn("tried vibe coding and", words)
        self.assertIn("We tried vibe coding", (folder / "script.conv").read_text())
        self.assertEqual((folder / "glossary.txt").read_text(), "bi coding => vibe coding\nvibe coding\n")

        # The glossary is part of how a recording is heard: without it, the same recording is heard anew.
        with mock.patch("constructive_media.transcription.transcriber", return_value=self.listener), \
                mock.patch("constructive_media.conv.written.write", side_effect=mended_script_of):
            scout.run([self.footage / "event" / "talk.mp4"], self.folder / "again", shortest=5.0, longest=13.0,
                      shortest_recording=1.0, floor_gb=0.0, stop_below_gb=0.0, model=False,
                      settings=self.settings, say=lambda line: None)
        self.assertEqual(self.listener.prompts[-1], None)

    def test_below_the_floor_what_is_here_goes_on_and_nothing_is_brought_down(self):
        cloud = str(self.footage / "updates" / "update.mp4")
        with mock.patch.object(hearings, "online_only", side_effect=lambda path: str(path) == cloud), \
                mock.patch.object(scout, "free", return_value=20 << 30):
            told = scout.run([self.footage], self.out, shortest=5.0, longest=13.0, shortest_recording=1.0,
                             floor_gb=45.0, stop_below_gb=10.0, model=False, settings=self.settings,
                             say=lambda line: None)
        self.assertEqual((told["done"], told["skipped"], told["stopped"]), (1, 1, None))

    def test_one_too_big_to_bring_down_above_the_floor_is_left_out(self):
        cloud = str(self.footage / "updates" / "update.mp4")
        with mock.patch.object(hearings, "online_only", side_effect=lambda path: str(path) == cloud), \
                mock.patch.object(scout, "free", return_value=scout.ROOM + (1 << 30)):
            told = scout.run([self.footage], self.out, shortest=5.0, longest=13.0, shortest_recording=1.0,
                             floor_gb=1.0, stop_below_gb=0.0, model=False, settings=self.settings,
                             say=lambda line: None)
        self.assertEqual((told["done"], told["skipped"]), (1, 1))
        state = json.loads((self.out / "state.json").read_text())
        self.assertIn("too big", state["recordings"][cloud]["why"])


class Index(unittest.TestCase):
    def test_a_clip_found_in_two_copies_of_a_recording_is_shown_once(self):
        a = {"conv": "a.conv", "text": "We cut our cloud bill in half last spring and nobody noticed", "score": 2.0}
        b = {"conv": "b.conv", "text": "We cut our cloud bill in half last spring, and nobody noticed.", "score": 1.0}
        c = {"conv": "c.conv", "text": "Something else altogether is said here", "score": 0.5}
        a["warnings"], b["warnings"], c["warnings"] = ["money"], ["not for posting: from footage marked so"], []
        shown = scout.unique([a, b, c])
        self.assertEqual([s["conv"] for s in shown], ["a.conv", "c.conv"])
        self.assertEqual(shown[0]["also"], ["b.conv"])
        self.assertEqual(shown[0]["warnings"], ["not for posting: from footage marked so", "money"])


class GivingBack(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.file = self.folder / "talk.mp4"
        self.file.write_bytes(b"x")

    def stand_in(self, status):
        """A program in swift's place: it notes the script and file it was given, and ends with `status`."""
        tool = self.folder / "swift"
        tool.write_text(f"#!/bin/sh\necho \"$1\" >> {self.folder / 'given.txt'}\n"
                        f"echo \"$2\" >> {self.folder / 'given.txt'}\n"
                        f"[ {status} = 0 ] || echo \"$2: not synced with a drive\" >&2\nexit {status}\n")
        tool.chmod(0o755)
        return [str(tool)]

    def test_a_file_is_given_back_by_a_small_swift_program(self):
        from constructive_media import cloud

        self.assertEqual(cloud.evict(self.file, runner=self.stand_in(0)), (True, ""))
        script, given = (self.folder / "given.txt").read_text().splitlines()
        self.assertTrue(script.endswith("evict.swift"))
        self.assertEqual(given, str(self.file))
        self.assertFalse(Path(script).exists())   # the program is not left behind
        self.assertIn("evictUbiquitousItem", cloud.EVICT)

    def test_a_file_that_could_not_be_given_back_says_why(self):
        from constructive_media import cloud

        done, why = cloud.evict(self.file, runner=self.stand_in(1))
        self.assertFalse(done)
        self.assertEqual(why, f"{self.file}: not synced with a drive")
        self.assertEqual(cloud.evict(self.folder / "gone.mp4", runner=self.stand_in(0))[0], False)

    def test_anywhere_but_a_mac_with_its_tools_nothing_is_done(self):
        import subprocess

        from constructive_media import cloud

        with mock.patch("sys.platform", "linux"):
            self.assertEqual(cloud.evicting()[0], None)
            done, why = cloud.evict(self.file)
        self.assertFalse(done)
        self.assertIn("macOS", why)
        with mock.patch("sys.platform", "darwin"), mock.patch("shutil.which", return_value="/usr/bin/tool"), \
                mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 2, "", "")):
            runner, why = cloud.evicting()
        self.assertIsNone(runner)
        self.assertIn("developer tools", why)
        with mock.patch("sys.platform", "darwin"), mock.patch("shutil.which", return_value="/usr/bin/tool"), \
                mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "/dev/tools\n", "")):
            self.assertEqual(cloud.evicting(), (["xcrun", "swift"], ""))


class Command(unittest.TestCase):
    def test_list_says_what_it_would_go_through(self):
        from constructive_media.cli import main

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "talk.mp4").write_bytes(b"x")
        out = io.StringIO()
        with mock.patch.object(scout, "inventory", return_value=[
                {"path": str(folder / "talk.mp4"), "size": 1 << 30, "online_only": True, "seconds": 600.0,
                 "sound": True}]), redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["scout", str(folder), "--out", str(folder / "o"), "--list"]), 0)
        self.assertIn("1 videos, 1 with sound and long enough: 0.2 hours, 1.0 GB of it kept only in the cloud",
                      out.getvalue())

    def test_a_glossary_and_evict_after_reach_the_run(self):
        from constructive_media.cli import main

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "names.txt").write_text("bi coding => vibe coding\n")
        told = {"done": 0, "candidates": 0, "skipped": 0, "stopped": None}
        with mock.patch.object(scout, "run", return_value=told) as run, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(main(["scout", str(folder), "--out", str(folder / "o"), "--evict-after",
                                   "--glossary", str(folder / "names.txt")]), 0)
        self.assertTrue(run.call_args.kwargs["evict_after"])
        self.assertEqual(run.call_args.kwargs["glossary"].mends, (("bi coding", "vibe coding"),))
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit):
            main(["scout", str(folder), "--out", str(folder / "o"), "--evict-after", "--release", "true"])
        self.assertIn("not allowed with", errors.getvalue())
        with redirect_stderr(errors):
            self.assertEqual(main(["scout", str(folder), "--out", str(folder / "o"), "--glossary",
                                   str(folder / "none.txt")]), 2)


if __name__ == "__main__":
    unittest.main()
