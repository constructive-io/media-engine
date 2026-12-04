"""Shorts: the picks counted from a script, and shorts made from a made-up video with a stand-in face finder."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG, make_video

HAVE_PIL = importlib.util.find_spec("PIL") is not None


def line(who, start, end, text):
    return {"who": who, "start": start, "end": end, "text": text}


TALK = [
    line("HOST", 0.0, 6.0, "and so that was the thing about it."),
    line("HOST", 6.2, 14.0, "Quillstore was built at Halden in the eighties. Why does that still matter?"),
    line("GUEST", 14.2, 24.0, "Because the first version never had a test suite, and it actually failed often."),
    line("HOST", 24.2, 30.0, "Really? How many bugs did you find?"),
    line("GUEST", 30.2, 38.0, "About twenty memory errors before it even booted."),
    line("HOST", 38.2, 52.0, "which is a long way of saying we kept going on and on about the weather for a while."),
    line("HOST", 52.2, 66.0, "and then we went on to lunch and it was a quiet afternoon with nothing much said at all."),
]


class Picks(unittest.TestCase):
    def test_a_stretch_starts_where_a_sentence_does(self):
        from constructive_media import shorts

        starts = {w[0]["start"] for w in shorts.windows(TALK, 10, 40)}
        self.assertIn(6.2, starts)          # after a full stop, with a capital
        self.assertNotIn(0.0, starts)       # starts lower case
        self.assertNotIn(52.2, starts)

    def test_back_and_forth_and_questions_beat_a_monologue(self):
        from constructive_media import shorts

        chosen = shorts.pick(TALK, 2, shortest=10, longest=35)
        # The question that opens the exchange, inside the line that holds it: a sentence, not a line, starts it.
        asked = next(s for s in shorts.sentences(TALK) if s["text"].startswith("Why does"))
        self.assertAlmostEqual(chosen[0]["start"], asked["start"], places=2)
        self.assertGreater(asked["start"], 6.2)
        self.assertTrue(any("change" in w for w in chosen[0]["why"]))
        self.assertTrue(any("question" in w for w in chosen[0]["why"]))
        self.assertEqual(chosen[0]["title"], "Why does that still matter")
        self.assertEqual(chosen[0]["lines"][0]["text"], "Why does that still matter?")
        for a in chosen:
            for b in chosen:
                if a is not b:
                    self.assertFalse(a["start"] < b["end"] and b["start"] < a["end"])

    def test_lines_spoken_over_each_other_end_where_the_latest_does(self):
        from constructive_media import shorts

        talk = [line("A", 0.0, 20.0, "Quillstore started at Halden and grew from there."),
                line("B", 5.0, 9.0, "Right."),
                line("A", 20.5, 30.0, "It was the first of its kind.")]
        # A and B together last until A ends at 20 s, not until B does at 9 s, so they are too long for 5-12 s.
        for window in shorts.windows(talk, 5, 12):
            self.assertFalse(window[0]["start"] == 0.0 and len(window) > 1)
        picked = shorts.pick(talk, 2, shortest=5, longest=12)
        self.assertTrue(all(not (p["start"] == 0.0 and p["end"] < 20.0) for p in picked))
        self.assertEqual(shorts.pick(talk, 1, shortest=15, longest=25)[0]["end"], 20.0)

    def test_captions_in_pieces_timed_from_the_start_of_the_short(self):
        from constructive_media import shorts

        chosen = shorts.pick(TALK, 1, shortest=10, longest=35)[0]
        pieces = shorts.pieces(chosen, most=4)
        self.assertEqual(pieces[0][0], 0.0)
        self.assertTrue(all(len(p[2].split()) <= 4 for p in pieces))
        self.assertTrue(all(a[1] <= b[0] + 1e-6 for a, b in zip(pieces, pieces[1:])))
        self.assertAlmostEqual(pieces[-1][1], chosen["end"] - chosen["start"], delta=0.5)


# A transcriber's turns split in the middle of a sentence: "...moved out to Brindle" / "for work. When was that?"
SPLIT = [
    line("HOST", 0.0, 5.0, "So then you spent five years at Halden and then you moved out to Brindle"),
    line("GUEST", 5.0, 11.0, "for work. When was that? About ten years ago. Oh, nice."),
    line("HOST", 11.5, 14.0, "So you were there during the tail end of the old wave,"),
    line("GUEST", 14.0, 30.0, "right... Yes, I was. I was building ledgers for shipping firms. We never had a test "
                              "suite, and it failed often."),
    line("HOST", 30.5, 34.0, "How did you go from that to starting Quillstore?"),
    line("GUEST", 34.5, 50.0, "We did not plan to start a database company. We had to build one to do what we do, "
                              "and it worked."),
]

# Something said as not for everyone, a word from the host in the middle of it, then a new subject.
OFF = [
    line("HOST", 0.0, 10.0, "Tell me about the new storage engine. How fast is it?"),
    line("GUEST", 10.5, 25.0, "It is quick. A little secret, we don't talk about this publicly, but the index is a "
                              "plain ledger file."),
    line("HOST", 25.2, 26.0, "Oh, wow."),
    line("GUEST", 26.2, 40.0, "We tuned the search by hand. We also built our own cache into it."),
    line("HOST", 41.0, 52.0, "Let us talk about the team. How many people work on Quillstore today?"),
    line("GUEST", 52.5, 65.0, "About twenty people work on it now, and most of them came from Halden."),
]


def heard(lines):
    """Each line's words as a recogniser hears them: evenly over the line, a little inside its edges."""
    out = []
    for l in lines:
        words = l["text"].split()
        step = (l["end"] - l["start"] - 0.4) / len(words)
        out += [{"start": round(l["start"] + 0.2 + k * step, 3), "end": round(l["start"] + 0.2 + (k + 0.8) * step, 3),
                 "text": w} for k, w in enumerate(words)]
    return out


class Sentences(unittest.TestCase):
    def test_a_sentence_split_between_lines_is_read_whole(self):
        from constructive_media import shorts

        found = [s["text"] for s in shorts.sentences(SPLIT)]
        self.assertIn("So then you spent five years at Halden and then you moved out to Brindle for work.", found)
        self.assertFalse(any(s.startswith("for work") for s in found))

    def test_picks_start_and_end_on_sentences_not_lines(self):
        from constructive_media import shorts

        found = shorts.sentences(SPLIT)
        starts = {round(s["start"], 3) for s in found}
        ends = {round(s["end"], 3) for s in found}
        picked = shorts.pick(SPLIT, 3, shortest=8, longest=20)
        self.assertTrue(picked)
        for chosen in picked:
            self.assertIn(round(chosen["start"], 3), starts)
            self.assertIn(round(chosen["end"], 3), ends)
            self.assertTrue(chosen["lines"][0]["text"][0].isupper(), chosen["lines"][0]["text"])
            last = max(chosen["lines"], key=lambda l: l["end"])["text"]
            self.assertTrue(last.endswith((".", "?", "!")), last)

    def test_a_monologue_is_cut_on_its_sentences(self):
        from constructive_media import shorts

        talk = [line("GUEST", 0.0, 30.0, "Quillstore began as a ledger for one shipping firm. It grew into a database. "
                                         "Then it grew a cache. Then it grew a search index. Nobody planned any of it.")]
        found = shorts.sentences(talk)
        picked = shorts.pick(talk, 1, shortest=5, longest=12)[0]
        self.assertLess(picked["end"] - picked["start"], 12.01)
        self.assertIn(picked["start"], [round(s["start"], 3) for s in found])
        self.assertIn(picked["end"], [round(s["end"], 3) for s in found])
        self.assertLess(picked["end"], 30.0)
        self.assertTrue(any(picked["lines"][0]["text"].startswith(s["text"]) for s in found))
        self.assertTrue(picked["lines"][-1]["text"].endswith("."))

    def test_a_reply_does_not_open_a_short_when_the_question_is_just_before(self):
        from constructive_media import shorts

        talk = [line("HOST", 0.0, 4.0, "Did Quillstore ever ship on time?"),
                line("GUEST", 4.5, 5.0, "Yeah."),
                line("GUEST", 5.2, 9.0, "Yeah, twice, but only just."),
                line("GUEST", 9.2, 20.0, "The first version never had a test suite, and it failed often.")]
        found = shorts.sentences(talk)
        self.assertEqual([shorts.opens(found, k) for k in range(len(found))], [True, False, False, True])
        self.assertEqual(shorts.pick(talk, 1, shortest=10, longest=25)[0]["start"], 0.0)

    def test_with_the_words_heard_a_short_is_cut_on_them_with_a_moment_of_room(self):
        from constructive_media import shorts

        words = heard(SPLIT)
        chosen = shorts.pick(SPLIT, 1, shortest=8, longest=20, heard=words)[0]
        first = next(w for w in words if w["text"] == chosen["lines"][0]["text"].split()[0]
                     and abs(w["start"] - chosen["start"]) <= shorts.LEAD + 1e-6)
        self.assertAlmostEqual(chosen["start"], max(first["start"] - shorts.LEAD, 0.0), places=3)
        last = max(chosen["lines"], key=lambda l: l["end"])
        spoken = next(w for w in words if abs(w["end"] - last["end"]) < 1e-6)
        following = [w["start"] for w in words if w["start"] > spoken["end"]]
        self.assertAlmostEqual(chosen["end"], min(spoken["end"] + shorts.TAIL, min(following, default=99.0)),
                               places=3)


class OffTheRecord(unittest.TestCase):
    def test_what_is_said_off_the_record_is_never_picked_and_is_told(self):
        from constructive_media import shorts

        secret = shorts.off_record(shorts.sentences(OFF))
        self.assertEqual(len(secret), 1)
        self.assertEqual(secret[0]["phrase"], "don't talk about this publicly")
        # From the sentence before, by the same person, on past the host's "Oh, wow." to the new subject.
        self.assertEqual(secret[0]["start"], 10.5)
        self.assertEqual(secret[0]["end"], 40.0)
        left_out = []
        picked = shorts.pick(OFF, 3, shortest=10, longest=30, left_out=left_out)
        self.assertTrue(picked)
        for chosen in picked:
            self.assertFalse(chosen["start"] < 40.0 and 10.5 < chosen["end"], chosen)
        self.assertEqual(len(left_out), 1)
        self.assertIn("off the record", left_out[0]["why"])
        self.assertIn("don't talk about this publicly", left_out[0]["why"])

    def test_render_warns_of_a_line_said_off_the_record(self):
        from constructive_media import shorts

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short-01.conv"
            script.write_text("@characters\nGUEST: { persona: guest }\nHOST: { persona: host }\n---\n"
                              "[source talk.mp4]\n[output 9:16]\n"
                              "GUEST[start:7.00, end:9.00]: This is off the record, okay?\n"
                              "HOST[start:9.50, end:11.00]: Thanks for coming.\n")
            notes = shorts.off_record_notes(script)
        self.assertEqual(len(notes), 1)
        self.assertIn("GUEST at 0:07.0", notes[0])
        self.assertIn("off the record", notes[0])


@unittest.skipUnless(HAVE_PIL, "Pillow is needed")
class Captions(unittest.TestCase):
    def test_an_overlapped_caption_gives_way_and_the_next_keeps_its_time(self):
        from constructive_media import shorts

        chosen = {"start": 0.0, "end": 15.0, "lines": [line("A", 0.0, 10.0, "one two three"),
                                                        line("B", 5.0, 15.0, "four five six")]}
        with tempfile.TemporaryDirectory() as folder:
            plan = shorts._captions(chosen, (64, 64), Path(folder), None).read_text().splitlines()
        durations = [float(l.split()[1]) for l in plan if l.startswith("duration")]
        self.assertAlmostEqual(sum(durations), 15.0, places=2)
        self.assertAlmostEqual(durations[0], 5.0, places=2)      # A shows until B starts at 5 s
        self.assertAlmostEqual(durations[1], 10.0, places=2)     # B from its own start to its end


@unittest.skipUnless(HAVE_PIL, "Pillow is needed")
class Framings(unittest.TestCase):
    """Framings graded on made-up looks: where faces are, in frames that change at a cut."""

    def looks(self, plan, root):
        from PIL import Image

        from constructive_media.faces import Face

        made = []
        for k, (colour, faces) in enumerate(plan):
            frame = root / f"{k}.png"
            Image.new("RGB", (64, 36), colour).save(frame)
            made.append((k * 0.5, [Face(x=x, y=0.3, w=0.1, h=0.2, score=0.9) for x in faces], frame))
        return made

    def test_following_a_face_beats_the_middle_and_moves_free_at_cuts(self):
        from constructive_media import shorts

        with tempfile.TemporaryDirectory() as folder:
            # A face on the left for a while, then a cut to a face on the right.
            plan = [("grey", [0.1])] * 6 + [("navy", [0.8])] * 6
            graded = shorts.framings(self.looks(plan, Path(folder)), 0.3)
        best = graded[0]
        self.assertEqual(best["framing"], "face")
        self.assertEqual(best["moves"], 0)            # its one move is at the cut
        self.assertEqual(best["with_face"], 1.0)
        middle = next(g for g in graded if g["framing"] == "middle")
        self.assertLess(middle["grade"], best["grade"])

    def test_where_no_one_is_the_whole_picture_is_shown(self):
        from constructive_media import shorts

        with tempfile.TemporaryDirectory() as folder:
            plan = [("grey", [0.4])] * 4 + [("grey", [])] * 4 + [("grey", [0.4])] * 4
            best = shorts.framings(self.looks(plan, Path(folder)), 0.3)[0]
        self.assertEqual(best["fitted"][4:8], [True] * 4)
        self.assertFalse(any(best["fitted"][:4]))

    def test_following_the_speaker_is_taken_unless_it_frames_much_worse(self):
        from constructive_media import shorts

        others = [{"framing": "face", "grade": 1.4}, {"framing": "fit", "grade": 0.3}]
        close = {"framing": "speaker", "grade": 1.3}
        far = {"framing": "speaker", "grade": 0.9}
        self.assertEqual([g["framing"] for g in shorts._with_speaker(others, close)], ["speaker", "face", "fit"])
        self.assertEqual([g["framing"] for g in shorts._with_speaker(others, far)], ["face", "speaker", "fit"])

    def test_following_the_speaker_shows_the_whole_picture_where_no_one_is_and_pays_for_moves(self):
        from unittest import mock

        from constructive_media import reframe, shorts
        from constructive_media.faces import Face

        from PIL import Image

        face = [Face(x=0.45, y=0.3, w=0.1, h=0.2, score=0.9)]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        frame = Path(folder.name) / "f.png"
        Image.new("RGB", (64, 36)).save(frame)
        looked = [(k * 0.5, face if k < 4 else [], frame) for k in range(8)]
        # A plan that pans once, slowly, over the first two seconds, then holds.
        lefts = [min(30, k) for k in range(120)]
        planned = {"window": [100, 360], "fps": 30.0, "lefts": lefts, "moves": [], "note": "n"}
        with mock.patch.object(reframe, "plan", lambda *a, **k: planned):
            told = shorts._speaker(Path("x.mp4"), {"start": 0, "end": 4, "lines": []}, "9:16", None, None, looked,
                                   640, 360, 100, 0.0, 1.0)
        self.assertEqual(told["moves"], 1)
        self.assertEqual(told["fitted"], [False] * 4 + [True] * 4)

    def test_a_face_cut_off_at_the_top_counts_against(self):
        from constructive_media import shorts
        from constructive_media.faces import Face

        face = [Face(x=0.45, y=0.05, w=0.1, h=0.1, score=0.9)]
        self.assertGreater(shorts._grade_frame(face, 0.0, 1.0, 0.0, 0.56), 1.0)     # frame at the top: whole
        self.assertLess(shorts._grade_frame(face, 0.0, 1.0, 0.1, 0.56), 0.0)        # frame lower: cut in half

    def test_a_face_cut_by_the_edge_counts_against(self):
        from constructive_media import shorts
        from constructive_media.faces import Face

        face = [Face(x=0.40, y=0.3, w=0.1, h=0.2, score=0.9)]
        self.assertGreater(shorts._grade_frame(face, 0.35, 0.3), 1.0)        # whole
        self.assertLess(shorts._grade_frame(face, 0.45, 0.3), 0.0)           # cut in half


class Finder:
    """A stand-in face finder: one face, right of the middle."""

    name, model = "stand-in", "one-face"

    def __init__(self):
        self.asked = 0

    def find(self, images, confidence=0.6):
        from constructive_media.faces import Face

        self.asked += len(images)
        return [[Face(x=0.62, y=0.3, w=0.12, h=0.2, score=0.9)] for _ in images]


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL, "ffmpeg and Pillow are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.video = make_video(self.root / "talk.mp4", colours=("0x305080",), seconds=66.0, size="640x360")
        self.script = self.root / "talk.conv"
        self.script.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n"
                               "[source talk.mp4]\n" + "\n".join(
                                   f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}"
                                   for l in TALK) + "\n")

    def test_vertical_shorts_framed_on_the_speaker_captioned_and_told(self):
        from constructive_media import ffmpeg, shorts

        finder = Finder()
        told = shorts.make(self.video, self.root / "out", script=self.script, count=2, shortest=10, longest=25,
                           finder=finder)
        self.assertEqual(len(told["shorts"]), 2)
        first = told["shorts"][0]
        found = ffmpeg.probe(first["file"])
        self.assertEqual((found.width, found.height), (1080, 1920))
        self.assertTrue(found.has_audio)
        self.assertAlmostEqual(found.duration_s, first["seconds"], delta=0.3)
        self.assertTrue(first["framed"].startswith("speaker"), first["framed"])
        self.assertIn("no voice could be matched", first["framed"])       # the stand-in faces have no mouths
        self.assertIn("speaker", [g["framing"] for g in first["framings"]])
        self.assertEqual({g["framing"] for g in first["framings"]}, {"speaker", "middle", "face", "group", "fit"})
        self.assertGreater(finder.asked, 20)          # two looks a second
        self.assertTrue(Path(first["file"]).with_suffix(".framings.png").is_file())
        self.assertTrue(Path(first["still"]).is_file())
        written = json.loads((self.root / "out" / "shorts.json").read_text())
        self.assertEqual(written["shorts"][0]["title"], first["title"])
        self.assertIn(first["title"], (self.root / "out" / "index.md").read_text())

    def test_captions_are_drawn_on_the_picture(self):
        from constructive_media import ffmpeg, shorts

        with_text = shorts.make(self.video, self.root / "a", script=self.script, count=1, shortest=10, longest=35,
                                finder=Finder())["shorts"][0]["file"]
        without = shorts.make(self.video, self.root / "b", script=self.script, count=1, shortest=10, longest=35,
                              finder=Finder(), captions=False)["shorts"][0]["file"]
        grab = lambda f: ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", "2", "-i", f, "-frames:v", "1",  # noqa: E731
                                    "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True).stdout
        a, b = grab(with_text), grab(without)
        self.assertEqual(len(a), len(b))
        self.assertGreater(sum(1 for x, y in zip(a, b) if abs(x - y) > 60), 2000)

    def test_a_video_stored_sideways_is_framed_as_it_is_shown(self):
        from constructive_media import ffmpeg, shorts

        stored = self.root / "stored.mp4"
        ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-y", "-display_rotation", "90", "-i", self.video, "-c", "copy",
                   stored)
        shown = ffmpeg.probe(stored)
        self.assertEqual(shorts._shown_size(stored, shown), (360, 640))
        told = shorts.make(stored, self.root / "r", script=self.script, count=1, shortest=10, longest=20,
                           aspect="1:1", finder=Finder())
        self.assertEqual((ffmpeg.probe(told["shorts"][0]["file"]).width,
                          ffmpeg.probe(told["shorts"][0]["file"]).height), (1080, 1080))
        whole = shorts.make(stored, self.root / "w", script=self.script, count=1, shortest=10, longest=20,
                            aspect="original")
        self.assertEqual(whole["size"], [360, 640])
        made = ffmpeg.probe(whole["shorts"][0]["file"])
        self.assertEqual((made.width, made.height), (360, 640))

    def test_without_following_the_speaker_the_face_is_framed(self):
        from constructive_media import shorts

        told = shorts.make(self.video, self.root / "n", script=self.script, count=1, shortest=10, longest=20,
                           finder=Finder(), speaker=False)
        short = told["shorts"][0]
        self.assertTrue(short["framed"].startswith("face"), short["framed"])
        self.assertNotIn("speaker", [g["framing"] for g in short["framings"]])

    def test_what_was_left_out_off_the_record_is_told_and_the_words_beside_the_recording_are_used(self):
        from constructive_media import captions, shorts
        from constructive_media.shorts import edit

        script = self.root / "off.conv"
        script.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n[source talk.mp4]\n"
                          + "\n".join(f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}"
                                      for l in OFF) + "\n")
        captions.save_words(heard(OFF), edit.words_file(self.video))
        said = []
        told = shorts.make(self.video, self.root / "off", script=script, count=2, shortest=10, longest=30,
                           finder=Finder(), captions=False, progress=said.append)
        # What was left out is told once, by the command line from what is returned, not again on the way.
        self.assertFalse([line for line in said if line.startswith("left out")])
        self.assertTrue(told["edges"].startswith("sentences, by the words heard"), told["edges"])
        self.assertEqual(len(told["off_record"]), 1)
        self.assertTrue(told["left_out"])
        for short in told["shorts"]:
            self.assertFalse(short["start"] < told["off_record"][0]["end"]
                             and told["off_record"][0]["start"] < short["end"])
        written = json.loads((self.root / "off" / "shorts.json").read_text())
        self.assertEqual(written["left_out"], told["left_out"])
        index = (self.root / "off" / "index.md").read_text()
        self.assertIn("## Left out", index)
        self.assertIn("## Off the record", index)

    def test_original_size_and_what_cannot_be_made(self):
        from constructive_media import ffmpeg, shorts

        told = shorts.make(self.video, self.root / "o", script=self.script, count=1, shortest=10, longest=35,
                           aspect="original")
        self.assertEqual((ffmpeg.probe(told["shorts"][0]["file"]).width, told["size"]), (640, [640, 360]))
        for how in ({"aspect": "3:2"}, {"count": 0}, {"shortest": 50, "longest": 40}):
            with self.subTest(how=how), self.assertRaises(shorts.ShortsError):
                shorts.make(self.video, self.root / "x", script=self.script, **how)
        with self.assertRaises(shorts.ShortsError):
            shorts.make(self.video, self.root / "y", script=self.script, shortest=200, longest=300)
