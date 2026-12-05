"""Spaces: a folder for each piece of work, made, found, written into and let go of by the engine. Every folder here is
the test's own."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from constructive_media import spaces, tidy
from constructive_media.cli import main
from constructive_media.scratch import size
from constructive_media.settings import Settings

DAY = 24 * 3600


def aged(space, days):
    """Make a space look as if it was last used `days` ago."""
    record = json.loads((space.home / spaces.RECORD).read_text())
    record["last_used"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - days * DAY))
    (space.home / spaces.RECORD).write_text(json.dumps(record))
    return spaces._read(space.home)


class Spaces(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.here = Path(held.name).resolve()
        self.work = self.here / "home" / "work"
        self.env = {"CONSTRUCTIVE_MEDIA_HOME": str(self.here / "home"), "CONSTRUCTIVE_MEDIA_WORK_DIR": str(self.work),
                    "CONSTRUCTIVE_MEDIA_AGENT": "an-agent", "CLAUDE_SESSION_ID": "session-1"}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("CONSTRUCTIVE_MEDIA_SPACE", None)
        self.addCleanup(os.chdir, os.getcwd())

    def run_media(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(list(argv))
        return status, out.getvalue(), err.getvalue()


class MakeTest(Spaces):
    def test_a_space_is_a_dated_folder_with_a_record_and_its_path_alone_is_printed(self):
        status, out, _ = self.run_media("space", "Harbour shorts", "--note", "three shorts from the talk")
        self.assertEqual(status, 0)
        where = Path(out.strip())
        self.assertEqual(out.count("\n"), 1)
        self.assertEqual(where, self.work / "spaces" / f"{date.today().isoformat()}_harbour-shorts")
        self.assertTrue(where.is_dir())
        record = json.loads((where / "space.json").read_text())
        self.assertEqual(record["name"], "harbour-shorts")
        self.assertEqual(record["note"], "three shorts from the talk")
        self.assertFalse(record["kept"])
        self.assertIsNone(record["adopted"])
        self.assertEqual(record["made_by"]["agent"], "an-agent")
        self.assertEqual(record["made_by"]["session"], "session-1")
        self.assertIn("media space 'Harbour shorts'", record["made_by"]["command"])
        for key in ("created", "last_used", "sources", "remake", "made"):
            self.assertIn(key, record)

    def test_the_newest_of_a_name_is_reused(self):
        older = self.work / "spaces" / "2020-01-02_takes"
        older.mkdir(parents=True)
        newer = self.work / "spaces" / "2021-03-04_takes"
        newer.mkdir()
        self.assertEqual(spaces.make("takes").home, newer)
        again = spaces.make("takes", note="later")
        self.assertEqual(again.home, newer)
        self.assertEqual(again.record["note"], "later")

    def test_keep_and_unkeep(self):
        _, out, _ = self.run_media("space", "takes", "--keep")
        record = Path(out.strip()) / "space.json"
        self.assertTrue(json.loads(record.read_text())["kept"])
        self.run_media("space", "takes", "--unkeep")
        self.assertFalse(json.loads(record.read_text())["kept"])
        self.assertEqual(self.run_media("space")[0], 2)

    def test_a_folder_adopted_stays_where_it_is(self):
        folder = self.here / "elsewhere" / "run-7"
        folder.mkdir(parents=True)
        (folder / "cut.mp4").write_bytes(b"x" * 100)
        _, out, _ = self.run_media("space", "--adopt", str(folder), "night-run")
        self.assertEqual(Path(out.strip()), folder)
        self.assertTrue((folder / "cut.mp4").is_file())
        self.assertFalse((folder / "space.json").exists(), "nothing is written into an adopted folder")
        space = spaces.find("night-run")
        self.assertEqual(space.record["adopted"], str(folder))
        self.assertEqual(spaces.kept_why(space), "adopted where it is")
        self.assertEqual(spaces.adopt(folder).home, space.home, "adopting it again finds the same space")
        self.assertEqual(spaces.make("night-run").where, folder)

    def test_spaces_are_listed_the_most_lately_used_first(self):
        first = aged(spaces.make("first", note="the older one"), 3)
        spaces.make("second")
        (first.where / "verdicts.jsonl").write_text("{}\n")
        _, out, _ = self.run_media("spaces", "--json")
        listed = json.loads(out)
        self.assertEqual([one["name"] for one in listed], ["second", "first"])
        self.assertEqual(listed[1]["kept_why"], "holds review verdicts (verdicts.jsonl)")
        _, out, _ = self.run_media("spaces")
        self.assertLess(out.index("second"), out.index("first"))
        self.assertIn("note: the older one", out)
        self.assertIn("an-agent", out)


class OutTest(Spaces):
    def test_with_no_space_a_default_is_what_it_always_was(self):
        self.assertEqual(spaces.out("audition/ada"), Path("audition/ada"))
        self.assertEqual(spaces.out(self.work / "renders" / "cut.mp4"), self.work / "renders" / "cut.mp4")

    def test_in_a_space_a_default_goes_in_it(self):
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SPACE": "harbour"}):
            where = spaces.find("harbour") or spaces.make("harbour")
            self.assertEqual(spaces.out("audition/ada"), where.where / "audition" / "ada")
            self.assertEqual(spaces.out(self.work / "renders" / "cut.mp4"), where.where / "renders" / "cut.mp4")
            self.assertEqual(spaces.out(self.here / "home" / "evals" / "x"), where.where / "evals" / "x")
            self.assertEqual(spaces.out(Path(".")), where.where)
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SPACE": str(where.where)}):
            self.assertEqual(spaces.out("a.mp3"), where.where / "a.mp3")
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SPACE": str(self.here)}), \
                self.assertRaisesRegex(spaces.SpaceError, "is not a space"):
            spaces.out("a.mp3")

    def test_a_render_with_no_out_goes_in_the_space(self):
        from constructive_media.edit import render

        made = mock.MagicMock(clips=1, duration_s=1.0, width=2, height=2, rate=25, encoder=None, gains=[], mixed=0,
                              sizes=[], looked=0, uniform=True, adrift_s=0.0, path="rough.mp4")
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SPACE": "cuts"}), \
                mock.patch.object(render, "render", return_value=made) as rendered:
            self.run_media("render", "rough")
        self.assertEqual(rendered.call_args[0][1], spaces.find("cuts").where / "renders" / "rough.mp4")


class SettleTest(Spaces):
    def test_what_the_engine_wrote_is_noted_and_a_script_it_did_not_keeps_the_space(self):
        source = self.here / "talk.mp4"
        source.write_bytes(b"x")
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_SPACE": "harbour"}):
            began = time.time()
            written = spaces.out("cut.mp4")
            written.write_bytes(b"x" * 10)
            script = spaces.out("cut.conv")
            script.write_text("ADA: hello\n")
            settled = spaces.settle(["shorts", str(source), "cut.mp4"], began)
        space = spaces.find("harbour")
        self.assertEqual([one.home for one in settled], [space.home])
        self.assertEqual(sorted(space.record["made"]), ["cut.conv", "cut.mp4"])
        self.assertIn(str(source), space.record["sources"])
        self.assertEqual(space.record["remake"], [f"media shorts {source} cut.mp4"])
        self.assertIsNone(spaces.kept_why(space), "all of it is the engine's: cache")
        later = time.time() + 5
        os.utime(script, (later, later))
        self.assertEqual(spaces.kept_why(space), "holds cut.conv, written or changed by hand")

    def test_a_script_that_was_not_handed_out_is_a_person_s(self):
        space = spaces.make("drafts")
        os.chdir(space.where)
        began = time.time()
        (space.where / "mine.conv").write_text("ADA: by hand\n")
        (space.where / "made.wav").write_bytes(b"x")
        spaces.settle(["say", "mine.conv", "made.wav"], began)
        space = spaces.find("drafts")
        self.assertEqual(list(space.record["made"]), ["made.wav"], "a command run in a space writes into it")
        self.assertEqual(spaces.kept_why(space), "holds mine.conv, written or changed by hand")

    def test_a_record_that_cannot_be_read_keeps_its_space(self):
        space = spaces.make("broken")
        (space.home / "space.json").write_text("{not json")
        self.assertEqual(spaces.kept_why(spaces._read(space.home)), "its space.json cannot be read")


class TidyTest(Spaces):
    def setUp(self):
        super().setUp()
        self.settings = Settings.from_env({**self.env, "CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB": str(2500 / (1 << 30))})

    def filled(self, name, days, size=1000):
        space = spaces.make(name)
        (space.where / "part.mp4").write_bytes(b"x" * size)
        return aged(space, days)

    def test_the_least_lately_used_go_first_never_one_kept_used_lately_or_adopted(self):
        oldest = self.filled("oldest", 9)
        kept = self.filled("kept", 8)
        spaces.make("kept", keep=True)
        kept = aged(spaces.find("kept"), 8)
        verdicts = self.filled("reviewed", 7)
        (verdicts.where / "verdicts.jsonl").write_text("{}\n")
        older = self.filled("older", 5)
        self.filled("today", 0)
        outside = self.here / "outside"
        outside.mkdir()
        (outside / "big.mp4").write_bytes(b"x" * 100000)
        aged(spaces.adopt(outside, "outside"), 30)
        found = spaces.survey(self.settings)
        mine = [space for space in spaces.every(self.settings) if not space.adopted]
        self.assertEqual(found.bytes, sum(size(space.where) for space in mine),
                         "an adopted folder is not counted against the cap")
        self.assertEqual([space.name for space in found.going], ["oldest", "older"])
        going = size(oldest.home) + size(older.home)
        told = tidy.tidy(self.settings, cursor=object())
        self.assertEqual(told["spaces"]["going"], 2)
        self.assertEqual(told["freed"], going)
        self.assertTrue(oldest.home.exists())
        told = tidy.tidy(self.settings, yes=True, cursor=object())
        self.assertEqual(told["freed"], going)
        self.assertFalse(oldest.home.exists() or older.home.exists())
        self.assertTrue(kept.home.exists() and verdicts.home.exists())
        self.assertTrue((outside / "big.mp4").exists())
        self.assertIsNotNone(spaces.find("outside"))

    def test_tidy_shows_the_spaces(self):
        self.filled("oldest", 9, size=3000)
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB": str(2500 / (1 << 30))}):
            _, out, _ = self.run_media("tidy")
        self.assertIn("spaces", out)
        self.assertRegex(out, r"oldest\s+would go")
        shutil.rmtree(self.work / "spaces")


if __name__ == "__main__":
    unittest.main()
