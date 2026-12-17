---
name: constructive-media
description: Constructive Media — one engine for video, images, audio and voice, driven by the `media` command line with its state in PostgreSQL. Use when asked to "render a .conv", "turn a script into audio", "make a voiced scene", "say this script", "say this in a voice", "give a persona a voice", "clone a voice", "audition a voice", "blend two voices", "mix voices", "make a new voice from two", "make a quick voice", "a fast voice for talking", "mimic a voice", "use Kokoro", "say this recording in another voice", "revoice a recording", "ADR", "replace the dialogue in a video", "fix bad audio in a video", "clean voices for each person in a video", "make stems for each speaker", "convert a voice", "talk in a cloned voice", "take a voice out of a song", "separate a voice from music", "remove the music from under a voice", "remove filler words", "cut the ums out of a recording", "add captions", "burn in subtitles", "caption a video", "TikTok-style captions", "word-by-word captions", "clean up a talk", "turn a recording into a script", "write a recording as a .conv", "who is speaking in this recording", "recognise a voice", "evaluate a speech model", "compare transcription models", "say numbers and acronyms properly", "preview how a line will be said", "make a narrated deck", "film a deck", "turn a script into a video", "make a walkthrough video", "narrate a document", "add a voice library", "set up the media engine", "ingest footage", "transcribe recordings", "find the best takes", "make a cut", "render a cut", "generate an image", "generate a video", "make a picture from a prompt", "lip sync a video", "make a face say a recording", "make a picture talk", "use LatentSync", "find the best moments in a video", "find highlights", "what is worth clipping", "make TikTok clips from a talk", "find the hook", "make a music visualizer", "visualize a song", "a 3D scene that moves with the music", "make visuals for a podcast", "use Vim3D", "render a scene", "render a 3D scene", "render with Blender", "use Cycles", "use EEVEE", "render frames", "preview a 3D scene", "render a glTF", "render USD", "export a Vim3D scene to Blender", "split a render across machines", "make a vertical video", "reframe to 9:16", "crop a video for TikTok", "follow the speaker", "make a video tall", "write a 3D scene from a prompt", "make shorts", "cut a TikTok", "edit a short", "zoom in on a line", "add a push-in", "pan across", "add a dissolve", "add a J-cut", "change who the frame follows", "re-render a short", "make Reels from a video", "make a vibes reel", "cut footage to music", "find the good shots in my footage", "which shots are good", "make a b-roll reel", "cut on the beat", "find the best moments in a video", "cut clips from a podcast", "vertical video", "make a scene from a description", "generate a Vim3D scene", "talk to a model", "have a voice conversation", "measure the voice latency", "tag faces in photos", "recognize family members in photos", "organize old photos", "date old photos", "rename photos by date", "sort my photos", "find duplicate photos", "remove duplicate photos", "open the photos page", "OCR a page", "OCR a PDF", "transcribe a scanned document", "read a scanned page", "read the words on a slide", "serve an OCR model", "where should I put these files", "make a workspace", "what is being worked on", "free disk space", or to choose a model, an adapter or a plugin for the engine.
compatibility: Python 3.11+, PostgreSQL 17+ with pgvector, pgpm, ffmpeg, whisper.cpp; Chrome or Chromium for video of a page
metadata:
  author: constructive-io
  version: "0.31.0"
---

# Constructive Media

One engine for video, images, audio and voice. Everything it knows is kept in a
PostgreSQL database, everything it does is a `media` command, and every model it
uses is reached through an adapter you can swap.

It is the renderer for the [`.conv` format](https://github.com/constructive-io/conversation-format):
a plain-text script of who speaks, what they say and what is heard around them
goes in, and a mixed recording comes out.

## When to apply

- **A script to sound:** writing a `.conv` script, checking it, giving its
  personas voices, rendering it, saying one line again.
- **A script to video:** filming a deck, a document or a walkthrough that
  follows the recording. See [A script to video](#a-script-to-video).
- **Voices:** saying a few words in a voice, cutting a clip to clone from,
  auditioning a voice, blending voices into a new one, a quick voice for
  talking that leans towards a recording, a recording said again in
  another voice, sharing voices, sounds
  and faces as a library. See
  [Voices and libraries](#voices-and-libraries).
- **Footage to a cut:** ingesting recordings, transcribing them, telling voices
  apart, ranking what is worth using, assembling and rendering a cut. See
  [references/footage.md](references/footage.md).
- **A recording cleaned up and written down:** filler words cut out of a talk,
  any recording written as a `.conv` with each line's times, a voice offered
  the persona it sounds like, a model scored with `media eval`. See
  [A recording cleaned up and written down](#a-recording-cleaned-up-and-written-down).
- **Pictures and video from a description:** asking a model for one, and
  keeping what it made apart from what was filmed. See
  [Pictures and video from a description](#pictures-and-video-from-a-description).
- **Talking with a model:** a page that hears, answers and speaks, and how
  long it makes someone wait. See [Talk with a model](#talk-with-a-model).
- **Reels from footage:** the best-looking moments of a folder of clips found
  and cut to music on the beat, 9:16, as an editable script. See
  [Reels from a folder of footage](#reels-from-a-folder-of-footage).
- **Photographs:** a folder of old family photographs dated, the faces in
  them found, grouped and named, and the photographs copied or renamed into
  order. See [Photographs](#photographs-dated-faces-named-put-in-order).
- **Reading a page or a document:** a scanned PDF into Markdown, read by
  several readers and checked word by word, with a report of what to look
  at; the words on a slide or a frame. See [Reading a page](#reading-a-page).
- **Setting up:** the database, the speech server, the settings, an adapter or
  a plugin.

## How the pieces fit

| Piece | Where | What it does |
| --- | --- | --- |
| The `.conv` format | [conversation-format](https://github.com/constructive-io/conversation-format) | says what a script may hold; has the `conv` skill for writing one |
| `conv`, from `@conversation/cli` on npm | the same repository | checks a script and prints it as JSON. It makes no sound |
| `media`, this engine | here | checks a script with a parser of its own, then says and mixes it |
| Plugins | [media-engine-plugins](https://github.com/constructive-io/media-engine-plugins) | optional adapters, each a package installed apart |
| Libraries | repositories of your own, started with `media init library NAME` from [media-engine-boilerplates](https://github.com/constructive-io/media-engine-boilerplates) | voices to clone, banks of sounds and faces, added with `media library add` |
| Projects | a workspace of your own, started with `media init` from [media-engine-boilerplates](https://github.com/constructive-io/media-engine-boilerplates) | a pnpm workspace whose packages are what `media film` records; `media init workspace NAME`, then `media init deck NAME` inside it, or `walkthrough`, `animation` or `document` |

`media` is the engine's command. The same command is installed as
`constructive-media`. Every command that speaks takes the voice by
name: there is no command that belongs to one voice.

`conv` and `media` do not call each other. They agree on what a script means
because the engine's parser is held to the format's own conformance files, kept
in [`tests/fixtures/conversation-format`](../../../tests/fixtures/conversation-format).
A script that `conv check` passes is a script `media conv` passes.

## Where work goes

Put engine work in a space, not a folder of your own. Before a piece of work
that makes files (a cut, shorts, an audition, a render to look at):

```sh
cd "$(media space harbour-shorts --note "what this is for")"
export CONSTRUCTIVE_MEDIA_SPACE=harbour-shorts
```

`media space NAME` makes or reuses `spaces/YYYY-MM-DD_NAME/` in the work folder
and prints its path. With `CONSTRUCTIVE_MEDIA_SPACE` set, `media render`, `export`,
`pull`, `audition`, `ab` and `eval` given no `--out` write there (`media generate`
still writes to the work folder's `generated`), and a command run in a space notes
what it wrote in `space.json`. `media spaces` shows what is being worked on. A space
is cache: copy a final out of it, and `media space NAME --keep` one that must
stay. Review verdicts, and any file the engine did not write as it is (a `.conv`
you edited, a file you put there), keep their space on their own. A
folder that already exists is taken in where it is with
`media space --adopt PATH NAME`, never moved. Where everything else goes:
[docs/STORAGE.md](../../../docs/STORAGE.md).

## Set up, once

```sh
git clone https://github.com/constructive-io/media-engine
cd media-engine
pnpm install

# 1. A database. Docker, or skip these two lines and export PGHOST/PGPORT/PGUSER/PGPASSWORD
pgpm docker start
eval "$(pgpm env)"
pgpm deploy --database media --createdb --yes --package media-video
pgpm deploy --database media --yes --package media-audio

# 2. The engine, and the two programs it runs
pip install ".[audio]"            # ".[all]" for footage as well
brew install ffmpeg whisper.cpp   # or your system's packages

# 3. Where the database is
export CONSTRUCTIVE_MEDIA_DATABASE_URL=postgres://postgres:password@localhost:5432/media

media status                      # the database it found and what it holds
```

Never stop a PostgreSQL that is already running to make room for Docker: use
it, by exporting the `PG*` variables for it.

## A script to sound

**1. Write the script.** Save this as `scene.conv`
(the same scene is in [`examples/scene.conv`](../../../examples/scene.conv)):

```conv
@characters
ADA:   { persona: ada }
GRACE: { persona: grace, reverb: room }
---
ADA: The lantern is lit at dusk.
GRACE: Then we should leave before the tide comes in.
[pause 0.5]
ADA[whisper]: Bring the map, <break 0.3> and the small brass key.
```

**2. Check it.** No database and no model is needed for this:

```sh
media conv scene.conv         # ok, or every problem with its line and how to mend it
media conv scene.conv --json  # the scene the script describes
```

On a machine with Node.js and no engine, `npx @conversation/cli check scene.conv`
is the same check, from the format's own parser.

**3. Point the engine at a speech server.** Any server that answers the usual
`audio/speech` request will do, on your machine or hosted:

```sh
export CONSTRUCTIVE_MEDIA_URL_SPEECH=http://localhost:8080/v1
export CONSTRUCTIVE_MEDIA_MODEL_SPEECH=the-name-the-server-knows-its-model-by
export CONSTRUCTIVE_MEDIA_KEY_SPEECH=...     # only if the server wants a key
```

No speech server yet? On a Mac, `python3 examples/mac-voice-server.py` speaks
with the system's own voice, which is enough to hear a script end to end. Use
`CONSTRUCTIVE_MEDIA_MODEL_SPEECH=say` with it.

**4. Give everybody a voice.** A voice is a name the speech server knows, kept
against a persona. No recording is stored:

```sh
media voice ada   the-servers-name-for-a-voice --new
media voice grace another-of-its-voices --new
media voice ada   a-quieter-voice --emotion whisper  # optional: one voice per emotion
media voices
media persona ada --kind character --bio "Keeps the light."  # who she is: a real person, or an invented character
media personas                   # everybody, what kind they are and how many voices each has
```

**5. Render.**

```sh
media say scene.conv out/scene.flac --stems
```

```
out/scene.flac                  the mix, at -16 LUFS
out/scene.lines/line_001.wav    every line as it was said
out/scene.stems/dialogue.wav    each track on its own, with --stems
out/scene.words.json            every word with when it was said, spelt as the script spells it
out/scene.manifest.json         each line's seed, takes and verdict, and where everything landed
```

The words file is timed by the listening each line already had, so a render or
its film is never put through Whisper again to be captioned or cut into shorts.

Each line is said, listened back to with Whisper, compared with its words, and
said again with another seed until a take passes. A take that stutters, or
that stops in the middle of its last word, does not pass; a line of one word
is not judged by its ending, so listen to those yourself. The first render downloads
the Whisper model (about 1.6 GB) into `~/.constructive-media/models`.

**6. Change one thing.** Edit the script, then say again only what changed.
Every other line is kept as it was:

```sh
media say scene.conv out/scene.flac --only grace  # one persona's lines
media say scene.conv out/scene.flac --only 2,3    # lines by number, as in out/scene.lines/
media say scene.conv out/scene.flac --keep        # only the music or the sounds changed: nothing is said again
```

`--keep` still says a line that is new, whose words have changed, or that is
said differently: a new break, seed, emotion or speed, or a layer that changes it.

**How fast words are said: speed.** A voice sets its own pace, and a cloned
one often hurries a long line. `speed:` slows it or quickens it, from 0.5 to
2, where 1 is the voice's own pace and 0.9 a tenth slower. Nothing changes
until one is written. The nearest one wins: a span's, then its line's, then
its character's, then `--speed` for whoever names none.

```sh
media say scene.conv out/scene.flac --speed 0.9     # every line a tenth slower, but those that name a speed
media say scene.conv out/scene.flac --sentences     # a long line said a few sentences at a time
media say --voice ada "The lantern is lit at dusk." out/line.wav --speed 0.85
```

In the script: `ADA: { persona: ada, speed: 0.9 }` under `@characters`,
`ADA[speed:1.1]: ...` on a line, `{speed:0.8: these words}` inside one. A
voice that can be told how fast to speak is told (Kokoro); any other is said
at its own pace and stretched in time, its pitch kept. Stay near 1: the
further from it, the more a stretched voice shows it, so listen to a line or
two before a whole script is said that way. A `<break>` is as long as it
says at any speed. `--sentences` says a line of several
sentences in pieces of whole sentences, each gathered to 25 words
(`--sentences 40` for more, `--sentences 1` for every sentence by itself),
so a long turn is said at the pace of a short one; the pieces are checked one
by one and joined. Each line's `wpm` in the manifest is the words a minute it
came out at, and `pace` at its top is the middle of them and the lines more
than a fifth away from it, which `media say` prints: read that before
listening for a line that runs away. A line is not far from the others for
being asked to be slower or faster: the speed asked of its words (the line's
`speed` in the manifest) is divided out first.

**How words are said: layers.** The voice is not handed the script as it is
written. Layers lay how each line is said over what it says, and the script
keeps its words; what the voice was given is each line's `spoken` in the
manifest, and the check compares what it hears with that. `numbers` ("2016"
is *twenty sixteen*, "$1.5M" *one point five million dollars*), `web`
("example.com" is *example dot com*) and `acronyms` ("FAQ" is *F A Q*) are on.
`tech-words` and `fillers` (leaves out "um" and "uh", for a transcript said
again) are there to switch on. A project's own names and mishearings go in a
word list beside the script, never in the engine:
`{"heard": {"Lumen": ["loo men"]}, "say": {"Qx": "queue ex"}, "keep": ["NOAA"]}`.

```sh
media say scene.conv --dry-run                                  # each line said differently, and nothing said
media say scene.conv out/scene.flac --layers default,fillers,words.json
media say scene.conv out/scene.flac --layers none               # every line as it is written
```

Run the dry run before rendering a transcript or anything with numbers,
names or capitals in it, and read it: a name a layer gets wrong goes in the
word list.

**Shown one way, said another.** When one word in one line has to be said
differently from how it is written, and a word list is too wide for it, write
both in the line: `{written|said}`. `ADA: Our {CVSS|C V S S} score fell
{19x|nineteen times}.` is said "Our C V S S score fell nineteen times." and
shown "Our CVSS score fell 19x." Either side may be empty: `1.5{M|}` is shown
"1.5M" and said "1.5"; `{|um}` is said and never shown. The line's `text` in
the manifest is how it is said, and `shown` beside it is how it is written,
which is what the stage's captions show (`conv.shown`, `conv.said` read a line
either way). Respell this way rather than rewriting the line to be said: the
script then keeps the words a caption or a short needs. A respelling goes
outside a `{emotion: …}` span, never inside one.

## A script to video

`media say` writes down when every line and mark fell. `media film` opens a page in a
browser with no window, lets it follow the recording, and lays the pictures
under the sound. The whole of it is in [docs/STAGE.md](../../../docs/STAGE.md).

**1. Say what is on the screen, in the script.** These marks are part of the
format; a renderer of sound alone passes over them:

| Write | To get |
| --- | --- |
| `[slide pricing]` | the slide called `pricing` |
| `[slide pricing step:2]` | its steps up to 2 revealed |
| `<slide pricing step:3>` inside a line | step 3 revealed where the words have reached, the sentence still said in one breath |
| `[speakers faces lower-third waveform captions]` | what is drawn of whoever speaks |
| `[speakers off]` | nothing drawn of them |
| `[video DEMO]` | the clip `DEMO` takes the screen and is heard |
| `ADA: { persona: ada, name: Ada Marsh, title: Keeper }` | the words on her lower third |

**2. Make the page.** Any HTML that loads `stage.js` and `stage.css` (the
engine hands both over; a page never carries a copy) and marks its parts:

| In the page | Means |
| --- | --- |
| `<body data-stage="deck">` | one slide at a time. `document` scrolls to what is being read; `walkthrough` moves a pointer across a screen; `plain` leaves the page alone |
| `data-slide="pricing"` | what `[slide pricing]` shows |
| `data-step="2"` | revealed at `step:2` |
| `data-enter="left"` | how it arrives: `rise`, `fade`, `left`, `right`, `grow`, `pop`, `wipe`, or `draw` for an SVG stroke. `style="--stage-delay: 0.15s"` holds one back, `--stage-time` is how long it takes |
| `data-point="60%,40%"` | where a walkthrough's pointer goes |

A build per spoken line reads best: put `[slide ID step:N]` before the line
that speaks of it, or `<slide ID step:N>` inside the line when the build
belongs to a clause in the middle of a sentence. Do not cut a sentence into
two lines to cue a build; the voice starts over at every line. `body[data-stage-speaker="ada"]` styles the page by who is
talking. What a page draws itself, a chart filling or a clock, is drawn from
`window.stage.since('pricing', 2)`, the seconds since the script reached that
step (null before it), so the film and the preview agree. The engine names
whoever speaks first at the bottom left: keep that corner of a slide clear.
All of it is in [docs/STAGE.md](../../../docs/STAGE.md).

There is a deck in [`examples/talk`](../../../examples/talk).

**3. Look at it, then film it.**

```sh
media say   examples/talk/talk.conv out/talk.flac
media still out/talk.flac out/stills --page examples/talk --sheet  # a picture of every beat, in seconds; --at pricing:2+0.4 for one moment
media film  out/talk.flac out/talk.mp4 --page examples/talk  # 1920x1080 at 30 a second, unless --size and --fps say; --bitrate 1M for a file a third the size
media film  out/talk.flac out/talk-clean.mp4 --page examples/talk --clean  # no faces, names or captions drawn: the film to cut shorts from
media stage out/talk.flac --page examples/talk              # the same page in your browser, to scrub through
media print examples/talk out/talk.pdf                      # the page as a PDF; --pictures for a deck whose glows and gradients print wrong
```

Beside the film go `out/talk.words.json` (the render's words, on the film's
clock) and `out/talk.script.json` (every line and slide with when it falls),
so `media shorts out/talk.mp4` finds the words it cuts by without hearing the
film. Without `--page` the built-in page is filmed: whoever speaks, their words and
a waveform. Filming is in real time, a minute for a minute, and needs a Chrome
or Chromium that is already installed
(`CONSTRUCTIVE_MEDIA_MODEL_BROWSER` names one that is not found by itself).
Its frames go in a temporary `stage-PID-…` folder that is removed however the
film ends (done, failed, Ctrl-C or `kill`); `--keep FOLDER` leaves them there
to look at instead.

**4. Look at it.** Read the pictures `media still` wrote (`out/stills/sheet_01.jpg`
and on, four beats to a sheet) after every change to the page, and fit the page
to the script that way: it takes seconds, and a film takes as long as the talk.
A still shows what the page draws from `window.stage` exactly as the film will;
a CSS animation or a timer of the page's own it shows only finished, which is
one more reason to draw from the script's clock. Both commands print anything
the page complained of. A slide the script names and the page does not have is
one of those. After filming, pull a frame out with
`ffmpeg -ss 12 -i out/talk.mp4 -frames:v 1 frame.png` and look at it before
saying the video is right.

## Voices and libraries

All of it is in [docs/VOICES.md](../../../docs/VOICES.md) and
[docs/LIBRARIES.md](../../../docs/LIBRARIES.md).

**Say a few words in a voice**, with no script:

```sh
media say --voice ada "The lantern is lit at dusk." out/line.wav
media say --voice ada --emotion whisper "Bring the map." out/quiet.wav
```

It prints how the words came out, and under that what is worth a listen in a
take that passed, as a script's lines have it:

```
ada/neutral seed 4100, 1 take, clean: out/line.wav
  worth a listen (it may stop early: -40 dB at its end)
```

**Record a voice, mood by mood**, in a browser: `media record LIBRARY` serves a
page that gives the person words to read in each mood (neutral, excited, warm,
firm, tender, whisper, or one of their own), checks every take (its length, its
level, the room's noise, a quiet at each end), cuts the take they choose into
the library's clip for that mood with the consent they give, and lets them hear
the voice say something new. The person records; an agent starts it and says
where it is served.

**Give a persona a voice to clone**, where the speech server clones from a
recording. The clip is 15 to 28 seconds of one person in one mood:

```sh
media clean recording.wav              # how noisy it is, and what is worth doing about it
media clean recording.wav cleaned.wav  # do that; a recording that is clean enough is left alone
media reference recording.wav          # of a long recording: where it could be cut, the likeliest first
media reference recording.wav voices/ada/neutral.flac --from 12 --to 34 --listen
media voice ada ada --reference voices/ada/neutral.flac --new
media audition ada --out out/audition
```

Without `--from` and `--to`, a recording too long to be a clip is cut at the
first place `media reference` would have listed. Those places are found by
loudness alone: listen that it is one person in one mood.

End the clip in the quiet after a complete sentence (`--to`), and make its
words exactly what is heard: a model goes on from where its clip stops, so a
clip that ends mid-word is heard at the start of every line. `--tighten`
shortens long pauses. On a Mac with no speech server, `pip install mlx-audio`
and `CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH=mlx` run the model in the engine itself.

`media reference` cuts the clip, sets its loudness, writes the words said in it
beside it and says what is wrong with it. `media audition` says a set of lines
and reports any that came back with the clip's own words in them. `media eval
speech --voice ada` (or `transcription`) scores the slot's adapter on lines
whose words are known and adds the run to a record; `--adapter NAME` compares
two adapters. Evals are in [docs/ADAPTERS.md](../../../docs/ADAPTERS.md#evals). Only clone a
voice whose owner said yes: your own, or one you hold permission for.

**Make a voice between other voices.** It needs the `mlx` speech adapter
(`CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH=mlx`, or `--engine mlx`), and voices that
were cloned from clips, or recordings:

```sh
media blend ada:0.35 grace:0.65 out/between.wav       # hear it say a passage; shares are in proportion
media blend ada:0.35 grace:0.65 out/between-2.wav --seed 31   # another reading of the same voice
media blend ada:0.35 grace:0.65 voices/wren/neutral.wav --keep wren   # keep it: a clip, its words, a voice for wren
media audition wren
```

It prints how like each voice the blend came out, as the speaker model hears
it (the same person is near 0.7 or over, two people under 0.4). Those numbers
are not the shares, and a blend near the middle is like neither very much:
it is a third voice. One near 0.7 against a source is that source. Make a few with different shares and seeds, give the
person the files, and let them choose: you cannot hear it, and nothing here
says whether it is a voice anyone wants. Keep only the one they chose. A kept
blend is a cloned voice like any other, spoken by anything that clones, and
what it was made of is in the `.blend.json` beside its clip. It carries the
voices it was made from: blend only voices whose owners said yes to that.

**Make a quick voice for talking.** A model that clones takes seconds over a
sentence. The `kokoro` adapter runs a small one that takes about a tenth of a
second on a Mac and speaks in voices of its own (`af_heart`, `bm_george`: `a`
American, `b` British, then `f` or `m`). The person installs what it needs,
none of it an extra of the engine: `pip install mlx-audio misaki spacy` and
`python -m spacy download en_core_web_sm`. Do not tell them to install
`misaki[en]` or `num2words`: those are GPL and LGPL packages the adapter does
without (it reads unknown words and writes numbers out in words itself).

```sh
CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH=kokoro media talk --profile af_heart
media mimic ada.flac voices/little-ada.safetensors --keep "Little Ada"   # about a minute
media talk --voice little-ada
```

`media mimic` takes a recording, or a persona whose voice was cloned from a
clip. It hears every one of the model's voices beside it, mixes the nearest
few, and writes the mix as a table (`.safetensors`), with a passage said in it
and a `.mimic.json` saying what it is a mix of. **It is not a clone and must
not be called one.** A clone scores about 0.8 alike its recording; a mimicked
voice scores 0.2 to 0.4, and the first line it prints sets that beside the
nearest of the model's own voices alone, which is often as near. Tell the
person both numbers, give them both to listen to, and say plainly that it is
the same sort of voice and not theirs. Keep it under a name of its own
(`--keep "Little Ada"`): a persona has one voice for each emotion, and keeping
it as `ada` takes the place of the cloned one. A kept one is spoken by the
`kokoro` adapter whatever speaks everybody else. It is made from somebody's
recording: only with their yes.

**Take a voice out from over music.** A recording with music under the voice
is pulled apart before a clip is cut from it: `media clean` takes off a hiss
or a hum, and music is neither. Nothing in the engine does it: it needs a
plugin from
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins)
(`demucs`), chosen with `CONSTRUCTIVE_MEDIA_ADAPTER_SEPARATION=demucs` or
`--adapter demucs`. Its code is MIT and its weights are not: their authors
provide them "only for scientific purposes". Say that before installing it,
and again before a voice made with it goes into anything that is not
research.

```sh
media separate interview.wav parts     # parts/voice.wav and parts/rest.wav, and how loud each is
media separate interview.wav parts --json
media clean parts/voice.wav            # then as any other recording
```

It prints a level for each part. Where it says hardly anything came out as
the voice, there was none to find; where it says hardly anything came out but
the voice, use the recording as it is. Some of the music stays in the voice
(about 13 dB further under it, in one trial) and a clone copies it: have the
person listen to `voice.wav`, and prefer a recording of the voice alone when
there is one. The recording is somebody's, and so is the voice in it.

**Say a recording again in another voice.** A model that converts keeps a
recording's words, timing and tune and changes whose voice it is. Nothing in
the engine does it: it needs a plugin from
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins)
(`seedvc`, GPL-3.0, Python 3.11 or 3.12), chosen with
`CONSTRUCTIVE_MEDIA_ADAPTER_VOICE_CONVERSION=seedvc`. Say what the license is
before installing it. `media adapters` shows whether one is there.

```sh
media revoice take.wav out/take-as-ada.wav --voice ada      # a persona whose voice was cloned from a clip
media revoice take.wav out/take-as-ada.wav --like ada.flac  # or a recording of the voice
media talk --voice ada --quick af_heart                     # a conversation: said quickly, then again in ada's voice
```

**Dialogue replacement (ADR).** When a video's sound is poor (a far
microphone, a room that rings), each person can be said again in a clean voice
with their words and timing kept, so it still matches the picture:

```sh
media transcript talk.mp4 talk.conv               # who speaks when, each word given to whoever said it
media adr talk.mp4 talk.conv adr/ --voice VOICE1=dan --voice VOICE2=guest2.wav --voice VOICE3=guest3.wav
```

It writes `voice1-converted.wav` and `voice1-original.wav` for each one cast
(48 kHz, all starting at `--from`, as long as the stretch asked for, so an
editor lays them at one point and they line up), `mixed-converted.wav`,
`adr.json`, and `preview.mp4` when the recording has a picture. A character is
a persona (`VOICE1=dan`, `VOICE1=dan:warm`) or a clip of the voice
(`VOICE2=guest.wav`). For someone with no persona, cut the clip from the
recording itself: `media reference talk.mp4 guest.wav --from S --to S --listen`
on 15 to 20 s of only them, nothing clipped, ending after a sentence. Read the
script first and put right who said what: `media adr` follows it line by line.
Every number is a setting: `--pad` and `--fade` at the edges of a line,
`--offset` to move every line, `--from`/`--to` for a stretch, `--keep-under`
to leave quick lines ("yeah") as they were, and `--converter-options` for the
adapter (seedvc: `steps`, `guidance`, and `length`, above 1 slower, below 1
faster). Where two people speak at once both are said in one voice: say so,
and point the editor to the original stems there. Send the person a 10 s
stretch of `preview.mp4` before the whole.

`media revoice` prints two numbers: how like the voice the recording was, and
how like it the result is. A clone scores about 0.8; a conversion scored 0.79
for one voice and 0.38 to 0.53 for another. Report both numbers, and when the
second is under about 0.6 say that it leans towards the voice and is not it.
`--quick` costs 0.6 to 0.9 seconds of wait over the quick voice alone. The
voice is somebody's and so is the reading: only with a yes from both.

**Share voices, sounds and faces as a library.** A library is a folder or a git
repository with a `media-library.json` that names what is in it and, for every
voice, who consented:

```sh
media library check my-library              # is it a library, and what is wrong with it
media library search weather voices         # look in the indexes for a library, by any words
media library add owner/lighthouse-voices   # a GitHub repository, any git address, a folder, or a name an index lists
media library voices lighthouse             # give its voices to the personas here, and its words on who each one is
media library clip ada recording.wav --by "Ada Marsh" --kind own   # in your own library: clean, cut, words, consent, README
media library prose ada letters/ --by "Ada Marsh" --kind own       # in your own library: how she writes, from her own writing
media write ada "the fog last night" --out fog.conv                # a script in her manner; ada,otto for a conversation
media library lock                          # write media-libraries.json beside your scripts
media library install                       # on another machine: the same libraries at the same commits
```

Once added, `@include weather` in a script finds the library's bank, the
bank's sounds are found in it, and its faces are drawn by `media film`. A script
still names only personas and banks, so it renders anywhere the libraries are.
Start a library with `media init library NAME`, from
[media-engine-boilerplates](https://github.com/constructive-io/media-engine-boilerplates),
whose skills `voice-library` and `build-a-voice` go from a recording to a
voice that passes its audition. `media library clip` never guesses `--by`
(whose voice) or `--kind` (`own`, `permission`, `licensed`, `synthetic`): ask
the person, and do not put in a voice whose owner has not said yes.

`media write` trains nothing: the configured text model is shown the persona's
passages and `style.md` and asked for the words (`--words`, `--notes FILE` for
the facts, `--seed` for which passages). It needs no database. What it writes
is a draft: have the person read it before `media say`. Prose needs `--by` and
`--kind` as a voice does: do not keep the writing of somebody who has not said
yes. See `docs/PROSE.md`.

## A recording cleaned up and written down

For a recording of real people: a talk, a panel, an interview, a call.

```sh
media fillers talk.mp4 out/                       # ums, uhs, stutters and restarts cut out
media fillers talk.mp4 out/ --remove "I think"    # and named words, everywhere or `"like@1:05-1:40"`
media fillers talk.mp4 out/ --script out/script.txt  # the cut a person marked in script.txt
media transcript talk.mp4 talk.conv               # the recording as a .conv: a line a turn (a long turn broken at about 20 s), placed in it
media transcript talk.mp4 talk.conv --glossary names.txt --save-words talk.words.json   # names mended; the words kept too
media transcript talk.conv mended.conv --glossary names.txt   # a script already written, mended without hearing it
media transcript talk.mp4 talk.conv --verbatim    # word for word: the ums, uhs and words started over written down
media hear-again talk.mp4 --model large-v3 --from 240 --to 300   # the words a second hearing writes differently, with when
media hear-again talk.mp4 --with voices.wav --model large-v3      # the second hearing of a cleaner copy of the sound
media heard footage/                              # each recording heard or not (a recording is heard once, kept by its content)
media scout footage/ --out scouted/ --skip Archive   # every video heard once, candidate clips picked, ranked in scouted/index.html
media scout footage/ --out scouted/ --glossary names.txt --evict-after   # names mended in words and titles; files brought down from the cloud given back (macOS)
media captions talk.mp4 out.mp4 --save-words talk.words.json   # the words drawn on it as they are said
media captions short.mp4 short-cap.mp4 --words talk.words.json --from 61 --to 105 --upper   # a stretch, in capitals
media captions short.mp4 short-card.mp4 --words talk.words.json --style card --accent "#e4572e"   # words on a box
media ab talk.mp4 talk-cleaned.wav --at 1:01.2 --name "the s in the name"   # old, beep, new: ten seconds at most, to judge by ear
```

**Two ways of one sound, by ear.** When a recording is cleaned, its voices
converted or a line said again, hand the person a slice to listen to, not the
whole render: `media ab OLD NEW --at TIME` writes a few seconds of the old
(4.5 by default, `--for`), a beep, the same moment of the new, both brought to
one loudness so the louder is not heard as the better, ten seconds in all at
most. Name it for what to listen for (`--name`), so a folder of slices reads as
a list of questions. Two recordings not on one clock take a time each:
`--at 12 14.35`.

**Heard once.** Every command that transcribes a recording (`transcribe`,
`transcript`, `captions`, `shorts`, `highlights`, `hear-again`, `fillers`,
`scout`) looks first for a hearing kept in the database by the recording's
content and how it is heard, and says "heard before" in a line when it finds
one: a copy, a move or a rename is found again. Don't work around it with words
files of your own. To hear one anew: `--again` on `transcript`, `captions`
and `shorts`, `--force` on `transcribe`; `media relisten` always does.
`media heard FOLDER` says what has been heard. See `docs/HEARINGS.md`.

**Scouting a folder.** To find clips across many recordings, `media scout
FOLDER... --out DIR` hears each once, writes candidate `.conv` files with three
stills each and ranks them in `DIR/index.html`, with warnings (money, off the
record, `--not-for-posting PATTERN`). It renders nothing; render the chosen
ones with `media shorts render`. `touch DIR/STOP` stops it; started again it
goes on. A name it keeps mishearing (titles saying "bi coding" for "vibe
coding") goes in a glossary, `--glossary FILE` as `media transcript` takes it:
listened for, and mended in the words, scripts and titles. Files kept only in
the cloud are brought down one at a time; `--evict-after` gives each back once
it is done with it (macOS, with the developer tools; elsewhere it says so),
never a file that was already on the disk.

**Words in doubt.** A word a recogniser is unsure of comes out differently when
it is heard again. `media hear-again RECORDING` hears it (or a stretch,
`--from`/`--to`) a second time, with a bigger model (`--model`), another
recogniser (`--adapter`), or from a cleaner copy of the sound on the same clock
(`--with`: a voice taken out from under music, a converted stem), and lists
every place the two hearings write different words, with its time. The first
hearing is the words file kept beside the recording, `--words FILE`, or heard
there and then. Spelling, case, punctuation and how a number is written are not
differences. Listen to each place and settle it: in the script, or in a
glossary when a name keeps coming out wrong. Neither hearing is taken as right.

**Fillers.** `media fillers` writes the cut, `edl.json`, `report.md` and
`script.txt`. Edges are taken from the sound, a word running into a cut rings
out, and every cut is listened to letter by letter: one that would take a word
is put back, and laughter or a long pause is never cut. Named words ("like",
"I think") come out only when asked. A person edits `script.txt` (`[cut]` marks
what goes) and runs it again with `--script`. Listen to the joins the report
lists before calling it done. No shot is shorter than `--shortest-shot`
(1 s): a stretch kept between two cuts with nothing said or heard in it (not
the room laughing) is cut with them, else the shorter cut beside it is put back, so a short filler stays
rather than a flash in the picture; the report gives the joins and the
shortest shot before and after. A punch-in framing is held at least 3 s
before it changes. The report also notes anything said "off the record". It
needs `whisper-cli`, and `torch` with `transformers` for wav2vec2.

**Names misheard.** A name the transcript gets wrong (a product, a company, a
person) goes in a glossary, and the glossary is given every time that recording
is written down. It is a text file, one entry a line, `#` for a note:

```
# names.txt
Pelacor Labs => Pellacor Labs     # heard => written
quill store => Quillstore         # two words heard, one written
Orrin                             # a name alone: listened for, nothing replaced
```

`media transcript talk.mp4 talk.conv --glossary names.txt` gives the recogniser
every name to listen for and mends each `heard => written` as whole words, in
any case, a plural or possessive kept, in the script and in the words it keeps
(`--save-words talk.words.json`). A script or words file written already is
mended without hearing it again: `media transcript talk.conv mended.conv
--glossary names.txt` (or a `.words.json`). `media captions --glossary` does
the same for its words. Use it when the same name keeps coming out wrong;
for one slip, edit the script. Transcripts in the database use `media
vocabulary --heard-as` and `media mend` instead. Keep a real glossary with the
project, never in the engine.

**Captions.** `media captions` transcribes the video (or takes a words file
from `--save-words`, so it is heard once) and draws the words on it as they
are said. `pop` (the default) shows a few big words at a time, the one being
said highlighted and a little larger, wrapped to fit a 9:16 picture: the look
of a short vertical video. `lines` is a line or two of subtitles a sentence at
a time. `card` is up to three words in capitals on a box (`--box`), a block of
the accent set off behind it, the said word in the accent; `chip` is white
words with the said one on a chip of the accent, the bottom of the picture
shaded behind them (`--shade 0.4`, `--no-shade`). `--font` (a file or a name
on this machine), `--size`, `--colour`, `--accent` (or `--highlight`),
`--outline`, `--position lower|middle|upper` or `--at 0.7`, `--max-words` and
`--upper`/`--no-upper` set the look; `--from`/`--to` caption a stretch, timed from its
start; `--ass FILE` also writes them for an editing program. They are drawn
with Pillow and laid on by ffmpeg's `overlay`, so they look the same on every
machine whatever its ffmpeg was built with. Look at a frame before calling it
done: a word cut off at the edge, or captions over a face, mean a smaller
`--size` or another `--position`.

**Written down.** `media transcript` needs no library and no database: it
transcribes one file, finds its voices, and writes `[source FILE]` then one
`VOICE1[start:…, end:…]: …` line a turn (a long turn, several of about 20 s), whoever speaks most first. `--voices N`
when you know how many people speak. Each word goes to whoever said it, so a
sentence that holds the end of one person and the start of the next is split
where they change, and a quick "yeah" from across the table is a line of its
own; `--whole-segments` turns that off, and `--word-step`, `--word-around`,
`--word-margin` and `--shortest-run` tune it. The script reads back with `media conv`,
and `start:`/`end:` say where in the recording each line is.

**The best moments.** `media highlights talk.mp4 --count 5` finds the stretches
that would hold up as clips on their own (a hook in the first seconds, a
claim, a story, a laugh), each with its times, a title, the hook, why and a
score, plus who the speakers seem to be. `--brief "…"` says what to look for;
`--save-words FILE` then `--words FILE` writes the recording down once for
many looks; `--out picks.json` keeps the result for cutting. Read the
transcript around the top picks before trusting them: a small local model is
good at spotting a claim or a laugh and weaker at judging whether it lands.
It needs the `text` slot, and whisper and the speaker model to write it down.

**Whose voice.** A voice that sounds like a persona in the voice library, or a
voice named in another recording, is offered with how alike it is: `sounds like
ada (0.71)?` in `media speakers` and a comment in a written `.conv`. It is only
an offer: `media name RECORDING voice2 ada` confirms it, and `--new --character`
makes someone nobody knew a character who is offered from then on.

**Is a model good enough?** `media eval speech --voice ada` or `media eval
transcription --voice ada` scores an adapter on made-up lines whose words are
known, against a bar, and writes the run down with the model's name. Compare
two with `--adapter`. See [docs/ADAPTERS.md](../../../docs/ADAPTERS.md#evals).

## Photographs: dated, faces named, put in order

```sh
pip install ".[detection]"                # the engine and face finding; the page comes with it
pgpm deploy --database media --yes --package media-image   # once
media photos add ~/Pictures/Family        # on record, dated, faces found, grouped and suggested
media photos serve                        # the page (127.0.0.1:8790): name, confirm (Y/N), dates, sort, look-alikes; a card before any file moves
media faces people                        # who is named, and the groups still to name
media faces name 3 "Ada Marsh" --new      # a whole group at once
media photos date DSC0042 "Dec 1987"      # 1987, 1987-12, 1987-12-25, Dec 1987 or 1980s
media photos organize --into ~/Pictures/In\ order          # the plan; nothing changes
media photos organize --into ~/Pictures/In\ order --apply  # copy, the originals untouched
media photos done --ready                              # mark gone-through photographs done
media photos sort ~/Pictures/Family/Sorted --apply      # 2005-04-09-Ada-Ben-9f2c41ab07.jpg; duplicates set aside
media photos export ~/tags.jsonl                        # every name, date and done mark, by file hash
media photos alike --find                              # rescans and smaller copies of one picture; best starred
media photos alike --keep-sure --aside ~/Duplicates     # keep the best, names carried over; or --trash
media photos undo                         # put the last batch back
```

- The photographs are somebody's family. Never copy, upload or show them
  anywhere but the person's own machine, and never put a face or a name of
  theirs in a repository.
- Only a person names a face. The engine groups and suggests; confirming is
  theirs to do, on the page or with `media faces name`.
- Show the plan before anything moves. Copy unless they ask to rename in
  place, and say that `media photos undo` puts a batch back.
- A date says where it came from (the camera, the file name, a folder, the
  file, or a person). One from the file is often only the day it was copied:
  say so rather than trusting it.

See `docs/PHOTOS.md`.

## Notes beside a file: who is in it, where to look, what people made of it

```sh
media notes talk.mp4                      # what is true of it now; --log for every note, --json for a program
media notes add talk.mp4 speaker --when 1:00-2:10 --who "Ada Marsh"
media notes add talk.mp4 look --when 5:00-6:00 --box 0,0,0.2,1 --sign - --why "a private screen"
media notes add short.mp4 verdict --value '{"value": "keep", "stars": 4}'   # carried back to the footage too
media view photos/                        # a page to go through a folder on: 1-5 stars, P pick, X reject, tags, comments; its menu copies picks and moves rejects
media sweep photos/                       # what was rejected goes to `Cutting Room Floor/`, keeping its path; --below 3, --back, --dry-run
media share photos/ --to handover/        # copies of what was picked or has 4+ stars, without any notes file; --prune
media notes add photo.jpg rating --stars 4 --why "the light"                # a stretch of a video too: --when 1:00-1:20
media notes add talk.mp4 comment --when 3:02-3:20 --text "use this for the opening"
media notes metadata photos/              # camera, lens, exposure, when, how long, said in each file's notes
media notes find footage/ --who ada --kind speaker
media notes find photos/ --stars 4        # four stars or more
media notes trace short.mp4               # what it was made from, and what was made from it
media notes merge footage/                # fold conflicted copies back in
media notes check footage/
media notice footage/                     # what the engine's database knows of each file, said in its notes
media shorts notes out/                   # a run's cuts made before shorts wrote notes: their origin, from scripts
```

- Every short rendered gets `SHORT.mp4.media-notes.json` beside it: what it was
  made from, stretch by stretch, and where its frame was. Faces named in
  photographs (`media faces name`, `media photos serve`) are `person` notes, in
  the engine's store unless `--beside` (`CONSTRUCTIVE_MEDIA_PHOTO_NOTES`).

- A notes file (`talk.mp4.media-notes.json`) is a log: add a note that
  replaces or withdraws another, never edit one. `media notes add` writes it
  safely; do not write the file by hand while something else may.
- A person's note beats a model's. Say who is speaking with
  `CONSTRUCTIVE_MEDIA_PERSON` set to their id, or `--by person:ID`.
- Notes hold names and opinions of real people: they stay in the person's own
  folders, never in a repository.

See `docs/MEDIA-NOTES.md`.

## Reading a page

```sh
pip install ".[reading]"                  # the built-in reader: PP-OCRv6 through ONNX Runtime
media read page.png                       # the words, row by row
media read page.png --lines               # each line with where it is and how sure the reader is
media read page.png --reader http:mlx-community/olmOCR-2-7B-1025-mlx-8bit@http://127.0.0.1:8090/v1
media read scan.pdf scan.md               # every page, by every reader set, checked; scan.checks/report.md
media read scan.pdf scan.md --pages 3-5 --reader http:MAIN@URL --reader http:SECOND@URL2 --reader onnx
media read scan.pdf scan.md --settle      # then a page (127.0.0.1:8792) to settle each disagreement, kept with who
media eval reading --adapter onnx         # a reader scored on pages whose words are known (--pages FOLDER: your own)
media eval detection --pictures marked/   # a detector scored on pictures whose things are known (a .txt beside each)
media detect --find "tripod, microphone"   # look for things by name in the frames already searched (OWLv2)
media segment block.png --find "grass lawn, trees, paved sidewalk, sand, road" --keep "grass lawn, sand" --bbox=W,S,E,N --tile 400 --out block.geojson  # the ground a picture shows, by name, as GeoJSON polygons (CLIPSeg)
```

- `media read FILE OUT.md` takes a PDF's own text where it has some and reads
  the rest with each reader (`--reader`, again for each, the main reader
  first; or `CONSTRUCTIVE_MEDIA_READERS`). Every reading is kept, in the
  database or the work folder, so a rerun reads only what is new.
- Read `OUT.checks/report.md` before you call the text done: every
  disagreement to look at has a crop of the page. Look at each crop and settle
  it from the page, never from what reads more plausibly; a model's "fix" reads
  plausibly. Look at the pages with loops or far-off word counts, totals that
  do not add up and lines read unsurely.
- With only the built-in reader, nothing is compared: say so, and suggest a
  served model as main reader (`docs/READING.md`).
- A person settles what you cannot: `--settle` serves a page that shows one
  disagreement at a time with its crop (`1` the main reader's words, `2` the
  second's, `E` to type the page's own, `U` to take a choice back, arrows to
  move, `?` for the keys, `⌘K` for everything the page can do). Each choice is kept with their name and put into
  `OUT.md` at once. Never settle one in their name.

- The built-in reader (`onnx`) fetches its models once, then runs on the CPU
  with no network. It never loops, and counts any line it left out as too
  unsure in its notes, but it misreads characters
  (0 for O, S for $) and reads in rows, not columns.
- A vision model reads far better and is served apart (`mlx_vlm.server` on a
  Mac, or Ollama): see `docs/ADAPTERS.md#reading`. Keep its server on
  `127.0.0.1`, and send a page only where the person said it may go.
- Never trust one reader. A model may loop (`media read` warns when one ran
  out of room) or quietly "correct" a word the page spells otherwise; read a
  page that matters with two readers and look at the page where they differ.
- Handwriting is read unreliably by every reader. Say so, and read it by eye.
- A document is the person's own: read it on their machine, and never put its
  words in a repository, an issue or a pull request.

See `docs/READING.md`.

## A life from a family tree

```sh
media life tree.ged                              # who is in a GEDCOM file
media life tree.ged "Ada Marsh 1921" --with told.md --out ada.md   # her life as the file has it, and what is remembered
media proof story.conv --page .                  # every line that is research, doubt or the film talking about itself; a score of 100
media write narrator "the life of Ada Marsh" --notes ada.md --words 600 --out ada.conv
```

`media life` asks no model anything: the sheet is the file put in order, each
line with how many records are behind it, then what the file does not say.
Rules for a story from it:

- Say only what the sheet says. Never add a date, a place, a feeling or a
  reason.
- The story is never about its own making. The sheet's doubts and counts of
  records are for you: nothing said or shown tells what a record says or does
  not say, what is not settled, or what the film is doing. Where the sheet is
  unsure, say the part that is sure (the city, the year) or leave it out, and
  keep the question in your notes. `media proof` finds such lines; run it,
  then read the story aloud as the person it is for.
- What a person remembers goes in a file of its own and is joined with
  `--with`; the story says it as remembered ("her daughter remembers"), never
  as recorded.
- The sheet names who may be living. Ask before sharing a story about a living
  person, and never clone their voice or draw their face without their yes:
  tell it in the teller's own voice.
- Read the draft against the sheet line by line before `media say`. A model
  fills gaps with something likely (a made-up name, an unsettled place said as
  fact): strike what the sheet does not have, or write the script by hand from
  the sheet.
- Records found after the tree was saved go in a file, each line naming its
  record, joined with `--records`.

See `docs/LIVES.md`.

The index searched when no other is named is
[media-engine-libraries](https://github.com/constructive-io/media-engine-libraries);
it lists only libraries anybody can fetch. One of them is
[foley](https://github.com/constructive-io/media-engine-library-foley):
everyday sounds, CC0, in banks. `media library add foley`, then `@include
foley` at the top of a script and `[DOOR]` in it. A sound no bank has is made
from a description: `media generate audio`, or `prompt:` under `@sounds`.
Music too: a `prompt:` sound on the `music` track is made by the `music`
slot, as music, and `media generate music` asks for one by itself.

## Pictures and video from a description

```sh
media generate image "a harbour at dawn, fog over the water"       # 1344x768, about twenty seconds
media generate image "the same harbour at night" --from harbour.png --size 1024x1024
media generate video "fog lifting off the harbour" --seconds 2    # 832x480, minutes: say so before you start
media generate video "fog drifting over the water" --from harbour.png --adapter ltx   # a still made to move: a plugin
media generate audio "rain on a tin roof, steady" --seconds 6      # a sound, in about four seconds
media generate music "warm felt piano and soft pads, slow, hopeful, no vocals" --seconds 60   # music, in about twenty seconds
media generations                # every request, how it came out and where the file is
media synthetic talk-over        # the clips of a cut that nobody filmed; status 1 when there are any
media train ada photos/ada --word adamrsh --about "a woman" --by "Ada Marsh"   # teach the picture model a face: an hour or two
media generate image "adamrsh, a woman at a harbour at dawn" --like ada         # a picture of her
media train                      # what the picture model has been taught
```

- **Neither model is installed by the engine.** Pictures need the `mflux`
  programs (`uv tool install mflux`, Apple silicon); video needs
  `pip install torch diffusers transformers ftfy`. Where mflux is not on the
  path: `CONSTRUCTIVE_MEDIA_EXTRA_IMAGE='{"program": "/path/to/mflux-generate-flux2"}'`.
  `media adapters` shows what fills `image` and `video`; all of it is in
  [docs/ADAPTERS.md](../../../docs/ADAPTERS.md#pictures-and-video).
- **Sounds need mlx-speech, in a Python of its own.** It wants Python 3.13 or
  newer: `uv venv --python 3.13 ~/tools/sounds`, `uv pip install --python
  ~/tools/sounds/bin/python mlx-speech`, then
  `CONSTRUCTIVE_MEDIA_EXTRA_AUDIO='{"python": "~/tools/sounds/bin/python"}'`.
  Apple silicon; about 6 GB of weights the first time. The same words are the
  same sound every time; `--again` makes another.
- **Music needs ACE-Step, in a Python of its own.** Clone
  `https://github.com/ACE-Step/ACE-Step-1.5`, run `uv sync` in it, then
  `CONSTRUCTIVE_MEDIA_EXTRA_MUSIC='{"python": "/path/to/clone/.venv/bin/python"}'`.
  About 10 GB of weights the first time. Ten to six hundred seconds, no voice;
  describe the genre, mood, instruments and tempo, and say "no vocals".
- **A still made to move needs the `ltx` plugin.** The engine's own video
  adapter starts from words and refuses a picture. `ltx` is in
  [media-engine-plugins](https://github.com/constructive-io/media-engine-plugins)
  (`pip install ./plugins/ltx-video`, about 26 GB of weights and 29 GB of
  memory, about a minute for two seconds). Its model is under Lightricks' own
  terms, not MIT: say so before installing it, and read the
  `media-engine-plugins` skill, which has what to tell the person.
- **The same request is made once.** Run again, the command prints `had` and
  the file. `--again` makes another with a new seed; `--seed N` makes one you
  can make again. `--dry-run` says where it would go and makes nothing.
- **A face, a thing or a manner is taught from photographs.** `media train
  NAME FOLDER --word WORD --by WHO` wants fifteen to forty photographs of the
  one subject, unalike: near and far, other light, other clothes, other rooms.
  Each may have a `.txt` of the same name saying what is in it; one without is
  given the word and `--about`. The word is a made-up one (`adamrsh`), and a
  picture is of the subject only when the word is in the description and
  `--like NAME` is given; `--like ada:0.8` puts less of it in. What is taught
  is the base of the picture model (FLUX.2 klein base 4B, about 8 GB fetched
  the first time), because the quick one taught as it comes draws a blur;
  pictures are still drawn by the quick one. Teaching is about six seconds a
  photograph a time through, thirty times through unless `--epochs` says, and
  fifteen was enough for a face from forty photographs, which is an hour: say
  so before you start, run `--dry-run` first, and run it in the background. What
  is learned is one file of about 80 MB under the engine's home, in
  `trained/`, or where `--out` says. It is the likeness of whoever was
  photographed: `--by` is who said it may be learned, never guess it, and
  keep the file with their other private things, never in a public
  repository. Look at a picture made with it before saying it worked: too few
  times through and it is nobody in particular, too many and every picture is
  one of the photographs. `--every 10` keeps `NAME-10`, `NAME-20` and so on
  as well, so the right one can be chosen without teaching again.
- **A face made to say a recording needs the `latentsync` plugin.** See
  [A face made to say a recording](#a-face-made-to-say-a-recording).
- **Sides are multiples of 16**, or of 32 for `ltx`. The command says the
  nearest size that works.
- **One at a time.** A model holds a lock every `media` on the machine shares;
  do not start a second in the background to save time.
- **Look at it.** Read the picture, or pull a frame from the video with
  `ffmpeg -ss 1 -i FILE -frames:v 1 frame.png`, before saying it is right.
  Models draw hands, lettering and faces badly; ask again rather than use one
  that is wrong.
- **It is on record as generated, never as footage.** Do not `media ingest` a
  made file to use it: it is already an asset, and `media lineage FILE` says
  what made it. Before a cut is called a record of what happened, run
  `media synthetic` on it.
- A request handed to a service (an adapter from a plugin) prints `asked`;
  `media collect` brings in what the service made.

## A picture that moves with a recording

```sh
media visualize song.wav out/song.mp4 --adapter vim3d
media visualize talk.mp4 out/talk.mp4 --scene stage.vim3d --from 60 --to 70 --size 1920x1080
```

The engine hears the recording once a frame as channels: `loudness`, `bass`,
`mid`, `treble`, `onset` (a new sound starting) and `travel` (loudness added
up, for turning). A visualizer draws with them and the recording goes under
the picture.

- **Vim3D draws it, built in,** but the `vim3d` program is installed apart:
  build it from https://github.com/pyramation/vim3d (`cd src && make`); say
  where it is with `CONSTRUCTIVE_MEDIA_EXTRA_VISUALS='{"binary": "…/vim3d"}'`
  unless it is on the PATH. `media adapters` shows the slot.
- **Write scenes to the format.** Vim3D's
  [SPEC.md](https://github.com/pyramation/vim3d/blob/master/docs/SPEC.md) defines it, and the
  `vim3d-scenes` skill in that repository has the rules that most often go wrong
  (the current object, `s Cam0`, sizes, set-vs-turned animation) and how to
  check a scene, since a mistake there does nothing rather than failing.
- **A scene is text.** Vim3D's commands, one a line; the channels are loaded
  first, so `register ball ty bass 1 16 2` lifts `ball` from 2 to 18 with the
  bass. With no `--scene` the engine's own stage is drawn. docs/ADAPTERS.md
  (Visuals) lists what can be moved.
- **Vim3D records off screen** (a recent build; it still needs a desktop or
  Xvfb) and exports with no window at all. Mistakes in a scene fail as `scene`
  errors with their line, since the engine runs `vim3d --check` first: fix the
  line it names.
- **Tune with flags, not code:** `--floor`, `--attack`, `--release`, `--bands`,
  `--fps`. `--features FILE` keeps the channels as JSON to look at, or to draw
  with something else.
- **Send ten seconds first** (`--from`, `--to`) before a whole song.
- **Final frames to music:** add `--renderer blender` (and `--samples`,
  `--engine`) once the Vim3D preview moves right. One command: the motion is
  Vim3D's, the light Blender's, the song under it. `--keep FOLDER` keeps the
  frames.

## A scene rendered into frames

```sh
media draw stage.vim3d out/preview --frames 0-89 --video                    # Vim3D: seconds
media draw stage.vim3d out/final --frames 0-89 --video --renderer blender   # the same scene, by Blender
media draw shot.glb out/final --renderer blender --engine eevee --frames 1-240
media draw job.json
```

- **Pick the renderer for the job.** `vim3d` (built in) for quick previews and
  for scenes made by procedural edits: it draws hundreds of frames a second,
  needs a screen, and reads Vim3D scenes. `blender` (the `blender-render`
  plugin, GPL-3.0 as Blender is) for final frames with real light: Cycles or
  EEVEE, no window, glTF or USD, about a second a frame on a GPU. The first
  Cycles render on a machine compiles its GPU kernels and takes minutes once.
- **Preview with Vim3D, finish with Blender.** The same `.vim3d` file goes to
  Blender with `--renderer blender`: Vim3D exports it to glTF first (the
  bridge), frame for frame. If it comes out dark, raise the lights with
  `CONSTRUCTIVE_MEDIA_EXTRA_RENDER='{"vim3d": {"lux": 3000}}'`.
- **Read `result.json`**, not the console: `status`, each frame with its
  seconds, `timings`, `notes`, and `errors` as `{code, message, frame}`.
  `media draw` returns 1 when the job failed.
- **Animate in Vim3D, render once in Blender.** Vim3D works out the motion
  both ways. Drawn by Vim3D, it computes each frame and draws it in OpenGL: all
  the frames of an 8 s intro in about a second. Rendered by Blender, Vim3D still
  computes every frame (its `export`), the bridge bakes that motion into the
  glTF as keyframes, and Blender only lights and renders frames it is handed:
  about a second *a frame* on a GPU. Blender's time buys the look, never the
  motion. So:
  
  1. Tune everything that moves in Vim3D: timing, which beat a thing lands on,
     heights, paths, the camera. Each try is a second; look at a few frames.
  2. Check the look on **one** Blender frame (`--frames 200`), small: light
     strength (`{"vim3d": {"lux": …}}`), colours, framing.
  3. Render the whole range in Blender once, when the motion is settled.
  
  Do not re-render a range in Blender to fix motion: the motion it shows is
  exactly what the Vim3D preview showed.
- **Look at a frame first.** Render one (`--frames 20`) at a small size, open
  it, fix the camera and light, then the range.
- **Long ranges split by frame numbers** (`--frames 0-119` here, `--frames
  120-239` there): frames are named by their own number. Pour the `frames/`
  folders into one and `media draw FOLDER --encode` makes the video.
- **A scene from words:** `media scene "PROMPT" out.vim3d` has the engine's
  text model write a checked scene, grounded in Vim3D's command table and the
  library's closest scenes. Look at it in Vim3D (`media draw`) before Blender,
  and keep the good ones in a folder passed with `--library`, so the next ones
  learn from them.
- **Settings, never code:** each renderer's binary, default engine, device and
  limits (seconds, frames, pixels, bytes) go in `CONSTRUCTIVE_MEDIA_EXTRA_RENDER`
  under its name. docs/ADAPTERS.md (Rendering) has them all.

## A wide video made tall

```sh
media reframe talk.mp4 talk-tall.mp4 --from 60 --to 120 --words talk.conv
media reframe talk.mp4 talk-square.mp4 --aspect 1:1 --follow faces
```

- **Give it the words when there are several people.** A transcript
  (`media transcript talk.mp4 talk.conv`) lets each voice be matched to the
  face whose mouth moves with it; without one it follows the mouth that moves
  most, which is right for one person talking and guesses for a panel.
- **Look at it.** Make a contact sheet of the result and check that the window
  is on the person speaking and nobody's face is cut at the edge: `--margin`
  and `--smooth` change how much room and how slow.
- **Nothing is enlarged** unless `--size` asks; a 720p source gives a 404x720
  tall video.
- **The faces are people's.** Reframing changes nothing about whose they are:
  only use footage whose people have agreed to be in it.

## Shorts from a long recording

```sh
media shorts talk.mp4 out/ --count 3                 # 9:16 for TikTok, Reels, Shorts
media shorts talk.mp4 out/ --aspect original --longest 90
media shorts take:panel-01 out/ --from 180 --to 340   # only that stretch, in take time
media shorts sentences take:panel-01 --from 180 --to 340   # the numbered sentences, to edit yourself
media shorts run plan.toml                            # many cuts, unattended, until its budget is spent
media shorts edit out/short-01-x.conv                 # a short's script on a page: watch it and change it by hand (pieces, framing, caption words, joins, look), say why
media shorts edit out/short-01-x.conv --host 0.0.0.0 --no-open   # a phone on the network opens the address it prints
media shorts review out/                              # go through a run's cuts: k keep, m maybe, x kill
media shorts review out/ --report                     # the keep rate of the top, by source, aspect, look
media shorts check short-01.conv                      # a finished cut looked over by machine: findings, with when and why
media shorts check out/                               # a run's cuts not checked yet
media shorts report out/                              # a run's numbers: made, not made and why, findings, scores
```

- **Edited by a local model, when one is set:** with the text slot set
  (`CONSTRUCTIVE_MEDIA_URL_TEXT`, `_MODEL_TEXT`; a model on this machine by
  default), it chooses each short from numbered whole sentences: opens on a hook,
  stitches 2–3 spans with `[cut]`, skips what was said off the record (never sent).
  Its reasons and name are `#` notes in each `.conv`; `shorts.json` has `picked_by`
  and the `editor`'s notes. The first stderr line says which editor, or "picking by
  counting" and why. `--no-model` counts; `--text-model`/`--text-url` name another
  for one run (a hosted one only by choice). A model that fails falls back to
  counting; the run never fails for want of one. A thinking model needs room:
  `CONSTRUCTIVE_MEDIA_EXTRA_TEXT={"max_tokens": 6000, "reasoning_effort": "low"}`.
- **The opening:** each short, the model's or counted, then opens on its strongest
  sentence and `[cut]`s back to how the thought began (a claim said later in an
  answer, as an editor cuts it): the model is asked once more per short (3 at most a
  run), counting decides without one. A `#` note says what moved; `--no-opening`
  keeps the order said, and `--spans` keeps yours. A recording's slides are shown to
  the model beside the sentences when the reader's model is here (40 sentences a
  run, or what `sentences --screen` read and kept).
- **What is written for you:** a camera shot flat (log) gets `[grade log]` in each
  short's script (`[grade log camera:LABEL]` when only some of a take's are), with a
  `#` note giving the measures; `--no-grade` leaves it out. `--look looks/show.look`
  writes `[look …]` into every script (its captions then win). A title that names a
  number, an amount or a name nobody says in the short is replaced by its opening
  words, with a note.
- **You as the editor (an agent):** `media shorts sentences take:NAME` (or
  `RECORDING --script S.conv`) prints each sentence numbered and as a `.conv` line,
  plus the script's head; `--json` adds each word's time, and `--screen` what a
  slide behind each sentence says. Either write the short's
  `.conv` from those lines (`[cut]` between spans, captions only, no `[name]`) and
  `media shorts render` it, or pass the numbers back with the same `--from/--to`:
  `media shorts take:NAME out/ --spans "24-26,31-33; 9-15"` (two shorts), checked as
  a model's choice is.
- **Fast and cheap:** with no model (none set, or `--no-model`), picks are counted
  from the script (back and forth, questions, openings that start a thought, claims,
  pace). Seconds, once the script exists (`script.conv` in the folder; `--script`
  takes one you corrected).
- **Whole sentences:** a short starts and ends on a sentence, across the script's
  lines (a transcriber often splits turns mid-sentence), and never opens on a reply
  ("Yeah.") or an answer to the question just before. Keep the recording's words
  beside it (`talk.words.json`, from `media transcript --save-words` or `media
  captions --save-words`; or `--words FILE`) so the cuts land on the words.
- **Off the record:** nothing is picked from a stretch where someone says what
  follows is not for everyone. The list (`constructive_media/offrecord.py`):
  "off the record"; "we don't talk about this publicly" / "in public"; "between
  us", "between you and me" (not "between us and them"); "don't share / post /
  repeat this"; "not public yet", "hasn't been announced"; "keep this quiet";
  "under NDA", "under embargo"; "this is confidential". What is left out runs
  from that sentence through the rest of what the person says. The stretches
  dropped for it, and why, are in `index.md` ("Left out", "Off the record") and
  `shorts.json` (`left_out`, `off_record`), and the command prints them.
  `media shorts render` and `media fillers` warn of the same words. The list
  cannot know every secret: watch the shorts before anyone else does.
- **Money talk:** `media shorts render` also warns of a company's money in a
  line's words: a raise, a round ("seed round", "Series A"), burn, runway, a
  valuation, investors, a sum ("$2M", "two million dollars")
  (`constructive_media/money.py`), and of money shown on screen: one frame of
  each line is read by the reading slot (`--no-screen` skips it; until
  `media read` has fetched the reader's models once, the render says the
  slides were not read). One frame a
  line can miss a slide shown briefly, so still look at the slides of a short
  cut from a deck or an investor update.
- **A zoom carried into a new shot:** a `zoom:`/`offset:` holds across lines,
  so a `zoom:2` on one line holds into the next. The render warns when such a
  key is carried into a line that follows something else (faces after centre)
  or is another moment of the recording, cut to, and names the line it came
  from: write `zoom:1`/`offset:0/0` (or the line's own framing) on it.
- **The render's line names the grade** (`grade log`, `no grade`): a short of
  log footage that says `no grade` is missing its `[grade]` or its look.
- **Many cuts, unattended (`media shorts run PLAN.toml`):** a plan (TOML, written
  by hand) names the sources (`file` with its `script`/`words`, `take`, or `convs`:
  a folder of scripts someone else wrote, with `skip` words for paths to leave alone), `[[reel]]`s (a scout's folder or
  footage, and music), the variations to draw from (`[vary]`: `aspect`, `seconds`,
  `look`, `captions`, `widen`, `opening`, `grade`, `model`, `frame`), a `seed` and a
  `[budget]` (`hours`, `outputs`, `disk_gb`, `free_gb`). The editor's questions take
  the `[run] lock` folder per cut (as `until mkdir LOCK; …; rmdir LOCK` does), never
  for the run; `workers` cuts are made at once, each in its own process, as a
  small copy and its script (`keep_full` for the full size). It goes on where it
  left off, reads only stretches with enough left to cut (never asking the editor
  about less than a cut), skips a pick that overlaps an earlier one (`overlap`),
  and notices when it runs dry (`[dry]`: when `share` 0.8 of the last `recent` 40
  picks were repeats or had nothing to cut, it reads stretches `widen` 2 times as
  long and draws the sources used least; a round ends when that is dry too or
  every source is picked over; after `rounds` 1 new round it stops by itself,
  saying `it ran dry`, with why each pick was not made counted in run.log and on
  the page; `stop = false` keeps it picking). It starts nothing new while
  the disk is under `free_gb` (stopping if that lasts `floor_wait_min`) or memory
  under `memory_gb`, stops at its budget or when `touch FOLDER/STOP`, and never reads a file kept only in the cloud.
  A take is heard through its microphones, never silently through a camera's own sound: a take whose
  microphone is kept only in the cloud is left out (said in run.log and on the page) unless `[run]
  fetch_cloud = true` (brought down, given back when the run stops) or `camera_sound = "allow"`; a cut with
  a line heard through a camera in a take with microphones is warned of and scored down. Before a run, check
  `media takes NAME`: a microphone `not placed` is not heard until `media sync NAME` places it. A script in
  a `convs` folder cut from one camera of a take with microphones is made from the take, heard through them,
  unless it says what it is heard through itself (`[sound …]`, `sound:`) or names another file (`source:`).
  `index.html`/`index.md` there rank the cuts (3 stills, length, source, the
  editor's reasons and 1–10 rating, the warnings); `--dry-run --count 20` shows
  what it would draw. `[run] encoder = "auto"` and `hardware = true` (also
  `media shorts render --encoder auto --hardware`) encode and decode on the
  machine's video hardware, falling back to software. A run takes the ums,
  uhs and stutters out of each cut as it makes it (`[run] fillers =
  "standard"`, or `off`, `gentle`, `tight`; `remove = ["you know"]` for named
  words, none by default); the script is left as written. `media shorts render
  SHORT.conv OUT.mp4 --fillers standard` does the same for one short (off by
  default there). For the editor to see the ums when it picks, transcribe word
  for word: `media transcript REC OUT.conv --verbatim --save-words OUT.words.json`
  for one recording (the plan's `script` and `words`), and `media transcribe
  --match '^/full/path/of/REC$' --force --verbatim` (a regular expression: anchor it) for each recording of a take (who said each
  line is kept; run `media microphones TAKE` again after).
- **Reviewing a run (`media shorts review FOLDER`):** a page on 127.0.0.1:8793
  (`--host 0.0.0.0` for a phone on the network) plays one cut at a time with its
  title, score, source, notes and script lines, and a strip of the cuts being
  gone through under it. `k`/`m`/`x` keep, maybe, kill and go on; `1`–`5` stars,
  `w` one reason (the run's `chips.txt`, or a default list; the page edits that
  list) and `n` a note come before it; `j`/`l` or the arrows back and on; `?`
  lists the keys. It shows 60 not yet judged (`--count`): half the top, a
  quarter where the score is least sure, a quarter at random, spread across
  sources and looks; `--all` walks every one, `--pairs` asks which of two cuts
  of one recording is better, and the page's menu changes between those and
  what was judged already (to answer again) without starting it again. Each
  answer is a line in `verdicts.jsonl` in the run's folder, with the cut's
  source, fingerprint, spans and variations. `--report` (and Numbers on the
  page) gives the keep rate of the top 30, by sample, source, aspect and look,
  the reasons, and whether the higher score won pairs. Wrong here (`h`): wrong
  person framed, wrong camera, start later, end earlier, bad sound, and look
  here / not here with a click on the picture; each can be taken back. Edit cut
  (`e`) opens the cut's script in `media shorts edit`. Every answer and
  correction is also a note on the cut, carried back to its footage, and the
  next cut from that footage follows it (`# notes:` lines at the head of its
  script say which). Hand the person the review; never answer for them.
- **Checked by machine (`media shorts check CUT.conv|FOLDER`):** faults that need
  no taste, each a finding with a time and a reason: a cut point inside a word
  (the recording's words and the cut's sound must both say so), a face at the
  frame's edge or no face where the cut shows faces (the `faces` slot), captions
  that are not what is heard (the `transcription` slot), no sound, loudness off
  by more than 3 LU, dark frames. A check whose model is not set is not made and
  says so; `--no-model` skips them. A run checks each cut as it makes it
  (`[run] checks = "quick"` or `"off"` for less), keeps the findings with it,
  takes them from its score, and a cut held back never tops a review. A folder's
  findings go to its `checks.jsonl` (`--findings FILE`). A finding is a reason to
  look, not a verdict: say what was found and let the person judge.
- **A run's numbers (`media shorts report FOLDER`):** cuts made and an hour, what
  was not made by reason, findings by kind, the spread of scores, and once a
  review has answers, the keep and kill rates and how often each check's flagged
  cuts were not kept, and which faults a person named that the checks missed.
- **Read `index.md`** in the folder: each short's title, times and why it was
  picked. Watch a short before calling it good: counting finds lively stretches,
  not always the best ones.
- Captions are drawn by Pillow (the house ffmpeg has no libass); `--font` for a
  brand font. Details in docs/SHORTS.md.
- **Each short has its script** beside it (`short-01-….conv`). To change a short,
  edit the script and make it again; don't recut the video by hand:

  ```sh
  media shorts render out/short-01-x.conv out/short-01-x.mp4
  media shorts render out/ --preview    # every script in it, each beside its script, and a small copy
  ```

  Many scripts (or a folder) are made one by one, each beside its script as
  `.mp4`, a line printed for each; one that fails doesn't stop the rest, and the
  command then exits non-zero. `--preview` adds `X.small.mp4`, 540 wide: send
  that one to a phone, not the full one.

  To watch a script while it is changed, `media shorts edit out/short-01-x.conv`
  serves a page on 127.0.0.1:8794 (`--port`, `--no-open`; `--host 0.0.0.0`, or
  this machine's Tailscale address, for a phone). With the page left on
  localhost, `tailscale serve --bg --https=8801 http://127.0.0.1:8801` publishes
  it on the tailnet over HTTPS, at the address Tailscale prints. The page shows
  the script's pieces in order and to scale, played straight from the recordings
  with nothing made (captions drawn roughly, no joins), with the short's window
  drawn over the picture where the render puts it. Everything is done by hand
  on the page and written into the script, one line at a time: the window is
  dragged, zoomed by a corner or the wheel, or set to follow someone (`follow:centre, zoom:,
  offset:`, a pan as `zoom:1->1.3`, or `follow:faces|group|fit|NAME`); a
  piece's edge is dragged to trim it (`in:`/`out:`, or `start:`/`end:` past
  them); a piece is dragged along the strip to move it, or dropped (its line
  becomes `# dropped: LINE`, brought back from the page), split where the
  player is, copied, or added from a recording the script names. A word is
  pressed to change how the captions show it (`{shown|said}`; what is said,
  which times the captions, is never changed there). A `<key ...>` at a word
  is a mark on the bar under the picture: added, dragged to another word,
  framed by dragging the window, made to jump or to cut to someone, taken
  away. The mark between two pieces sets how they join (`[cut]`, `[join
  ...]`); *Look* sets the short's `[captions]`, `[output]` and `[grade]`; a
  piece's panel sets who says it, its `caption:`, `grade:` and name card. Left
  to the file: keys at times, a `[frame]` between lines, anything that names a
  file (`[look]`, `[overlay]`, a LUT) and a take's cameras. A line the render
  frames itself is an outline until "Work out the framing" (what `media shorts
  frame` does) writes its windows. A change the reader would refuse is not
  written; the other pieces stay framed as they were. A thumb or a comment on
  a piece is a note, with the script, line and choice in its `context`: on
  **this cut only** (`SHORT.conv.media-notes.json` beside the script, carried
  nowhere) or on **this footage, always** (the recording's own notes, over the
  stretch the piece uses, which the next cut reads; optionally the whole
  recording turned down). Hand the person the page; never judge a piece for
  them. Not for `.reel` scripts.

  In it (the conv skill's "Cut it" has the whole syntax): `in:`/`out:` trim a
  line; `zoom:1.3` holds, `zoom:1->1.3` pushes in, `offset:-0.5/0->0.5/0` pans;
  `<key zoom:1.25>` before a word moves there, `ease:hold` punches in;
  `follow:GUEST` (by voice and mouth, when reframing is installed), `faces`,
  `group`, `centre`, `fit`; `[join dissolve for:0.4]` and the other joins; `[cut
  lead:0.4]` for a J-cut, `trail:` for an L-cut; `[cut settle]` (or
  `settle:auto` on the first line) so a line cut from a slide film opens on
  its slide, not on the fade into it; `[captions …]`, `[output …]`.
  Look at frames of the result at each key before calling it done.
- **Edited recordings are framed shot by shot.** When a picked stretch has a
  cut in it (an edited talk: slides, a wide shot, close-ups), or its one shot
  has no face or only a small one, `media shorts` frames each shot on its own:
  no face (a slide, a screen) is shown whole; a face under 11% of the frame's
  height is zoomed in to 15% (at most 2.5x, and only as far as leaves 480
  pixels of the recording: 2.25x on 1080 lines, 1.5x on 720); a big face is
  held for the shot and moved to only if they walk out. With two people it
  frames the one talking (mouth, or head and hands when a microphone hides the
  mouth). A single camera with big faces is framed as before.
- **The result is in the script, to edit.** The line is split at the cut
  (between words) and each part says its framing in plain numbers, under a
  `#` note saying why; the short is made from that script:

  ```
  # shot 1 of 2 (1:00.70-1:11.63): the whole picture (no face)
  SPEAKER[start:1:00.70, end:1:11.63, follow:fit]: ...
  # shot 2 of 2 (1:11.63-1:41.85): the one talking; its face 8% of the frame's height, so zoomed 1.9x
  SPEAKER[start:1:11.63, end:1:41.85, follow:centre, zoom:1.9, offset:0.22/0.62]: ...
  ```

  Change `zoom:`/`offset:` (x and y from -1 to 1 across the room), or write
  `follow:fit`, and render again. A slide shown whole sits in the middle with
  the captions in the band under it; `fit:top` (on a line, or `[frame fit:top]`)
  puts it high to leave one big band, `fit:content` cuts a minimal slide down to
  its words and makes them as big as fits (`fit:content-top` or `content-bottom`
  sets those words high or low, one big band left). Captions with no `at:` of their own
  go in the larger band. Lines you picked by hand get the same with `media
  shorts frame short.conv` (in place, the old script kept as
  `short.before.conv`; `--all` reframes lines framed by hand too): split at the
  recording's cuts, numbers written, and a line starting or ending a frame or two
  from a cut moved onto it when no word is lost; a take's lines through the
  camera each is seen through, keeping `camera:` and `sound:`. Read the notes: "who is talking could not be
  told" means it took the bigger face, which may be the wrong person (move
  `offset:` x to the other side). `follow:faces` and `follow:GUEST` do the
  same shot by shot at render time, held within a shot; the render prints each
  line's shots.
- **Captions and name cards are in the script too**: `[captions card
  accent:#e4572e]` or `[captions chip]` (with `box:`, `upper`, `at:`, `shade:`,
  `font:`), and `[name Jo Example | Host for:3]` for who is talking (`accent:` its bar, `box:`
  the bar set off behind it, `colour:` its words). Put a show's
  colours there, not in the engine. One line in another style is `caption:chip`
  on it, or `caption:off` for none (over a slide full of words); the rest keep the
  script's. Captions are timed by when each word was
  said when the recording has a words file beside it (`talk.words.json`);
  `media shorts render … --transcribe` makes it once. The render says which.
- **A caption that should read otherwise than it is said**: write the line
  `{written|said}` (`{CVSS|C V S S}`, `{86%|eighty six percent}`) instead of
  rewriting it for the screen; the captions show the written form timed by the
  said one. A word the speaker swallowed that the screen should show (`1.5M` said
  "1.5") is `1.5{M|}`; the render lists every such word: check each.
- **Captions or a name card, not both at once.** On a short, the moving
  captions are what help people follow what is said; a name card on top of
  them covers the picture and is hard to read. Leave `[name …]` out of a
  captioned short; use a name card where the captions are off.
- **A show's look goes in one file**, not repeated in every short: a `.look`
  file of `[captions …]`, `[names …]` (every name card's options, no name), `[grade …]` and
  `[overlay logo.png at:top-right size:0.12]` marks, its fonts and pictures named
  from its own folder; each short then has `[look ../looks/show.look]` and its
  own lines (and a `[name Jo Example | Host]` only if it has no captions). Marks after the look win (`[overlay off]`
  takes its logo off). An error in a look names its file and line.
- **A whole shoot** (several cameras, a microphone on each person, lined up
  with `media group`/`media sync`, and `media wear` for who wore which): write
  `[source take:NAME]` and times in take time (what `media takes NAME`
  shows; before the primary started is negative seconds). `[camera WIDE]`
  or `camera:TIGHT` on a line says the camera (`auto`: the primary, or the
  camera rolling then); `[sound best]` (the default) hears each line
  through its speaker's mic: `mic:LAV1` on the character, else who `media
  wear` says wore it, else the loudest, else the board feed, else the
  camera's own. `[sound mix]` follows whoever speaks; `[sound LAV2]` or
  `sound:` one recording. The render prints what each line was seen and
  heard through, and a note for every camera or mic that was not rolling and
  was replaced: read them. `media shorts take:NAME out/ --count 3` picks and
  cuts them for you: each line from the mic that heard it loudest, each
  camera graded on the faces it frames (tight for someone talking at length,
  wide for back and forth, held `--shortest-shot` seconds, 2 by default; a
  long answer cut to the wide after `--widen` seconds, 9, at a sentence's end,
  the line split there),
  written into each short's `.conv` as `camera:`/`sound:` under a `#` note
  saying why. `out/script.conv` is what was said, once: correct a speaker
  there and pick again with `--script out/script.conv`.

  ```
  @characters
  HOST: { persona: jo-example, mic: LAV1 }
  GUEST: { persona: sam-example }
  ---
  [source take:panel-01]
  [camera WIDE]
  HOST[start:12:04.5, end:12:09]: So what changed?
  GUEST[start:12:09.2, end:12:21, camera:TIGHT]: We stopped losing data on Fridays.
  ```
- **Sound made again apart from the picture** (voices cleaned or converted, a
  mix from the sound desk, a stem), on the recording's timeline: `[sound
  cleaned/mix.wav under:-14]` hears the lines after it through that file, the
  recording's own sound 14 dB under it (the room), found from the script's
  folder; `[sound best]` or a new `[source]` is the recording's own again. No
  need to mux the mix into a copy of the video first. The render prints what
  each line was heard through. A file that does not start where the recording
  does takes `at:` (`[sound desk.wav at:1:02.5]`). In a take, `[sound LABEL]`
  is one of its recordings, and a file of sound (named with its ending) is laid
  on the take's timeline with each line's own microphone under it.
- **One short from several recordings** (a recap: the opening, a talk, an
  interview): write `[source FILE]` again where the lines change recording,
  or `source:FILE` on one line for a single line from another recording.
  Don't render parts and join them with ffmpeg: one script keeps the captions
  and the loudness across the whole short, and each recording's sound is
  evened with the others (the render says by how much). Framing keys carry
  across lines, so give each recording's first line its own framing
  (`follow:faces, zoom:1`). Each recording's words file sits beside it.
- **Follow one person by their face**, not by voice, whenever more than one
  face is in the picture or the camera is handheld: `GUEST: { persona: guest,
  face: middle }` (their seat in a shot that shows them all), `face: 4:22 left`,
  `face: 52` (the biggest face then) or `face: faces/guest.jpg` (a still), and
  `follow:GUEST` on their lines. The render says in how many looks each line
  found them; a low count means a wrong `face:`. Where they are out of view the
  whole picture is shown; check a still there. In a short from a take, a
  character with no `face:` is found by their voice (the face that moves
  most while they talk) and followed the same way; the render's notes say so,
  or that no face was clearly theirs (then give a `face:`). Don't hand-write
  per-second `zoom`/`offset` keys from your own face tracking.
- **Colour**: footage that looks grey and washed out was shot in a log
  profile: `[grade log]` (the engine's own curve) fixes it; `[grade
  lut:looks/show.cube]` for a show's LUT; `contrast:`, `saturation:` (1 is as
  shot), `brightness:`, `warmth:` (0 is as shot) by hand. `camera:WIDE` makes
  it one camera's (in a take), `grade:off` on a line leaves that line, `[grade
  off]` ends it. It can go in the show's `.look`. Compare a frame before and
  after before calling it done.
- **Overlays**: `[overlay FILE at:… size:… for:… opacity:…]` lays a PNG over
  the short from there (`<overlay …>` in a line: from that word); `at:` is a
  corner or side (`top-right`, `bottom`, `middle`, …) or `X/Y` shares. Look at a
  frame to check it sits clear of the captions and the name card.

## Reels from a folder of footage

```sh
media reel scout footage/ picks/                                  # ranked moments, contact.jpg, rejects.jpg
media reel make picks/ reel.mp4 --music bed.mp3 --length 30       # cut on the beats, 9:16, reel.reel beside it
media reel render reel.reel                                       # made again after editing the script
```

- **Scout first, and look at the sheet.** `contact.jpg` shows the best moments
  with their grades and what they show; `rejects.jpg` what was left out and why
  (blurred, too dark for the event, blown out, shaking, whip pan, nothing in it,
  pointed at the floor or ceiling, something over the lens, a talk). The grades
  are pixels, motion and sound, not taste: crew fixing a light can pass, and a
  selfie or a ride is kept as meant motion. A good-looking room with no one in
  it counts as a subject too. Several reels from one scout cost no second look.
- **One folder, one event.** Each folder given to `scout` is graded against
  itself (a good rave shot is darker than a poor beach shot), so scout events
  as separate folders, not one folder of everything.
- **What it rewards.** A face toward the lens, the light changing colour while
  the camera holds, a light itself in the frame, someone moving through a still
  frame. Camera jolts count against a shot; people moving in it never do.
- **Talks go to shorts.** Speech kept up through a long held shot is left out of
  a reel ("someone talking"); cut it with `media shorts` instead.
- **Mind the shape.** When `make` says most shots are wide scenes with people
  small in them, try `--aspect 4:5`: a 9:16 window keeps a third of a wide frame.
  When it says shots are blown up (a 1080p landscape clip in a 9:16 reel), change
  those lines to `follow:fit` or use a wider `--aspect`. Selfies and groups that
  any crop would cut someone out of are shown whole over a blur on their own.
- **The music decides the cuts.** The reel opens two bars before a drop in the
  music, lands its best shot on the drop, cuts every two beats with four-beat
  holds on the best, and ends on an eight-beat shot under a two-second fade.
  `--music-from` chooses the start yourself. A bed with a clear beat and a drop
  cuts best.
- **Phone footage.** Clips made at 120 fps play at half speed (smooth slow
  motion); HDR (HLG/PQ) clips are brought down to ordinary video as they are
  scouted and made, with nothing extra installed.
- **Edit the `.reel`, not the film.** A shot a line: `FILE IN-OUT follow:centre
  zoom:Z x:X y:Y` (`x:-0.4->0.2` slides the window; `follow:fit` shows the
  whole picture; `speed:0.5` is slow motion). Keep a shot's length to keep the
  cuts on the beat; delete a line to drop a shot. See [docs/REELS.md](../../../docs/REELS.md).
- **Check frames before calling it done**: pull a still every second and look
  for a face cut off or a shot that should not be there.
- **The people are people.** Use footage whose people agreed to be filmed, and
  keep a reel private until they would be glad to see it.

## A face made to say a recording

```sh
media lipsync face.mp4 line.wav out/face-says-line.mp4 --adapter latentsync
media lipsync face.mp4 line.wav out/face-says-line.mp4 --json
```

A piece of video with a face in it and a recording of speech go in, and the
video comes back with the mouth saying the recording, for as long as the
speech runs. The speech under it is the recording as it was handed in.

- **Nothing in the engine does it.** It needs the `latentsync` plugin from
  [media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
  chosen with `CONSTRUCTIVE_MEDIA_ADAPTER_LIP_SYNC=latentsync` or
  `--adapter latentsync`, and a checkout of LatentSync with a Python of its
  own. The plugin's README and the `media-engine-plugins` skill say how.
  `media adapters` shows whether one is there.
- **Say what it is under before installing it.** LatentSync's code is
  Apache-2.0. Its weights are under the Open RAIL++-M License, which lists
  what they may not be used for. The face models it fetches from InsightFace
  are, in their makers' words, "for non-commercial research purposes only".
  Describe that; do not rule on whether somebody's use is allowed.
- **Whose face is it?** Ask before anything else. A face a model made
  (`media generate image`) is yours to use. A real person's face needs that
  person's yes to these words, and without it the answer is no: do not make a
  picture or a video of a real person say what they did not say.
- **Start from a face that moves.** A still made into a video holds stock
  still but for the mouth. Make the still move first
  (`media generate video "…" --from face.png --adapter ltx`), then sync it.
- **A face in every frame, looking at the camera.** A frame with none stops
  it, and the command says so.
- **Keep it short, and say how long it takes.** Five seconds of speech took
  under three minutes on Apple silicon, with 17 to 20 GB of memory in use.
  Every frame is held at once: sync a line at a time, not a speech.
- **Read the notes.** Where the video ran out before the speech did, the
  model looped it, forwards and then backwards: look at the join. Where the
  picture came back another size, it says so.
- **Look at it.** Pull frames (`ffmpeg -i OUT -vf fps=2,tile=6x2 -frames:v 1
  sheet.png`) and look at the mouth before saying it is right.
- **Nothing is put on record.** It writes a file, as `media say` does. A
  face made to speak is not footage: say so wherever it is shown.

## Talk with a model

```sh
media talk --measure         # serve nothing: time hearing, answering and saying, and the wait they add up to
media talk --voice ada       # serve the page on this machine; prints its address and runs until stopped
media talk --typed           # no microphone and no transcription: turns are typed, and answered aloud
media talk --voice ada --quick af_heart   # with a voice conversion plugin: a quick voice, said again in ada's
```

- **It runs until it is stopped.** Start it in the background, read the
  address it prints (port 8850 unless `--port` says; `--port 0` for a free
  one), give the address to the person, and stop it when they are done. Never
  wait on it in the foreground.
- **What the person sees.** One line always says what it is doing
  (Listening, Hearing you, Thinking, Speaking, Microphone off, Disconnected).
  They turn the microphone on with its button or `M`, stop an answer with
  Stop or `Esc`, and can type a turn at any time; which microphone, and the
  rest, is in the menus ([docs/TALK.md](../../../docs/TALK.md#the-page)). If
  you stop and start `media talk` on the same port, their page reconnects by
  itself, as a new conversation.
- **Measure first.** `--measure` proves all three models work and says what
  the wait is, with nothing served; status 1 and the reason when one fails.
  Report the wait it prints. Over two seconds, try a smaller transcription
  model or a smaller text model before anything else.
- **It needs the `text` slot**: `CONSTRUCTIVE_MEDIA_URL_TEXT` and
  `CONSTRUCTIVE_MEDIA_MODEL_TEXT`, a server that speaks the usual chat API. A
  model that thinks before it answers spends the wait thinking; a small one
  that does not is right here.
- **You cannot hear it.** You can type a turn at it from a program (a
  WebSocket at `/talk`, described in [docs/TALK.md](../../../docs/TALK.md#from-a-program))
  and read what came back; say that is what you checked, and that nobody
  listened.
- **This machine only.** It listens on `127.0.0.1` and answers only its own
  page. Do not put it behind a proxy or open the port to a network: it is a
  microphone and a model with no login.
- **Nothing is kept.** No turn is written to the database or to a file.

## Start a project

```sh
media init workspace harbour-talks          # a pnpm workspace, with a first deck in packages/
media init deck quarterly-review --title "…"  # at the top of a workspace: another deck
media init walkthrough first-day            # or a tour of an application; `animation` and `document` are the other two
media init --list                           # the templates, and what each asks
```

Every question a template asks is a flag of the same name, and `--no-tty`
takes the defaults. It never writes into a folder that has something in it and
runs nothing a template holds. The templates are in
[media-engine-boilerplates](https://github.com/constructive-io/media-engine-boilerplates),
which has the skills for working in what is made (`media-workspace`,
`narrated-video`, `narrated-document`). `media init` copies the skills a
template names, this one among them, into `.agents/skills/` at the top of the
workspace; `--no-skills` leaves them out. `--repo` reads other boilerplates.
The same templates work with `pgpm init --repo`. More in
[docs/PROJECTS.md](../../../docs/PROJECTS.md).

## Before you say it is done

`media say` ends by saying what it wrote, and then anything that wants a look:

```
3 lines, 9.2 seconds: out/scene.flac
  pace: 164 words a minute in the middle; far from it: 2 (211)
left out, having no file: THUNDER
1 need a listen: 3
1 passed, worth a listen for an ending or a pause: 2
```

- **No `need a listen`.** A line named there had no take that passed. In
  `out/scene.manifest.json` that is `needs_review` above 0, and the line's
  `status` is `needs_review`. Say it again with `--only 3`, or reword it.
- **No line `far from it`.** A line named there was said more than a fifth
  faster or slower than the middle pace of the script's lines (`pace` in the
  manifest, each line's `wpm`). A long line that hurries is said with
  `--sentences`, or given a `speed:` of its own. A line written with a
  `speed:` is held against the others with that speed divided out, so it is
  named only when the voice itself hurried or dragged; it is then shown with
  what was asked, as `5 (131 at speed 0.8)`.
- **Hear what is `worth a listen`.** A line named there passed and has a
  `listen` in the manifest: an `ending` that is quiet but not gone (`end_db` from -45 to -36),
  which may be a last word cut short, or a `pause` of `seconds` between the
  words `after` and `before` where the script has nothing to pause for. The
  engine never says a line again for these, and the words a pause is put
  between can be one out. Play `out/scene.lines/line_002.wav`. If the ending
  is clipped, give the line another seed (`ADA[seed:31]: ...`) and say it again
  with `--only 2`; if the pause is heard, join the words it splits with a
  hyphen or reword them. Tell the person which lines were noted and which you
  listened to. A voice model that speaks much quieter or louder than most has
  every line noted, or none: move the levels with the `LISTEN_…` settings
  below, and say that you did.
- **No `left out`.** A sound named there was not in the mix, for want of a
  file: `sound.left_out` in the manifest. Give it a `file:`, or point
  `--sounds` at the folder it is in.
- **Say what was checked.** Whisper listened to every line; no person did.
  Report the render as made and checked by the engine, not as heard.
- **Leave the sound where it is.** Recordings, models and anything under
  `out/` are never committed.

**When the work is finished, not before, clear up.** A render keeps every line
(`out/scene.lines`) and each track (`out/scene.stems`) so one line can be said
again and the mix made again. Keep them while anything might still change.
Once the person says it is done:

```sh
media purge out          # what each finished render kept, and how much it weighs
media purge out --yes    # take it away; the rendered file and its manifest stay
```

A render with a line that still needs a listen is left alone, and so is one
whose output is gone. Do not purge in the middle of the work, and do not pass
`--unreviewed` unless the person asks: after a purge every line is said again.

## Writing `.conv`

The grammar is [SPEC.md in conversation-format](https://github.com/constructive-io/conversation-format/blob/main/SPEC.md),
and that repository has a `conv` skill for writing scripts
(`npx skills add https://github.com/constructive-io/conversation-format --skill conv`). The shape of it:

| Write | To get |
| --- | --- |
| `ADA: { persona: ada, emotion: warm, reverb: room }` under `@characters` | a character, the persona whose voice speaks it, and how it sounds by default |
| `RAIN: { file: sounds/rain.wav, loop: true, track: ambience }` under `@sounds` | a sound, from a file beside the script |
| `---` | the end of the declarations and the start of the scene |
| `ADA: Did you hear that?` | a line |
| `ADA[whisper, seed:207, reverb:hall]: ...` | a line with its own emotion, take and effects |
| `speed: 0.9` on a character, `ADA[speed:0.9]: ...`, `{speed:0.8: these words}` | a voice, a line or a few words said slower (under 1) or faster (over 1), from 0.5 to 2 |
| `<break 0.4>` inside a line | a silence in the middle of it |
| `{CVSS\|C V S S}`, `{19x\|nineteen times}`, `1.5{M\|}` inside a line | a word as it is shown and as it is said: captions show `CVSS`, the voice says "C V S S" |
| `[pause 1.5]` | a silence between lines |
| `[RAIN]`, `[CREAK hold]` | a sound; `hold` makes the scene wait for it |
| `[music BED fade-in:3]`, `[music off]` | a sound started or stopped on a track |

Names of characters and sounds are UPPERCASE, tracks are lowercase. Effects are
`reverb` (`room`, `hall`, `cathedral`, `plate`), `reverb-mix`, `delay`,
`delay-feedback`, `delay-mix`, `compress` and `gain`, on a character, a line or
a track.

Two things this renderer asks of a script:

- **A sound is a `file:` or a `prompt:`.** One described by a `prompt:` is made
  from its words the first time the script is rendered, by whatever fills the
  `audio` slot (`media adapters`), and kept. Where nothing can make it, the
  render stops and says so before a line is said; `media say
  --without-generated` leaves those sounds out instead.
- **Sound files are yours.** They are looked for beside the script, then in
  each folder given with `--sounds`.

## When something goes wrong

| It says | Do |
| --- | --- |
| `could not connect to database` | Export `CONSTRUCTIVE_MEDIA_DATABASE_URL`, and deploy the two modules into that database |
| `nothing says where the speech model is` | Export `CONSTRUCTIVE_MEDIA_URL_SPEECH` and `CONSTRUCTIVE_MEDIA_MODEL_SPEECH` |
| `` `GRACE` speaks as `grace`, and `grace` has no voice `` | `media voice grace <the server's name for a voice> --new` |
| the speech server refuses the request | It may not take a `seed`. `export CONSTRUCTIVE_MEDIA_EXTRA_SPEECH='{"seed": null}'` |
| a line is marked `needs_review` | No take of it passed. Listen to `out/scene.lines/`, reword the line, or raise `--attempts` |
| a line's `reason` is `cut_off` | No take passed, and the one kept stopped in the middle of its last word (`tail_db` is how loud it ended). Give the line a seed of its own, or end it on another word |
| a line's `listen` in the manifest is a list and not `null` | It passed. Listen to it: an `ending` may be a word cut short, a `pause` a hesitation where nothing is written. Nothing is said again unless you ask |
| `this command needs the '...' package` | Install the extra it names: `pip install ".[all]"` |
| `no Chrome or Chromium was found` | Install one, or export `CONSTRUCTIVE_MEDIA_MODEL_BROWSER` as the program. In a container, `CONSTRUCTIVE_MEDIA_EXTRA_BROWSER='{"flags": ["--no-sandbox"]}'` |
| `this is not a library yet` | `media library check` listed what is missing above that line. A voice with no `consent` is the usual one |

`media status` shows where things are kept; `media adapters` shows every slot and
what fills it; `media <command> --help` describes every command.

When the disk fills, `media tidy` shows what the engine's temporary folders and
work caches hold, and what can go; `media tidy --yes` gives it back. Every
temporary folder is `PID-WHAT-…` in one scratch folder and goes when its command
ends; a killed command's is swept by the next command once its process is gone
and the folder has sat ten minutes. `proxies` and `frames` in the work folder are
trimmed to a cap each (20 GB), the database rows that name them cleared first;
nothing used in the last day goes, nor a frame detection still needs. Sound copies, renders and what a
model made are never trimmed. Look before you run it with `--yes` for somebody:
a render going on in another terminal is safe, its folders are in use. Plain
`media tidy` only looks; it removes nothing.

## Settings

Environment variables, all starting `CONSTRUCTIVE_MEDIA_`:

| Variable | For |
| --- | --- |
| `DATABASE_URL` | `postgres://user:pass@host:port/name`. Without it the `PG*` variables, and a database called `media` |
| `HOME` | Where everything is written. `~/.constructive-media` unless you say |
| `DEVICE` | `auto`, `cpu`, `mps` or `cuda` |
| `ADAPTER_<SLOT>` | Which adapter fills a slot, such as `ADAPTER_EFFECTS=ffmpeg` |
| `MODEL_<SLOT>`, `URL_<SLOT>`, `KEY_<SLOT>`, `EXTRA_<SLOT>` | The model, server, key and extra request fields for a slot |
| `SCRATCH_DIR` | Where temporary folders are made: `constructive-media` in the system's temporary folder unless you say. Put it on a bigger disk for long renders; its path has no spaces or quotes |
| `SCRATCH_KEEP` | `on` leaves every temporary folder in place to look into, until `media tidy --yes` |
| `WORK_CAP_GB`, `WORK_CAP_<KIND>_GB` | How big `proxies`, `frames` and `spaces` in the work folder may grow, `20` unless you say; `off` for no cap |
| `SPACE` | The space (`media space NAME`) that `render`, `export`, `pull`, `audition`, `ab` and `eval` given no `--out` write into: a name or its folder |
| `AGENT` | Who is running the engine, written into the spaces it makes (`AI_AGENT` is read too) |
| `LISTEN_STOPPED_DB`, `LISTEN_UNSURE_DB`, `LISTEN_SPEAKING_DB` | How a line said by a voice is judged by its ending, in dB: its last moment above `-36` after speech above `-40` is a line stopped and said again, above `-45` is worth a listen. For a voice model much quieter or louder than most |
| `LISTEN_PAUSE_S`, `LISTEN_PAUSE_DB` | A pause worth a listen: `0.2` seconds or more between two words, under `-45` dB |

Never print or commit a key. Say where it is kept, not what it is.

## Adapters, models and plugins

- Every slot and what an adapter for it must do: [docs/ADAPTERS.md](../../../docs/ADAPTERS.md).
- Every model the engine knows by name, with its source and license: [docs/MODELS.md](../../../docs/MODELS.md).
- The engine holds only MIT, Apache-2.0 and BSD code: [docs/LICENSING.md](../../../docs/LICENSING.md).
  An adapter for a tool under a copyleft license is a separate package in
  [media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
  which has a skill of its own (`media-engine-plugins`).

## Related skills

| Skill | Where | For |
| --- | --- | --- |
| `conv` | [conversation-format](https://github.com/constructive-io/conversation-format) | Writing and checking `.conv` scripts |
| `media-engine-plugins` | [media-engine-plugins](https://github.com/constructive-io/media-engine-plugins) | Installing, choosing and writing plugins |
| `pgpm` | [`.agents/skills/pgpm`](../pgpm/SKILL.md) | The database modules: deploy, revert, verify, test |
