"""What a finished render kept is taken away, and only that."""

import json
import tempfile
import unittest
from pathlib import Path

from constructive_media.audio import purge

from .test_cli import run


def render(folder: Path, name: str = "scene", *, output: bool = True, stems: bool = True, waiting: int = 0,
           ending: str = ".flac") -> Path:
    """What `media say` leaves: the file, its manifest, every line, and each track on its own."""
    folder.mkdir(parents=True, exist_ok=True)
    if output:
        (folder / f"{name}{ending}").write_bytes(b"the scene, were it sound")
    (folder / f"{name}.lines").mkdir()
    for number in (1, 2):
        (folder / f"{name}.lines" / f"line_{number:03d}.wav").write_bytes(b"a line " * 100)
    if stems:
        (folder / f"{name}.stems").mkdir()
        (folder / f"{name}.stems" / "dialogue.wav").write_bytes(b"a track " * 100)
    manifest = folder / f"{name}.manifest.json"
    # The paths are of the machine it was rendered on, which may not be this one.
    manifest.write_text(json.dumps({"label": name, "output": f"/somewhere/else/{name}{ending}", "needs_review": waiting,
                                    "lines": [{"line": 1}, {"line": 2}]}), encoding="utf-8")
    return manifest


class PurgeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def test_a_finished_render_loses_its_lines_and_stems_and_nothing_else(self):
        render(self.folder / "out")
        (found,) = purge.find([self.folder])
        self.assertEqual((found.state, [one.name for one in found.kept], found.size), (purge.DONE, ["scene.lines", "scene.stems"], 2200))
        self.assertEqual(purge.clear([found]), [found])
        self.assertEqual(sorted(one.name for one in (self.folder / "out").iterdir()), ["scene.flac", "scene.manifest.json"])
        (after,) = purge.find([self.folder])
        self.assertEqual((after.state, after.kept), (purge.NOTHING, ()))
        self.assertEqual(purge.clear([after]), [])

    def test_a_render_is_found_by_its_file_its_manifest_or_its_folder(self):
        manifest = render(self.folder / "out")
        for given in (self.folder / "out" / "scene.flac", manifest, self.folder):
            self.assertEqual([one.manifest for one in purge.find([given])], [manifest])
        self.assertEqual(len(purge.find([self.folder, manifest])), 1)
        self.assertEqual(purge.find([self.folder / "out" / "other.flac"]), [])

    def test_what_is_not_a_renders_manifest_is_passed_over(self):
        out = self.folder / "out"
        out.mkdir()
        (out / "deck.manifest.json").write_text('{"slides": []}', encoding="utf-8")
        (out / "deck.lines").mkdir()
        (out / "torn.manifest.json").write_text("{", encoding="utf-8")
        self.assertEqual(purge.find([self.folder]), [])
        self.assertTrue((out / "deck.lines").is_dir())

    def test_a_render_whose_output_is_gone_is_left_alone(self):
        render(self.folder / "out", output=False)
        (found,) = purge.find([self.folder])
        self.assertEqual(found.state, purge.NO_OUTPUT)
        self.assertEqual(purge.clear([found], unreviewed=True), [])
        self.assertTrue((self.folder / "out" / "scene.lines" / "line_001.wav").is_file())

    def test_a_render_with_a_line_to_listen_to_is_left_unless_told(self):
        render(self.folder / "out", waiting=1)
        (found,) = purge.find([self.folder])
        self.assertEqual((found.state, found.needs_review), (purge.NEEDS_REVIEW, 1))
        self.assertEqual(purge.clear([found]), [])
        self.assertTrue((self.folder / "out" / "scene.lines").is_dir())
        self.assertEqual(purge.clear([found], unreviewed=True), [found])
        self.assertFalse((self.folder / "out" / "scene.lines").exists())

    def test_a_link_is_never_followed(self):
        render(self.folder / "out", stems=False)
        elsewhere = self.folder / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "kept.wav").write_bytes(b"not a render's")
        (self.folder / "out" / "scene.stems").symlink_to(elsewhere, target_is_directory=True)
        (found,) = purge.find([self.folder])
        self.assertEqual([one.name for one in found.kept], ["scene.lines"])
        purge.clear([found])
        self.assertTrue((elsewhere / "kept.wav").is_file())

    def test_the_command_shows_first_and_takes_away_with_yes(self):
        render(self.folder / "one")
        render(self.folder / "two", waiting=2, stems=False)
        render(self.folder / "three", output=False, stems=False)
        code, out, _ = run("purge", str(self.folder))
        self.assertEqual(code, 0)
        self.assertIn("scene.flac: scene.lines, scene.stems (2.2 KB)", out)
        self.assertIn("left alone, 2 of its lines still want listening to", out)
        self.assertIn("left alone, the rendered file is gone", out)
        self.assertIn("1 render kept 2.2 KB; --yes takes it away", out)
        self.assertTrue((self.folder / "one" / "scene.lines").is_dir())
        self.assertIn("took away what 1 render kept: 2.2 KB", run("purge", str(self.folder), "--yes")[1])
        self.assertFalse((self.folder / "one" / "scene.lines").exists())
        self.assertTrue((self.folder / "two" / "scene.lines").is_dir())
        self.assertIn("took away what 1 render kept", run("purge", str(self.folder), "--yes", "--unreviewed")[1])
        self.assertTrue((self.folder / "three" / "scene.lines").is_dir())
        self.assertIn("nothing to take away", run("purge", str(self.folder / "one"), "--yes")[1])

    def test_the_command_says_when_there_is_nothing_there(self):
        self.assertEqual(run("purge", str(self.folder / "nowhere"))[0], 2)
        self.assertIn("no render is here", run("purge", str(self.folder))[1])
