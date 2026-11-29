"""How a persona writes: passages chosen, a model asked, what it wrote read as a script."""

from __future__ import annotations

import json
import os
from unittest import mock

from constructive_media import conv, libraries, prose
from constructive_media.libraries import LibraryError

from .test_cli import run
from .test_libraries import OWN, InFolder, write_library


def passage(word: str, count: int = 150) -> str:
    """A passage of `count` words that is somebody's own: no word in it twice."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    return " ".join(f"{word}{letters[number // 26]}{letters[number % 26]}" for number in range(count)) + "."


class Says:
    """A writer that answers with what it was told to, and keeps what it was asked."""

    name, model = "stand-in", "a-model"

    def __init__(self, *answers: str) -> None:
        self.answers, self.asked, self.limits = list(answers), [], []

    def reply(self, messages, *, limit=400):
        self.asked.append(messages)
        self.limits.append(limit)
        yield from self.answers.pop(0)


ADA = prose.Writing("ada", "Ada Marsh", "Keeps the light at Gull Rock.", "Short sentences. The sea first.",
                    (passage("lamp"), passage("tide"), passage("gull"), passage("rope"), passage("salt")))
OTTO = prose.Writing("otto-finch", "Otto Finch", None, None, (passage("ledger"),))


class PassagesTest(InFolder):
    def test_a_text_is_cut_into_passages_where_paragraphs_end(self):
        text = "# A heading\n\n" + "\n\n".join(passage(f"p{n}", 70) for n in range(5)) + "\n\n00:01:02\n\nToo short."
        found = prose.stretches(text)
        self.assertEqual([len(one.split()) for one in found], [140, 140])
        self.assertNotIn("heading", " ".join(found))

    def test_a_paragraph_too_long_is_cut_where_a_sentence_ends(self):
        long = " ".join(f"Sentence {n} has exactly these eight words." for n in range(100))
        found = prose.stretches(long)
        self.assertTrue(found)
        for one in found:
            self.assertLessEqual(len(one.split()), prose.LONGEST)
            self.assertTrue(one.endswith("."))

    def test_the_densest_passages_are_picked_some_from_every_text(self):
        dull = " ".join(["nothing whatever happens around here today"] * 30) + "."
        texts = {"a.txt": passage("alpha") + "\n\n" + dull + "\n\n" + passage("beta"), "b.txt": passage("gamma")}
        picked = prose.pick(texts, 2)
        self.assertEqual(len(picked), 2)
        self.assertTrue(picked[0].startswith(("alpha", "beta")))
        self.assertTrue(picked[1].startswith("gamma"))
        self.assertEqual(picked, prose.pick(dict(reversed(texts.items())), 2))
        self.assertEqual(len(prose.pick(texts, 9)), 4)
        self.assertEqual(prose.pick(texts, 9)[-1], dull)

    def test_no_passages_cannot_be_asked_for(self):
        with self.assertRaises(prose.ProseError):
            prose.pick({"a.txt": passage("alpha")}, 0)


class AskingTest(InFolder):
    def test_a_model_is_told_who_they_are_how_they_write_and_shown_passages(self):
        system, user = prose.asking([ADA], "the fog last night", words=120, passages=2, notes="It lifted at four.")
        self.assertEqual((system["role"], user["role"]), ("system", "user"))
        self.assertIn("You write as Ada Marsh", system["content"])
        self.assertIn("Keeps the light at Gull Rock.", system["content"])
        self.assertIn("Short sentences. The sea first.", system["content"])
        self.assertIn("About 120 words", system["content"])
        self.assertEqual(sum(one in system["content"] for one in ADA.passages), 2)
        self.assertIn("the fog last night", user["content"])
        self.assertIn("It lifted at four.", user["content"])

    def test_the_same_request_is_shown_the_same_passages_and_a_seed_changes_them(self):
        self.assertEqual(prose.asking([ADA], "the fog", passages=2), prose.asking([ADA], "the fog", passages=2))
        shown = {tuple(prose.shown(ADA, 2, seed)) for seed in range(12)}
        self.assertGreater(len(shown), 1)
        self.assertEqual(prose.shown(ADA, 9, 1), list(ADA.passages))

    def test_several_are_asked_for_a_conversation_by_name(self):
        system, _ = prose.asking([ADA, OTTO], "the fog")
        self.assertIn("a conversation between Ada Marsh and Otto Finch", system["content"])
        self.assertIn("ADA MARSH, OTTO FINCH", system["content"])

    def test_nobody_nothing_and_no_words_are_refused(self):
        for writers, brief, words in (([], "the fog", 100), ([ADA], "  ", 100), ([ADA], "the fog", 0)):
            with self.assertRaises(prose.ProseError):
                prose.asking(writers, brief, words=words)


class ReadTest(InFolder):
    def test_one_persona_says_every_paragraph_without_the_marks(self):
        lines, left = prose.read("# The fog\n\n**The fog** came in at dusk.\nIt stayed.\n\n[pause]\n\nThen it went.", [ADA])
        self.assertEqual(lines, [("ada", "The fog came in at dusk. It stayed."), ("ada", "Then it went.")])
        self.assertEqual(left, 0)

    def test_one_persona_named_by_the_model_all_the_same_loses_the_name(self):
        lines, _ = prose.read("ADA MARSH: The fog came in.\n\nADA: It stayed.", [ADA])
        self.assertEqual(lines, [("ada", "The fog came in."), ("ada", "It stayed.")])

    def test_a_conversation_is_read_by_name_and_strangers_are_left_out(self):
        written = ("**ADA MARSH:** The fog came in.\nOtto: I saw it: thick as wool.\nand it stayed\n"
                   "NARRATOR: The night wore on.\nnobody heard this\nADA: It went at four.\n")
        lines, left = prose.read(written, [ADA, OTTO])
        self.assertEqual(lines, [("ada", "The fog came in."), ("otto-finch", "I saw it: thick as wool. and it stayed"),
                                 ("ada", "It went at four.")])
        self.assertEqual(left, 2)

    def test_what_is_written_is_a_script_that_can_be_read(self):
        writer = Says("ADA MARSH: The fog came in.\nOTTO FINCH: I saw it.\n")
        written = prose.write(writer, [ADA, OTTO], "the fog", words=40)
        self.assertEqual((written.words, written.left_out, written.model), (7, 0, "a-model"))
        self.assertGreaterEqual(writer.limits[0], 2000)
        script = prose.as_conv(written, [ADA, OTTO], title="The  fog")
        self.assertEqual(script, "# The fog\n@characters\nADA: { persona: ada, name: Ada Marsh }\n"
                                 "OTTO_FINCH: { persona: otto-finch, name: Otto Finch }\n---\n"
                                 "ADA: The fog came in.\nOTTO_FINCH: I saw it.\n")
        parsed = conv.parse(script)
        self.assertEqual(parsed["problems"], [])
        self.assertEqual([(item["speaker"], item["text"]) for item in parsed["items"]],
                         [("ADA", "The fog came in."), ("OTTO_FINCH", "I saw it.")])

    def test_a_model_that_writes_nothing_is_an_error(self):
        with self.assertRaises(prose.ProseError):
            prose.write(Says("NARRATOR: Nothing.\n"), [ADA, OTTO], "the fog")

    def test_how_somebody_writes_is_asked_of_a_model(self):
        writer = Says("**You** write short.\n")
        self.assertEqual(prose.describe(writer, [passage("lamp")], "Ada Marsh"), "You write short.")
        self.assertIn("Passages by Ada Marsh", writer.asked[0][1]["content"])
        with self.assertRaises(prose.ProseError):
            prose.describe(writer, [], "Ada Marsh")


class LibraryTest(InFolder):
    def library(self, **changes):
        folder = write_library(self.folder / "library", **changes)
        return folder

    def with_prose(self, card="Short sentences.", passages=("01.txt",), consent=OWN):
        folder = self.folder / "library"
        (folder / "prose/ada").mkdir(parents=True)
        if card:
            (folder / "prose/ada/style.md").write_text(card + "\n", encoding="utf-8")
        for name in passages:
            (folder / "prose/ada" / name).write_text(passage("lamp") + "\n", encoding="utf-8")
        kept = {"folder": "prose/ada", "consent": consent}
        return libraries.check(self.library(prose={"ada": {k: v for k, v in kept.items() if v is not None}}),
                               measure=False)

    def test_prose_is_read_with_its_card_passages_and_consent(self):
        checked = self.with_prose(passages=("02.txt", "01.txt"))
        self.assertEqual((checked.problems, checked.notes), ((), ()))
        kept = checked.library.prose["ada"]
        self.assertEqual((kept.card, [one.name for one in kept.passages], kept.consent),
                         ("Short sentences.", ["01.txt", "02.txt"], OWN))
        self.assertEqual(kept.read(), (passage("lamp"),) * 2)

    def test_prose_without_consent_or_without_anything_is_a_problem(self):
        self.assertIn('the prose of ada: it has no "consent"', self.with_prose(consent=None).problems[0])

    def test_an_empty_folder_and_a_missing_one_are_problems(self):
        problems = self.with_prose(card=None, passages=()).problems
        self.assertEqual(len(problems), 1)
        self.assertIn("neither a style.md nor a passage", problems[0])

    def test_a_card_alone_is_noted(self):
        checked = self.with_prose(passages=())
        self.assertEqual(checked.problems, ())
        self.assertIn("with no passages", checked.notes[0])

    def test_prose_is_kept_in_a_library_and_kept_again_in_its_place(self):
        folder = self.library()
        told = libraries.keep_prose(folder, "ada", [passage("lamp"), passage("tide"), "  "], by="Ada Marsh",
                                    kind="own", card="Short sentences.")
        self.assertEqual((told["passages"], told["card"], told["replaced"], told["problems"]), (2, True, False, []))
        self.assertEqual(json.loads((folder / libraries.MANIFEST).read_text())["prose"],
                         {"ada": {"folder": "prose/ada", "consent": {"by": "Ada Marsh", "kind": "own"}}})
        told = libraries.keep_prose(folder, "ada", [passage("gull")], by="Ada Marsh", kind="own")
        self.assertEqual((told["passages"], told["card"], told["replaced"]), (1, True, True))
        kept = libraries.load(folder).prose["ada"]
        self.assertEqual((kept.card, kept.read()), ("Short sentences.", (passage("gull"),)))

    def test_nothing_to_keep_and_no_consent_are_refused(self):
        folder = self.library()
        with self.assertRaises(LibraryError):
            libraries.keep_prose(folder, "ada", [], by="Ada Marsh", kind="own")
        with self.assertRaises(LibraryError):
            libraries.keep_prose(folder, "ada", [passage("lamp")], by="", kind="own")
        with self.assertRaises(LibraryError):
            libraries.keep_prose(folder, "Ada Marsh", [passage("lamp")], by="Ada Marsh", kind="own")
        self.assertFalse((folder / "prose").exists())


class CommandTest(InFolder):
    def setUp(self):
        super().setUp()
        home = mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home")})
        home.start()
        self.addCleanup(home.stop)
        self.library = write_library(self.folder / "library",
                                     personas={"ada": {"name": "Ada Marsh", "bio": "Keeps the light at Gull Rock."},
                                               "otto-finch": {"name": "Otto Finch"}})
        (self.folder / "texts").mkdir()
        (self.folder / "texts/log.txt").write_text(passage("lamp") + "\n\n" + passage("tide"), encoding="utf-8")
        (self.folder / "texts/letters.md").write_text(passage("gull"), encoding="utf-8")

    def keep(self, *more):
        return run("library", "prose", "ada", str(self.folder / "texts"), "--by", "Ada Marsh", "--kind", "own",
                   "--library", str(self.library), *more)

    def test_prose_is_put_into_a_library_from_a_folder_of_texts(self):
        status, out, err = self.keep("--count", "2")
        self.assertEqual((status or 0, err), (0, ""))
        self.assertIn("ada: 2 passages in prose/ada, chosen from 2 texts", out)
        self.assertIn("nothing says how they write yet", out)
        self.assertEqual(sorted(one.name for one in (self.library / "prose/ada").iterdir()), ["01.txt", "02.txt"])

    def test_a_model_can_say_how_they_write(self):
        writer = Says("You write short.")
        with mock.patch("constructive_media.text.writer", return_value=writer):
            status, out, _ = self.keep("--describe", "--json")
        self.assertEqual(status or 0, 0)
        self.assertTrue(json.loads(out)["described"])
        self.assertEqual((self.library / "prose/ada/style.md").read_text(), "You write short.\n")

    def test_what_is_not_there_and_what_is_too_short_are_refused(self):
        status, _, err = run("library", "prose", "ada", str(self.folder / "nowhere"), "--by", "Ada Marsh", "--kind",
                             "own", "--library", str(self.library))
        self.assertEqual(status, 2)
        self.assertIn("no file or folder", err)
        (self.folder / "short.txt").write_text("Only a few words are written in this one.", encoding="utf-8")
        status, _, err = run("library", "prose", "ada", str(self.folder / "short.txt"), "--by", "Ada Marsh",
                             "--kind", "own", "--library", str(self.library))
        self.assertEqual(status, 1)
        self.assertIn("120 words or more", err)

    def test_a_script_is_written_as_a_persona_and_as_two(self):
        self.keep()
        self.assertEqual(run("library", "add", str(self.library))[0] or 0, 0)
        writer = Says("The fog came in.\n\nIt stayed.", "ADA MARSH: The fog came in.\nOTTO: I saw it.\nBEN: Me too.\n")
        out_file = self.folder / "fog.conv"
        with mock.patch("constructive_media.text.writer", return_value=writer):
            status, out, err = run("write", "ada", "the fog last night", "--title", "Fog")
            self.assertEqual(status, 0)
            self.assertEqual(out, "# Fog\n@characters\nADA: { persona: ada, name: Ada Marsh }\n---\n"
                                  "ADA: The fog came in.\nADA: It stayed.\n")
            self.assertIn("2 lines, 6 words, by a-model", err)
            status, out, _ = run("write", "ada,otto-finch", "the fog", "--out", str(out_file))
        self.assertEqual(status, 0)
        self.assertIn("no library holds prose for otto-finch", out)
        self.assertIn("1 line the model gave to nobody asked for", out)
        self.assertIn("OTTO_FINCH: I saw it.", out_file.read_text())
        self.assertIn("Keeps the light at Gull Rock.", writer.asked[0][0]["content"])
        self.assertEqual(run("conv", str(out_file))[0], 0)

    def test_somebody_no_library_knows_is_refused(self):
        status, _, err = run("write", "nobody", "the fog")
        self.assertEqual(status, 1)
        self.assertIn("no library added says who nobody is", err)
