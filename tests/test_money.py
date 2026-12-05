"""Money talk in a short's words: a raise, a round, burn, runway, a valuation, investors, a sum."""

import tempfile
import unittest
from pathlib import Path


class MoneyWords(unittest.TestCase):
    def test_each_kind_is_found(self):
        from constructive_media import money

        cases = {
            "We raised $2M last spring.": ["a raise", "a sum of money"],
            "We are raising a seed round now.": ["a raise", "a round"],
            "Fundraising takes a quarter.": ["a raise"],
            "Our burn is low and the runway is long.": ["burn", "runway"],
            "At a valuation nobody believed.": ["a valuation"],
            "Our investors asked for it.": ["investors"],
            "It cost two million dollars.": ["a sum of money"],
            "Series B next year, pre-seed done.": ["a round", "a round"],
            "They were burning cash.": ["burn"],
            "We give 10,000 free credits and a 40k matching grant.": ["a grant or credits", "a grant or credits"],
            "So it's a 50k package.": ["a grant or credits"],
        }
        for text, kinds in cases.items():
            with self.subTest(text=text):
                self.assertEqual([found.kind for found in money.found(text)], kinds)

    def test_everyday_words_are_not_money(self):
        from constructive_media import money

        for text in ("Raise your hand if you use a database.", "The next round of drinks is on us.",
                     "We round the numbers down.", "A burn mark on the table.", "It raised a question.",
                     "Thanks to the 3 credits in the film.", "We ran 2,000 tests a day."):
            with self.subTest(text=text):
                self.assertEqual(money.found(text), [])

    def test_a_script_is_warned_of_line_by_line(self):
        from constructive_media.shorts import money_notes

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\n"
                              "A[start:1, end:4]: We build the parser first.\n"
                              "A[start:5, end:9]: Then we closed our seed round at a fair valuation.\n",
                              encoding="utf-8")
            notes = money_notes(script)
        self.assertEqual(len(notes), 1)
        self.assertIn('"seed round", "valuation"', notes[0])
        self.assertIn("a round, a valuation", notes[0])


class GradeSaid(unittest.TestCase):
    def test_the_report_names_the_grade_or_its_absence(self):
        from constructive_media.cli.shorts import grade_said

        self.assertEqual(grade_said({"lines": 3, "graded": []}), "no grade")
        every = [{"line": n, "log": True, "saturation": 1.1} for n in (5, 6, 7)]
        self.assertEqual(grade_said({"lines": 3, "graded": every}), "grade log, saturation 1.1")
        self.assertEqual(grade_said({"lines": 4, "graded": every}), "grade log, saturation 1.1 on 3 of 4 lines")
        mixed = [{"line": 5, "log": True}, {"line": 6, "lut": "show.cube"}]
        self.assertEqual(grade_said({"lines": 2, "graded": mixed}), "grades log on 1 of 2 lines; lut show.cube on 1 of 2 lines")


if __name__ == "__main__":
    unittest.main()
