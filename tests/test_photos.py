"""Photographs: dated, their faces named and suggested, put in order and put back.

The pictures are made here, with Pillow. Faces are "found" by a stand-in
finder that reads who is in a picture from its file name, so the grouping,
naming and suggesting are tested on known people without a model.
"""

import importlib.util
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from constructive_media.photos import dates, organize, sorting

from .support import DatabaseTest

HAVE = all(importlib.util.find_spec(name) for name in ("PIL", "numpy"))
needs_pictures = unittest.skipUnless(HAVE, "numpy and pillow are needed")


def picture(path: Path, colour=(120, 90, 60), size=(64, 48), taken: str | None = None, turned: int | None = None) -> Path:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, colour)
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    if turned:
        exif[0x0112] = turned
    image.save(path, "JPEG", exif=exif.tobytes())
    return path


class NamesTest(unittest.TestCase):
    def test_a_phone_names_a_file_with_the_moment(self):
        found = dates.from_name("IMG_20050612_143005")
        self.assertEqual((found.at, found.precision, found.source), (datetime(2005, 6, 12, 14, 30, 5), "time", "filename"))
        self.assertEqual(dates.from_name("2005-06-12 party").precision, "day")

    def test_a_camera_number_is_not_a_year(self):
        self.assertIsNone(dates.from_name("DSC01987"))
        self.assertIsNone(dates.from_name("IMG_2005"))

    def test_a_year_or_decade_said_in_words_dates_a_file(self):
        circa = dates.from_name("Marjorie Circa 1954 East Tawas")
        self.assertEqual((circa.at, circa.precision), (datetime(1954, 1, 1), "year"))
        self.assertEqual(dates.from_name("grandpa ca. 1931").at.year, 1931)
        self.assertEqual(dates.from_name("c1960 beach").at.year, 1960)
        self.assertEqual(dates.from_name("kitchen 1950s").precision, "decade")
        self.assertIsNone(dates.from_name("pic1954"))

    def test_a_folder_says_as_much_as_it_says(self):
        cases = {
            "1987-12 Christmas": (datetime(1987, 12, 1), "month"),
            "Dec 1987": (datetime(1987, 12, 1), "month"),
            "Summer 1992": (datetime(1992, 1, 1), "year"),
            "1980s": (datetime(1980, 1, 1), "decade"),
            "Grandma's 70s": (datetime(1970, 1, 1), "decade"),
        }
        for name, (at, precision) in cases.items():
            with self.subTest(folder=name):
                found = dates.from_name(name, "folder")
                self.assertEqual((found.at, found.precision), (at, precision))
        self.assertIsNone(dates.from_name("Beach trip", "folder"))

    def test_a_person_writes_dates_their_own_way(self):
        self.assertEqual(dates.parse("1987-12-25 18:30").precision, "time")
        self.assertEqual(dates.parse("1987").label(), "1987")
        self.assertEqual(dates.parse("Dec 1987").label(), "1987-12")
        self.assertEqual(dates.parse("1980s").source, "person")
        with self.assertRaises(ValueError):
            dates.parse("a while ago")

    def test_a_clock_never_set_is_no_date(self):
        self.assertIsNone(dates.camera_time("1980:01:01 00:00:00"))
        self.assertIsNone(dates.camera_time("    :  :     :  :  "))
        self.assertEqual(dates.camera_time("2005:06:12 14:30:00\x00"), datetime(2005, 6, 12, 14, 30))


@needs_pictures
class DescribeTest(unittest.TestCase):
    def test_the_camera_date_and_the_right_way_up(self):
        with tempfile.TemporaryDirectory() as folder:
            path = picture(Path(folder) / "a" / "b" / "c" / "d" / "DSC0001.jpg", size=(60, 40), taken="2005:06:12 14:30:00", turned=6)
            facts = dates.describe(path)
        self.assertEqual((facts.width, facts.height), (40, 60))
        self.assertEqual((facts.when.at, facts.when.source), (datetime(2005, 6, 12, 14, 30), "camera"))

    def test_a_folder_that_names_another_year_is_believed_over_the_camera(self):
        with tempfile.TemporaryDirectory() as folder:
            # Deep enough that the random name of the folder made for the test, which can
            # look like a year ("tmpx1987ab"), is past the folders a date is looked for in.
            folder = Path(folder) / "a" / "b" / "c"
            scan = picture(Path(folder) / "Christmas 1987" / "scan.jpg", taken="2011:03:02 10:00:00")
            right = picture(Path(folder) / "2005" / "DSC0002.jpg", taken="2006:01:02 10:00:00")
            loose = picture(Path(folder) / "loose" / "IMG_19991231_235959.jpg")
            self.assertEqual(dates.describe(scan).when.label(), "1987")
            self.assertEqual(dates.describe(right).when.source, "camera")
            self.assertEqual(dates.describe(loose).when.source, "filename")

    def test_with_nothing_else_the_files_own_day(self):
        with tempfile.TemporaryDirectory() as folder:
            path = picture(Path(folder) / "a" / "b" / "c" / "d" / "untitled.jpg")  # four folders: past the temporary one
            self.assertEqual(dates.describe(path).when.source, "file")


class PatternTest(unittest.TestCase):
    def fill(self, pattern, **changes):
        values = dict(at=datetime(2005, 6, 12, 14, 30), precision="time", people=["Ada", "Ben"],
                      path=Path("/photos/Trip/DSC0001.JPG"), camera="Canon")
        values.update(changes)
        return organize.fill(pattern, **values)

    def test_a_pattern_is_filled_in(self):
        self.assertEqual(self.fill(organize.DEFAULT_COPY), "2005/2005-06-12 Ada and Ben DSC0001")
        self.assertEqual(self.fill("{folder}/{date} {time} {camera}"), "Trip/2005-06-12 1430 Canon")

    def test_a_date_the_name_begins_with_is_not_said_twice(self):
        named = dict(path=Path("/photos/1945-07-19-bronze-star.jpg"), at=datetime(1945, 7, 19), precision="day", people=[])
        self.assertEqual(self.fill("{date} {name}", **named), "1945-07-19 bronze-star")
        self.assertEqual(self.fill("{date} {name}", **{**named, "at": datetime(1945, 7, 20)}),
                         "1945-07-20 1945-07-19-bronze-star")
        self.assertEqual(self.fill("{name}", path=Path("/p/20050612_143005.jpg")), "20050612_143005")

    def test_first_names_and_the_id_make_a_sorted_name(self):
        name = self.fill(sorting.SORT_PATTERN, first=["Ada", "Ben", "Cy", "Dee", "Eve"], photo_id="9f2c41ab07")
        self.assertEqual(name, "2005/2005-06-12-Ada-Ben-Cy-+2-9f2c41ab07")
        self.assertEqual(self.fill(sorting.SORT_PATTERN, at=None, precision=None, first=[], photo_id="9f2c41ab07"),
                         "undated/undated-9f2c41ab07")
        self.assertEqual(self.fill(sorting.SORT_PATTERN, at=datetime(1950, 1, 1), precision="decade", first=["Ada"],
                                   photo_id="9f2c41ab07"), "1950s/1950s-Ada-9f2c41ab07")

    def test_a_person_is_called_by_a_first_word_fit_for_a_file(self):
        self.assertEqual(sorting.short_name("Ada Joy Example"), "Ada")
        self.assertEqual(sorting.short_name("John Essex (Ada's brother)"), "John")
        self.assertEqual(sorting.short_name("(the baby)"), "Someone")
        self.assertEqual(sorting.id_in_name(Path("2005-06-12-Ada-9f2c41ab07.jpg")), "9f2c41ab07")
        self.assertIsNone(sorting.id_in_name(Path("DSC01987.jpg")))

    def test_what_is_not_known_is_left_out_tidily(self):
        self.assertEqual(self.fill(organize.DEFAULT_COPY, at=None, precision=None, people=[]), "undated/undated DSC0001")
        self.assertEqual(self.fill("{year}/{month}-{day} {name}", at=datetime(1980, 1, 1), precision="decade"),
                         "1980s/DSC0001")

    def test_many_people_are_counted_and_odd_characters_made_safe(self):
        self.assertEqual(organize.people_words(["A", "B", "C", "D", "E"]), "A, B +3")
        self.assertEqual(self.fill("{people}", people=["Ada: the elder"]), "Ada- the elder")

    def test_an_unknown_word_is_named(self):
        with self.assertRaises(organize.OrganizeError) as raised:
            self.fill("{place}")
        self.assertIn("{people}", str(raised.exception))


class _Finder:
    """Finds one face per person named in the file name (ada-ben-1.jpg), each person's numbers their own."""

    name = "test"
    model = "test-faces"

    def find(self, images, confidence=0.6):
        import numpy as np

        from constructive_media.faces import Face

        found = []
        for path in images:
            people = [part for part in Path(path).stem.split("-") if not part.isdigit()]
            faces = []
            for n, who in enumerate(people):
                rng = np.random.default_rng(sum(map(ord, who)))
                centre = rng.normal(size=128)
                noise = np.random.default_rng(sum(map(ord, Path(path).name)) + n).normal(scale=0.08, size=128)
                vector = centre / np.linalg.norm(centre) + noise
                x = 0.05 + n * 0.3
                faces.append(Face(x=x, y=0.2, w=0.2, h=0.25, score=0.95,
                                  landmarks=(x + 0.05, 0.3, x + 0.15, 0.3, x + 0.1, 0.35, x + 0.06, 0.4, x + 0.14, 0.4),
                                  embedding=(vector / np.linalg.norm(vector)).astype(np.float32)))
            found.append(faces)
        return found


@needs_pictures
class CollectionTest(DatabaseTest):
    """A folder of family photographs, end to end."""

    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)
        files = ["ada-1", "ada-2", "ada-3", "ada-4", "ben-1", "ben-2", "ben-3", "ada-ben-1", "cy-1", "view-0"]
        for n, name in enumerate(files):
            # Every picture different, so each is its own file on record.
            picture(self.folder / "2005" / f"{name}.jpg", colour=(20 * n, 255 - 20 * n, 7 * n), size=(1000, 800),
                    taken=f"2005:0{1 + n % 9}:1{n % 9} 12:00:00")
        from constructive_media import photos

        self.added = photos.add(self.folder, using=_Finder())

    def faces_of(self, name):
        return [str(row[0]) for row in self.query(
            """SELECT f.id FROM media_image.faces f JOIN media.assets a ON a.id = f.asset_id
                WHERE a.path ~ %s ORDER BY a.path, f.idx""", (f"/{name}\\.jpg$",))]

    def test_every_photograph_is_dated_and_its_faces_kept(self):
        self.assertEqual((self.added.files, self.added.faces), (10, 11))
        rows = self.query("SELECT taken_source, count(*) FROM media_image.photos GROUP BY 1")
        self.assertEqual([tuple(row) for row in rows], [("camera", 10)])
        self.assertEqual(self.query("SELECT count(*) FROM media_image.photos WHERE looked_at IS NULL")[0][0], 0)

    def test_one_person_is_one_group(self):
        from constructive_media.faces import store

        groups = store.groups()
        sizes = sorted(group.faces for group in groups)
        self.assertEqual(sizes, [4, 5], sizes)

    def test_naming_one_face_offers_the_rest_and_a_refusal_is_remembered(self):
        from constructive_media.faces import store

        store.name_faces(self.faces_of("ada-1"), "Ada Example", new=True)
        self.assertEqual(store.suggest(), 4)
        suggested = {row[0] for row in self.query(
            "SELECT a.path FROM media_image.faces f JOIN media.assets a ON a.id = f.asset_id WHERE f.suggested_id IS NOT NULL")}
        self.assertEqual({Path(path).name for path in suggested}, {"ada-2.jpg", "ada-3.jpg", "ada-4.jpg", "ada-ben-1.jpg"})
        wrong = self.faces_of("ada-ben-1")[0]
        store.refuse([wrong])
        store.suggest()
        row = self.query("SELECT suggested_id IS NULL, array_length(not_ids, 1) FROM media_image.faces WHERE id = %s",
                         (wrong,))[0]
        self.assertEqual(tuple(row), (True, 1))

    def test_a_group_is_named_at_once_less_what_is_left_out(self):
        from constructive_media.faces import store

        ben = next(group for group in store.groups() if group.faces == 4)
        out = str(ben.face_ids[-1])
        self.assertEqual(store.name_group(ben.number, "Ben Example", new=True, leave_out=[out]), 3)
        self.assertEqual([(p.name, p.faces) for p in store.people()], [("Ben Example", 3)])
        self.assertIsNone(self.query("SELECT group_no FROM media_image.faces WHERE id = %s", (out,))[0][0])

    def test_looking_again_keeps_whose_each_face_is(self):
        from constructive_media.faces import store

        store.name_faces(self.faces_of("cy-1"), "Cy Example", new=True)
        store.look(again=True, using=_Finder())
        self.assertEqual([(p.name, p.faces) for p in store.people()], [("Cy Example", 1)])

    def test_a_face_the_model_missed_is_drawn_and_named(self):
        from constructive_media.faces import store

        [asset_id] = self.query("SELECT id FROM media.assets WHERE path ~ 'view-0'")[0]
        store.draw(asset_id, 0.1, 0.1, 0.2, 0.2, "Dee Example", new=True)
        rows = self.query("SELECT model, embedding IS NULL FROM media_image.faces WHERE asset_id = %s AND model = 'person'",
                          (asset_id,))
        self.assertEqual([tuple(row) for row in rows], [("person", True)])

    def test_a_date_a_person_gives_is_kept_and_can_be_taken_back(self):
        [[asset_id, path]] = self.query("SELECT id, path FROM media.assets WHERE path ~ 'cy-1'")
        dates.set_by_person([asset_id], dates.parse("Dec 1987"))
        dates.keep(asset_id, dates.describe(Path(path)))
        self.assertEqual(self.query("SELECT taken_source FROM media_image.photos WHERE asset_id = %s", (asset_id,))[0][0],
                         "person")
        dates.set_by_person([asset_id], None)
        self.assertEqual(self.query("SELECT taken_source FROM media_image.photos WHERE asset_id = %s", (asset_id,))[0][0],
                         "camera")

    def test_a_files_own_date_does_not_file_a_photograph(self):
        self.query("UPDATE media_image.photos SET taken_source = 'file' WHERE asset_id IN "
                   "(SELECT id FROM media.assets WHERE path ~ '/cy-1\\.jpg$') RETURNING 1")
        [move] = organize.plan(into=self.folder / "out", match="/cy-1\\.jpg$")
        self.assertEqual((move.target.parent.name, move.target.name), ("undated", "undated cy-1.jpg"))

    def sorted_into(self):
        """A sorted folder of the test's own, so the Duplicates beside it are the test's own too."""
        base = self.folder.parent / f"{self.folder.name}-out"
        if not base.exists():
            base.mkdir()
            self.addCleanup(__import__("shutil").rmtree, base, True)
        return base / "Sorted"

    def test_done_photographs_are_sorted_with_their_other_files_set_aside_and_put_back(self):
        from constructive_media import photos
        from constructive_media.faces import store

        twin = self.folder / "again" / "ada-ben-1.jpg"
        twin.parent.mkdir()
        twin.write_bytes((self.folder / "2005" / "ada-ben-1.jpg").read_bytes())
        photos.add(self.folder, using=_Finder())
        self.assertEqual(self.query("SELECT count(*) FROM media_image.copies")[0][0], 11)
        self.assertEqual(self.query("SELECT count(photo_id) FROM media_image.photos")[0][0], 10)

        store.name_faces(self.faces_of("ada-ben-1"), None)
        ada, ben = self.faces_of("ada-ben-1")
        store.name_faces([ada], "Ada Example", new=True)
        store.name_faces([ben], "Ben Example", new=True)
        self.assertIn(str(self.query("SELECT id FROM media.assets WHERE path ~ '2005/ada-ben-1'")[0][0]), sorting.ready())
        [[asset_id]] = self.query("SELECT id FROM media.assets WHERE path ~ '2005/ada-ben-1'")
        sorting.mark_done([asset_id])
        steps = sorting.plan(self.sorted_into())
        self.assertEqual([step.mode for step in steps], ["sort", "aside"])
        [[photo_id]] = self.query("SELECT photo_id FROM media_image.photos WHERE asset_id = %s", (asset_id,))
        self.assertEqual(steps[0].target.name, f"2005-08-17-Ada-Ben-{photo_id}.jpg")
        self.assertFalse(self.sorted_into().exists(), "a plan changes nothing")

        done = sorting.apply(steps, self.sorted_into())
        self.assertEqual((done.sorted, done.aside, done.failed), (1, 1, []))
        self.assertTrue((self.sorted_into() / "2005" / steps[0].target.name).exists())
        self.assertTrue((self.sorted_into().parent / sorting.DUPLICATES / "2005" / steps[0].target.name).exists())
        self.assertFalse(twin.exists())
        self.assertEqual(sorting.plan(self.sorted_into()), [], "a sorted photograph is not sorted twice")

        # Naming someone else in it renames it where it is.
        store.name_faces([ben], "Cy Example", new=True)
        [step] = sorting.stale()
        self.assertEqual((step.mode, step.target.name), ("rename", f"2005-08-17-Ada-Cy-{photo_id}.jpg"))
        self.assertEqual(sorting.apply([step]).renamed, 1)

        for _ in range(2):
            organize.undo()
        self.assertTrue((self.folder / "2005" / "ada-ben-1.jpg").exists())
        self.assertTrue(twin.exists())
        self.assertEqual(self.query("SELECT sorted_into FROM media_image.photos WHERE asset_id = %s", (asset_id,))[0][0], None)
        self.assertEqual(self.query("SELECT count(*) FROM media_image.copies WHERE path ~ 'sorted|Duplicates'")[0][0], 0)

    def test_a_short_name_is_used_in_file_names(self):
        from constructive_media.faces import store

        store.name_faces(self.faces_of("cy-1"), "Cyril Example", new=True)
        [[asset_id]] = self.query("SELECT id FROM media.assets WHERE path ~ 'cy-1'")
        person = self.query("SELECT id FROM media.personas WHERE name = 'Cyril Example'")[0][0]
        self.assertEqual(sorting.set_short_name(person, "Cy E"), "Cy-E")
        [step] = sorting.plan(self.sorted_into(), [asset_id])
        self.assertIn("-Cy-E-", step.target.name)
        with self.assertRaises(sorting.SortError):
            sorting.set_short_name(person, "Cy/E")
        self.assertEqual(sorting.set_short_name(person, None), "Cyril")

    def test_what_a_person_said_is_exported_and_put_back_by_hash(self):
        from constructive_media.faces import store

        store.name_faces(self.faces_of("ada-1"), "Ada Example", new=True)
        [[asset_id]] = self.query("SELECT id FROM media.assets WHERE path ~ '/ada-1'")
        dates.set_by_person([asset_id], dates.parse("1987"))
        sorting.mark_done([asset_id])
        out = self.folder / "tags.jsonl"
        self.assertEqual(sorting.export(out), 1)
        lines = out.read_text().splitlines()
        self.assertEqual(json.loads(lines[0])["people"], [{"name": "Ada Example"}])
        entry = json.loads(lines[1])
        self.assertEqual((entry["done"], entry["date"]["precision"], entry["faces"][0]["who"]), (True, "year", "Ada Example"))

        store.name_faces(self.faces_of("ada-1"), None)
        sorting.mark_done([asset_id], False)
        dates.set_by_person([asset_id], None)
        done = sorting.import_(out)
        self.assertEqual((done.photos, done.unknown, done.named, done.drawn), (1, 0, 1, 0))
        row = self.query("SELECT done_at IS NOT NULL, taken_source FROM media_image.photos WHERE asset_id = %s", (asset_id,))[0]
        self.assertEqual(tuple(row), (True, "person"))

    def test_a_sorted_file_changed_elsewhere_is_found_again_by_its_id(self):
        [[asset_id, path]] = self.query("SELECT id, path FROM media.assets WHERE path ~ 'view-0'")
        [[photo_id]] = self.query("SELECT photo_id FROM media_image.photos WHERE asset_id = %s", (asset_id,))
        changed = self.folder / "elsewhere" / f"1999-{photo_id}.jpg"
        changed.parent.mkdir()
        picture(changed, colour=(1, 2, 3), size=(1000, 800))
        Path(path).unlink()
        self.assertTrue(sorting.reconnect(changed))
        self.assertEqual(self.query("SELECT path FROM media.assets WHERE id = %s", (asset_id,))[0][0], str(changed.resolve()))
        self.assertFalse(sorting.reconnect(changed), "only once")

    def test_copies_are_made_and_taken_away_again(self):
        from constructive_media.faces import store

        store.name_faces(self.faces_of("ada-1"), "Ada Example", new=True)
        into = self.folder / "in order"
        moves = organize.plan(into=into)
        self.assertEqual(len(moves), 10)
        self.assertFalse(into.exists(), "a plan changes nothing")
        done = organize.apply(moves)
        self.assertEqual((done.moved, done.failed), (10, []))
        made = sorted(str(path.relative_to(into)) for path in into.rglob("*.jpg"))
        self.assertIn("2005/2005-01-10 Ada Example ada-1.jpg", made)
        self.assertTrue((self.folder / "2005" / "ada-1.jpg").exists(), "the original stays")
        batch, undone, failed = organize.undo()
        self.assertEqual((undone, failed), (10, []))
        self.assertEqual(list(into.rglob("*.jpg")), [])

    def test_a_rename_moves_the_record_with_the_file_and_is_put_back(self):
        moves = organize.plan(into=None, rename=True, match="/ben-1\\.jpg$")
        self.assertEqual([m.target.name for m in moves], ["2005-05-14 ben-1.jpg"])
        organize.apply(moves, rename=True)
        self.assertTrue((self.folder / "2005" / "2005-05-14 ben-1.jpg").exists())
        self.assertTrue(self.query("SELECT path FROM media.assets WHERE id = %s", (moves[0].asset_id,))[0][0]
                        .endswith("2005-05-14 ben-1.jpg"))
        organize.undo()
        self.assertTrue((self.folder / "2005" / "ben-1.jpg").exists())
        with self.assertRaises(organize.OrganizeError):
            organize.undo()

    def test_a_file_is_never_written_over(self):
        moves = organize.plan(into=None, rename=True, pattern="same", match="ada-[12]")
        self.assertEqual(sorted(m.target.name for m in moves), ["same (2).jpg", "same.jpg"])

    def test_the_page_answers_what_it_is_asked(self):
        from constructive_media.photos.serve import Photos

        server = Photos(port=0)
        self.addCleanup(server._server.server_close)
        summary = server.get("/api/summary", {})
        self.assertEqual((summary["photos"], summary["faces"]), (10, 11))
        page = server.get("/api/photos", {"limit": "3"})
        self.assertEqual((page["total"], len(page["photos"])), (10, 3))
        photo = server.get(f"/api/photo/{page['photos'][0]['id']}", {})
        self.assertEqual(len(photo["faces"]), 1)
        answer = server.post("/api/name", {"faces": [photo["faces"][0]["id"]], "who": "Ada Example", "new": True})
        self.assertEqual(answer["named"], 1)
        plan = server.post("/api/organize/plan", {"into": str(self.folder / "out")})
        self.assertEqual(plan["count"], 10)

        # Done, and sorted at once; then a new name renames it where it is.
        photo = server.get(f"/api/photo/{photo['id']}", {})
        self.assertTrue(photo["willBe"].endswith(f"-Ada-{photo['photoId']}.jpg"))
        sorted_ = server.post("/api/done", {"photos": [photo["id"]], "into": str(self.sorted_into())})
        self.assertEqual((sorted_["done"], sorted_["sorted"], sorted_["failed"]), (1, 1, []))
        state = server.get("/api/sort", {"kind": "ready"})
        self.assertEqual((state["sorted"], state["unsorted"]), (1, 9))
        renamed = server.post("/api/name", {"faces": [photo["faces"][0]["id"]], "who": "Bea Example", "new": True})
        self.assertEqual(renamed["renamed"], 1)
        self.assertTrue(server.get(f"/api/photo/{photo['id']}", {})["name"].endswith(f"-Bea-{photo['photoId']}.jpg"))
        with self.assertRaises(ValueError):
            server.post("/api/sort/plan", {"into": "relative/folder"})

    def page(self):
        from constructive_media.photos.serve import Photos

        server = Photos(port=0)
        server.background, server.finder = False, _Finder()    # what takes long is done at once, in this test's transaction
        self.addCleanup(server._server.server_close)
        return server

    def test_the_page_is_told_how_far_the_collection_is_and_what_this_machine_can_do(self):
        server = self.page()
        summary = server.get("/api/summary", {})
        self.assertEqual((summary["sorting"]["photos"], summary["sorting"]["sorted"], summary["alikeSets"]), (10, 0, 0))
        self.assertIsNone(summary["job"])
        self.assertIsInstance(summary["manager"], str)
        self.assertIn(summary["chooser"], (True, False))
        self.assertIn(summary["trash"], (True, False))
        everything = server.get("/api/photo-ids", {})["ids"]
        self.assertEqual(everything, [row["id"] for row in server.get("/api/photos", {"limit": "100"})["photos"]])
        self.assertEqual(len(server.get("/api/photo-ids", {"folder": "ben-"})["ids"]), 4)
        rows = server.get("/api/photos", {"folder": "ada-ben-1"})["photos"]
        self.assertEqual([row["unnamed"] for row in rows], [2])

    def test_a_path_is_looked_at_before_anything_is_done_with_it(self):
        server = self.page()
        here = server.post("/api/where", {"to": str(self.folder)})
        self.assertEqual((here["path"], here["exists"], here["refused"], here["holds"]),
                         (str(self.folder.resolve()), True, None, 1))
        self.assertIn("starts with / or ~/", server.post("/api/where", {"to": "relative/folder"})["refused"])
        new = server.post("/api/where", {"to": str(self.folder / "not-there")})
        self.assertEqual((new["exists"], new["refused"]), (False, None))
        self.assertIn("there is no folder", server.post("/api/where", {"to": str(self.folder / "not-there"),
                                                                        "must": True})["refused"])
        file = self.folder / "2005" / "ada-1.jpg"
        self.assertIn("is a file, not a folder", server.post("/api/where", {"to": str(file)})["refused"])
        self.assertIn("is a folder", server.post("/api/where", {"to": str(self.folder), "for": "file"})["refused"])
        self.assertIsNone(server.post("/api/where", {"to": str(file), "for": "file", "must": True})["refused"])

    def test_only_photographs_and_their_folders_are_shown_in_the_file_manager(self):
        from unittest import mock

        from constructive_media.notes import desktop

        server = self.page()
        photo = server.get("/api/photos", {"limit": "1"})["photos"][0]
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, elsewhere, True)
        with mock.patch.object(desktop, "reveal") as reveal:
            shown = server.post("/api/reveal", {"photo": photo["id"]})
            self.assertEqual(Path(shown["shown"]).parent, (self.folder / "2005").resolve())
            server.post("/api/reveal", {"path": str(self.folder / "2005")})
            self.assertEqual(reveal.call_count, 2)
            # Not a folder somewhere above them, and nowhere else.
            for nowhere in (str(elsewhere), "/", str(Path.home()), str(self.folder.parent), "relative"):
                with self.assertRaises(ValueError, msg=nowhere):
                    server.post("/api/reveal", {"path": nowhere})
            self.assertEqual(reveal.call_count, 2)
            # A folder this page copied into is one it may show.
            server.post("/api/organize/apply", {"into": str(elsewhere / "out")})
            server.post("/api/reveal", {"path": str(elsewhere / "out")})
            self.assertEqual(reveal.call_count, 3)

    def test_what_takes_long_is_a_job_that_says_how_it_went(self):
        server = self.page()
        self.assertEqual(server.get("/api/job", {}), {"job": None})
        more = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, more, True)
        picture(more / "ben-9.jpg", colour=(9, 99, 199), size=(1000, 800), taken="2006:03:04 12:00:00")
        job = server.post("/api/job/start", {"what": "add", "folder": str(more)})["job"]
        self.assertEqual((job["what"], job["running"], job["error"]), ("add", False, None))
        self.assertEqual((job["result"]["files"], job["result"]["new"], job["result"]["faces"]), (1, 1, 1))
        self.assertEqual(server.get("/api/job", {})["job"]["id"], job["id"])
        self.assertEqual(server.get("/api/summary", {})["photos"], 11)
        found = server.post("/api/job/start", {"what": "alike"})["job"]
        self.assertEqual((found["id"], found["result"]["pairs"]), (job["id"] + 1, 0))
        self.assertEqual(server.post("/api/job/start", {"what": "faces"})["job"]["result"]["photos"], 0)
        for body in ({"what": "nothing"}, {"what": "add", "folder": str(more / "not-there")},
                     {"what": "add", "folder": "relative"}):
            with self.assertRaises(ValueError, msg=body):
                server.post("/api/job/start", body)

    def test_what_was_said_is_exported_and_put_back_from_the_page(self):
        server = self.page()
        face = self.faces_of("ada-1")[0]
        server.post("/api/name", {"faces": [face], "who": "Ada Example", "new": True})
        file = self.folder / "kept" / "said.jsonl"
        file.parent.mkdir()
        written = server.post("/api/export", {"file": str(file)})
        self.assertEqual((written["written"], written["file"], written["folder"]),
                         (1, str(file), str(file.parent.resolve())))
        self.assertTrue(file.is_file())
        server.post("/api/name", {"faces": [face], "who": None})
        back = server.post("/api/import", {"file": str(file)})
        self.assertEqual((back["photos"], back["unknown"], back["named"]), (1, 0, 1))
        with self.assertRaises(ValueError):
            server.post("/api/export", {"file": str(self.folder)})
        with self.assertRaises(ValueError):
            server.post("/api/import", {"file": str(self.folder / "nothing.jsonl")})
        with self.assertRaises(ValueError):
            server.post("/api/export", {"file": "said.jsonl"})

    def test_every_batch_is_listed_and_any_of_them_is_put_back(self):
        server = self.page()
        self.assertEqual(server.get("/api/batches", {}), [])
        into = self.folder.parent / f"{self.folder.name}-out"
        self.addCleanup(__import__("shutil").rmtree, into, True)
        copied = server.post("/api/organize/apply", {"into": str(into)})
        self.assertEqual((copied["moved"], copied["to"]), (10, str(into.resolve())))
        renamed = server.post("/api/organize/apply", {"rename": True, "match": "/ben-1\\.jpg$"})
        self.assertEqual((renamed["moved"], renamed["to"]), (1, None))
        latest, first = server.get("/api/batches", {})
        self.assertEqual((latest["batch"], latest["mode"], latest["files"], latest["left"], latest["undone"]),
                         (renamed["batch"], "rename", 1, 1, False))
        self.assertEqual((first["batch"], first["mode"], first["files"], first["undone"]),
                         (copied["batch"], "copy", 10, False))
        self.assertEqual(first["from"], str((self.folder / "2005").resolve()))
        undone = server.post("/api/organize/undo", {"batch": copied["batch"]})    # not the latest: the one named
        self.assertEqual((undone["undone"], undone["failed"]), (10, []))
        latest, first = server.get("/api/batches", {})
        self.assertEqual((latest["undone"], first["undone"], first["left"]), (False, True, 0))
        self.assertEqual(list(into.rglob("*.jpg")), [])
        self.assertTrue((self.folder / "2005" / "2005-05-14 ben-1.jpg").exists())

    def test_a_face_is_sent_by_the_same_start_as_a_photograph(self):
        server = self.page()
        face = self.faces_of("ada-1")[0]
        self.assertEqual(server.picture(f"/thumb/face/{face}", {}), server.picture(f"/face/{face}", {}))


class GuardTest(unittest.TestCase):
    """The page's server answers this machine's browser, and changes nothing without its token."""

    def test_no_change_without_the_token_and_nothing_for_another_name(self):
        from constructive_media.photos.serve import Photos
        from constructive_media.settings import Settings

        server = Photos(port=0, settings=Settings.from_env()).start()
        self.addCleanup(server.stop)
        request = urllib.request.Request(f"{server.address}/api/name", data=json.dumps({"faces": []}).encode(),
                                          method="POST")
        with self.assertRaises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(raised.exception.code, 403)
        elsewhere = urllib.request.Request(f"{server.address}/", headers={"Host": "photos.example.com"})
        with self.assertRaises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(elsewhere, timeout=5)
        self.assertEqual(raised.exception.code, 403)
        with urllib.request.urlopen(f"{server.address}/", timeout=5) as answer:
            page = answer.read().decode()
        self.assertIn(server.token, page)

    def ask(self, server, path):
        try:
            with urllib.request.urlopen(f"{server.address}{path}", timeout=5) as answer:
                return answer.status, answer.read(), answer.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def test_the_built_page_is_served_with_its_own_files_and_nothing_else(self):
        import re

        from constructive_media.photos.serve import PAGE, Photos
        from constructive_media.settings import Settings

        page = (PAGE / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="media-token" content="{{token}}"', page)
        named = re.findall(r'(?:src|href)="([^"]+)"', page)
        self.assertTrue(named)
        for name in named:
            self.assertTrue(name.startswith("./assets/"), name)
            self.assertTrue((PAGE / name).is_file(), name)
        # Nothing is kept that the page does not name, and nothing is fetched from anywhere else.
        self.assertEqual(sorted(name.rsplit("/", 1)[1] for name in named),
                         sorted(file.name for file in (PAGE / "assets").iterdir()))
        self.assertEqual(sorted(file.name for file in PAGE.iterdir()), ["assets", "index.html"])
        for file in (PAGE / "assets").iterdir():
            text = file.read_text(encoding="utf-8")
            if file.suffix == ".css":
                self.assertEqual(re.findall(r"url\((?!['\"]?data:)[^)]*\)", text), [], file.name)
                self.assertNotIn("@import", text)
            self.assertEqual(re.findall(r"""(?:src|href)=["']https?://""", text), [], file.name)

        server = Photos(port=0, settings=Settings.from_env()).start()
        self.addCleanup(server.stop)
        kinds = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
        for name in named:
            status, body, headers = self.ask(server, name[1:])
            self.assertEqual((status, headers["Content-Type"]), (200, kinds[Path(name).suffix]), name)
            self.assertEqual(body, (PAGE / name).read_bytes())
            elsewhere = urllib.request.Request(f"{server.address}{name[1:]}", headers={"Host": "photos.example.com"})
            with self.assertRaises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(elsewhere, timeout=5)
            self.assertEqual(raised.exception.code, 403)
        for nothing in ("/assets/", "/assets/nothing.js", "/assets/../index.html", "/assets/%2e%2e/index.html",
                        "/assets/..%2Fserve.py", "/serve.py", "/assets//etc/hosts", "/photos.js", "/photos.css"):
            self.assertEqual(self.ask(server, nothing)[0], 404, nothing)

    def test_a_request_that_is_not_the_pages_is_refused_in_words(self):
        from constructive_media.photos.serve import Photos
        from constructive_media.settings import Settings

        server = Photos(port=0, settings=Settings.from_env()).start()
        self.addCleanup(server.stop)
        for body in (b"[1, 2]", b'"text"', b"not json"):
            request = urllib.request.Request(f"{server.address}/api/where", data=body, method="POST",
                                              headers={"X-Token": server.token})
            with self.assertRaises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(raised.exception.code, 400)
            self.assertIn("error", json.loads(raised.exception.read()))
        request = urllib.request.Request(f"{server.address}/api/where", method="POST", headers={"X-Token": server.token},
                                          data=json.dumps({"to": "relative"}).encode())
        with urllib.request.urlopen(request, timeout=5) as answer:    # asked of no database: a path is only looked at
            self.assertIn("starts with / or ~/", json.loads(answer.read())["refused"])


def scene(path: Path, seed: int, size=(1200, 900), turn: int = 0, quality: int = 92) -> Path:
    """A made-up photograph: soft shapes with fine grain, the same for one seed at any size."""
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    coarse = Image.fromarray((rng.random((9, 12, 3)) * 255).astype("uint8")).resize((1200, 900), Image.BICUBIC)
    grain = (np.random.default_rng(seed + 1000).random((900, 1200, 3)) * 40 - 20)
    image = Image.fromarray(np.clip(np.asarray(coarse, dtype=np.float32) + grain, 0, 255).astype("uint8"))
    image = image.resize(size, Image.LANCZOS)
    if turn:
        image = image.rotate(90 * turn, expand=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "JPEG", quality=quality)
    return path


@needs_pictures
class AlikeTest(DatabaseTest):
    """One picture kept more than once, its files all different."""

    def setUp(self):
        super().setUp()
        from constructive_media import photos

        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)
        self.aside = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.aside, True)
        scene(self.folder / "scans" / "ada-1.jpg", 1)                          # the best copy
        scene(self.folder / "web" / "ada-2.jpg", 1, size=(400, 300), quality=60)  # made small and squeezed
        scene(self.folder / "sideways" / "ada-3.jpg", 1, size=(800, 600), turn=1)  # scanned on its side
        scene(self.folder / "scans" / "ben-4.jpg", 2)                          # another picture
        photos.add(self.folder, using=_Finder())

    def id_of(self, name):
        return str(self.query("SELECT id FROM media.assets WHERE path ~ %s", (f"/{name}\\.jpg$",))[0][0])

    def test_copies_are_found_however_they_were_saved_and_the_best_is_chosen(self):
        from constructive_media.photos import alike

        found = alike.find()
        self.assertEqual(found.fingerprinted, 0, "photos add fingerprinted them")
        [one] = alike.sets()
        self.assertEqual({Path(c.path).name for c in one.copies}, {"ada-1.jpg", "ada-2.jpg", "ada-3.jpg"})
        self.assertTrue(one.sure)
        self.assertEqual(one.best, self.id_of("ada-1"))
        self.assertIn("largest", next(c for c in one.copies if c.id == one.best).reasons)

    def test_keeping_one_gives_it_the_names_and_sets_the_others_aside_and_back(self):
        from constructive_media import photos
        from constructive_media.faces import store
        from constructive_media.photos import alike

        alike.find()
        [[small_face]] = self.query("SELECT f.id FROM media_image.faces f JOIN media.assets a ON a.id = f.asset_id "
                                    "WHERE a.path ~ 'ada-2'")
        store.name_faces([small_face], "Ada Example", new=True)
        dates.set_by_person([self.id_of("ada-2")], dates.parse("1987"))
        best, small, side = self.id_of("ada-1"), self.id_of("ada-2"), self.id_of("ada-3")
        kept = alike.keep(best, [small, side], aside=self.aside)
        self.assertEqual((kept.dropped, kept.files, kept.names, kept.failed), (2, 2, 1, []))
        self.assertEqual(sorted(p.name for p in self.aside.iterdir()), ["ada-2.jpg", "ada-3.jpg"])
        self.assertEqual(self.query("SELECT count(*) FROM media.assets")[0][0], 2, "the others are off record")
        row = self.query("""SELECT pe.name, p.taken_source FROM media_image.faces f JOIN media.personas pe ON pe.id = f.persona_id
                             JOIN media_image.photos p ON p.asset_id = f.asset_id WHERE f.asset_id = %s""", (best,))
        self.assertEqual(tuple(row[0]), ("Ada Example", "person"))
        self.assertEqual(alike.sets(), [])

        # Found again, a copy set aside is the kept photograph's, not one of its own.
        added = photos.add(self.aside, using=_Finder())
        self.assertEqual(added.new, 0)
        self.assertEqual(self.query("SELECT count(*) FROM media_image.copies WHERE asset_id = %s", (best,))[0][0], 3)

        organize.undo()
        self.assertTrue((self.folder / "web" / "ada-2.jpg").exists())
        self.assertTrue((self.folder / "sideways" / "ada-3.jpg").exists())
        self.assertEqual(self.query("SELECT count(*) FROM media_image.merged")[0][0], 0)

    def test_different_photographs_are_not_asked_about_again(self):
        from constructive_media.photos import alike

        alike.find()
        [one] = alike.sets()
        alike.different([copy.id for copy in one.copies])
        self.assertEqual(alike.sets(), [])
        alike.find()
        self.assertEqual(alike.sets(), [], "what a person said is kept")

    def test_a_folder_of_copies_is_emptied_only_of_copies_kept_elsewhere(self):
        from unittest import mock

        from constructive_media.photos import alike

        bin_ = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, bin_, True)
        twin = self.aside / "ada-1 copy.jpg"
        twin.write_bytes((self.folder / "scans" / "ada-1.jpg").read_bytes())
        stranger = scene(self.aside / "nobody.jpg", 9)
        from constructive_media import photos

        photos.add(self.aside, using=_Finder())
        with mock.patch.object(alike, "trash_folder", return_value=bin_):
            plan = alike.empty(self.aside)
            self.assertEqual((plan.trashed, [Path(p).name for p, _ in plan.kept]), (1, ["nobody.jpg"]))
            self.assertTrue(twin.exists(), "a plan moves nothing")
            done = alike.empty(self.aside, apply=True)
        self.assertEqual(done.trashed, 1)
        self.assertFalse(twin.exists())
        self.assertTrue(stranger.exists())
        self.assertEqual([p.name for p in bin_.iterdir()], ["ada-1 copy.jpg"])
        organize.undo()
        self.assertTrue(twin.exists())

    def test_the_page_settles_a_set(self):
        from constructive_media.photos.serve import Photos

        server = Photos(port=0)
        self.addCleanup(server._server.server_close)
        found = server.post("/api/alike/find", {})
        self.assertEqual(found["sure"] >= 2, True)
        [one] = server.get("/api/alike", {})
        self.assertEqual(server.get("/api/summary", {})["alike"], 3)
        others = [c["id"] for c in one["copies"] if c["id"] != one["best"]]
        kept = server.post("/api/alike/keep", {"keeper": one["best"], "others": others, "aside": str(self.aside)})
        self.assertEqual((kept["sets"], kept["files"], kept["failed"]), (1, 2, []))
        self.assertEqual(server.get("/api/alike", {}), [])
        with self.assertRaises(ValueError):
            server.post("/api/alike/keep-sure", {"aside": "relative"})
