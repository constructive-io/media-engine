"""A recording is heard once: hearings kept by the recording's content and how it was heard."""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from constructive_media import ffmpeg
from constructive_media.settings import Settings
from constructive_media.transcription import Segment, Word, hearings

from .support import DatabaseTest, make_tone, make_video, needs_ffmpeg, settings_in


class Listener:
    """A stand-in recogniser that keeps what it was given and says it hears the same way every time."""

    name = "stand-in"
    remembers = True

    def __init__(self, model="made-up-small", listens_at=None, said="We cut the bill in half."):
        self.model, self.listens_at, self.said, self.heard = model, listens_at, said, []

    def transcribe(self, audio, *, language="en", prompt=None):
        self.heard.append((Path(audio), language, prompt))
        words = self.said.split()
        return [Segment(0.1, 0.1 + 0.3 * len(words), self.said,
                        tuple(Word(0.1 + 0.3 * k, 0.35 + 0.3 * k, w, 0.9) for k, w in enumerate(words)), -0.2)]


def kept_in(folder):
    return settings_in(folder, hearings=True)


class Keys(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def write(self, name, data):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_a_copy_moved_or_renamed_has_the_same_fingerprint_and_a_change_does_not(self):
        data = os.urandom(3 << 20)
        first = self.write("talk.mov", data)
        copied = self.write("elsewhere/renamed.mov", data)
        changed = self.write("changed.mov", data[:-1] + bytes([data[-1] ^ 1]))
        longer = self.write("longer.mov", data + b"x")
        self.assertEqual(hearings.fingerprint(first), hearings.fingerprint(copied))
        self.assertNotEqual(hearings.fingerprint(first), hearings.fingerprint(changed))
        self.assertNotEqual(hearings.fingerprint(first), hearings.fingerprint(longer))

    def test_a_file_seen_before_is_known_without_being_read(self):
        path = self.write("talk.mov", os.urandom(1 << 16))
        store = hearings.MemoryStore()
        found = hearings.fingerprint(path, store=store)
        with mock.patch("constructive_media.ingest.quick_hash", side_effect=AssertionError("read")):
            self.assertEqual(hearings.fingerprint(path, store=store), found)
        os.utime(path, (1, 1))   # touched: read again
        with mock.patch("constructive_media.ingest.quick_hash", return_value="again") as read:
            self.assertEqual(hearings.fingerprint(path, store=store), "again")
        read.assert_called_once()

    def test_the_recipe_is_what_changes_the_words(self):
        plain = hearings.recipe(Listener(), "en", None)[0]
        self.assertEqual(plain, hearings.recipe(Listener(), "en", None)[0])
        for other in (hearings.recipe(Listener(model="made-up-large"), "en", None),
                      hearings.recipe(Listener(), "de", None),
                      hearings.recipe(Listener(), "en", "Ada, Otto")):
            self.assertNotEqual(plain, other[0])
        shown = Listener()
        shown.heard_with = {"speech_only": False}
        self.assertNotEqual(plain, hearings.recipe(shown, "en", None)[0])

    def test_only_a_transcriber_that_says_so_is_remembered(self):
        self.assertTrue(hearings.remembers(Listener()))

        class Forgetful:
            def transcribe(self, audio, *, language="en"):
                return []

        self.assertFalse(hearings.remembers(Forgetful()))
        from constructive_media.transcription.whispercpp import WhisperCpp

        self.assertTrue(WhisperCpp.remembers)
        self.assertEqual(WhisperCpp.listens_at, hearings.SOUND_RATE)

    def test_settings_keep_hearings_unless_told_not_to(self):
        self.assertTrue(Settings.from_env({}).hearings)
        self.assertFalse(Settings.from_env({"CONSTRUCTIVE_MEDIA_HEARINGS": "off"}).hearings)
        self.assertFalse(settings_in(self.folder).hearings)


class Hear(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = kept_in(self.folder)
        self.store = hearings.MemoryStore()
        self.said: list[str] = []

    def recording(self, name="talk.mov", data=None):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if data is not None else b"made-up recording " * 1000)
        return path

    def hear(self, path, listener, **more):
        return hearings.hear(path, transcriber=listener, settings=self.settings, say=self.said.append,
                             store_=self.store, **more)

    def test_what_was_kept_is_read_without_hearing_anything(self):
        path = self.recording()
        self.assertIsNone(hearings.kept(path, store_=self.store))            # never heard: nothing, and not heard now
        first = self.hear(path, Listener(), prompt="Ada, Otto")              # heard some way of its own
        self.said.clear()
        self.assertEqual(hearings.kept(path, store_=self.store), first)
        self.assertEqual(self.said, [])                                       # and nothing is said of it
        moved = self.folder / "elsewhere.mov"
        shutil.copy(path, moved)
        self.assertEqual(hearings.kept(moved, store_=self.store), first)     # known by its content
        self.assertIsNone(hearings.kept(self.folder / "gone.mov", store_=self.store))
        # A hearing with no time for each word is no use to what asks for them.
        other = self.recording("other.mov", b"another made-up recording " * 1000)
        wordless = Listener()
        wordless.transcribe = lambda audio, **how: [Segment(0.0, 2.0, "We cut the bill in half.")]
        self.hear(other, wordless)
        self.assertIsNone(hearings.kept(other, store_=self.store))
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_HEARINGS": "off"}):
            self.assertIsNone(hearings.kept(path))                           # switched off: nothing is looked for

    def test_heard_once_then_found_wherever_it_is_and_heard_again_only_when_asked(self):
        path = self.recording()
        listener = Listener()
        first = self.hear(path, listener)
        self.assertEqual(len(listener.heard), 1)
        self.assertIn("kept, not to be heard again", self.said[-1])
        again = self.hear(path, listener)
        self.assertEqual(len(listener.heard), 1)
        self.assertEqual(again, first)
        self.assertTrue(self.said[-1].startswith("heard before: talk.mov (made-up-small"))
        moved = self.folder / "moved" / "renamed.mov"
        moved.parent.mkdir()
        shutil.copy(path, moved)
        path.unlink()
        self.assertEqual(self.hear(moved, listener), first)
        self.assertEqual(len(listener.heard), 1)
        self.hear(moved, listener, again=True)
        self.assertEqual(len(listener.heard), 2)

    def test_a_hearing_only_tried_is_neither_looked_up_nor_kept(self):
        path = self.recording()
        listener = Listener()
        self.hear(path, listener)
        self.hear(path, listener, keep=False)
        self.assertEqual(len(listener.heard), 2)
        self.store.hearings.clear()
        self.hear(path, listener, keep=False)
        self.assertEqual(self.store.hearings, {})

    def test_a_store_that_cannot_be_read_means_no_sound_copy(self):
        path = self.recording()
        with mock.patch.object(hearings, "store", side_effect=RuntimeError("the database went away")):
            self.assertIsNone(hearings.copy_of(path, self.settings))

    def test_another_model_language_or_prompt_is_heard_anew(self):
        path = self.recording()
        listener = Listener()
        self.hear(path, listener)
        self.hear(path, listener, language="de")
        self.hear(path, listener, prompt="Ada, Otto")
        self.hear(path, Listener(model="made-up-large"))
        self.assertEqual([(l, p) for _, l, p in listener.heard], [("en", None), ("de", None), ("en", "Ada, Otto")])

    def test_what_is_kept_comes_back_as_it_was_heard(self):
        path = self.recording()
        heard = self.hear(path, Listener())
        found = self.hear(path, Listener())
        self.assertEqual([(w.start, w.end, w.text, w.probability) for w in found[0].words],
                         [(w.start, w.end, w.text, w.probability) for w in heard[0].words])
        self.assertEqual((found[0].text, found[0].avg_logprob), (heard[0].text, heard[0].avg_logprob))

    def test_a_transcriber_that_does_not_say_so_is_asked_every_time(self):
        path = self.recording()
        listener = Listener()
        listener.remembers = False
        with mock.patch.object(hearings, "store", side_effect=AssertionError("asked for the store")):
            hearings.hear(path, transcriber=listener, settings=self.settings, say=self.said.append)
            hearings.hear(path, transcriber=listener, settings=self.settings, say=self.said.append)
        self.assertEqual(len(listener.heard), 2)

    def test_with_no_store_every_recording_is_heard(self):
        path = self.recording()
        listener = Listener()
        with mock.patch.object(hearings, "store", return_value=None):
            hearings.hear(path, transcriber=listener, settings=self.settings, say=self.said.append)
            hearings.hear(path, transcriber=listener, settings=self.settings, say=self.said.append)
        self.assertEqual(len(listener.heard), 2)

    def test_a_store_that_fails_is_no_store(self):
        path = self.recording()

        class Broken(hearings.MemoryStore):
            def get(self, fingerprint, recipe):
                raise RuntimeError("the database went away")

        self.store = Broken()
        listener = Listener()
        self.assertEqual(self.hear(path, listener)[0].text, "We cut the bill in half.")
        self.assertIn("the database went away", self.said[-1])

    def test_a_database_without_the_table_keeps_nothing_and_says_so_once(self):
        said = []
        with mock.patch("constructive_media.db.cursor", side_effect=RuntimeError("no such table")):
            hearings._unkept.clear()
            self.assertIsNone(hearings.store(self.settings, say=said.append))
            self.assertIsNone(hearings.store(self.settings, say=said.append))
        hearings._unkept.clear()
        self.assertEqual(len(said), 1)
        self.assertIn("no such table", said[0])
        self.assertIsNone(hearings.store(settings_in(self.folder)))   # switched off: the database is not asked

    def test_anything_heard_is_kept_the_same_way(self):
        path = self.recording()
        made = []

        def make():
            made.append(1)
            return [{"start": 0.1, "end": 0.4, "text": "um", "heard_by": ["verbatim"]}]

        what = {"adapter": "a-pass", "model": "made-up-small", "settings": {"pieces": [[0, 28]]}}
        first = hearings.remember(path, what, make, settings=self.settings, say=self.said.append, store_=self.store)
        second = hearings.remember(path, what, make, settings=self.settings, say=self.said.append, store_=self.store)
        self.assertEqual((first, len(made)), (second, 1))
        hearings.remember(path, {**what, "prompt": "Um, uh."}, make, settings=self.settings, say=self.said.append,
                          store_=self.store)
        hearings.remember(path, what, make, again=True, settings=self.settings, say=self.said.append,
                          store_=self.store)
        self.assertEqual(len(made), 3)


@needs_ffmpeg
class SoundCopy(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = kept_in(self.folder)

    def test_a_recogniser_at_sixteen_thousand_hears_the_sound_copy_and_it_is_the_same_sound(self):
        video = make_video(self.folder / "talk.mp4", seconds=1.0)
        listener = Listener(listens_at=hearings.SOUND_RATE)
        store = hearings.MemoryStore()
        hearings.hear(video, transcriber=listener, settings=self.settings, say=lambda line: None, store_=store)
        given = listener.heard[0][0]
        self.assertEqual(given.suffix, ".flac")
        self.assertTrue(str(given).startswith(str(self.settings.work_dir / hearings.SOUNDS)))
        probe = ffmpeg.probe(given)
        self.assertEqual(probe.medium, "audio")

        def pcm(path):
            done = ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-ac", "1",
                              "-ar", str(hearings.SOUND_RATE), "-f", "s16le", "-", binary=True)
            return done.stdout

        self.assertEqual(pcm(given), pcm(video))   # what Whisper is given, either way
        self.assertEqual(hearings.sound(video, settings=self.settings), given)   # made once, then found

    def test_a_recogniser_that_hears_otherwise_is_given_the_original(self):
        tone = make_tone(self.folder / "tone.wav", seconds=0.5)
        listener = Listener()
        hearings.hear(tone, transcriber=listener, settings=self.settings, say=lambda line: None,
                      store_=hearings.MemoryStore())
        self.assertEqual(listener.heard[0][0], tone)


class Status(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = kept_in(self.folder)
        self.store = hearings.MemoryStore()
        for name in ("a/one.mov", "a/two.mp4", "b/three.wav", "b/notes.txt"):
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode() * 500)

    def test_each_recording_heard_this_way_another_way_or_not(self):
        hearings.hear(self.folder / "a/one.mov", transcriber=Listener(), settings=self.settings,
                      say=lambda line: None, store_=self.store)
        hearings.hear(self.folder / "b/three.wav", transcriber=Listener(model="made-up-large"),
                      settings=self.settings, say=lambda line: None, store_=self.store)
        told = {Path(row["path"]).name: row for row in
                hearings.status([self.folder], transcriber=Listener(), settings=self.settings, store_=self.store)}
        self.assertEqual(sorted(told), ["one.mov", "three.wav", "two.mp4"])
        self.assertEqual(told["one.mov"]["state"], "heard")
        self.assertEqual(told["three.wav"]["state"], "heard another way")
        self.assertEqual(told["two.mp4"]["state"], "not heard")

    def test_without_reading_a_file_not_seen_where_it_is_is_unknown(self):
        told = hearings.status([self.folder / "a"], transcriber=Listener(), read=False, settings=self.settings,
                               store_=self.store)
        self.assertEqual({row["state"] for row in told}, {"unknown"})

    def test_the_heard_command_lists_them(self):
        from constructive_media.cli import main

        hearings.hear(self.folder / "a/one.mov", transcriber=Listener(), settings=self.settings,
                      say=lambda line: None, store_=self.store)
        out = io.StringIO()
        with mock.patch.object(hearings, "store", return_value=self.store), \
                mock.patch("constructive_media.transcription.transcriber", return_value=Listener()), \
                redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["heard", str(self.folder / "a")]), 0)
            self.assertEqual(main(["heard"]), 0)
        printed = out.getvalue()
        self.assertIn("1 heard, 1 not heard", printed)
        self.assertIn("1 hearings kept", printed)


class Callers(unittest.TestCase):
    """Every command that transcribes a recording looks for it first."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.store = hearings.MemoryStore()
        patched = mock.patch.object(hearings, "store", return_value=self.store)
        patched.start()
        self.addCleanup(patched.stop)
        self.path = self.folder / "talk.mov"
        self.path.write_bytes(b"made-up recording " * 1000)

    def test_captions_words_are_heard_once(self):
        from constructive_media import captions

        listener = Listener()
        with redirect_stderr(io.StringIO()) as said:
            first = captions.words_of(self.path, transcriber=listener)
            second = captions.words_of(self.path, transcriber=listener)
            captions.words_of(self.path, transcriber=listener, again=True)
        self.assertEqual(first, second)
        self.assertEqual(len(listener.heard), 2)
        self.assertIn("heard before: talk.mov", said.getvalue())

    def test_again_is_refused_for_a_take(self):
        from constructive_media.cli import main

        with redirect_stderr(io.StringIO()) as said:
            self.assertEqual(main(["shorts", "take:made-up", str(self.folder / "out"), "--again"]), 1)
        self.assertIn("media transcribe --force", said.getvalue())

    def test_a_short_rendered_with_transcribe_and_again_hears_anew(self):
        from constructive_media.shorts import edit

        listener = Listener()
        notes: list[str] = []
        with redirect_stderr(io.StringIO()):
            edit._heard(self.path, None, True, listener, None, None, notes)
            edit._heard(self.path, None, True, listener, None, None, notes, again=True)
        self.assertEqual(len(listener.heard), 2)
        self.assertTrue(edit.words_file(self.path).is_file())


class Kept(DatabaseTest):
    """The store in the engine's database."""

    def test_a_hearing_and_where_it_was_seen_go_in_and_come_back(self):
        store = hearings.Store()
        digest, what = hearings.recipe(Listener(), "en", "Ada")
        heard = Listener().transcribe("x")
        store.put("f" * 64, digest, what, hearings._stored(heard), 12.5, 1.0)
        store.put("f" * 64, digest, what, hearings._stored(heard), 12.5, 2.0)   # heard again: in its place
        found = store.get("f" * 64, digest)
        self.assertEqual((found.model, found.prompt, found.seconds), ("made-up-small", "Ada", 12.5))
        self.assertEqual([w.text for w in found.segments[0].words], "We cut the bill in half.".split())
        self.assertEqual(len(store.of("f" * 64)), 1)
        store.saw("/made/up/talk.mov", 10, 1.5, "f" * 64)
        self.assertEqual(store.seen("/made/up/talk.mov", 10, 1.5), "f" * 64)
        self.assertIsNone(store.seen("/made/up/talk.mov", 11, 1.5))
        self.assertEqual(store.places("f" * 64), ["/made/up/talk.mov"])
        self.assertEqual(store.every(1)[0][1], "/made/up/talk.mov")


if __name__ == "__main__":
    unittest.main()
