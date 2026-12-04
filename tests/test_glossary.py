"""A glossary of names misheard: read, given to the recogniser, and mended in scripts and words. Made-up names."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

GLOSSARY = """# names the recogniser gets wrong
Kestral Labs => Kestrel Labs
quill store => Quillstore
Zepp => Zep          # a short name heard long
Orrin                # listened for, nothing mended
"""


class Read(unittest.TestCase):
    def test_entries_and_names(self):
        from constructive_media.transcription import glossary

        read = glossary.parse(GLOSSARY)
        self.assertEqual(read.mends, (("Kestral Labs", "Kestrel Labs"), ("quill store", "Quillstore"), ("Zepp", "Zep")))
        self.assertEqual(read.names, ("Kestrel Labs", "Quillstore", "Zep", "Orrin"))
        self.assertEqual(read.prompt, "Kestrel Labs, Quillstore, Zep, Orrin")

    def test_a_line_with_nothing_on_one_side_is_refused_with_its_number(self):
        from constructive_media.transcription import glossary

        with self.assertRaisesRegex(glossary.GlossaryError, "line 2"):
            glossary.parse("Orrin\nZepp =>\n")


class Mend(unittest.TestCase):
    def setUp(self):
        from constructive_media.transcription import glossary

        self.glossary = glossary.parse(GLOSSARY)

    def test_text_as_whole_words_in_any_case_with_what_is_round_them(self):
        mended = self.glossary.mend("We met KESTRAL LABS at Quill-store's stand; ZEPP and two Zepps. Zeppelin stays.")
        self.assertEqual(mended, "We met Kestrel Labs at Quillstore's stand; Zep and two Zeps. Zeppelin stays.")

    def test_words_keep_their_times_and_a_name_heard_as_two_words_is_one(self):
        words = [{"start": 0.0, "end": 0.4, "text": " Quill"}, {"start": 0.4, "end": 0.9, "text": "store,"},
                 {"start": 1.0, "end": 1.3, "text": "Zepp's"}, {"start": 1.4, "end": 1.8, "text": "kestral"},
                 {"start": 1.8, "end": 2.2, "text": "labs."}, {"start": 2.3, "end": 2.6, "text": "Orrin"}]
        mended = self.glossary.mend_words(words)
        self.assertEqual([w["text"] for w in mended], [" Quillstore,", "Zep's", "Kestrel", "Labs.", "Orrin"])
        self.assertEqual((mended[0]["start"], mended[0]["end"]), (0.0, 0.9))
        self.assertEqual((mended[2]["start"], mended[2]["end"]), (1.4, 1.8))

    def test_a_script_has_only_what_is_said_mended(self):
        from constructive_media.conv import parse

        script = ("@characters\nZEPP: { persona: zepp }\n---\n[source talk.mp4]\n# Zepp said this\n"
                  "ZEPP[start:1.00, end:3.00]: Zepp is built on quill store.\n")
        mended = self.glossary.mend_script(script)
        self.assertIn("ZEPP: { persona: zepp }", mended)
        self.assertIn("# Zepp said this", mended)
        self.assertIn("ZEPP[start:1.00, end:3.00]: Zep is built on Quillstore.", mended)
        parse(mended)

    def test_segments_are_mended_in_their_text_and_words(self):
        from constructive_media.transcription import Segment, Word

        segment = Segment(0.0, 1.0, "Zepp ships.", (Word(0.0, 0.5, "Zepp", 0.9), Word(0.5, 1.0, "ships.", 0.8)))
        mended = self.glossary.mend_segments([segment])[0]
        self.assertEqual(mended.text, "Zep ships.")
        self.assertEqual(mended.words[0], Word(0.0, 0.5, "Zep", 0.9))


class Heard(unittest.TestCase):
    def test_the_recogniser_is_given_the_names_and_the_words_kept_are_mended(self):
        from constructive_media import captions
        from constructive_media.transcription import Segment, Word, glossary

        asked = {}

        def transcribe(audio, language="en", prompt=None):
            asked["prompt"] = prompt
            return [Segment(0.0, 1.2, "Kestral labs made Zepp.",
                            (Word(0.0, 0.3, "Kestral"), Word(0.3, 0.6, "labs"), Word(0.6, 0.9, "made"),
                             Word(0.9, 1.2, "Zepp."))),
                    Segment(2.0, 3.0, "Kestrel Labs, Quillstore, Zep, Orrin.")]      # the prompt read back

        with tempfile.TemporaryDirectory() as folder:
            recording = Path(folder) / "talk.wav"
            recording.write_bytes(b"not read by the stand-in")
            words = captions.words_of(recording, transcriber=SimpleNamespace(transcribe=transcribe),
                                      glossary=glossary.parse(GLOSSARY))
        self.assertIn("Kestrel Labs", asked["prompt"])
        self.assertEqual([w["text"] for w in words], ["Kestrel", "Labs", "made", "Zep."])

    def test_media_transcript_mends_a_script_and_a_words_file_already_written(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "names.txt").write_text(GLOSSARY)
            (root / "talk.conv").write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\n"
                                            "A[start:0.00, end:2.00]: We use zepp and quill store.\n")
            (root / "talk.words.json").write_text(json.dumps({"words": [
                {"start": 0.0, "end": 0.5, "text": "We"}, {"start": 0.5, "end": 1.0, "text": "use"},
                {"start": 1.0, "end": 1.4, "text": "zepp."}]}))
            status, out, err = run("transcript", str(root / "talk.conv"), str(root / "mended.conv"),
                                   "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 0, err)
            self.assertIn("We use Zep and Quillstore.", (root / "mended.conv").read_text())
            status, _, err = run("transcript", str(root / "talk.words.json"), str(root / "mended.words.json"),
                                 "--glossary", str(root / "names.txt"))
            self.assertEqual(status, 0, err)
            self.assertEqual(json.loads((root / "mended.words.json").read_text())["words"][-1]["text"], "Zep.")
            status, _, err = run("transcript", str(root / "talk.conv"), str(root / "x.conv"))
            self.assertEqual(status, 2)
            self.assertIn("--glossary", err)
