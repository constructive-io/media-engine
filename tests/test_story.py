import json
import os
import re
import unittest
from dataclasses import replace
from unittest import mock

from constructive_media.edit import EditError, assemble, story, timelines
from constructive_media.edit.assemble import Style

from .support import TEST_DATABASE_VARIABLE
from .test_assemble import LOOSE, Talks, member
from .test_cli import run


class Teller:
    """A stand-in model that orders passages by a word each has in it, and says why."""

    name = "made-up"

    def __init__(self, *words, extra=(), title="The Wall and the Light", logline="A coast, told by those who keep it.",
                 model="made-up-teller"):
        self.words, self.extra, self.title, self.logline, self.model, self.sent = words, extra, title, logline, model, []

    def numbers(self, prompt):
        """The number each passage was given, by a word in it."""
        listed = re.findall(r"^\[(\d+)\] \(\d+s\) (.*)$", prompt, flags=re.M)
        return {word: int(number) for number, said in listed for word in ("wick", "quarry", "herring") if word in said}

    def write(self, prompt, *, limit=200, as_json=False):
        self.sent.append((prompt, limit, as_json))
        numbers = self.numbers(prompt)
        chosen = [{"id": numbers[word], "why": f"the {word}   comes here"} for word in self.words if word in numbers]
        return "Here it is. " + json.dumps({"title": self.title, "logline": self.logline, "picks": [*chosen, *self.extra]})


class PicksTest(unittest.TestCase):
    def test_a_reply_is_read_as_numbers_in_the_order_given(self):
        reply = ('Sure. {"title": " The  Light ", "logline": "A keeper looks back.", "picks": '
                 '[{"id": 2, "why": "opens  with a question"}, {"id": "[0]"}, 1]}')
        self.assertEqual(story.picks(reply, 3),
                         ([(2, "opens with a question"), (0, None), (1, None)], 0, "The Light", "A keeper looks back."))

    def test_a_number_that_was_not_shown_or_was_used_already_is_ignored(self):
        reply = '{"picks": [{"id": 1}, {"id": 7}, {"id": 1}, {"id": "the first"}, {"id": -1}, {"id": 0}], "title": 4}'
        self.assertEqual(story.picks(reply, 3), ([(1, None), (0, None)], 4, None, None))
        self.assertEqual(story.picks("I would rather not say.", 3), ([], 0, None, None))
        self.assertEqual(story.picks('{"picks": "all of them"}', 3), ([], 0, None, None))
        self.assertEqual(story.picks(None, 3), ([], 0, None, None))

    def test_what_is_long_is_cut_to_length(self):
        chosen, _, title, logline = story.picks(json.dumps(
            {"title": "t" * 200, "logline": "l" * 400, "picks": [{"id": 0, "why": "w" * 300}]}), 1)
        self.assertEqual((len(chosen[0][1]), len(title), len(logline)), (story.WHY, story.TITLE, story.LOGLINE))

    def test_another_camera_is_used_after_one_when_another_was_rolling(self):
        main = member("main", "video", primary=True, length=40.0)
        second = member("second", "video", offset=5.0)
        cast = [main, member("collar"), second]
        self.assertIs(assemble.camera(cast, 10.0, 30.0, after=main.asset_id), second)
        self.assertIs(assemble.camera(cast, 10.0, 30.0, after=second.asset_id), main)
        self.assertIs(assemble.camera(cast, 1.0, 4.0, after=main.asset_id), main)
        self.assertIsNone(assemble.camera(cast, 70.0, 80.0, after=main.asset_id))


class Stories(Talks):
    def setUp(self):
        super().setUp()
        self.wall()

    def slip(self):
        """A second camera on the quay, started three seconds before the first."""
        self.second_camera = self.asset("slip.mov", medium="video")
        ((take_id,),) = self.query("SELECT id FROM media.takes WHERE name = 'made-up-harbour-wall'")
        self.join(self.second_camera, "camera", take_id=take_id, offset=-3.0)


class StoryTest(Stories):
    def test_a_model_chooses_passages_and_their_order_and_its_reasons_are_kept(self):
        teller = Teller("herring", "wick")
        told = story.tell("made-up-story", LOOSE, project="made-up", about="the  people of the coast", by=teller)
        self.assertEqual([part.passage_id for part in told.made.parts], [self.fish, self.first])
        self.assertEqual((told.title, told.logline, told.shown, told.ignored, told.model),
                         ("The Wall and the Light", "A coast, told by those who keep it.", 3, 0, "made-up-teller"))
        cut = timelines.load("made-up-story")
        self.assertEqual((cut.title, cut.logline), (told.title, told.logline))
        self.assertEqual([clip.note for clip in cut.clips], ["the herring comes here", "the wick comes here"])
        self.assertEqual([clip.picture for clip in cut.clips], [self.quay, self.camera])
        self.assertEqual(cut.clips[1].sound, self.collar)
        self.assertEqual(cut.params["story"], {"model": "made-up-teller", "pool": 3, "about": "the  people of the coast"})
        self.assertEqual(cut.params["style"]["target_s"], 60.0)
        # Only the cut itself was stored: finding what suits it wrote nothing.
        self.assertEqual([cut.name for cut in timelines.listing()], ["made-up-story"])

    def test_the_model_is_shown_what_suits_the_cut_and_nothing_asked_not_to_be_used(self):
        teller = Teller("quarry", "herring")
        story.tell("made-up-story", LOOSE, project="made-up", about="the people of the coast", by=teller)
        ((prompt, limit, as_json),) = teller.sent
        self.assertEqual((limit, as_json), (1500, True))
        self.assertEqual(sorted(teller.numbers(prompt).values()), [0, 1, 2])
        self.assertIn("together run about 60 seconds", prompt)
        self.assertIn('The film is to be about: "the people of the coast"', prompt)
        self.assertNotIn("Off the record", prompt)
        self.assertNotIn("asleep at his post", prompt)
        teller = Teller("wick", "quarry", "herring")
        story.tell("made-up-other", LOOSE, project="made-up", pool=2, by=teller)
        self.assertEqual(len(teller.numbers(teller.sent[0][0])), 2)
        self.assertNotIn("The film is to be about", teller.sent[0][0])

    def test_picks_that_cannot_be_used_are_counted_and_left_out(self):
        teller = Teller("wick", "herring", extra=[{"id": 9, "why": "made up"}, {"id": "none"}])
        told = story.tell("made-up-story", LOOSE, project="made-up", by=teller)
        self.assertEqual(([part.passage_id for part in told.made.parts], told.ignored), ([self.first, self.fish], 2))
        # A pick that would run past the length is left out, and the ones after it that fit are not.
        teller = Teller("wick", "quarry", "herring")
        told = story.tell("made-up-short", replace(LOOSE, target_s=32.0), project="made-up", by=teller)
        self.assertEqual(([part.passage_id for part in told.made.parts], told.ignored), ([self.first, self.fish], 1))

    def test_a_title_given_by_a_person_stands(self):
        told = story.tell("made-up-story", LOOSE, project="made-up", title="Thirty Winters", by=Teller("wick", "quarry"))
        self.assertEqual((told.title, timelines.load("made-up-story").title), ("Thirty Winters", "Thirty Winters"))

    def test_no_story_is_stored_when_there_is_none_to_tell(self):
        def refused(teller, **scope):
            with self.assertRaises(EditError) as raised:
                story.tell("made-up-story", LOOSE, **{"project": "made-up", "by": teller, **scope})
            return str(raised.exception)

        self.assertEqual(refused(Teller("wick")), "made-up-teller gave no order that could be used for "
                                                  "'made-up-story': it was shown 3 passages and chose 1 of them")
        self.assertEqual(refused(Teller()), "made-up-teller gave no order that could be used for "
                                            "'made-up-story': it was shown 3 passages and chose 0 of them")
        untold = Teller("wick", "quarry")
        self.assertEqual(refused(untold, project=None, take="made-up-lighthouse"),
                         "only 1 passage here suits 'made-up-story': a story is chosen from two or more")
        self.assertEqual(refused(untold, pool=1), "a story is chosen from two passages or more")
        self.assertEqual(untold.sent, [])
        self.assertEqual(timelines.listing(), [])


class SwitchTest(Stories):
    def test_each_clip_is_seen_through_another_camera_than_the_one_before_and_heard_as_it_was(self):
        self.slip()
        named = [self.short(self.built), self.short(self.fish)]
        plain = assemble.interview("made-up-plain", LOOSE, only=named)
        self.assertEqual([(clip.picture, clip.sound) for clip in plain.timeline.clips],
                         [(self.quay, None), (self.quay, None)])
        made = assemble.interview("made-up-angles", LOOSE, only=named, switch=True)
        first, second = made.timeline.clips
        was = plain.timeline.clips[1]
        self.assertEqual(first, plain.timeline.clips[0])
        # The second camera started three seconds earlier, so its own time is three seconds on.
        self.assertEqual((second.picture, second.start_s, second.end_s), (self.second_camera, was.start_s + 3.0, was.end_s + 3.0))
        self.assertEqual((second.sound, second.sound_start_s, second.sound_end_s), (self.quay, was.start_s, was.end_s))
        self.assertEqual([(part.picture, part.sound) for part in made.parts], [("quay.mov", None), ("slip.mov", "quay.mov")])
        self.assertEqual((made.timeline.params.get("switch"), plain.timeline.params.get("switch")), (True, None))
        self.assertEqual(made.timeline.duration_s, plain.timeline.duration_s)

    def test_a_microphone_goes_on_being_heard_and_one_camera_alone_is_not_changed(self):
        named = [self.short(self.first), self.short(self.built), self.short(self.fish)]
        made = assemble.interview("made-up-angles", LOOSE, only=named, switch=True)
        self.assertEqual([(clip.picture, clip.sound) for clip in made.timeline.clips],
                         [(self.camera, self.collar), (self.quay, None), (self.quay, None)])

    def test_a_story_can_change_camera_too(self):
        self.slip()
        told = story.tell("made-up-story", LOOSE, project="made-up", switch=True, by=Teller("herring", "quarry", "wick"))
        self.assertEqual([clip.picture for clip in told.made.timeline.clips], [self.quay, self.second_camera, self.camera])
        self.assertEqual([clip.sound for clip in told.made.timeline.clips], [None, self.quay, self.collar])


class StoryCommandsTest(Stories):
    def setUp(self):
        super().setUp()
        self.teller = Teller("herring", "wick", extra=[{"id": 9}])
        for patch in (
            mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_HOME": "/made-up/home",
                                         "CONSTRUCTIVE_MEDIA_DATABASE_URL": os.environ[TEST_DATABASE_VARIABLE]}),
            mock.patch("constructive_media.text.writer", return_value=self.teller),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_story_is_assembled_and_what_the_model_said_is_shown(self):
        loose = ("--min-words", "20", "--min-length", "5", "--target", "60")
        status, out, _ = run("assemble", "made-up-story", "--project", "made-up", *loose, "--story",
                             "--about", "the people of the coast", "--dry-run")
        self.assertEqual(status, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "The Wall and the Light: A coast, told by those who keep it.")
        self.assertRegex(lines[1], r"^    1  0:40\.0-0:\d\d\.\d  \(\d+\.\ds\)  quay\.mov  kept  My mother sold fish")
        self.assertEqual(lines[2], "       the herring comes here")
        self.assertRegex(lines[3], r"^    2  0:10\.0-0:29\.9  \(19\.9s\)  lighthouse\.mov with collar\.wav  kept  So how long")
        self.assertEqual(lines[4], "       the wick comes here")
        self.assertEqual(lines[5], "chosen and ordered by made-up-teller, from the best 3 passages; "
                                   "1 of its picks could not be used")
        self.assertRegex(lines[6], r"^2 clips, 0:\d\d\.\d of 1:00\.0, from 2 passages$")
        self.assertEqual(lines[-1], "nothing was written")
        self.assertEqual(run("timelines")[1], "0 timelines\n")
        self.assertIn("the people of the coast", self.teller.sent[0][0])

        self.slip()
        self.teller.words = ("quarry", "herring")
        status, out, _ = run("assemble", "made-up-story", "--takes", "wall", *loose, "--story", "--switch",
                             "--pool", "2", "--title", "Sixty Winters")
        self.assertEqual(status, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Sixty Winters: A coast, told by those who keep it.")
        self.assertRegex(lines[3], r"^    2  0:43\.0-0:\d\d\.\d  \(\d+\.\ds\)  slip\.mov with quay\.mov  kept  My mother sold fish")
        self.assertEqual(run("timelines")[1].splitlines()[-1], "1 timelines")
        shown = run("timeline", "made-up-story")[1].splitlines()
        self.assertEqual(shown[-2], "Sixty Winters: A coast, told by those who keep it.")

    def test_what_does_not_go_with_a_story_is_refused(self):
        for given, said in (
            (("--about", "the coast"), "--about and --pool say how a story is chosen: give --story with them"),
            (("--pool", "5"), "--about and --pool say how a story is chosen: give --story with them"),
            (("--story", "--passage", "0123456789ab"),
             "--story chooses the passages and their order itself: leave out --passage and --after"),
            (("--story", "--after", "made-up-talk"),
             "--story chooses the passages and their order itself: leave out --passage and --after"),
        ):
            self.assertEqual(run("assemble", "made-up-story", "--project", "made-up", *given)[0], said)
        status, _, err = run("assemble", "made-up-story", "--take", "made-up-lighthouse", "--min-words", "20",
                             "--min-length", "5", "--story")
        self.assertEqual((status, err), (1, "media: only 1 passage here suits 'made-up-story': a story is chosen "
                                            "from two or more\n"))
        self.assertEqual(self.teller.sent, [])
