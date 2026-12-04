"""A glossary of names misheard: read, given to the recogniser, and mended in scripts and words. Made-up names."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

GLOSSARY = """# names the recogniser gets wrong
Pelacor Labs => Pellacor Labs
quill store => Quillstore
Velle => Vell          # a short name heard long
Orrin                # listened for, nothing mended
"""


class Read(unittest.TestCase):
    def test_entries_and_names(self):
        from constructive_media.transcription import glossary

        read = glossary.parse(GLOSSARY)
        self.assertEqual(read.mends, (("Pelacor Labs", "Pellacor Labs"), ("quill store", "Quillstore"), ("Velle", "Vell")))
        self.assertEqual(read.names, ("Pellacor Labs", "Quillstore", "Vell", "Orrin"))
        self.assertEqual(read.prompt, "Pellacor Labs, Quillstore, Vell, Orrin")

    def test_a_line_with_nothing_on_one_side_is_refused_with_its_number(self):
        from constructive_media.transcription import glossary

        with self.assertRaisesRegex(glossary.GlossaryError, "line 2"):
            glossary.parse("Orrin\nVelle =>\n")


class Mend(unittest.TestCase):
    def setUp(self):
        from constructive_media.transcription import glossary

        self.glossary = glossary.parse(GLOSSARY)

    def test_text_as_whole_words_in_any_case_with_what_is_round_them(self):
        mended = self.glossary.mend("We met PELACOR LABS at Quill-store's stand; VELLE and two Velles. Vellemont stays.")
        self.assertEqual(mended, "We met Pellacor Labs at Quillstore's stand; Vell and two Vells. Vellemont stays.")

    def test_words_keep_their_times_and_a_name_heard_as_two_words_is_one(self):
        words = [{"start": 0.0, "end": 0.4, "text": " Quill"}, {"start": 0.4, "end": 0.9, "text": "store,"},
                 {"start": 1.0, "end": 1.3, "text": "Velle's"}, {"start": 1.4, "end": 1.8, "text": "pelacor"},
                 {"start": 1.8, "end": 2.2, "text": "labs."}, {"start": 2.3, "end": 2.6, "text": "Orrin"}]
        mended = self.glossary.mend_words(words)
        self.assertEqual([w["text"] for w in mended], [" Quillstore,", "Vell's", "Pellacor", "Labs.", "Orrin"])
        self.assertEqual((mended[0]["start"], mended[0]["end"]), (0.0, 0.9))
        self.assertEqual((mended[2]["start"], mended[2]["end"]), (1.4, 1.8))

    def test_a_script_has_only_what_is_said_mended(self):
        from constructive_media.conv import parse

        script = ("@characters\nVELLE: { persona: velle }\n---\n[source talk.mp4]\n# Velle said this\n"
                  "VELLE[start:1.00, end:3.00]: Velle is built on quill store.\n")
        mended = self.glossary.mend_script(script)
        self.assertIn("VELLE: { persona: velle }", mended)
        self.assertIn("# Velle said this", mended)
        self.assertIn("VELLE[start:1.00, end:3.00]: Vell is built on Quillstore.", mended)
        parse(mended)

    def test_segments_are_mended_in_their_text_and_words(self):
        from constructive_media.transcription import Segment, Word

        segment = Segment(0.0, 1.0, "Velle ships.", (Word(0.0, 0.5, "Velle", 0.9), Word(0.5, 1.0, "ships.", 0.8)))
        mended = self.glossary.mend_segments([segment])[0]
        self.assertEqual(mended.text, "Vell ships.")
        self.assertEqual(mended.words[0], Word(0.0, 0.5, "Vell", 0.9))


class Heard(unittest.TestCase):
    def test_the_recogniser_is_given_the_names_and_the_words_kept_are_mended(self):
        from constructive_media import captions
        from constructive_media.transcription import Segment, Word, glossary

        asked = {}

        def transcribe(audio, language="en", prompt=None):
            asked["prompt"] = prompt
            return [Segment(0.0, 1.2, "Pelacor labs made Velle.",
                            (Word(0.0, 0.3, "Pelacor"), Word(0.3, 0.6, "labs"), Word(0.6, 0.9, "made"),
                             Word(0.9, 1.2, "Velle."))),
                    Segment(2.0, 3.0, "Pellacor Labs, Quillstore, Vell, Orrin.")]      # the prompt read back

        with tempfile.TemporaryDirectory() as folder:
            recording = Path(folder) / "talk.wav"
            recording.write_bytes(b"not read by the stand-in")
            words = captions.words_of(recording, transcriber=SimpleNamespace(transcribe=transcribe),
                                      glossary=glossary.parse(GLOSSARY))
        self.assertIn("Pellacor Labs", asked["prompt"])
        self.assertEqual([w["text"] for w in words], ["Pellacor", "Labs", "made", "Vell."])

    def test_media_transcript_mends_a_script_and_a_words_file_already_written(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "names.txt").write_text(GLOSSARY)
            (root / "talk.conv").write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\n"
                                            "A[start:0.00, end:2.00]: We use velle and quill store.\n")
            (root / "talk.words.json").write_text(json.dumps({"words": [
                {"start": 0.0, "end": 0.5, "text": "We"}, {"start": 0.5, "end": 1.0, "text": "use"},
                {"start": 1.0, "end": 1.4, "text": "velle."}]}))
            status, out, err = run("transcript", str(root / "talk.conv"), str(root / "mended.conv"),
                                   "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 0, err)
            self.assertIn("We use Vell and Quillstore.", (root / "mended.conv").read_text())
            status, _, err = run("transcript", str(root / "talk.words.json"), str(root / "mended.words.json"),
                                 "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 0, err)
            self.assertEqual(json.loads((root / "mended.words.json").read_text())["words"][-1]["text"], "Vell.")
            status, _, err = run("transcript", str(root / "talk.conv"), str(root / "x.conv"))
            self.assertEqual(status, 2)
            self.assertIn("--glossary", err)


class ReviewFixes(unittest.TestCase):
    def test_a_heard_side_with_a_hyphen_is_mended(self):
        from constructive_media.transcription import glossary

        read = glossary.parse("quill-store => Quillstore\n")
        self.assertEqual(read.mend("the quill-store is up, the Quill store too"), "the Quillstore is up, the Quillstore too")

    def test_a_script_with_no_header_is_mended_whole(self):
        from constructive_media.conv import parse
        from constructive_media.transcription import glossary

        script = "A[start:0.00, end:2.00]: We use velle daily.\n# Velle in a note\n"
        mended = glossary.parse("Velle => Vell\n").mend_script(script)
        self.assertIn("A[start:0.00, end:2.00]: We use Vell daily.", mended)
        self.assertIn("# Velle in a note", mended)
        parse(mended)

    def test_media_transcript_save_words_never_writes_over_the_recording_or_the_script(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            recording = root / "talk.wav"
            recording.write_bytes(b"footage")
            for kept in (recording, root / "talk.conv"):
                with self.subTest(kept=kept.name):
                    status, _, err = run("transcript", str(recording), str(root / "talk.conv"), "--save-words", str(kept))
                    self.assertEqual(status, 2)
                    self.assertIn("--save-words", err)
            self.assertEqual(recording.read_bytes(), b"footage")

    def test_mending_a_words_file_writes_json_and_says_plainly_what_cannot_be_read(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "names.txt").write_text("Velle => Vell\n")
            (root / "talk.words.json").write_text(json.dumps({"words": [{"start": 0, "end": 1, "text": "velle"}]}))
            status, _, err = run("transcript", str(root / "talk.words.json"), str(root / "talk.conv"),
                                 "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 2)
            self.assertIn(".json", err)
            self.assertFalse((root / "talk.conv").exists())
            status, _, err = run("transcript", str(root / "talk.words.json"), str(root / "out.words.json"),
                                 "--glossary", str(root / "names.txt"), "--save-words", str(root / "x.json"))
            self.assertEqual(status, 2)
            self.assertIn("--save-words", err)
            (root / "bad.conv").write_bytes(b"\xff\xfe\x00 not text")
            status, _, err = run("transcript", str(root / "bad.conv"), str(root / "out.conv"),
                                 "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 2)
            self.assertNotIn("Traceback", err)
