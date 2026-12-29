"""The browser slot: Chrome driven over a pipe, against a stand-in program and against the real one."""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import adapters, browser, ffmpeg
from constructive_media.browser import BrowserError, chrome
from constructive_media.stage import film, serve

from .support import HAVE_FFMPEG, make_render, settings_in

# A program that answers as a browser does: messages end with a zero byte, in on 3 and out on 4.
STAND_IN = r'''
import base64, json, os, sys
log = open(os.environ["STAND_IN_LOG"], "a")
mode = os.environ.get("STAND_IN_MODE", "films")
print(json.dumps({"argv": sys.argv[1:]}), file=log, flush=True)
asked, held, at = 0, b"", ""

def say(message):
    os.write(4, json.dumps(message).encode() + b"\0")

while True:
    piece = os.read(3, 65536)
    if not piece:
        break
    held += piece
    while b"\0" in held:
        raw, held = held.split(b"\0", 1)
        message = json.loads(raw)
        method, session = message["method"], message.get("sessionId")
        print(json.dumps(message), file=log, flush=True)
        result = {}
        if method == "Browser.close":
            say({"id": message["id"], "result": {}})
            sys.exit(0)
        if method == "Target.createTarget":
            result = {"targetId": "a-tab"}
        elif method == "Target.attachToTarget":
            result = {"sessionId": "a-session"}
        elif method == "Page.navigate" and mode == "dies":
            sys.exit(1)
        elif method == "Page.navigate" and mode == "refuses":
            say({"id": message["id"], "sessionId": session, "error": {"message": "Cannot navigate to invalid URL"}})
            continue
        elif method == "Page.printToPDF":
            result = {"data": base64.b64encode(b"%PDF-1.4 a stand-in").decode()}
        elif method == "Page.captureScreenshot":
            result = {"data": base64.b64encode(b"a picture at " + at.encode()).decode()}
        elif method == "Runtime.evaluate" and "__stage.at(" in message["params"]["expression"]:
            at = message["params"]["expression"].split("(")[1].rstrip(")")
            result = {"result": {"type": "number", "value": float(at)}}
        elif method == "Runtime.evaluate" and "__stage" in message["params"]["expression"]:
            asked += 1
            state = None
            if mode == "films":
                state = {"startEpoch": 1000000, "seconds": 0.5, "done": asked >= 4}
                say({"method": "Page.screencastFrame", "sessionId": session, "params": {
                    "data": base64.b64encode(b"picture %d" % asked).decode(), "sessionId": asked,
                    "metadata": {"timestamp": 1000.0 + asked / 10}}})
                if asked == 2:
                    say({"method": "Runtime.exceptionThrown", "sessionId": session, "params": {"exceptionDetails": {
                        "text": "Uncaught", "exception": {"description": "TypeError: no deck\n    at page.js:1"}}}})
            elif mode == "dropped-opening":
                state = {"startEpoch": 1000000, "shownEpoch": 999950, "seconds": 2.0, "done": asked >= 2}
                if asked == 1:
                    say({"method": "Page.screencastFrame", "sessionId": session, "params": {
                        "data": base64.b64encode(b"stale background").decode(), "sessionId": 1,
                        "metadata": {"timestamp": 999.8}}})
                else:
                    say({"method": "Page.screencastFrame", "sessionId": session, "params": {
                        "data": base64.b64encode(b"later beat").decode(), "sessionId": 2,
                        "metadata": {"timestamp": 1001.5}}})
            elif mode == "pre-start-no-shown":
                state = {"startEpoch": 1000000, "seconds": 2.0, "done": asked >= 2}
                if asked == 1:
                    say({"method": "Page.screencastFrame", "sessionId": session, "params": {
                        "data": base64.b64encode(b"opening").decode(), "sessionId": 1,
                        "metadata": {"timestamp": 999.9}}})
            elif mode == "stills":
                state = {"seconds": 3.0, "still": asked >= 2, "notes": ["the page has no slide called `coda`"]}
            elif mode == "fails":
                state = {"error": "the timeline could not be read: 404"}
            result = {"result": {"type": "string", "value": json.dumps(state)}}
        say({"id": message["id"], "sessionId": session, "result": result})
'''


class StandInTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.program = self.folder / "browser"
        self.program.write_text(f"#!{sys.executable}\n{STAND_IN}")
        self.program.chmod(self.program.stat().st_mode | stat.S_IXUSR)
        self.log = self.folder / "log"
        self.settings = settings_in(self.folder / "home", models={"browser": str(self.program)})

    def use(self, mode="films"):
        patched = mock.patch.dict(os.environ, {"STAND_IN_LOG": str(self.log), "STAND_IN_MODE": mode})
        patched.start()
        self.addCleanup(patched.stop)
        return chrome.Chrome(settings=self.settings)

    def sent(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_the_slot_is_filled_by_chrome(self):
        self.assertIn("browser", adapters.SLOTS)
        self.assertEqual(adapters.registry().describe("browser", settings=self.settings).name, "chrome")
        self.assertTrue(callable(browser.browser))

    def test_a_page_is_filmed_until_it_says_it_is_done(self):
        filmed = self.use().film("http://127.0.0.1:1/?capture=1", self.folder / "frames", size=(640, 360),
                                 seconds=0.5)
        self.assertEqual(filmed.start, 1000.0)
        self.assertEqual([frame.at for frame in filmed.frames], [1000.1, 1000.2, 1000.3, 1000.4])
        self.assertEqual([frame.file.read_bytes() for frame in filmed.frames],
                         [b"picture %d" % number for number in (1, 2, 3, 4)])
        self.assertEqual(filmed.notes, ["TypeError: no deck"])
        sent = self.sent()
        self.assertIn("--remote-debugging-pipe", sent[0]["argv"])
        self.assertIn("--window-size=640,360", sent[0]["argv"])
        methods = [message["method"] for message in sent[1:]]
        self.assertLess(methods.index("Page.startScreencast"), methods.index("Page.navigate"))
        self.assertEqual(methods.count("Page.screencastFrameAck"), 4)    # every picture is answered for
        self.assertEqual(methods[-1], "Browser.close")
        metrics = [message for message in sent[1:] if message["method"] == "Emulation.setDeviceMetricsOverride"][0]
        self.assertEqual((metrics["params"]["width"], metrics["params"]["height"]), (640, 360))
        self.assertEqual(metrics["sessionId"], "a-session")

    def test_a_dropped_opening_frame_is_captured_with_a_screenshot(self):
        filmed = self.use("dropped-opening").film("http://127.0.0.1:1/?capture=1", self.folder / "frames",
                                                  size=(640, 360), seconds=2.0)
        self.assertEqual(filmed.start, 1000.0)
        self.assertEqual(filmed.shown, 999.95)
        self.assertEqual([frame.at for frame in filmed.frames], [999.8, 1000.0, 1001.5])
        self.assertEqual([frame.file.read_bytes() for frame in filmed.frames],
                         [b"stale background", b"a picture at ", b"later beat"])
        methods = [message["method"] for message in self.sent()[1:]]
        self.assertEqual(methods.count("Page.captureScreenshot"), 1)

    def test_a_custom_stage_without_shown_keeps_its_pre_start_frame(self):
        filmed = self.use("pre-start-no-shown").film("http://127.0.0.1:1/?capture=1", self.folder / "frames",
                                                     size=(640, 360), seconds=2.0)
        self.assertEqual([frame.at for frame in filmed.frames], [999.9])
        self.assertEqual([frame.file.read_bytes() for frame in filmed.frames], [b"opening"])
        methods = [message["method"] for message in self.sent()[1:]]
        self.assertNotIn("Page.captureScreenshot", methods)

    def test_a_page_is_printed(self):
        printed = self.use().print("http://127.0.0.1:1/", self.folder / "out" / "page.pdf")
        self.assertEqual(printed.read_bytes(), b"%PDF-1.4 a stand-in")

    def test_a_page_is_printed_as_pictures_of_the_screen(self):
        printed = self.use().print("http://127.0.0.1:1/", self.folder / "out" / "page.pdf", pictures=(640, 360))
        written = printed.read_bytes()
        self.assertEqual(written[:5], b"%PDF-")
        self.assertIn(b"/Count 1 ", written)                       # a page that says no length is one page long
        self.assertIn(b"/MediaBox [0 0 480 270]", written)         # 640 by 360 pixels, in points
        self.assertIn(b"/Width 1280 /Height 720", written)         # and the picture is twice that across
        self.assertIn(b"a picture at ", written)
        methods = [message["method"] for message in self.sent()[1:]]
        self.assertNotIn("Page.printToPDF", methods)
        taken = [message for message in self.sent()[1:] if message["method"] == "Page.captureScreenshot"][0]
        self.assertEqual(taken["params"]["clip"], {"x": 0, "y": 0, "width": 640, "height": 360, "scale": 1})

    def test_a_page_is_held_at_each_moment_and_a_picture_taken_there(self):
        wanted = [(0.7, self.folder / "stills" / "one.png"), (2.25, self.folder / "stills" / "two.png")]
        told = []
        notes = self.use("stills").stills("http://127.0.0.1:1/?still=1", wanted, size=(640, 360), tell=told.append)
        self.assertEqual([file.read_bytes() for _, file in wanted], [b"a picture at 0.7000", b"a picture at 2.2500"])
        self.assertEqual(notes, ["the page has no slide called `coda`"])
        self.assertEqual(told, ["  one.png", "  two.png"])
        sent = self.sent()
        self.assertIn("--window-size=640,360", sent[0]["argv"])
        methods = [message["method"] for message in sent[1:]]
        self.assertNotIn("Page.startScreencast", methods)                # nothing is filmed
        self.assertEqual(methods.count("Page.captureScreenshot"), 2)
        self.assertEqual(methods[-1], "Browser.close")
        # A picture is asked for only after the page has said it is at the moment.
        put = [number for number, message in enumerate(sent[1:])
               if message["method"] == "Runtime.evaluate" and "__stage.at(" in message["params"]["expression"]]
        taken = [number for number, method in enumerate(methods) if method == "Page.captureScreenshot"]
        self.assertEqual([after - before for before, after in zip(put, taken)], [1, 1])
        self.assertTrue(all(sent[1:][number]["params"]["awaitPromise"] for number in put))

    def test_a_page_that_cannot_be_held_still_is_an_error(self):
        with mock.patch.object(chrome, "READY_S", 0.4):
            with self.assertRaisesRegex(BrowserError, "never said it could be held still"):
                self.use("films").stills("http://127.0.0.1:1/", [(0.0, self.folder / "one.png")], size=(640, 360))
        self.assertFalse((self.folder / "one.png").exists())
        with self.assertRaisesRegex(BrowserError, "could not be read: 404"):
            self.use("fails").stills("http://127.0.0.1:1/", [(0.0, self.folder / "one.png")], size=(640, 360))

    def test_a_page_that_never_starts_is_an_error(self):
        with mock.patch.object(chrome, "READY_S", 0.4):
            with self.assertRaisesRegex(BrowserError, "never said it had started"):
                self.use("silent").film("http://127.0.0.1:1/", self.folder / "frames", size=(640, 360), seconds=1)
        self.assertEqual(self.sent()[-1]["method"], "Browser.close")   # and the browser is not left running

    def test_a_page_that_could_not_start_says_why(self):
        with self.assertRaisesRegex(BrowserError, "could not be read: 404"):
            self.use("fails").film("http://127.0.0.1:1/", self.folder / "frames", size=(640, 360), seconds=1)

    def test_a_browser_that_stops_is_an_error(self):
        with self.assertRaisesRegex(BrowserError, "stopped before it had finished"):
            self.use("dies").film("http://127.0.0.1:1/", self.folder / "frames", size=(640, 360), seconds=1)

    def test_what_the_browser_refuses_is_said(self):
        with self.assertRaisesRegex(BrowserError, "Cannot navigate"):
            self.use("refuses").print("nowhere", self.folder / "page.pdf")

    def test_more_flags_can_be_given(self):
        self.settings = settings_in(self.folder / "home", models={"browser": str(self.program)},
                                    extras={"browser": '{"flags": ["--no-sandbox"]}'})
        self.use().print("http://127.0.0.1:1/", self.folder / "page.pdf")
        self.assertIn("--no-sandbox", self.sent()[0]["argv"])
        with self.assertRaisesRegex(BrowserError, "EXTRA_BROWSER"):
            chrome.Chrome(settings=settings_in(self.folder / "home", models={"browser": str(self.program)},
                                               extras={"browser": '["--no-sandbox"]'}))

    def test_a_browser_that_is_not_there_is_said(self):
        with self.assertRaisesRegex(BrowserError, "not a program that can be run"):
            chrome.Chrome(settings=settings_in(self.folder / "home", models={"browser": "/nowhere/chrome"}))
        with mock.patch.object(chrome, "CANDIDATES", ("no-such-browser-anywhere",)):
            with self.assertRaisesRegex(BrowserError, "MODEL_BROWSER"):
                chrome.Chrome(settings=settings_in(self.folder / "home"))


def real_browser():
    try:
        return chrome.Chrome().program if HAVE_FFMPEG else None
    except BrowserError:
        return None


DECK = """<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="stage.css"><script src="stage.js" defer></script>
<style>
  [data-slide] { background: rgb(200, 0, 0); transition: none !important; }
  [data-step] { position: absolute; inset: 0; background: rgb(0, 160, 0); transition: none !important; }
</style>
<body data-stage="deck" data-stage-overlay="off"><section data-slide="title"><div data-step="1"></div></section></body>
"""


#: A deck that moves: a build that wipes in, a colour for whoever speaks, and a square the page draws by the clock.
MOVING = """<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="stage.css"><script src="stage.js" defer></script>
<style>
  [data-slide] { background: rgb(200, 0, 0); transition: none !important; }
  .build, .who, .late { position: absolute; width: 50%; }
  .build { left: 0; top: 0; height: 100%; background: rgb(0, 160, 0); --stage-time: 0.2s; }
  .who { right: 0; top: 0; height: 50%; }
  .late { right: 0; top: 50%; height: 50%; }
  body[data-stage-speaker="ada"] .who { background: rgb(0, 0, 200); }
  body[data-stage-speaker="grace"] .who { background: rgb(0, 160, 0); }
</style>
<body data-stage="deck" data-stage-overlay="off"><section data-slide="title">
  <div class="build" data-step="1" data-enter="wipe"></div><div class="who"></div><div class="late"></div>
</section>
<script>
  (function draw() {
    var since = window.stage ? window.stage.since('title', 1) : null;
    document.querySelector('.late').style.background = since !== null && since >= 0.6 ? 'rgb(0, 0, 200)' : '';
    requestAnimationFrame(draw);
  })();
</script></body>
"""


#: Two slides that fade as the stage's own do. The film is of the first; the second is last on the page.
OPENING = """<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="stage.css"><script src="stage.js" defer></script>
<body data-stage="deck" data-stage-overlay="off">
<section data-slide="title" style="background: rgb(0, 0, 200)"></section>
<section data-slide="last" style="background: rgb(0, 160, 0)"></section></body>
"""


@unittest.skipUnless(real_browser(), "no Chrome or Chromium, or no ffmpeg, is installed")
class RealBrowserTest(unittest.TestCase):
    """The real thing, where there is one: a deck filmed, and its build seen in the film."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        (self.folder / "deck").mkdir()
        (self.folder / "deck" / "index.html").write_text(DECK)

    def colour(self, at, where="64:64:128:58"):
        return tuple(ffmpeg.run("ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(at), "-i",
                                self.folder / "scene.mp4", "-frames:v", "1", "-vf", f"crop={where},scale=1:1",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout[:3])

    def test_a_deck_is_filmed_with_its_build_where_the_script_put_it(self):
        report = film.film(make_render(self.folder / "out"), self.folder / "scene.mp4", page=self.folder / "deck",
                           size=(320, 180), fps=25)
        self.assertEqual(report["notes"], [])
        made = ffmpeg.probe(self.folder / "scene.mp4")
        self.assertEqual((made.width, made.height), (320, 180))
        self.assertAlmostEqual(made.duration_s, 3.0, delta=0.1)
        red, green, _ = self.colour(0.7)     # the slide, before `[slide title step:1]` at 1.5 seconds
        self.assertGreater(red, 140)
        self.assertLess(green, 60)
        red, green, _ = self.colour(2.5)     # and after it, the build covers the slide
        self.assertLess(red, 60)
        self.assertGreater(green, 100)

    def test_what_arrives_is_seen_arriving_and_a_page_draws_by_the_script_s_clock(self):
        (self.folder / "deck" / "index.html").write_text(MOVING)
        report = film.film(make_render(self.folder / "out"), self.folder / "scene.mp4", page=self.folder / "deck",
                           size=(320, 180), fps=25)
        self.assertEqual(report["notes"], [])
        build, who, late = "32:32:64:74", "32:32:224:29", "32:32:224:119"

        def is_like(seen, wanted):
            for got, want in zip(seen, wanted):
                self.assertAlmostEqual(got, want, delta=70, msg=f"{seen} is not {wanted}")

        red, green, blue = (200, 0, 0), (0, 160, 0), (0, 0, 200)
        is_like(self.colour(0.7, build), red)        # `data-enter="wipe"` keeps the build off until its step, at 1.5
        is_like(self.colour(2.5, build), green)
        is_like(self.colour(0.7, who), blue)         # `data-stage-speaker` is whoever spoke last: Ada, then Grace
        is_like(self.colour(2.6, who), green)
        is_like(self.colour(1.8, late), red)         # `stage.since('title', 1)`: 0.3 seconds, and then 1.2
        is_like(self.colour(2.7, late), blue)

    def test_a_film_opens_on_its_first_slide_and_not_on_the_others_going_away(self):
        (self.folder / "deck" / "index.html").write_text(OPENING)
        film.film(make_render(self.folder / "out"), self.folder / "scene.mp4", page=self.folder / "deck",
                  size=(320, 180), fps=25)
        for at in (0.0, 0.12):
            red, green, blue = self.colour(at)
            self.assertGreater(blue, 140, f"at {at}")      # the first slide, whole, in the first picture
            self.assertLess(green, 60, f"at {at}")         # and nothing of the slide that is last on the page

    def test_a_still_is_the_picture_a_film_has_at_that_moment(self):
        (self.folder / "deck" / "index.html").write_text(MOVING.replace("--stage-time: 0.2s", "--stage-time: 1s"))
        report = film.stills(make_render(self.folder / "out"), self.folder / "stills", page=self.folder / "deck",
                             size=(320, 180), at=[0.7, "title:1+1", "title:1+0.3", "title:1+1.2", "title:1+0.5"],
                             sheets=True)
        self.assertEqual(report["notes"], [])
        self.assertEqual([Path(still["file"]).name for still in report["stills"]],
                         ["001_000.70s_title-0.png", "002_002.50s_title-1.png", "003_001.80s_title-1.png",
                          "004_002.70s_title-1.png", "005_002.00s_title-1.png"])
        first, built, soon, later, half = (Path(still["file"]) for still in report["stills"])
        made = ffmpeg.probe(first)
        self.assertEqual((made.width, made.height), (320, 180))
        build, who, late = "32:32:64:74", "32:32:224:29", "32:32:224:119"

        def is_like(picture, where, wanted):
            seen = tuple(ffmpeg.run("ffmpeg", "-hide_banner", "-loglevel", "error", "-i", picture, "-frames:v", "1",
                                    "-vf", f"crop={where},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                                    binary=True).stdout[:3])
            for got, want in zip(seen, wanted):
                self.assertAlmostEqual(got, want, delta=70, msg=f"{picture.name} at {where}: {seen} is not {wanted}")

        red, green, blue = (200, 0, 0), (0, 160, 0), (0, 0, 200)
        is_like(first, build, red)           # the build is off until its step, at 1.5 seconds
        is_like(built, build, green)
        is_like(first, who, blue)            # whoever spoke last: Ada, then Grace
        is_like(later, who, green)
        is_like(soon, late, red)             # `stage.since('title', 1)` is 0.3 seconds, and then 1.2
        is_like(later, late, blue)
        # A wipe that takes a second is half way across half a second after its step: not there, and not done.
        is_like(half, "8:32:8:74", green)
        is_like(half, "8:32:144:74", red)
        # Going back is the same picture as never having been further.
        again = film.stills(make_render(self.folder / "out"), self.folder / "again", page=self.folder / "deck",
                            size=(320, 180), at=[2.7, 0.7])
        is_like(Path(again["stills"][1]["file"]), build, red)
        is_like(Path(again["stills"][1]["file"]), late, red)
        # And the sheet holds them four to a picture, each at half its size.
        self.assertEqual([Path(laid).name for laid in report["sheets"]], ["sheet_01.jpg", "sheet_02.jpg"])
        laid = ffmpeg.probe(report["sheets"][0])
        self.assertEqual((laid.width, laid.height), (320, 180))

    def test_a_page_is_printed(self):
        with serve.Stage(page=self.folder / "deck") as stage:
            printed = chrome.Chrome().print(stage.url(), self.folder / "deck.pdf")
        self.assertEqual(printed.read_bytes()[:5], b"%PDF-")

    def test_a_page_is_printed_as_pictures(self):
        with serve.Stage(page=self.folder / "deck") as stage:
            printed = chrome.Chrome().print(stage.url(), self.folder / "deck.pdf", pictures=(320, 180))
        written = printed.read_bytes()
        self.assertEqual(written[:5], b"%PDF-")
        self.assertIn(b"/Filter /DCTDecode", written)
        self.assertIn(b"/Width 640 /Height 360", written)


if __name__ == "__main__":
    unittest.main()
