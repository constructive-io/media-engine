"""Temporary folders made in one place and named for their process, swept when it has gone; work caches kept to
their caps; and `media tidy`, which shows both and gives the space back. Every folder here is the test's own."""

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import scratch, tidy
from constructive_media.cli import main
from constructive_media.settings import Settings, SettingsError

from .support import DatabaseTest, settings_in

PYTHON = Path(__file__).resolve().parent.parent / "python"
HOUR = 3600
DAY = 24 * HOUR


def gone_pid():
    """The number of a process that has ended."""
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    return done.pid


def aged(path, seconds=HOUR):
    """Make `path` look as if it was last changed and used `seconds` ago."""
    when = time.time() - seconds
    os.utime(path, (when, when))
    return path


def filled(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


class Folders(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.here = Path(held.name).resolve()
        self.root = self.here / "scratch"
        self.temp = self.here / "tmp"
        self.temp.mkdir()
        self.settings = settings_in(self.here / "home", scratch_dir=self.root)
        patch = mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SCRATCH_DIR": str(self.root),
                                             "CONSTRUCTIVE_MEDIA_WORK_DIR": str(self.here / "home" / "work")})
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(tempfile, "tempdir", str(self.temp))
        patch.start()
        self.addCleanup(patch.stop)

    def left(self):
        return sorted(path.name for path in self.root.iterdir() if path.name != scratch.STAMP)


class ScratchTest(Folders):
    def test_a_folder_is_named_for_its_process_and_removed_however_it_is_left(self):
        with scratch.folder("Shorts edit!") as made:
            self.assertEqual(made.parent, self.root)
            self.assertRegex(made.name, rf"^{os.getpid()}-shorts-edit-[A-Za-z0-9_]+$")
            (made / "part.wav").write_bytes(b"x")
        self.assertFalse(made.exists())
        with self.assertRaises(KeyboardInterrupt), scratch.folder("scene") as made:
            raise KeyboardInterrupt
        self.assertFalse(made.exists())
        with scratch.file("said", ".wav") as path:
            self.assertEqual(path.name, "said.wav")
            self.assertEqual(path.parent.parent, self.root)
            self.assertFalse(path.exists())
            path.write_bytes(b"x")
        self.assertFalse(path.parent.exists())
        self.assertEqual(self.left(), [])

    def test_the_scratch_folder_is_this_user_s_alone(self):
        self.root.mkdir(mode=0o777)
        os.chmod(self.root, 0o777)
        with scratch.folder("scene"):
            pass
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o755)
        linked = self.here / "linked"
        linked.symlink_to(self.root)
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SCRATCH_DIR": str(linked)}), \
                self.assertRaisesRegex(scratch.ScratchError, "is a link"):
            scratch.make("scene")
        loose = self.here / "a-file"
        loose.write_text("x")
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SCRATCH_DIR": str(loose)}), \
                self.assertRaisesRegex(scratch.ScratchError, "is not a folder"):
            scratch.make("scene")

    def test_another_setting_that_is_wrong_is_not_the_scratch_folder_s_to_say(self):
        with mock.patch.dict(os.environ, {"PGPORT": "not-a-number"}), scratch.folder("evict") as made:
            self.assertEqual(made.parent, self.root)

    def test_keep_works_in_the_folder_given_and_leaves_it(self):
        kept = self.here / "kept"
        with scratch.folder("stage", kept) as made:
            (made / "frame.jpg").write_bytes(b"x")
        self.assertEqual(made, kept)
        self.assertTrue((kept / "frame.jpg").is_file())
        self.assertFalse(self.root.exists())

    def test_a_folder_made_and_let_go(self):
        made = scratch.make("reel")
        self.assertTrue(made.is_dir())
        scratch.release(made)
        self.assertFalse(made.exists())

    def test_what_is_never_let_go_is_removed_at_the_end_and_only_this_process_s(self):
        made = scratch.make("hdr")
        theirs = scratch.make("parent")
        with scratch._lock:
            scratch._held[theirs] = gone_pid()      # as a parent's folder looks to a forked child
        scratch._at_exit()
        self.assertFalse(made.exists())
        self.assertTrue(theirs.exists())

    def test_folders_kept_to_look_into(self):
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SCRATCH_KEEP": "on"}):
            with scratch.folder("scene") as made:
                pass
        self.assertTrue((made / scratch.KEPT).is_file())
        gone = self.root / f"{gone_pid()}-scene-abc"
        gone.mkdir()
        (gone / scratch.KEPT).touch()
        aged(gone)
        self.assertEqual(scratch.sweep(), 0)
        self.assertTrue(gone.exists())
        self.assertEqual(scratch.sweep(kept_too=True), 0)
        self.assertFalse(gone.exists())
        self.assertTrue(made.exists(), "this process is still going")


class SweepTest(Folders):
    def test_only_folders_of_ended_processes_that_have_been_still_a_while_go(self):
        gone = gone_pid()
        ended = filled(self.root / f"{gone}-scene-a1" / "said.wav", 3000).parent
        aged(ended)
        lately = filled(self.root / f"{gone}-scene-b2" / "said.wav", 10).parent
        mine = self.root / f"{os.getpid()}-scene-c3"
        mine.mkdir()
        aged(mine)
        stranger = aged(filled(self.root / "notes-of-someone-else" / "a.txt", 10).parent)
        loose = aged(filled(self.root / f"{gone}-scene-d4.txt", 10))
        film = aged(filled(self.temp / f"stage-{gone}-e5" / "frame.jpg", 1000).parent)
        outside = aged(filled(self.temp / f"{gone}-scene-f6" / "said.wav", 10).parent)
        found = {one.path.name: one.state for one in scratch.survey()}
        self.assertEqual(found, {ended.name: "ended", lately.name: "young", mine.name: "running",
                                 film.name: "ended"})
        self.assertEqual(scratch.sweep(), 4000)
        self.assertEqual(self.left(), sorted([lately.name, mine.name, stranger.name, loose.name]))
        self.assertFalse(film.exists())
        self.assertTrue(outside.exists(), "nothing outside the scratch folder is touched but a film's")

    def test_now_and_then_sweeps_once_an_hour(self):
        gone = gone_pid()
        first = aged(filled(self.root / f"{gone}-reel-a1" / "x", 100).parent)
        self.assertEqual(scratch.now_and_then(), 100)
        self.assertFalse(first.exists())
        second = aged(filled(self.root / f"{gone}-reel-b2" / "x", 100).parent)
        self.assertEqual(scratch.now_and_then(), 0)
        self.assertTrue(second.exists())
        aged(self.root / scratch.STAMP, 2 * HOUR)
        self.assertEqual(scratch.now_and_then(), 100)
        self.assertFalse(second.exists())

    def test_a_command_sweeps_on_its_way_in(self):
        ended = aged(filled(self.root / f"{gone_pid()}-shorts-edit-a1" / "x", 2 << 20).parent)
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["adapters"]), 0)
        self.assertFalse(ended.exists())
        self.assertIn("gave back 2.0 MB that killed runs left in", said.getvalue())

    def test_a_kill_stops_a_command_as_ctrl_c_does_and_its_folders_go(self):
        program = (
            "import os, signal, sys, time\n"
            "from constructive_media import scratch\n"
            "print(scratch.stop_on_signals(), flush=True)\n"
            "held = scratch.make('reel')\n"
            "with scratch.folder('scene') as made:\n"
            "    print(held, flush=True); print(made, flush=True)\n"
            "    time.sleep(60)\n"
        )
        for number in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number.name):
                running = subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE, text=True,
                                           env={**os.environ, "PYTHONPATH": str(PYTHON)})
                taken = running.stdout.readline()
                held, made = Path(running.stdout.readline().strip()), Path(running.stdout.readline().strip())
                self.assertTrue(held.is_dir() and made.is_dir())
                running.send_signal(number)
                self.assertEqual(running.wait(30), 128 + number)
                running.stdout.close()
                self.assertIn(str(int(number)), taken)
                self.assertFalse(held.exists())
                self.assertFalse(made.exists())

    def test_a_signal_somebody_else_has_is_left_to_them(self):
        program = (
            "import signal\n"
            "from constructive_media import scratch\n"
            "signal.signal(signal.SIGHUP, signal.SIG_IGN)\n"
            "signal.signal(signal.SIGTERM, lambda *a: None)\n"
            "print(scratch.stop_on_signals(), scratch.stop_on_signals())\n"
            "print(signal.getsignal(signal.SIGHUP) is signal.SIG_IGN)\n"
        )
        done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=30,
                              env={**os.environ, "PYTHONPATH": str(PYTHON)})
        self.assertEqual(done.stdout.split("\n")[:2], ["[] []", "True"], done.stderr)


class SettingsTest(unittest.TestCase):
    def test_caps_and_the_scratch_folder_are_read_from_the_environment(self):
        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_WORK_CAP_GB": "5",
                                      "CONSTRUCTIVE_MEDIA_WORK_CAP_PROXIES_GB": "off",
                                      "CONSTRUCTIVE_MEDIA_WORK_CAP_FRAMES_GB": "0.5",
                                      "CONSTRUCTIVE_MEDIA_SCRATCH_DIR": "/somewhere/scratch",
                                      "CONSTRUCTIVE_MEDIA_SCRATCH_KEEP": "on"})
        self.assertEqual(settings.cap("sound"), 5 << 30)
        self.assertIsNone(settings.cap("proxies"))
        self.assertEqual(settings.cap("frames"), 1 << 29)
        self.assertEqual(settings.scratch, Path("/somewhere/scratch"))
        self.assertTrue(settings.scratch_keep)
        plain = Settings.from_env({})
        self.assertEqual(plain.cap("proxies"), 20 << 30)
        self.assertEqual(plain.scratch.parent, Path(tempfile.gettempdir()))
        self.assertRegex(plain.scratch.name, r"^constructive-media(-\d+)?$")
        self.assertFalse(plain.scratch_keep)
        with tempfile.TemporaryDirectory() as shared:
            os.chmod(shared, 0o1777)        # as /tmp is: every user's, with its sticky bit
            with mock.patch.object(tempfile, "tempdir", shared):
                self.assertEqual(Settings.from_env({}).scratch.name, f"constructive-media-{os.getuid()}")
        with self.assertRaisesRegex(SettingsError, "WORK_CAP_GB is a size in GB"):
            Settings.from_env({"CONSTRUCTIVE_MEDIA_WORK_CAP_GB": "lots"})
        with self.assertRaisesRegex(SettingsError, "WORK_CAP_GB is a size in GB"):
            Settings.from_env({"CONSTRUCTIVE_MEDIA_WORK_CAP_GB": "inf"})
        blank = Settings.from_env({"CONSTRUCTIVE_MEDIA_WORK_CAP_GB": "3", "CONSTRUCTIVE_MEDIA_WORK_CAP_PROXIES_GB": " "})
        self.assertEqual(blank.cap("proxies"), 3 << 30, "a blank cap of one is the cap of all")
        with self.assertRaisesRegex(SettingsError, "no spaces"):
            Settings.from_env({"CONSTRUCTIVE_MEDIA_SCRATCH_DIR": "/a folder/scratch"})


class Cursor:
    """A stand-in for the database: what it was asked, and a failure when told to."""

    def __init__(self, fails=False, rows=()):
        self.asked, self.fails, self.rows = [], fails, list(rows)

    def execute(self, sql, params=()):
        if self.fails:
            raise RuntimeError("no such table")
        self.asked.append((sql, params))

    def fetchall(self):
        return self.rows


class CachesTest(Folders):
    def setUp(self):
        super().setUp()
        self.work = self.here / "home" / "work"
        # Three proxies, a kilobyte each, used two, four and three days ago; a cap of two of them.
        self.proxies = [aged(filled(self.work / "proxies" / f"{name}.mp4", 1024), days * DAY)
                        for name, days in (("new", 2), ("old", 4), ("middle", 3))]
        self.sound = aged(filled(self.work / "sound" / "ab" / "abcdef.flac", 4096), 5 * DAY)
        self.settings = settings_in(self.here / "home", scratch_dir=self.root,
                                    work_caps={"proxies": 2048 / (1 << 30)}, work_cap_gb=0.0)

    def test_the_least_lately_used_go_first_and_their_rows_are_cleared_before(self):
        cursor = Cursor()
        trimmed = tidy.trim("proxies", self.settings, cursor=cursor)
        self.assertEqual([path.name for path in trimmed.going], ["old.mp4"])
        self.assertEqual(trimmed.going_bytes, 1024)
        self.assertEqual(sorted(path.name for path in (self.work / "proxies").iterdir()), ["middle.mp4", "new.mp4"])
        (sql, (names, tails)), = cursor.asked
        self.assertIn("UPDATE media.assets SET proxy_path = NULL", sql)
        self.assertIn(str(self.work / "proxies" / "old.mp4"), names)
        self.assertEqual(tails, ["/proxies/old.mp4"], "a row written with another spelling of the work folder too")

    def test_nothing_used_in_the_last_day_goes(self):
        os.utime(self.proxies[1], (time.time() - HOUR, time.time() - 4 * DAY))     # read an hour ago
        trimmed = tidy.trim("proxies", self.settings, cursor=Cursor())
        self.assertEqual([path.name for path in trimmed.going], ["middle.mp4"])

    def entry(self, kind, name, days, files=("1.jpg", "2.jpg")):
        folder = self.work / kind / name
        for file in files:
            aged(filled(folder / file, 1024), days * DAY)
        return aged(folder, days * DAY)

    def test_a_frame_detection_still_needs_never_goes_nor_its_folder(self):
        needed = self.entry("frames", "abcd1234", 4)
        free = self.entry("frames", "ef567890", 3)
        settings = settings_in(self.here / "home", work_cap_gb=0.0)
        # Its row was written while the work folder was named another way.
        cursor = Cursor(rows=[("elsewhere/work/frames/abcd1234/1.jpg",)])
        trimmed = tidy.trim("frames", settings, cursor=cursor)
        self.assertEqual(trimmed.going, [free], "an entry goes whole")
        self.assertFalse(free.exists())
        self.assertTrue((needed / "2.jpg").exists())
        self.assertIn("shot_size IS NULL", cursor.asked[0][0])
        (sql, (names, tails)) = cursor.asked[1]
        self.assertEqual(sorted(tails), ["/frames/ef567890/1.jpg", "/frames/ef567890/2.jpg"])

    def test_an_entry_used_after_it_was_chosen_stays_and_its_rows_are_left(self):
        settings = settings_in(self.here / "home", work_cap_gb=0.0)
        cache = tidy.measure("proxies", settings)
        self.assertEqual(len(cache.going), 3)
        os.utime(self.proxies[1], None)      # used now, after it was chosen
        cursor = Cursor()
        trimmed = tidy.trim("proxies", settings, cursor=cursor, cache=cache)
        self.assertEqual(sorted(path.name for path in trimmed.going), ["middle.mp4", "new.mp4"])
        self.assertTrue(self.proxies[1].exists())
        (_, (names, tails)), = cursor.asked
        self.assertNotIn("/proxies/old.mp4", tails, "its row still names it")

    def test_a_link_is_an_entry_whose_target_no_row_is_cleared_for(self):
        settings = settings_in(self.here / "home", work_cap_gb=0.0)
        link = self.work / "proxies" / "alias.mp4"
        link.symlink_to(self.proxies[0])
        os.utime(link, (time.time() - 5 * DAY, time.time() - 5 * DAY), follow_symlinks=False)
        cursor = Cursor()
        trimmed = tidy.trim("proxies", settings, cursor=cursor)
        self.assertIn(link, trimmed.going)
        (_, (names, tails)), = cursor.asked
        self.assertNotIn("/proxies/alias.mp4", tails)
        self.assertEqual(sorted(tails), ["/proxies/middle.mp4", "/proxies/new.mp4", "/proxies/old.mp4"])

    def test_what_is_marked_kept_never_goes(self):
        settings = settings_in(self.here / "home", work_cap_gb=0.0)
        (self.work / "proxies" / ".old.mp4.kept").touch()
        trimmed = tidy.trim("proxies", settings, cursor=Cursor())
        self.assertEqual(sorted(path.name for path in trimmed.going), ["middle.mp4", "new.mp4"])
        inside = self.entry("frames", "abcd1234", 4)
        (inside / ".kept").touch()
        aged(inside, 4 * DAY)
        self.assertEqual(tidy.trim("frames", settings, cursor=Cursor(rows=[])).going, [])
        self.entry("frames", "ef567890", 3)
        (self.work / "frames" / ".kept").touch()
        cache = tidy.measure("frames", settings)
        self.assertEqual(cache.going, [])
        self.assertIn(".kept", cache.held)

    def test_what_was_made_by_this_run_never_goes(self):
        trimmed = tidy.trim("proxies", self.settings, cursor=Cursor(), since=time.time() - 3.5 * DAY)
        self.assertEqual([path.name for path in trimmed.going], ["old.mp4"])
        trimmed = tidy.trim("proxies", settings_in(self.here / "home", work_cap_gb=0.0), cursor=Cursor(),
                            since=time.time() - 3.5 * DAY)
        self.assertEqual(trimmed.going, [], "the two used since are kept, though over the cap")

    def test_rows_that_cannot_be_cleared_keep_their_files(self):
        trimmed = tidy.trim("proxies", self.settings, cursor=Cursor(fails=True))
        self.assertEqual(trimmed.going, [])
        self.assertIn("could not be cleared", trimmed.held)
        self.assertTrue(all(path.exists() for path in self.proxies))

    def test_tidy_shows_and_with_yes_gives_back(self):
        gone = aged(filled(self.root / f"{gone_pid()}-scene-a1" / "said.wav", 500).parent)
        told = tidy.tidy(self.settings, cursor=Cursor())
        self.assertTrue(told["dry_run"])
        self.assertEqual(told["freed"], 1524)
        self.assertTrue(gone.exists() and all(path.exists() for path in self.proxies))
        caches = {cache["kind"]: cache for cache in told["work"]["caches"]}
        self.assertEqual(caches["proxies"]["going"], 1)
        self.assertFalse(caches["sound"]["trimmed"], "a sound copy is never trimmed, whatever the cap")
        self.assertEqual(caches["sound"]["going"], 0)
        told = tidy.tidy(self.settings, yes=True, cursor=Cursor())
        self.assertEqual(told["freed"], 1524)
        self.assertFalse(gone.exists())
        self.assertFalse(self.proxies[1].exists())
        self.assertTrue(self.sound.exists())

    def test_with_no_database_nothing_it_names_goes(self):
        with mock.patch.object(tidy, "_cursor", return_value=(None, "the database could not be reached")):
            told = tidy.tidy(self.settings, yes=True)
        self.assertEqual(told["freed"], 0)
        self.assertTrue(all(path.exists() for path in self.proxies))
        caches = {cache["kind"]: cache for cache in told["work"]["caches"]}
        self.assertEqual(caches["proxies"]["held"], "the database could not be reached")

    def test_a_kept_folder_of_an_ended_command_is_counted_before_it_goes(self):
        kept = aged(filled(self.root / f"{gone_pid()}-scene-a1" / "said.wav", 500).parent)
        (kept / scratch.KEPT).touch()
        aged(kept)
        told = tidy.tidy(self.settings, cursor=Cursor())
        self.assertEqual(told["freed"], 500 + 1024)
        self.assertTrue(kept.exists())

    def test_the_command(self):
        ended = aged(filled(self.root / f"{gone_pid()}-scene-a1" / "said.wav", 500).parent)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_WORK_CAP_PROXIES_GB": str(2048 / (1 << 30))}), \
                mock.patch.object(tidy, "_cursor", return_value=(Cursor(), None)), contextlib.redirect_stdout(out):
            self.assertEqual(main(["tidy"]), 0)
            self.assertTrue(ended.exists(), "a look sweeps nothing on its way in")
            printed = out.getvalue()
            self.assertIn("500 B  1 left by commands that have ended: scene", printed)
            self.assertIn("proxies", printed)
            self.assertIn("would go: 1 entry, 1.0 KB", printed)
            self.assertIn("kept: a recording's sound copy", printed)
            self.assertIn("can be given back: media tidy --yes", printed)
            out.seek(0), out.truncate()
            self.assertEqual(main(["tidy", "--yes", "--json"]), 0)
        told = json.loads(out.getvalue())
        self.assertFalse(told["dry_run"])
        self.assertEqual(told["freed"], 1524)


class DatabaseCachesTest(DatabaseTest):
    def test_a_proxy_trimmed_is_one_no_asset_names(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        home = Path(held.name)
        proxy = aged(filled(home / "work" / "proxies" / "abc.mp4", 1024), 2 * DAY)
        other = aged(filled(home / "work" / "proxies" / "def.mp4", 1024), 3 * DAY)
        for name, named in (("abc", str(proxy)), ("def", "elsewhere/work/proxies/def.mp4")):   # another spelling
            self.query(
                """INSERT INTO media.assets (medium, path, content_hash, has_audio, proxy_path)
                   VALUES ('video', %s, %s, true, %s) RETURNING id""",
                (str(home / f"{name}.mov"), f"tidy-test-{name}", named),
            )
        trimmed = tidy.trim("proxies", settings_in(home, work_cap_gb=0.0))
        self.assertEqual(sorted(trimmed.going), [proxy, other])
        self.assertFalse(proxy.exists() or other.exists())
        found = self.query("SELECT proxy_path FROM media.assets WHERE content_hash LIKE 'tidy-test-%'")
        self.assertEqual([row[0] for row in found], [None, None])

if __name__ == "__main__":
    unittest.main()
