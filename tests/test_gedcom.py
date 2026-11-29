"""A life read out of a family tree file: only what the file says, and how well it is known."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from constructive_media import gedcom
from constructive_media.gedcom import GedcomError

from .test_cli import run

TREE = """0 HEAD
1 SOUR Lighthouse Trees
1 DATE 3 MAR 2020
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ada /Marsh/
1 NAME Ada Field /Marsh/
1 SEX F
1 BIRT
2 DATE 3 MAY 1921
2 PLAC Hull, England
2 SOUR @S1@
3 PAGE Volume 9d, page 211
2 SOUR @S2@
1 OCCU Keeper of the light
2 DATE 1946
2 PLAC Spurn Point, England
2 NOTE Took the light over
3 CONT from her father.
1 RESI
2 DATE ABT 1950
2 PLAC Spurn Point, England
1 DEAT
2 DATE 12 OCT 1988
2 PLAC Hull, England
2 SOUR @S2@
1 FAMC @F1@
1 FAMS @F2@
0 @I2@ INDI
1 NAME Otto /Marsh/
1 SEX M
1 BIRT
2 DATE 1890
1 OCCU Keeper of the light
1 DEAT
2 DATE BEF 1946
1 FAMS @F1@
0 @I3@ INDI
1 NAME Nell /Field/
1 SEX F
1 FAMS @F1@
0 @I4@ INDI
1 NAME Tom /Reed/
1 SEX M
1 FAMS @F2@
0 @I5@ INDI
1 NAME Wren /Reed/
1 SEX F
1 BIRT
2 DATE 1952
1 FAMC @F2@
0 @I6@ INDI
1 NAME Ada /Marsh/
1 BIRT
2 DATE 1860
1 DEAT
2 DATE 1901
0 @I7@ INDI
1 NAME Hal /Marsh/
1 BIRT
2 DATE 1924
1 FAMC @F1@
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I3@
1 CHIL @I1@
1 CHIL @I7@
0 @F2@ FAM
1 HUSB @I4@
1 WIFE @I1@
1 CHIL @I5@
1 MARR
2 DATE 1949
2 PLAC Hull, England
0 @S1@ SOUR
1 TITL Register of Births
0 @S2@ SOUR
1 TITL Parish book of Saint Mary
0 TRLR
"""
TODAY = date(2020, 1, 1)


class ReadingTest(unittest.TestCase):
    def setUp(self):
        self.tree = gedcom.parse(TREE)

    def test_everybody_and_every_family_is_read(self):
        self.assertEqual(len(self.tree.people), 7)
        self.assertEqual(len(self.tree.families), 2)
        self.assertEqual(self.tree.made, "3 MAR 2020")
        ada = self.tree.people["@I1@"]
        self.assertEqual(ada.names, ["Ada Marsh", "Ada Field Marsh"])
        self.assertEqual([one.name for one in self.tree.parents(ada)], ["Otto Marsh", "Nell Field"])
        self.assertEqual([one.name for one in self.tree.siblings(ada)], ["Hal Marsh"])

    def test_what_a_thing_is_known_from_is_kept_with_where_in_it(self):
        born = self.tree.people["@I1@"].born
        self.assertEqual(born.sources, ("Register of Births: Volume 9d, page 211", "Parish book of Saint Mary"))
        self.assertEqual(born.place, "Hull, England")

    def test_a_note_carried_over_lines_is_joined(self):
        work = self.tree.people["@I1@"].one("OCCU")
        self.assertEqual(work.note, "Took the light over from her father.")

    def test_dates_are_understood_as_far_as_they_go(self):
        self.assertEqual(gedcom.when("3 MAY 1921").said(), "3 May 1921")
        self.assertEqual(gedcom.when("ABT 1950").said(), "about 1950")
        self.assertEqual(gedcom.when("BEF 1946").said(), "before 1946")
        self.assertEqual(gedcom.when("BET 1900 AND 1910").said(), "between 1900 and 1910")
        self.assertEqual(gedcom.when("MAY 1970").said(), "May 1970")
        self.assertEqual(gedcom.when("").year, None)
        self.assertEqual(gedcom.when("the year of the flood").said(), "the year of the flood")
        self.assertLess(gedcom.when("1949").order, gedcom.when("JAN 1949").order)

    def test_somebody_is_found_by_name_year_or_id(self):
        self.assertEqual(gedcom.find(self.tree, "Otto").id, "@I2@")
        self.assertEqual(gedcom.find(self.tree, "I5").name, "Wren Reed")
        self.assertEqual(gedcom.find(self.tree, "ada marsh 1921").id, "@I1@")
        self.assertEqual(gedcom.find(self.tree, "Ada Field").id, "@I1@")

    def test_two_who_share_a_name_are_both_said(self):
        with self.assertRaises(GedcomError) as raised:
            gedcom.find(self.tree, "Ada Marsh")
        self.assertIn("2 people", str(raised.exception))
        self.assertIn("I6", str(raised.exception))
        with self.assertRaises(GedcomError):
            gedcom.find(self.tree, "Nobody Here")

    def test_who_is_taken_to_be_living(self):
        people = self.tree.people
        self.assertFalse(people["@I1@"].living(TODAY))          # a death is written
        self.assertTrue(people["@I5@"].living(TODAY))           # born 1952, no death
        self.assertTrue(people["@I3@"].living(TODAY))           # nothing written: not known, so taken to be
        self.assertFalse(people["@I6@"].living(TODAY))
        self.assertTrue(people["@I7@"].living(TODAY))
        self.assertFalse(people["@I7@"].living(date(2030, 1, 1)))   # born too long ago to be

    def test_what_is_not_a_family_tree_is_said(self):
        with self.assertRaises(GedcomError):
            gedcom.parse("hello\n")
        with self.assertRaises(GedcomError):
            gedcom.parse("0 HEAD\n0 TRLR\n")
        with self.assertRaises(GedcomError) as raised:
            gedcom.parse("0 HEAD\n2 DATE 1900\n")
        self.assertIn("line 2", str(raised.exception))


class SheetTest(unittest.TestCase):
    def setUp(self):
        self.tree = gedcom.parse(TREE)
        self.ada = self.tree.people["@I1@"]

    def test_a_life_is_put_in_order_with_what_is_around_it(self):
        said = [row[1] for row in gedcom.timeline(self.tree, self.ada)]
        self.assertEqual(said, [
            "born in Hull, England",
            "their father, Otto Marsh, died",
            "worked as Keeper of the light, in Spurn Point, England",
            "married Tom Reed in Hull, England",
            "lived in Spurn Point, England",
            "their child Wren Reed was born",
            "died in Hull, England",
        ])

    def test_every_line_says_how_many_records_are_behind_it(self):
        sheet = gedcom.sheet(self.tree, self.ada, today=TODAY)
        self.assertIn("- **3 May 1921**: born in Hull, England. [2 records]", sheet)
        self.assertIn("  - From: Register of Births: Volume 9d, page 211", sheet)
        self.assertIn("- **1946**, aged about 25: worked as Keeper of the light, in Spurn Point, England. "
                      "[no record named]", sheet)
        self.assertIn("  - The file notes: Took the light over from her father.", sheet)
        self.assertIn("- **12 October 1988**, aged about 67: died in Hull, England. [1 record]", sheet)

    def test_where_they_come_from_and_the_family_they_made(self):
        sheet = gedcom.sheet(self.tree, self.ada, today=TODAY)
        self.assertIn("- Their father: Otto Marsh, born 1890, died before 1946.", sheet)
        self.assertIn("  - Worked as: Keeper of the light.", sheet)
        self.assertIn("- With Tom Reed, may be living. Married 1949.", sheet)
        self.assertIn("  - Child: Wren Reed, born 1952, may be living.", sheet)
        self.assertIn("## Brothers and sisters", sheet)

    def test_the_living_are_named_at_the_top(self):
        sheet = gedcom.sheet(self.tree, self.ada, today=TODAY)
        self.assertIn("**May be living:** Nell Field, Hal Marsh, Tom Reed, Wren Reed.", sheet)
        self.assertNotIn("May be living:** Ada", sheet)
        self.assertNotIn("**May be living:**", gedcom.sheet(self.tree, self.tree.people["@I6@"], today=TODAY))

    def test_what_the_file_does_not_say_is_said(self):
        sheet = gedcom.sheet(self.tree, self.tree.people["@I3@"], today=TODAY)
        self.assertIn("- When they were born.", sheet)
        self.assertIn("- Who their parents were.", sheet)
        self.assertIn("- When they and Otto Marsh married.", sheet)
        self.assertIn("- What work they did.", sheet)
        self.assertIn("What they were like", sheet)
        ada = gedcom.sheet(self.tree, self.ada, today=TODAY)
        self.assertNotIn("- When they were born.", ada)
        self.assertIn("no record is named for them", ada)

    def test_how_far_back_it_goes_is_chosen(self):
        wren = self.tree.people["@I5@"]
        self.assertIn("Their mother's father: Otto Marsh", gedcom.sheet(self.tree, wren, today=TODAY))
        self.assertNotIn("Otto Marsh", gedcom.sheet(self.tree, wren, generations=1, today=TODAY))

    def test_what_was_told_is_kept_apart_from_what_is_recorded(self):
        sheet = gedcom.sheet(self.tree, self.ada, more=(("her daughter", "She sang while she wound the clock."),),
                             today=TODAY)
        told = sheet.index("## What was told: her daughter")
        self.assertGreater(told, sheet.index("## What the file does not say"))
        self.assertIn("This is not from the file.", sheet[told:])
        self.assertIn("She sang while she wound the clock.", sheet[told:])


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = Path(self.folder.name) / "tree.ged"
        self.file.write_text(TREE, encoding="utf-8")

    def test_with_no_name_everybody_is_listed(self):
        status, out, _ = run("life", str(self.file))
        self.assertEqual(status, 0)
        self.assertIn("Otto Marsh (1890 to 1946)", out)
        self.assertIn("7 people.", out)
        status, out, _ = run("life", str(self.file), "--json")
        self.assertEqual(len(json.loads(out)["people"]), 7)

    def test_a_life_is_written_to_a_file_with_what_was_told(self):
        told = Path(self.folder.name) / "her-daughter.md"
        told.write_text("She sang while she wound the clock.\n", encoding="utf-8")
        out_file = Path(self.folder.name) / "ada.md"
        status, out, _ = run("life", str(self.file), "Ada Marsh 1921", "--with", str(told), "--out", str(out_file))
        self.assertEqual(status, 0)
        self.assertIn("the life of Ada Marsh, 7 things in order", out)
        self.assertNotIn("living", out)
        sheet = out_file.read_text(encoding="utf-8")
        self.assertIn("## What was told: her daughter", sheet)
        self.assertTrue(sheet.startswith("# The life of Ada Marsh, as the family tree has it"))

    def test_records_found_since_are_kept_apart_from_the_file_and_from_what_was_told(self):
        found = Path(self.folder.name) / "the-harbour-log.md"
        found.write_text("- Lit the lamp late, 4 March 1947 (harbour log, page 12).\n", encoding="utf-8")
        told = Path(self.folder.name) / "her-daughter.md"
        told.write_text("She sang.\n", encoding="utf-8")
        status, out, _ = run("life", str(self.file), "I1", "--records", str(found), "--with", str(told))
        self.assertEqual(status, 0)
        recorded, remembered = out.index("## What else is recorded: the harbour log"), out.index("## What was told")
        self.assertLess(recorded, remembered)
        self.assertIn("It is from records found since", out[recorded:remembered])
        self.assertIn("page 12", out[recorded:remembered])

    def test_a_living_person_is_noted(self):
        out_file = Path(self.folder.name) / "wren.md"
        status, out, _ = run("life", str(self.file), "Wren", "--out", str(out_file))
        self.assertEqual(status, 0)
        self.assertIn("theirs to agree to", out)
        status, out, _ = run("life", str(self.file), "Wren", "--json")
        self.assertTrue(json.loads(out)["living"])

    def test_what_goes_wrong_is_said_plainly(self):
        status, _, err = run("life", str(self.file), "Ada Marsh")
        self.assertEqual(status, 1)
        self.assertIn("2 people in the file answer to", err)
        status, _, err = run("life", str(Path(self.folder.name) / "none.ged"))
        self.assertEqual(status, 1)
        self.assertIn("there is no file", err)


if __name__ == "__main__":
    unittest.main()
