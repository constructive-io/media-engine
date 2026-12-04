"""Any recording written down as a `.conv`: made-up voices, a stand-in transcriber and embedder."""

import tempfile
import unittest
from pathlib import Path

from constructive_media.conv import ConvError, parse

from .support import HAVE_FFMPEG, HAVE_NUMPY, ByNote, make_voices, settings_in

LINES = [("ada", 9.0), ("ben", 9.0), ("ada", 6.0), ("ben", 7.5)]


class Placed(unittest.TestCase):
    SRC = "@characters\nHOST: { persona: host }\n---\n[source talk.mp4]\nHOST[from:1:02.5, end:69]: Welcome.\n"

    def test_a_line_says_where_in_the_recording_it_was_said(self):
        scene = parse(self.SRC)
        items = scene["items"] if isinstance(scene, dict) else scene.items
        self.assertEqual(items[0], {"type": "mark", "line": 4, "kind": "source", "data": {"file": "talk.mp4"}})
        self.assertEqual(items[1]["overrides"], {"start": 62.5, "end": 69})

    def test_a_line_placed_badly_is_refused(self):
        for wrong, says in [(self.SRC.replace("end:69", "end:60"), "must come after"),
                            (self.SRC.replace(", end:69", ""), "both `start:` and `end:`"),
                            ("[source]\n", "needs the recording")]:
            with self.subTest(says=says), self.assertRaisesRegex(ConvError, says):
                parse(wrong)


class Turns(unittest.TestCase):
    def test_one_voice_speaking_on_is_one_line_and_a_long_pause_breaks_it(self):
        from types import SimpleNamespace

        from constructive_media.conv import written

        said = [SimpleNamespace(start=s, end=e, text=t) for s, e, t in
                [(0.0, 2.0, "Hello."), (2.2, 4.0, "Welcome."), (4.5, 6.0, "Thanks."), (11.0, 12.0, "So."),
                 (12.5, 13.0, "Right.")]]
        turns = written.turns(said, [0, 0, 1, 1, None])
        self.assertEqual([(t.who, t.start, t.end, t.text) for t in turns],
                         [("VOICE1", 0.0, 4.0, "Hello. Welcome."), ("VOICE2", 4.5, 6.0, "Thanks."),
                          ("VOICE2", 11.0, 12.0, "So."), ("UNKNOWN", 12.5, 13.0, "Right.")])

    def test_a_recording_named_with_brackets_is_still_its_source(self):
        from constructive_media.conv import written

        for name in ["talk [final].mp4", "a]b 100%.mp4", "x %20.mp4"]:
            with self.subTest(name=name):
                scene = parse(written.script(name, [written.Turn("VOICE1", 0.0, 1.0, "hi")]))
                items = scene["items"] if isinstance(scene, dict) else scene.items
                self.assertEqual(items[0]["data"], {"file": name})

    def test_someone_speaking_on_is_broken_into_lines_you_can_cut(self):
        from types import SimpleNamespace

        from constructive_media.conv import written

        said = [SimpleNamespace(start=n * 6.0, end=n * 6.0 + 5.5, text=f"part {n}.") for n in range(8)]
        turns = written.turns(said, [0] * 8)
        self.assertGreater(len(turns), 1)
        self.assertTrue(all(t.end - t.start <= written.LONGEST_LINE_S for t in turns))
        self.assertEqual(" ".join(t.text for t in turns), " ".join(f"part {n}." for n in range(8)))

    def test_a_line_heard_as_taking_no_time_still_reads(self):
        from constructive_media.conv import written

        for start, end in [(1526.45, 1526.45), (3.004, 3.006), (59.999, 59.999)]:
            with self.subTest(start=start):
                scene = parse(written.script("talk.wav", [written.Turn("UNKNOWN", start, end, "Yeah.")]))
                items = scene["items"] if isinstance(scene, dict) else scene.items
                placed = items[1]["overrides"]
                self.assertGreater(placed["end"], placed["start"])

    def test_what_would_read_as_markup_is_written_as_words(self):
        from constructive_media.conv import written

        text = written.script("talk.wav", [written.Turn("VOICE1", 0.0, 1.0, "a [note] {aside: no} <5> here")])
        self.assertIn("VOICE1[start:0.00, end:1.00]: a (note) (aside: no) (5) here", text)
        parse(text)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Written(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.spans = make_voices(self.root / "talk.wav", LINES)

    def transcriber(self):
        from types import SimpleNamespace

        from constructive_media.transcription import Segment

        words = ["Good morning to you all.", "And to you, thank you.", "Shall we begin then?", "Yes, let us begin."]
        segments = [Segment(start, end, text) for (start, end), text in zip(self.spans, words)]
        return SimpleNamespace(transcribe=lambda audio, language="en", prompt=None: segments)

    def test_a_two_voice_recording_comes_back_as_a_script_that_parses_with_its_times(self):
        from constructive_media.conv import written

        target = self.root / "talk.conv"
        told = written.write(self.root / "talk.wav", target, transcriber=self.transcriber(), embedder=ByNote(),
                             library=[("ada", None, None)], voices=2)
        self.assertEqual((told["lines"], told["voices"], told["unknown"]), (4, 2, 0))
        scene = parse(target.read_text())
        items = scene["items"] if isinstance(scene, dict) else scene.items
        lines = [item for item in items if item["type"] == "line"]
        # One person each, taking turns: the first and third lines are one voice, the others the other.
        speakers = [line["speaker"] for line in lines]
        self.assertEqual(speakers[0], speakers[2])
        self.assertEqual(speakers[1], speakers[3])
        self.assertNotEqual(speakers[0], speakers[1])
        # The times cut the right stretch: each line is where it was said.
        for line, (start, end) in zip(lines, self.spans):
            self.assertAlmostEqual(line["overrides"]["start"], start, places=2)
            self.assertAlmostEqual(line["overrides"]["end"], end, places=2)
        self.assertEqual(lines[0]["text"], "Good morning to you all.")
        self.assertIn("[source talk.wav]", target.read_text())

    def test_a_glossary_is_listened_for_and_mends_the_script_and_the_words_kept(self):
        import json
        from types import SimpleNamespace

        from constructive_media.conv import written
        from constructive_media.transcription import Segment, Word, glossary

        asked = []
        said = ["Good morning from Velle.", "And to you, thank you.", "Shall we begin then?", "Yes, let us begin."]

        def transcribe(audio, language="en", prompt=None):
            asked.append(prompt)
            return [Segment(start, end, text, tuple(Word(start + k * 0.3, start + k * 0.3 + 0.25, w)
                                                     for k, w in enumerate(text.split())))
                    for (start, end), text in zip(self.spans, said)]

        target, words = self.root / "talk.conv", self.root / "talk.words.json"
        written.write(self.root / "talk.wav", target, transcriber=SimpleNamespace(transcribe=transcribe),
                      embedder=ByNote(), library=[], voices=2, glossary=glossary.parse("Velle => Vell\nOrrin\n"),
                      words=words)
        self.assertEqual(asked, ["Vell, Orrin"])
        self.assertIn("Good morning from Vell.", target.read_text())
        self.assertNotIn("Velle", target.read_text())
        kept = [w["text"] for w in json.loads(words.read_text())["words"]]
        self.assertIn("Vell.", kept)
        self.assertNotIn("Velle.", kept)

    def test_a_voice_like_a_library_persona_is_noted_and_not_named(self):
        from constructive_media.conv import written
        from constructive_media.speakers import library
        from constructive_media.speech import GivenVoices, Voice

        embedder = ByNote()
        make_voices(self.root / "ada.wav", [("ada", 8.0)])
        clip = library.known(embedder, voices=GivenVoices([Voice("ada", reference_audio=str(self.root / "ada.wav"))]),
                             settings=settings_in(self.root))
        target = self.root / "talk.conv"
        told = written.write(self.root / "talk.wav", target, transcriber=self.transcriber(), embedder=embedder,
                             library=clip, voices=2)
        self.assertEqual([offers[0][0] for offers in told["offers"].values()], ["ada"])
        text = target.read_text()
        self.assertRegex(text, r"# VOICE\d sounds like ada \(\d\.\d\d\)")
        self.assertNotIn("persona: ada", text)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "needs ffmpeg and numpy")
class ByWord(unittest.TestCase):
    """A sentence holding two people is split at the word where one stops and the other starts."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # ada, ben, then one breath of ada running straight into ben.
        self.spans = make_voices(self.root / "talk.wav", [("ada", 9.0), ("ben", 9.0), (("ada", "ben"), 8.0)])

    def transcriber(self):
        from types import SimpleNamespace

        from constructive_media.transcription import Segment, Word

        def timed(start, end, text):
            words = text.split()
            step = (end - start) / len(words)
            return Segment(start, end, text, tuple(Word(start + n * step, start + (n + 1) * step, word)
                                                   for n, word in enumerate(words)))

        said = ["one two three four five six seven eight nine ten eleven twelve",
                "red orange yellow green blue indigo violet black white grey pink brown",
                "ada says this part now and ben says that part then"]
        segments = [timed(start, end, text) for (start, end), text in zip(self.spans, said)]
        return SimpleNamespace(transcribe=lambda audio, language="en", prompt=None: segments)

    def lines(self, **how):
        from constructive_media.conv import written

        target = self.root / "talk.conv"
        written.write(self.root / "talk.wav", target, transcriber=self.transcriber(), embedder=ByNote(),
                      library=[], voices=2, **how)
        scene = parse(target.read_text())
        items = scene["items"] if isinstance(scene, dict) else scene.items
        return [item for item in items if item["type"] == "line"]

    def test_each_word_goes_to_whoever_said_it(self):
        lines = self.lines()
        self.assertEqual(len(lines), 4)
        ada, ben = lines[0]["speaker"], lines[1]["speaker"]
        self.assertEqual([line["speaker"] for line in lines[2:]], [ada, ben])
        self.assertTrue(lines[2]["text"].startswith("ada says"))
        self.assertTrue(lines[3]["text"].endswith("that part then"))
        # The change is placed near where ben started, halfway through the last breath.
        middle = (self.spans[2][0] + self.spans[2][1]) / 2
        self.assertLess(abs(lines[3]["overrides"]["start"] - middle), 1.0)

    def assertWhole(self, lines):
        # The mixed breath stays one piece, given to one voice: ada's words are nobody's line of her own.
        ada = lines[0]["speaker"]
        self.assertFalse(any("ada says" in line["text"] for line in lines if line["speaker"] == ada))
        self.assertTrue(any("ada says this part now and ben says that part then" in line["text"] for line in lines))

    def test_whole_segments_gives_each_sentence_to_one_voice(self):
        self.assertWhole(self.lines(by_word=False))

    def test_a_long_shortest_run_leaves_the_sentence_whole(self):
        self.assertWhole(self.lines(word_settings={"shortest": 30.0}))


class LeadingRun(unittest.TestCase):
    """A short run of words leading a sentence goes with the run after it, whatever follows."""

    def judged(self, voices_at):
        from types import SimpleNamespace

        from constructive_media.speakers import voices as found
        from constructive_media.transcription import Segment, Word

        words = tuple(Word(n * 0.2, n * 0.2 + 0.2, f"w{n}") for n in range(len(voices_at)))
        segment = Segment(0.0, words[-1].end, " ".join(word.text for word in words), words)
        telling = found.Telling([SimpleNamespace(centre=(1.0, 0.0)), SimpleNamespace(centre=(0.0, 1.0))], [0])
        heard = {round(word.start + 0.1, 3): voice for word, voice in zip(words, voices_at)}

        def cuts(recording, spans):
            for n, (start, end) in enumerate(spans):
                yield n, (start + end) / 2

        class Embedder:
            def embed(self, sounds):
                import numpy as np

                rows = []
                for middle in sounds:
                    near = min(heard, key=lambda at: abs(at - float(middle)))
                    rows.append([1.0, 0.0] if heard[near] == 0 else [0.0, 1.0])
                return np.array(rows, dtype=np.float32)

        from unittest import mock

        with mock.patch.object(found, "cuts", cuts), \
                mock.patch.object(found, "_embedded",
                                  lambda sounds, count, embedder: [(row, 1.2) for row in
                                                                   Embedder().embed([s for _, s in sounds])]):
            return found.by_word("talk.wav", [segment], telling, None, step=0.2, around=0.0, shortest=0.35)[0]

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_one_short_word_then_one_long_run_is_one_piece(self):
        pieces = self.judged([1] + [0] * 6)
        self.assertEqual(len(pieces), 1)
        self.assertTrue(pieces[0][3].startswith("w0 w1"))
