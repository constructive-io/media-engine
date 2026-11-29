"""A story is read for lines that are the making of it and not the story."""

import tempfile
import unittest
from pathlib import Path

from constructive_media import proof
from constructive_media.cli import main

STORY = """title: Ada Marsh
persona: narrator

[slide born]
NARRATOR: Ada Marsh was born in Hull in the spring of nineteen twenty-one.
NARRATOR: Her father kept the light at Spurn Point <slide born step:2> for thirty years.
[slide married]
NARRATOR (warm): She married Tom Reeve at Saint Mary's in nineteen forty-six.
"""


class Reading(unittest.TestCase):
    def kinds(self, text):
        return [kind for kind, _ in proof.read(text)]

    def test_a_plain_line_of_story_is_left_alone(self):
        for line in ("Ada Marsh was born in Hull in the spring of nineteen twenty-one.",
                     "She kept a record shop on the high street, and a map of the coast above the till.",
                     "He said he would be back by Christmas.",
                     "The rest is mine to tell."):
            self.assertEqual(self.kinds(line), [], line)

    def test_the_research_talking_is_found(self):
        for line in ("No record I have found says when she took the light over.",
                     "The family tree says Whitby.",
                     "Her obituary says Hull.",
                     "According to the census she was a weaver.",
                     "The records disagree about the year."):
            self.assertIn(proof.WORKINGS, self.kinds(line), line)

    def test_a_doubt_is_found(self):
        for line in ("Where she went to school, I can't tell you.",
                     "Where she is buried is not settled.",
                     "Why she stayed, nobody wrote down.",
                     "She was probably a weaver."):
            self.assertIn(proof.DOUBT, self.kinds(line), line)

    def test_the_film_talking_about_itself_is_found(self):
        for line in ("So there is no pin on the map for it.", "As you can see, the house is small."):
            self.assertIn(proof.ITSELF, self.kinds(line), line)

    def test_only_what_is_said_is_read_from_a_script(self):
        lines = proof.said(STORY)
        self.assertEqual([number for number, _ in lines], [5, 6, 8])
        self.assertEqual(lines[1][1], "Her father kept the light at Spurn Point for thirty years.")

    def test_only_what_is_shown_is_read_from_a_page(self):
        page = ('<style>p { color: red }</style>\n<article>\n<h2>Born</h2>\n'
                '<p>Hull, <em>in spring</em>.</p>\n<cite>register of births</cite>\n</article>\n'
                '<script>var unknown = "no record";</script>')
        self.assertEqual(proof.shown(page), [(3, "Born"), (4, "Hull, in spring."), (5, "register of births")])


class Scoring(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.script = self.folder / "story.conv"

    def test_a_clean_story_scores_a_hundred_and_passes(self):
        self.script.write_text(STORY)
        result = proof.proof([self.script])
        self.assertEqual((result.lines, result.flagged, result.score), (3, 0, 100))
        self.assertEqual(main(["proof", str(self.script)]), 0)

    def test_one_line_in_four_that_is_not_story_scores_seventy_five_and_fails(self):
        self.script.write_text(STORY + "NARRATOR: Where she is buried is not settled, and no record says.\n")
        result = proof.proof([self.script])
        self.assertEqual((result.lines, result.flagged, result.score), (4, 1, 75))
        self.assertEqual({found.kind for found in result.findings}, {proof.WORKINGS, proof.DOUBT})
        self.assertEqual(result.findings[0].line, 9)
        self.assertEqual(main(["proof", str(self.script)]), 1)
        self.assertEqual(main(["proof", str(self.script), "--pass", "70"]), 0)

    def test_the_page_is_read_too(self):
        self.script.write_text(STORY)
        (self.folder / "index.html").write_text('<article><p>Born in Hull.</p><cite class="open">no record named</cite></article>')
        result = proof.proof([self.script], self.folder)
        self.assertEqual((result.lines, result.flagged), (5, 1))
        self.assertTrue(result.findings[0].where.endswith("index.html"))

    def test_a_script_that_is_not_there_is_an_error_not_a_pass(self):
        self.assertEqual(main(["proof", str(self.folder / "none.conv")]), 2)


if __name__ == "__main__":
    unittest.main()
