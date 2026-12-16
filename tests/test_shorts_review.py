"""`media shorts review RUN`: a run's cuts on a page, one at a time, and what is said of each kept.

The run's folder is made up here: a jobs.json as `media shorts run` writes it, and each cut's script, small copy
and stills (the copy and stills are a few bytes: the page serves them, nothing plays them). No model, no ffmpeg.
"""

import contextlib
import io
import json
import re
import tempfile
import unittest
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

from constructive_media import cli
from constructive_media.shorts import review

SCRIPT = """# cut {ident}: seed 7, round 0
@characters
ADA: {{ persona: ada }}
GRACE: {{ persona: grace }}
---
[source talk.mp4]
[output 9:16]
ADA[start:0:01.0, end:0:04.0]: Where does the time go?
[cut]
GRACE[start:0:10.0, end:0:12.5]: Into the column names, mostly.
"""


def job(ident, source, score, *, spans=((1.0, 4.0),), kind="file", aspect="9:16", look="", made_in=None):
    """A cut as jobs.json keeps it once made; its files named as made in `made_in` (another folder, as when a run's
    folder is moved)."""
    where = Path(made_in or "/elsewhere/run") / "cuts" / ident
    return {"id": ident, "n": int(ident[1:]), "epoch": 0, "seed": 7, "source": source, "kind": kind,
            "target": f"/elsewhere/{source}.mp4", "start": 0.0, "end": 120.0, "status": "done",
            "vary": {"aspect": aspect, "look": f"/elsewhere/looks/{look}.look" if look else "", "shortest": 20.0,
                     "longest": 30.0, "model": True, "opening": True},
            "judge": {"score": 7.0, "why": "a clear hook"},
            "pick": {"spans": [list(s) for s in spans], "title": f"Cut {ident}", "why": ["opens on a question"],
                     "picked_by": "a made-up editor", "words": "Where does the time go? [cut] Into the column names."},
            "made": {"conv": str(where / f"{ident}-cut.conv"), "small": str(where / f"{ident}-cut.small.mp4"),
                     "sheet": str(where / f"{ident}-cut.sheet.jpg"), "seconds": 28.0, "size": [540, 960],
                     "notes": ["warning: a face is cut off at the edge"] if score < 20 else [],
                     "title": f"Cut {ident}", "score": score, "checks": ["framing"] if score < 20 else []}}


def make_run(folder, jobs, *, files=True):
    folder = Path(folder)
    others = [{"id": "c09999", "status": "skipped", "source": "talk", "why": "nothing to pick"}]
    (folder / "jobs.json").write_text(json.dumps({"run": {"epoch": 0}, "jobs": jobs + others}), encoding="utf-8")
    if files:
        for each in jobs:
            cut = folder / "cuts" / each["id"]
            cut.mkdir(parents=True, exist_ok=True)
            (cut / f"{each['id']}-cut.conv").write_text(SCRIPT.format(ident=each["id"]), encoding="utf-8")
            (cut / f"{each['id']}-cut.small.mp4").write_bytes(bytes(range(256)) * 4)
            (cut / f"{each['id']}-cut.sheet.jpg").write_bytes(b"\xff\xd8 stills \xff\xd9")
    return folder


def many(n=100):
    """`n` cuts from four sources, one of them most of them, scores spread from 0 to 99."""
    sources = ["panel"] * 7 + ["talk", "keynote", "interview"]
    return [job(f"c{k:05d}", sources[k % 10], (k * 37) % 100, spans=((k * 10.0, k * 10.0 + 25),),
                aspect="9:16" if k % 3 else "4:5", look="card" if k % 2 else "chip") for k in range(n)]


class TheCuts(unittest.TestCase):
    def test_best_first_and_found_where_the_folder_is_now(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, [job("c00001", "talk", 40), job("c00002", "talk", 80), job("c00003", "panel", 10)])
            every = review.cuts(run)
        self.assertEqual([c["id"] for c in every], ["c00002", "c00001", "c00003"])
        self.assertEqual([c["rank"] for c in every], [1, 2, 3])
        first = every[0]
        self.assertEqual(first["small"].name, "c00002-cut.small.mp4")
        self.assertTrue(str(first["small"]).startswith(str(Path(tmp).resolve())))
        self.assertEqual((first["aspect"], first["look"]), ("9:16", "none"))
        self.assertIn("rated 7/10: a clear hook", first["reasons"][0])
        self.assertEqual(first["recipe"]["longest"], 30.0)
        self.assertEqual(first["where"], "0:01.0-0:04.0")
        self.assertEqual(every[2]["checks"], ["framing"])

    def test_a_folder_a_run_did_not_make_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(review.ReviewError, "jobs.json"):
            review.cuts(tmp)

    def test_a_file_outside_the_run_is_never_found(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            secret = Path(outside) / "c00001-cut.small.mp4"
            secret.write_bytes(b"not the run's")
            run = make_run(tmp, [job("c00001", "talk", 40, made_in=outside)], files=False)
            self.assertIsNone(review.cuts(run)[0]["small"])

    def test_the_lines_its_script_says(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, [job("c00001", "talk", 40)])
            cut = review.cuts(run)[0]
            self.assertEqual(review.lines_of(cut, Path(run).resolve()), [
                {"who": "ADA", "text": "Where does the time go?"}, {"who": "", "text": "[cut]"},
                {"who": "GRACE", "text": "Into the column names, mostly."}])
            (Path(run) / "cuts" / "c00001" / "c00001-cut.conv").unlink()
            self.assertEqual([line["text"] for line in review.lines_of(cut, Path(run).resolve())],
                             ["Where does the time go?", "Into the column names."])


class Choosing(unittest.TestCase):
    def test_half_from_the_top_a_quarter_unsure_a_quarter_at_random(self):
        every = self._ranked()
        shown = review.choose(every, set(), 60, seed="a morning")
        self.assertEqual(len(shown), 60)
        self.assertEqual(len({c["id"] for c in shown}), 60)
        parts = Counter(c["sample"] for c in shown)
        self.assertEqual(parts, {"top": 30, "unsure": 15, "random": 15})
        top = [c for c in shown if c["sample"] == "top"]
        self.assertGreater(min(c["score"] for c in top), 40)
        # Spread: the source with most of the cuts gives no more than twice its even share of the top.
        self.assertLessEqual(Counter(c["source"] for c in top)["panel"], 16)
        middle = sorted(c["score"] for c in every)[len(every) // 2]
        self.assertTrue(all(abs(c["score"] - middle) <= 25 for c in shown if c["sample"] == "unsure"))
        # Shown mixed, and the same each time for the same seed.
        self.assertNotEqual([c["sample"] for c in shown], sorted(c["sample"] for c in shown))
        self.assertEqual([c["id"] for c in shown], [c["id"] for c in review.choose(every, set(), 60, seed="a morning")])

    def test_what_was_judged_is_not_shown_again(self):
        every = self._ranked()
        judged = {c["id"] for c in every[:50]}
        shown = review.choose(every, judged, 60, seed=1)
        self.assertFalse(judged & {c["id"] for c in shown})
        self.assertEqual(len(shown), 50)
        whole = review.choose(every, judged, seed=1, whole=True)
        self.assertEqual([c["id"] for c in whole], [c["id"] for c in every[50:]])
        self.assertEqual({c["sample"] for c in whole}, {"all"})

    def test_pairs_are_of_one_source_the_same_moment_first(self):
        every = self._ranked()
        overlapping = [job("c10001", "talk", 50, spans=((500.0, 530.0),)), job("c10002", "talk", 60, spans=((505.0, 530.0),))]
        with tempfile.TemporaryDirectory() as tmp:
            extra = review.cuts(make_run(tmp, overlapping, files=False))
        every = every + extra
        found = review.pairs(every, set(), 30, seed=3)
        self.assertTrue(found)
        self.assertTrue(all(a["source"] == b["source"] for a, b in found))
        ids = [c["id"] for pair in found for c in pair]
        self.assertEqual(len(ids), len(set(ids)))
        talk = [p for p in found if p[0]["source"] == "talk"][0]
        self.assertEqual({talk[0]["id"], talk[1]["id"]}, {"c10001", "c10002"})
        again = review.pairs(every, {frozenset(("c10001", "c10002"))}, 30, seed=3)
        self.assertNotIn({"c10001", "c10002"}, [{a["id"], b["id"]} for a, b in again])

    def test_scripts_written_elsewhere_are_paired_by_their_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            written = []
            for k, (recording, start) in enumerate((("one.mp4", 1), ("two.mp4", 1), ("one.mp4", 2)), start=1):
                made = job(f"v{k:05d}", "drafts", 50, spans=(), kind="conv")
                made.pop("target")
                made["script"] = str(Path(tmp) / "drafts" / f"draft-{k}.conv")
                written.append(made)
            run = make_run(tmp, written)
            for k, (recording, start) in enumerate((("one.mp4", 1), ("two.mp4", 1), ("one.mp4", 2)), start=1):
                script = Path(run) / "cuts" / f"v{k:05d}" / f"v{k:05d}-cut.conv"
                script.write_text(SCRIPT.format(ident=k).replace("talk.mp4", recording)
                                  .replace("0:01.0", f"0:0{start}.0"), encoding="utf-8")
            every = review.cuts(run)
        self.assertEqual(every[0]["recording"], str(Path(tmp) / "drafts" / "one.mp4"))
        self.assertEqual(every[0]["spans"], [[1.0, 4.0], [10.0, 12.5]])
        (pair,) = review.pairs(every, set(), seed=1)
        self.assertEqual({pair[0]["id"], pair[1]["id"]}, {"v00001", "v00003"})

    def _ranked(self):
        with tempfile.TemporaryDirectory() as tmp:
            return review.cuts(make_run(tmp, many(), files=False))


class Answers(unittest.TestCase):
    def test_each_answer_is_a_line_the_last_one_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, [job("c00001", "talk", 40), job("c00002", "talk", 80)])
            a, b = review.cuts(run)
            review.answer(run, a, "kill", reason="weak opening", sample="top")
            review.answer(run, a, "keep", stars=4, note="  the ending lands  ", sample="top")
            review.choice(run, a, b, "b", reason="great hook")
            lines = (Path(run) / review.VERDICTS).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            first = json.loads(lines[0])
            self.assertEqual((first["type"], first["cut"], first["verdict"], first["reason"]),
                             ("cut", a["id"], "kill", "weak opening"))
            for key in ("at", "rank", "score", "source", "file", "spans", "start", "end", "aspect", "look", "recipe"):
                self.assertIn(key, first)
            self.assertIsNone(first["fingerprint"])         # the source is not on this disk
            self.assertEqual(first["recipe"]["picked_by"], "a made-up editor")
            one, two = review.last_said(review.verdicts(run))
            self.assertEqual((one[a["id"]]["verdict"], one[a["id"]]["stars"], one[a["id"]]["note"]),
                             ("keep", 4, "the ending lands"))
            self.assertEqual(two[frozenset((a["id"], b["id"]))]["winner"], b["id"])

    def test_a_source_on_this_disk_is_fingerprinted(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "talk.mp4"
            source.write_bytes(b"made-up footage" * 100)
            made = job("c00001", "talk", 40)
            made["target"] = str(source)
            run = make_run(tmp, [made])
            said = review.answer(run, review.cuts(run)[0], "maybe")
            self.assertRegex(said["fingerprint"], r"^[0-9a-f]{64}$")

    def test_what_is_not_an_answer_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, [job("c00001", "talk", 40), job("c00002", "talk", 80)])
            a, b = review.cuts(run)
            for bad in (dict(verdict="love"), dict(verdict="keep", stars=6), dict(verdict="keep", stars=True),
                        dict(verdict="keep", reason=["two", "reasons"])):
                verdict = bad.pop("verdict")
                with self.subTest(bad=bad, verdict=verdict), self.assertRaises(review.ReviewError):
                    review.answer(run, a, verdict, **bad)
            with self.assertRaises(review.ReviewError):
                review.choice(run, a, b, "both")
            self.assertFalse((Path(run) / review.VERDICTS).exists())

    def test_the_reasons_are_the_runs_own_when_it_has_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(review.chips(tmp), review.CHIPS)
            (Path(tmp) / review.CHIPS_FILE).write_text("# ours\nno payoff\n\nlovely light\n", encoding="utf-8")
            self.assertEqual(review.chips(tmp), ["no payoff", "lovely light"])


class Numbers(unittest.TestCase):
    def test_the_morning_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, many(40), files=False)
            every = review.cuts(run)
            for cut in every[:4]:
                review.answer(run, cut, "keep", stars=4, sample="top")
            review.answer(run, every[4], "kill", reason="weak opening", sample="top")
            review.answer(run, every[-1], "kill", reason="weak opening", sample="random")
            review.answer(run, every[-2], "maybe", reason="too long", sample="unsure")
            review.choice(run, every[0], every[-1], "a")
            told = review.report(run, top=10)
            lines = review.report_lines(told)
        self.assertEqual((told["judged"], told["keep"], told["maybe"], told["kill"]), (7, 4, 1, 2))
        self.assertEqual((told["top"]["judged"], told["top"]["keep"], told["top"]["rate"]), (5, 4, 0.8))
        self.assertEqual(told["reasons"], [("weak opening", 2), ("too long", 1)])
        self.assertEqual(told["stars"], 4.0)
        self.assertEqual({s["name"]: s["keep"] for s in told["samples"]}, {"top": 4, "random": 0, "unsure": 0})
        self.assertEqual(sum(s["judged"] for s in told["sources"]), 7)
        self.assertEqual({a["name"] for a in told["aspects"]}, {"9:16", "4:5"})
        self.assertEqual((told["pairs"]["judged"], told["pairs"]["higher_score_won"], told["pairs"]["of"]), (1, 1, 1))
        self.assertIn("7 of 40 cuts judged: 4 keep, 1 maybe, 2 kill; 1 pairs", lines[0])
        self.assertIn("top 10 by score: 80% kept of 5", lines[1])
        self.assertTrue(any(line.startswith("reasons: weak opening x2") for line in lines))

    def test_the_command_prints_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(tmp, many(10), files=False)
            review.answer(run, review.cuts(run)[0], "keep")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["shorts", "review", str(run), "--report"]), 0)
            self.assertIn("1 of 10 cuts judged: 1 keep", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["shorts", "review", str(run), "--report", "--json"])
            self.assertEqual(json.loads(out.getvalue())["keep"], 1)


class TheCount(unittest.TestCase):
    def test_a_plain_shorts_still_makes_three(self):
        from unittest import mock

        told = {"shorts": [], "left_out": [], "folder": "out"}
        with mock.patch("constructive_media.shorts.make", return_value=told) as made, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["shorts", "talk.mp4", "out", "--no-model"])
        self.assertEqual(made.call_args.kwargs["count"], 3)


class ThePage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = make_run(self.tmp.name, [job("c00001", "talk", 40), job("c00002", "talk", 80, spans=((2.0, 5.0),)),
                                            job("c00003", "panel", 10)])
        self.served = review.Review(self.run, port=0, seed=1).start()
        self.base = f"http://127.0.0.1:{self.served.port}"

    def tearDown(self):
        self.served.stop()
        self.tmp.cleanup()

    def ask(self, path, *, body=None, headers=None):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def state(self, mode=None):
        status, _, body = self.ask("/api/review" + (f"?mode={mode}" if mode else ""))
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def post(self, path, body):
        status, _, told = self.ask(path, body=body, headers={"X-Token": self.served.token})
        return status, json.loads(told)

    def test_the_page_is_the_built_one_with_its_token_and_its_own_files_by_name(self):
        status, headers, page = self.ask("/")
        self.assertEqual(status, 200)
        text = page.decode()
        self.assertIn(f'<meta name="media-token" content="{self.served.token}"', text)
        self.assertNotIn("{{token}}", text)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        # Everything the page is made of is served from here: nothing is asked of another machine.
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        named = re.findall(r'(?:src|href)="\./assets/([^"]+)"', text)
        self.assertTrue(any(name.endswith(".js") for name in named) and any(name.endswith(".css") for name in named))
        for name in named:
            status, headers, body = self.ask(f"/assets/{name}")
            self.assertEqual((status, bool(body)), (200, True), name)
            self.assertIn("javascript" if name.endswith(".js") else "css", headers["Content-Type"])
        for path in ("/assets/", "/assets/nothing.js", "/assets/../index.html", "/assets/%2e%2e/index.html",
                     "/assets/..%2Freview.py", "/reviewpage/index.html", "/review.py"):
            self.assertEqual(self.ask(path)[0], 404, path)

    def test_the_cuts_are_asked_for_and_nothing_outside_the_run_is_served(self):
        told = self.state()
        self.assertEqual((told["run"], told["mode"], told["cuts"], told["judged"], told["left"]),
                         (Path(self.run).resolve().name, "sample", 3, 0, 3))
        self.assertEqual({item["id"] for item in told["items"]}, {"c00001", "c00002", "c00003"})
        best = next(item for item in told["items"] if item["id"] == "c00002")
        self.assertRegex(best["video"], r"^/media/c00002/small\.mp4\?v=[0-9a-f]+$")
        self.assertRegex(best["sheet"], r"^/media/c00002/sheet\.jpg\?v=[0-9a-f]+$")
        self.assertEqual(self.ask(best["video"])[0], 200)
        self.assertEqual(best["lines"][-1]["text"], "Into the column names, mostly.")
        self.assertEqual((best["said"], best["corrections"], best["rank"]), (None, [], 1))
        self.assertTrue(Path(best["script"]).is_file())
        self.assertEqual(told["chips"], review.CHIPS)
        self.assertFalse(told["chips_own"])
        self.assertTrue(told["here"])
        self.assertNotIn(self.served.token, json.dumps(told))
        for path in ("/cut/c00002/../../jobs.json", "/cut/c99999/small.mp4", "/jobs.json", "/cut/c00002/x.conv",
                     "/media/c00002/../../jobs.json", "/media/c99999/small.mp4", "/media/c00002/c00002-cut.conv",
                     "/media/jobs.json", "/verdicts.jsonl"):
            self.assertEqual(self.ask(path)[0], 404, path)
        self.assertEqual(self.ask("/api/review?mode=everything")[0], 400)

    def test_the_same_cuts_are_shown_to_a_page_loaded_again_with_what_was_said_of_each(self):
        first = [item["id"] for item in self.state()["items"]]
        self.assertEqual(self.post("/api/verdict", {"cut": first[0], "verdict": "keep", "stars": 4,
                                                    "reason": "great hook", "note": "the opening"})[0], 200)
        again = self.state()
        self.assertEqual([item["id"] for item in again["items"]], first)
        self.assertEqual({key: again["items"][0]["said"][key] for key in ("verdict", "stars", "reason", "note")},
                         {"verdict": "keep", "stars": 4, "reason": "great hook", "note": "the opening"})
        self.assertEqual((again["judged"], again["left"]), (1, 2))
        # Drawn again, what is judged is left out; what was judged is its own list, to answer again.
        status, drawn = self.post("/api/draw", {"mode": "sample"})
        self.assertEqual((status, len(drawn["items"])), (200, 2))
        self.assertNotIn(first[0], [item["id"] for item in drawn["items"]])
        self.assertEqual([item["id"] for item in self.state("sample")["items"]],
                         [item["id"] for item in drawn["items"]])
        judged = self.state("judged")
        self.assertEqual([(item["id"], item["said"]["verdict"]) for item in judged["items"]], [(first[0], "keep")])
        self.assertEqual(self.post("/api/verdict", {"cut": first[0], "verdict": "kill"})[0], 200)
        said = review.verdicts(self.run)
        self.assertEqual([(v["verdict"], v["sample"]) for v in said],
                         [("keep", said[0]["sample"]), ("kill", said[0]["sample"])])
        self.assertIn(said[0]["sample"], ("top", "unsure", "random"))
        self.assertEqual([item["id"] for item in self.state("all")["items"]],
                         [c for c in ("c00002", "c00001", "c00003") if c != first[0]])
        self.assertEqual(self.ask("/api/draw", body={"mode": "sample"})[0], 403)

    def test_pairs_are_asked_for_from_the_same_page_and_keep_their_answer(self):
        told = self.state("pairs")
        self.assertEqual((told["mode"], told["asked"], len(told["items"])), ("pairs", "sample", 1))
        pair = told["items"][0]
        self.assertEqual({pair["a"]["id"], pair["b"]["id"]}, {"c00001", "c00002"})
        self.assertIsNone(pair["said"])
        self.assertEqual(self.post("/api/verdict", {"pair": [pair["a"]["id"], pair["b"]["id"]], "chose": "b"})[0], 200)
        again = self.state("pairs")["items"][0]
        self.assertEqual((again["a"]["id"], again["said"]["chose"]), (pair["a"]["id"], "b"))
        self.assertEqual(self.state()["pairs_judged"], 1)
        self.assertEqual(self.post("/api/draw", {"mode": "pairs"})[1]["items"], [])

    def test_the_reasons_are_changed_from_the_page_and_taken_back_to_the_usual_ones(self):
        chips = Path(self.run) / review.CHIPS_FILE
        status, told = self.post("/api/chips", {"chips": ["too slow", "  the  ending ", "too slow", ""]})
        self.assertEqual((status, told["chips"], told["chips_own"]), (200, ["too slow", "the ending"], True))
        self.assertEqual(chips.read_text(encoding="utf-8"), "too slow\nthe ending\n")
        self.assertEqual(self.state()["chips"], ["too slow", "the ending"])
        self.assertEqual([file.name for file in Path(self.run).iterdir() if file.name.startswith(".chips")], [])
        for bad in ({"chips": []}, {"chips": ["# not one"]}, {"chips": ["x" * 81]}, {"chips": "dull"},
                    {"chips": [3]}, {"chips": [f"reason {n}" for n in range(61)]}, {}):
            self.assertEqual(self.post("/api/chips", bad)[0], 400, bad)
        self.assertEqual(chips.read_text(encoding="utf-8"), "too slow\nthe ending\n")
        self.assertEqual(self.ask("/api/chips", body={"usual": True})[0], 403)
        self.assertTrue(chips.exists())
        status, told = self.post("/api/chips", {"usual": True})
        self.assertEqual((status, told["chips"], told["chips_own"]), (200, review.CHIPS, False))
        self.assertFalse(chips.exists())

    def test_the_numbers_are_asked_for_and_say_no_path(self):
        self.post("/api/verdict", {"cut": "c00002", "verdict": "keep", "stars": 5})
        status, _, body = self.ask("/api/report")
        told = json.loads(body)
        self.assertEqual((status, told["judged"], told["keep"], told["cuts"], told["stars"]), (200, 1, 1, 3, 5.0))
        self.assertEqual(told["folder"], Path(self.run).resolve().name)
        self.assertNotIn(str(Path(self.run).resolve().parent), body.decode())

    def test_a_cuts_script_is_opened_in_the_cut_editor_from_this_machine_only(self):
        status, told = self.post("/api/edit", {"cut": "c00002"})
        self.assertEqual(status, 200, told)
        self.assertRegex(told["address"], r"^http://127\.0\.0\.1:\d+$")
        self.assertNotEqual(told["address"], self.base)
        with urllib.request.urlopen(told["address"] + "/api/cut", timeout=10) as response:
            cut = json.loads(response.read())
        self.assertEqual(cut["script"], "c00002-cut.conv")
        self.assertEqual(self.post("/api/edit", {"cut": "c00002"})[1]["address"], told["address"])    # the same one
        self.assertEqual(self.post("/api/edit", {"cut": "c99999"})[0], 400)
        self.assertEqual(self.ask("/api/edit", body={"cut": "c00002"})[0], 403)
        (Path(self.run) / "cuts" / "c00001" / "c00001-cut.conv").unlink()
        status, told = self.post("/api/edit", {"cut": "c00001"})
        self.assertEqual(status, 400)
        self.assertIn("no script", told["error"])
        for address, here in (("127.0.0.1", True), ("::1", True), ("192.168.1.20", False), ("10.0.0.7", False),
                              ("somewhere", False)):
            self.assertEqual(review._this_machine(address), here, address)
        # The editors go when the review does.
        editor = self.served._editors["c00002"]
        self.served.stop()
        with self.assertRaises(OSError):
            urllib.request.urlopen(editor.address, timeout=2)
        self.served = review.Review(self.run, port=0, seed=1).start()

    def test_a_video_is_served_in_parts(self):
        status, headers, body = self.ask("/cut/c00002/small.mp4", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, body), (206, bytes(range(10, 20))))
        self.assertEqual(headers["Content-Range"], "bytes 10-19/1024")
        status, headers, body = self.ask("/cut/c00002/small.mp4", headers={"Range": "bytes=-4"})
        self.assertEqual((status, body), (206, bytes(range(252, 256))))
        status, _, body = self.ask("/cut/c00002/small.mp4")
        self.assertEqual((status, len(body)), (200, 1024))
        self.assertEqual(self.ask("/cut/c00002/small.mp4", headers={"Range": "bytes=5000-"})[0], 416)

    def test_an_answer_is_kept_only_from_its_own_page(self):
        answer = {"cut": "c00002", "verdict": "keep", "stars": 5, "reason": "great hook", "note": None}
        self.assertEqual(self.ask("/api/verdict", body=answer)[0], 403)
        self.assertEqual(self.ask("/api/verdict", body=answer, headers={"X-Token": "guessed"})[0], 403)
        self.assertEqual(self.ask("/", headers={"Host": "somewhere.example"})[0], 403)
        self.assertFalse((Path(self.run) / review.VERDICTS).exists())
        status, _, body = self.ask("/api/verdict", body=answer, headers={"X-Token": self.served.token})
        told = json.loads(body)
        self.assertEqual((status, told["ok"], told["judged"]), (200, True, 1))
        status, _, body = self.ask("/api/verdict", body={"pair": ["c00001", "c00002"], "chose": "a"},
                                   headers={"X-Token": self.served.token})
        self.assertEqual(status, 200)
        for bad in ({"cut": "c99999", "verdict": "keep"}, {"cut": "c00001", "verdict": "love"},
                    {"pair": ["c00001"], "chose": "a"}):
            self.assertEqual(self.ask("/api/verdict", body=bad, headers={"X-Token": self.served.token})[0], 400, bad)
        said = review.verdicts(self.run)
        self.assertEqual([v["type"] for v in said], ["cut", "pair"])
        self.assertEqual((said[0]["cut"], said[0]["stars"], said[0]["sample"]), ("c00002", 5, "top"))

    def test_by_address_only(self):
        for host, allowed in (("127.0.0.1:8793", True), ("localhost:8793", True), ("192.168.1.20:8793", True),
                              ("[::1]:8793", True), ("example.com:8793", False), ("", False)):
            self.assertEqual(review._host_allowed(host), allowed, host)

    def test_pairs_on_the_page(self):
        paired = review.Review(self.run, port=0, seed=1, paired=True)
        try:
            self.assertEqual(len(paired.queue), 1)
            self.assertEqual({paired.queue[0]["a"]["id"], paired.queue[0]["b"]["id"]}, {"c00001", "c00002"})
            self.assertEqual((paired.told()["mode"], paired.mode), ("pairs", "pairs"))
            self.assertIn(paired.token.encode(), paired.page())
        finally:
            paired.close()


if __name__ == "__main__":
    unittest.main()
