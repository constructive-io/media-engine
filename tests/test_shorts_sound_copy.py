"""A microphone kept only in the cloud is heard from the sound copy kept when it was heard, never brought down.

The made-up take: one camera here, and a worn microphone (LAV1) whose file is listed on this disk but kept only in
the cloud. Its sound copy was left in the work folder the time it was heard.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from constructive_media.transcription import hearings

from .support import HAVE_FFMPEG, make_tone, settings_in


def member(label="LAV1", medium="audio", role="lav", seconds=0.5, offset=-1.0, has_audio=True):
    return SimpleNamespace(asset_id=f"asset-{label}", label=label, role=role, medium=medium, source=f"/field/{label.lower()}.wav",
                           duration_s=seconds, is_primary=False, offset_s=offset, has_audio=has_audio)


@unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg")
class StandingIn(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = settings_in(self.folder, hearings=True)
        self.store = hearings.MemoryStore()
        self.recording = make_tone(self.folder / "field" / "lav1.wav", seconds=2.0)
        # Heard once: seen as its content, and its sound copy kept by it.
        self.content = hearings.fingerprint(self.recording, store=self.store)
        self.copy = hearings.sound(self.recording, settings=self.settings, fingerprint_=self.content)

    def standing_in(self, seconds=2.0, content=None):
        return hearings.standing_in(self.recording, content or self.content, seconds, settings=self.settings,
                                    store_=self.store)

    def test_a_whole_copy_of_the_file_as_it_was_seen_stands_in_for_it(self):
        self.assertEqual(self.standing_in(), self.copy)
        # Nothing of the recording is read to say so: it is known by where it was seen.
        with mock.patch("constructive_media.ingest.quick_hash", side_effect=AssertionError("read the recording")):
            self.assertEqual(self.standing_in(), self.copy)

    def test_a_copy_that_is_not_all_of_it_or_of_another_file_does_not(self):
        self.assertIsNone(self.standing_in(seconds=3.0))
        # A recording whose length is not known: the copy cannot be said to be all of it.
        self.assertIsNone(hearings.standing_in(self.recording, self.content, None, settings=self.settings,
                                               store_=self.store))
        self.assertIsNone(self.standing_in(content="0" * 64))
        self.assertIsNone(hearings.standing_in(self.recording, None, 2.0, settings=self.settings, store_=self.store))
        # Never seen here: what it holds is not known without reading it.
        self.assertIsNone(hearings.standing_in(self.recording, self.content, 2.0, settings=self.settings,
                                               store_=hearings.MemoryStore()))
        # Changed since it was seen.
        held = self.recording.stat()
        os.utime(self.recording, (held.st_atime, held.st_mtime + 60))
        self.assertIsNone(self.standing_in())

    def test_no_copy_kept_means_none(self):
        self.copy.unlink()
        self.assertIsNone(self.standing_in())


class Placed(unittest.TestCase):
    def place(self, made, *, cloud=True, fetch=False, copy=None):
        from constructive_media.shorts.shoot import placed

        asked = []

        def standing_in(file, content, seconds):
            asked.append((Path(file).name, content, seconds))
            return copy

        with mock.patch("constructive_media.cloud.in_cloud", return_value=cloud):
            found = placed(made, f"/field/{made.label.lower()}.wav", None, "c0ffee", ("Jo Host", "jo-host"),
                           fetch=fetch, copy=standing_in)
        return found, asked

    def test_a_microphone_in_the_cloud_is_heard_from_its_copy_at_the_same_offset(self):
        found, asked = self.place(member(), copy=Path("/work/sound/c0/c0ffee.flac"))
        self.assertEqual(asked, [("lav1.wav", "c0ffee", 0.5)])
        self.assertEqual((found.file, found.here, found.offset, found.seconds), (Path("/work/sound/c0/c0ffee.flac"),
                                                                                True, -1.0, 0.5))
        self.assertTrue(found.microphone)
        # It still answers to its own file's name.
        self.assertEqual(found.names, ("/field/lav1.wav",))
        # Even where the take may be brought down, the copy is read and nothing is fetched.
        self.assertEqual(self.place(member(), fetch=True, copy=Path("/c.flac"))[0].file, Path("/c.flac"))

    def test_with_no_copy_it_is_not_here_unless_fetched(self):
        found, _ = self.place(member())
        self.assertEqual((found.file, found.here), (Path("/field/lav1.wav"), False))
        self.assertTrue(self.place(member(), fetch=True)[0].here)

    def test_a_camera_in_the_cloud_is_never_stood_in_for_and_a_file_here_is_read_as_it_is(self):
        found, asked = self.place(member("CAM1", medium="video", role="camera"), copy=Path("/c.flac"))
        self.assertEqual((asked, found.here), ([], False))
        found, asked = self.place(member(), cloud=False, copy=Path("/c.flac"))
        self.assertEqual((asked, found.here), ([], True))

    def test_a_line_is_heard_through_it_with_no_warning(self):
        from constructive_media.shorts.shoot import Recording, Shoot

        from .test_shorts_take import plan

        lav, _ = self.place(member(seconds=12.0), copy=Path("/work/sound/c0/c0ffee.flac"))
        camera = Recording("CAM1", Path("/nowhere/cam1.mp4"), 0.0, 10.0, picture=True, sound=True, primary=True)
        made = plan("HOST[start:5, end:6]: one\n", Shoot("panel-01", [camera, lav]))
        heard = made["clips"][0]["heard"]
        self.assertEqual((heard["recording"].label, heard["recording"].file),
                         ("LAV1", Path("/work/sound/c0/c0ffee.flac")))
        self.assertFalse([n for n in made["notes"] if n.startswith("warning")])


if __name__ == "__main__":
    unittest.main()
