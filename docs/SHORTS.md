# Shorts

Short films cut from a long recording, for TikTok, Reels and YouTube Shorts (9:16), or at their own size.

```sh
media shorts talk.mp4 out/                                   # three 25–60 s shorts at 9:16
media shorts talk.mp4 out/ --count 5 --longest 45
media shorts talk.mp4 out/ --aspect original --longest 90     # the picture as it is
media shorts talk.mp4 out/ --script talk.conv                # a script you have already, or have corrected
media shorts talk.mp4 out/ --words talk.words.json           # cut on sentences by when each word was said
media shorts talk.mp4 out/ --from 600 --to 1500              # pick only from that stretch
media shorts talk.mp4 out/ --no-model                        # counted, even with a text model set
media shorts talk.mp4 out/ --no-opening                      # each short in the order it was said
media shorts take:panel-01 out/ --look looks/show.look       # each short's script in a show's look
media shorts sentences take:panel-01 --json                  # the numbered sentences, for any other editor
```

With a text model set, a model you run yourself by default, it chooses each short's sentences
([The editor](#the-editor)); with none, they are counted ([The fast way](#the-fast-way)). Either way
the run works, and says in a line which it was.

## The fast way

With no text model set, or with `--no-model`, `media shorts` asks no model anything, so it is quick
and costs nothing: three shorts from a 23-minute conversation took 20 seconds, once its script was
written. The editor, when there is one, starts from the same sentences and is checked by the same rules.

1. **The script.** `media transcript` writes who said what and when; the first run makes it and
   keeps it as `script.conv` in the folder, so later runs start at once. A script you have corrected
   by hand (`--script`) is used as it is. Names the recogniser mishears are mended with a glossary
   (`media transcript talk.mp4 talk.conv --glossary names.txt`, or a script already written: `media
   transcript talk.conv mended.conv --glossary names.txt`).
2. **The sentences.** A transcriber's lines do not always end where a sentence does: two people's turns
   are often split in the middle of one ("...moved out to the city" / "for work. When was that?"). So the
   lines are read as sentences, across their edges, and a short starts where a sentence starts and ends
   where one ends, in a monologue as in a conversation. With the recording's words (a words file
   beside it, `talk.words.json` for `talk.mp4`, or `--words FILE`; `media transcript --save-words` and
   `media captions --save-words` keep one), each word is placed where it was said and the short is cut
   on them, with a moment of room (0.1 s before the first word, up to 0.3 s after the last, never into
   another word). Without them, each line's time is spread over its letters. `shorts.json` says which
   (`edges`).

   A short does not open on a reply ("Yeah.", "Okay.", "Billions, yeah."), on a short question that
   points back ("When was that?", "Really?"), or on an answer to a question asked just before it: the
   stretch that opens on the question is a candidate instead.
3. **The picks.** Every run of whole sentences between `--shortest` and `--longest` seconds that may
   open where it does is scored by what can be counted in it:

   | Counts for | Counts against |
   | --- | --- |
   | talk going back and forth between people | an opening that carries on from before ("and so…") |
   | questions asked | silences of more than two seconds |
   | an opening that starts a thought | a voice no one has put a name to |
   | words that carry a claim: numbers, firsts, "never", "actually", "the problem" | being far from the middle length |
   | a lively pace (2.2 to 3.8 words a second) | ending on a question, left hanging |
   | ending on a full stop | |

   The best that do not overlap are kept, and each says why it was picked.
4. **Off the record.** Nothing said as not for everyone is picked. The words looked for are a short
   list (`constructive_media/offrecord.py`): "off the record"; "we don't talk about this publicly" (or
   "in public"); "between us" (not "between us and them"), "between you and me"; "don't share this"
   (post, repeat, quote); "not public yet", "hasn't been announced"; "keep this quiet" (to yourself,
   under wraps); "under NDA", "under embargo"; "this is confidential", "strictly confidential". They
   are matched as whole words, in any case, "do not" as "don't". What is left out runs from the
   sentence they are said in (and the one before, when the same person said it) on through what that
   person says next, past a word or two from anyone else ("Oh, wow."), until someone else says more or
   there is a pause of two seconds; at least to the next sentence, at most 90 s. `shorts.json` lists
   these (`off_record`) and the best stretch each one cost (`left_out`, with why), and `index.md` has
   them under "Left out" and "Off the record". The list cannot know what is secret: read the shorts
   before they are shared. `media shorts render` and `media fillers` warn of the same words.
5. **The framing.** For 9:16, 1:1 or 4:5, the stretch is first cut where the recording cuts, and the
   faces in it found (the faces slot): once a second, and four times a second where that is not enough.
   When the recording cuts inside the stretch (an edited talk: slides, a wide shot of the stage,
   close-ups), or its one shot has no face or only a small one, each shot is framed on its own: see
   [Shot by shot](#shot-by-shot). Otherwise frames are pulled twice a second and four framings are tried
   and graded on every one of them:

   | Framing | What it does |
   | --- | --- |
   | `face` | stays with whoever it is on, as an operator would: moves only when they have been out of the middle for two looks running, and changes who it is on at a cut in the recording, when they are gone, or when someone much bigger is there |
   | `group` | keeps everyone in frame when they fit, else as `face` |
   | `middle` | the middle, held still |
   | `fit` | the whole picture, fitted inside the frame over a blur of itself |
   | `speaker` | follows whoever is talking: `media reframe` matches each voice in the script to the face whose mouth moves while it speaks, and eases the frame to them (see [Reframing](./ADAPTERS.md#reframing)) |
   | shot by shot | taken instead of grading the others when the recording cuts inside the stretch, or its one shot has no face or only a small one: each shot shown whole, zoomed in to its small face, or held on its face ([Shot by shot](#shot-by-shot)), and written into the short's script |

   A frame scores for every whole face in it and more when the biggest is whole; a face cut by the
   edge counts against it, and an empty frame is nothing. Every move costs a little, but a move at a
   cut in the recording is free, since the picture changes there anyway. Wherever no one has been for a
   second or more, the framing shows the whole picture over a blur rather than an empty crop. The best
   is used; `shorts.json` keeps every framing's grade, and `short-01-….framings.png` shows the four on
   the same frames, to see why. On a three-person interview the framing found a face in 98–100% of
   seconds, where a still crop found one in 73–79%. `original` keeps the whole picture.

   Following the speaker is graded the same way (the whole picture where no one is, a cost for each
   move, one eased pan being one move), and is taken when it grades within 0.15 of the best
   of the others: framing the person talking is worth a little in whole-face counts, which do not see
   who is talking. `--no-speaker` leaves it out, for speed: it looks at the stretch six times a
   second.
6. **The captions.** Each line in pieces of a few words, timed by their share of the line, drawn as
   pictures by Pillow and laid over the picture, since an ffmpeg built without libass draws no
   text. `--font` takes a .ttf or .otf; `--no-captions` leaves them off.
7. **The sound.** Made as loud as a phone expects: -14 LUFS (`--loud`).

Each short is one pass of ffmpeg.

## The editor

Counting finds stretches of whole sentences that open on something. It cannot tell a hook from a
well-formed reply, put the line that makes a viewer stay first, or leave out the minute of small talk in
the middle of a good answer. An editor does, and when the text slot is set, `media shorts` asks one:

```sh
export CONSTRUCTIVE_MEDIA_URL_TEXT=http://localhost:11434/v1          # a model on this machine (Ollama)
export CONSTRUCTIVE_MEDIA_MODEL_TEXT=gpt-oss:20b
export CONSTRUCTIVE_MEDIA_EXTRA_TEXT='{"max_tokens": 6000, "reasoning_effort": "low"}'
media shorts take:panel-01 out/ --from 180 --to 340 --count 2
```

```
editing with gpt-oss:20b on this machine (--no-model to pick by counting)
asking gpt-oss:20b to edit 35 sentences, 3:08.1-5:34.2
```

1. **What it is shown.** The script's sentences, read as above, numbered, each with when it was said, how
   long it runs and who said it. Nothing said off the record is shown, wherever the model runs; with
   `--from`, what was flagged before the stretch starts still counts.
   Sentences a short may not open on (a reply, a filler, an answer to the question just before, a
   sentence that starts by pointing back, "So that's where…") are marked so. A long recording is
   shown in pieces of about 4000 tokens, each overlapping the last by `--longest`, where counting rates
   the recording best, and their shorts are taken strongest first. A piece a model thinks through all
   its tokens over, answering nothing, is asked again in halves, once; so is one whose answer cannot be
   read (not JSON, or cut off before its end). A model that answers there is no short, where a run of
   the sentences is the right length, is asked once more and shown that run ("sentences [4] to [9] run 31
   seconds in all"), to use or better: a model that thinks little gives up on adding the lengths. A run
   asks six times at most. A piece a model could cut no
   short from is not shown to it at all, and is left to counting: one whose three longest runs of
   sentences (each from its first word to its last, pauses and all; a run ends at what is not shown: what
   was cut already, what is off the record, or a sentence too long for any short) add up to less than four fifths of
   `--shortest`, one with no sentence to open on, or
   one where each sentence to open on is far longer than `--longest`.
2. **What it answers.** Shorts, best first, each one to three spans of sentences by their first and
   last number, in the order they are to be seen: a strong line said later may open, then cut back to
   how the thought began. With a title, what it opens on, why, and how strong it is. The answer is read
   forgivingly: the shorts under another name (`clips`), one short on its own, a list on its own, a span
   written alone (`"spans": [3, 7]`, `"3-7"`), a short's sentences one by one (`"sentences": [3, 4, 5]`),
   and, from an answer cut off, each short written whole. An
   answer with no short in it is told of with why (an empty answer, it chose none, JSON that cannot be
   read), never with what it said.
3. **What is checked.** Only sentences it was shown in that ask are used, so it cannot make up a moment or move an
   edge: each span starts and ends on whole sentences, cut on the words heard. A span with something it
   was not shown inside it is cut there. Two spans side by side are one; a span that would play a moment
   an earlier one plays is left out. An opening it may not open on is dropped; one too long loses
   sentences from its end; one too short runs on a sentence at a time; a question left hanging at the
   end runs on to its answer, or is left out;
   one that shares a moment with a short already chosen, or still too short, is not used. Fewer usable
   shorts than `--count` are filled from the counted picks.
4. **The opening.** A model seldom opens on a line said later, as an editor does: a panelist's "you can't create
   a table unless you choose its policy" said a minute into an answer opens the short, then it cuts back to how the
   answer began. So each short is looked at once more. The model is asked which one of the short's own sentences
   should open it (its sentences, numbered, the opening it has, and the one counting would choose), one small ask
   for each short and no more than three in a run, apart from the six above. Its answer is used only when it names
   a sentence of that short that may open one, is not its last, and is not a question whose answer does not follow
   it. Without a model, or when it answers nothing usable, counting decides: a claim ("you can't", "never", "the
   only", "unless"), a number, words that carry one and a real question count for a sentence; hedging ("I think",
   "probably"), carrying on ("And so…"), and being very short or very long count against it ("…, right?" is not a
   question). It is moved only when it counts 1.5 more than the opening the short has, and 1.5 at least; counting never moves a question, which would play apart from its answer. A strong
   sentence just after a weak opening opens it, and the weak one is left out; else the short opens on it and
   `[cut]`s back. The short is then checked again as above, and kept as it was when that fails. Counted shorts get
   the same, with no model asked; `--no-opening` keeps the order said, and shorts given by number (`--spans`) keep
   theirs. The script says what moved (`# opens on [58] "…", then cuts back (…)`), and `shorts.json` keeps each
   short's `opening`.
5. **What is on screen.** From one recording, with the reader's model here (the [reading slot](./ADAPTERS.md#reading);
   nothing is fetched), the model is shown what a slide behind a sentence says, beside it where it changes
   (`(on screen: …)`), so it can pick around the slides. One frame in the middle of each sentence is read, for 40
   sentences a run at most; past that only what was read before and kept is shown, and `media shorts sentences
   --screen` reads them all once. A take's slides are not read: which camera shows them is not known.
6. **Its titles.** A title is held to what is said in the short: one that names a figure or an amount ("$10k" for
   "five figures a month", "10x"), a number in words, or a name ("API", "GitHub", a capital inside a word or one in
   a title not capitalised word by word) that nobody says in it is not used. The short is titled by its opening
   words instead, and a note says so. In a title with a capital on every word, an ordinary name cannot be told from
   any other word and is not looked for. Counted titles are held to it too.
7. **What is written.** The same plain `.conv` as ever (captions, never a name card), the spans in its
   order with `[cut]` between them and a `# span 2 of 2: …, sentences 12-15` note above each, the model's
   name and reasons in its head, and what was changed of what it chose. `shorts.json` keeps `picked_by`,
   each short's `by` and `spans`, and the `editor`'s notes, asks and seconds; `index.md` says the same.
8. **When it cannot.** No model set, a server that does not answer, or nothing it chose that can be used:
   the picks are counted, and that is said in a line. A run never fails for want of a model.

Which model, and how fast: a 20B open model with its reasoning set low answered in 6 seconds for two
and a half minutes of conversation and in 24 seconds for eighteen; at its default effort it took 30 to
100 seconds, and with a long listing could think through all 6000 tokens it was allowed and answer
nothing, which falls back to counting. A model that thinks must be allowed room to answer
(`max_tokens`) or told to think less (`reasoning_effort`), as the text slot's settings say. A model
told not to think at all answered in seconds but could not add up lengths, so most of its shorts ran
on or were not used. The model's context must hold the listing and its answer: about 12000 tokens
(with Ollama, `OLLAMA_CONTEXT_LENGTH=16384`).

**Another model, by choice.** The editor is whatever the text slot names. A hosted model is used only
when it is named, for good in the settings (with `CONSTRUCTIVE_MEDIA_KEY_TEXT` for its key), or for one
run:

```sh
media shorts take:panel-01 out/ --text-url https://api.example.com/v1 --text-model a-large-model
```

**An editor the engine does not call.** An agent, another program or a person edits the same way.
`media shorts sentences` prints what a model is shown, each sentence as a line of a `.conv`, with the
head a short's script starts with; `--json` gives the same with each word's time:

```sh
media shorts sentences take:panel-01 --from 180 --to 340
```

```
#   [source take:panel-01]
#   [sound best]
#   ...
[24] HOST[start:4:34.90, end:4:39.68]: So once you remove the CI bottleneck, where's the next bottleneck?
[27] GUEST[start:4:46.12, end:4:54.48]: Yeah, so the next bottleneck that we found was review.   # no opening
```

With `--screen` (a recording, not a take), what is on screen is read from one frame of each sentence and
printed above the sentence where it changes (`#   on screen: ...`), and given as each sentence's `screen`
with `--json`: an editor then knows what the slide behind a line says.

Then either write the short's `.conv` from those lines, `[cut]` between spans, and make it with `media
shorts render`; or give the numbers back, with the same `--from` and `--to`, and the engine checks and
writes them as it does a model's: `media shorts take:panel-01 out/ --from 180 --to 340 --spans "24-26,
31-33; 9-15"` is two shorts.

## Shot by shot

An edited recording cuts between a slide, a wide shot of a stage and a close-up. No one framing fits all
three: in the wide shot a face is about 60 pixels tall in 1080, too small to follow, and a slide has no
face at all. So each shot is framed as a camera operator would:

| In the shot | Framing |
| --- | --- |
| no face, as on a slide or a screen | the whole picture, fitted inside the frame over a blur of itself |
| a face too small to frame on even zoomed in, as in a slide's picture-in-picture | the same |
| a face under 11% of the frame's height | zoomed in until it is 15% of it, at most 2.5x, and only as far as leaves 480 pixels of the recording along the frame's long side: 2.25x for 1080 lines, 1.5x for 720, so a 9:16 short is never enlarged more than four times |
| a face big enough | the frame set on it, the face on the line a third of the way down, and held for the shot |

With more than one face, the frame goes to the one talking: whose mouth moves, or, when a microphone hides
it, whose head and hands move. When that can't be told, it goes to the biggest, and the script says so. Others about as big that fit beside it are kept in. Inside a shot the
frame holds still while the face stays whole in it, and moves only when the face has been out of it for
the `hold:` time (a second unless said), easing there over a second. A move at a cut is free.

`media shorts` writes what it chose into the short's script, in plain numbers, so it can be changed: a
line is split where the recording cuts, between the words either side of the cut, and each part says its
framing. A note above the first line of each shot says why:

```
# shot 1 of 2 (1:00.70-1:11.63): the whole picture (no face)
SPEAKER[start:1:00.70, end:1:11.63, follow:fit]: Here is what we mean by it. ...
# shot 2 of 2 (1:11.63-1:41.85): the one talking; its face 8% of the frame's height, so zoomed 1.9x
SPEAKER[start:1:11.63, end:1:41.85, follow:centre, zoom:1.9, offset:0.22/0.62]: It reasons the way a person would. ...
```

When a cut falls before a line's first word is half said, or after its last, the line beside it is made
longer to meet it instead, so no word is split. A cut a frame or two from either end of a stretch (a sliver of
another camera, under half a second) is a shot of its own, framed on the faces in it, not as the shot beside
it: framed that way, the sliver showed an empty corner of the other camera's picture. A cut inside a stretch
less than half a second after the last is still part of the same shot (a flash, a dissolve). Someone who walks out of the frame inside a shot is
written as keys on the line (`offset:-0.6/0@0 -0.6/0@4 0.6/0@5`). The short is made from this script.
Change a number, or write `follow:fit` on a line, and make it again.

### Framing lines you picked yourself

A short whose lines you picked by hand gets the same, in its script:

```sh
media shorts frame short-04.conv                  # in place; the script as it was kept as short-04.before.conv
media shorts frame short-04.conv framed.conv      # written elsewhere
media shorts frame short-04.conv --all            # the lines framed by hand too
```

Each line is framed as `media shorts render` would frame it (the faces, or the character it follows), and
written out in plain numbers: split where the recording cuts, between the words either side, each part with
its `follow:`, `zoom:` and `offset:`, under a note per shot saying why. Change a number and render it.

- **Slivers.** A line that starts or ends a frame or two from a cut is moved onto the cut when no word is lost
  by it: by the words file beside the recording, or without one, by the sound there being quiet (24 dB under
  the line's loud level). One that can't be moved, a word said in the sliver, is framed in two with
  `ease:hold` keys: the sliver as its own shot is, then the line's shot. The command says which lines moved.
  A sliver between two lines played through is the next line's first shot, not a cut.
- **Left as they are:** lines framed by hand (`zoom:`, `offset:`, `x:`, `y:`, `follow:` to `centre`, `wide`,
  `fit` or `group`, a key or a frame at a word), unless `--all`. A line's other settings (`camera:`,
  `grade:`, `hold:` …), the script's marks, notes and joins, and marks inside a line (a name card at a word)
  are kept as written.
- **From a take.** Each line is framed through the camera it is seen through (its `camera:`, or the one the render
  chooses), in that camera's own time: split where that camera cuts, written in take time, each part keeping its
  `camera:` and `sound:`. Two lines seen through different cameras are framed apart, even when played through.

`follow:faces`, and following someone by name, do the same at render time: the line is cut where the
recording cuts, and each shot framed by these rules. A `zoom:` written on such a line is on top of the
shot's own.

### Following one person by their face

Following someone by name needs the engine to tell whose face is whose. Matching voices to moving mouths fails
where a microphone hides the mouth, where two sit close, or where the camera is handheld across a room: the
listener is framed, or a face in the audience. So a script can say which face is a character's, with `face:`:

```
@characters
HOST:  { persona: host, face: right }          # the one on the right, in a shot that shows them all
GUEST: { persona: guest, face: 4:22 middle }   # the one in the middle at 4:22
JO:    { persona: jo, face: 52 }               # the face seen at 52 s (the biggest, when there are several)
SAM:   { persona: sam, face: faces/sam.jpg }   # the face like this still, found from the script's folder
---
[source ../panel.mp4]
GUEST[start:4:24.29, end:4:53.63, follow:GUEST]: ...
```

- **Who they are.** The finder puts each face into numbers (`media faces`'s SFace), close for one person and apart
  for two. Their face, from `face:`, is the reference; the faces most like it in their lines (a cosine of 0.5 or
  more) are averaged into it, so their face at that distance and in that light is learned.
- **Where they are.** A look is sure of them where its face most like them is that like them. Between two sure looks
  up to 4 s apart, or within 1.5 s of one, their face is the one nearest where they were going, about as big, and
  still a little like them (a turned head, a face far away). A stranger across the room is not taken for them.
- **Found at the recording's own size.** Their lines are looked at twice a second at the recording's own width,
  up to 3840: a face across a stage in 4K is 3-5% of the picture's height, and is missed in a smaller copy.
- **Followed as they move.** Each shot is on them and nobody else, zoomed in until their face is 15% of the frame
  (up to 4x on a big recording, while 480 pixels of it are left along the frame's long side), and the frame follows
  them look by look in straight lines, as a camera operator follows someone through a handheld shot.
- **Not in view.** Where they are not seen for 2 s or more inside a shot (the camera turned to the room), or their face is
  too small to frame on even zoomed in, the whole picture is shown over a blur, not a stranger. Where their face is cut by the picture's own side (a close-up of someone across the
  table), the shot goes to someone it can show whole, or the whole picture.

The render says, for each line, in how many looks they were seen. A `face:` that finds no face (no face at that
moment, a still with none, a seat with no shot of two or more people) is said in the notes, and they are followed as
before.

**In a take, with no `face:`.** A short cut from a take knows who says each line, and often which microphone they
wore (`media wear`). So a character followed by name with no `face:` has their face found by their voice: their
lines in the short (those heard through the microphone they wore, when there are any) are looked at, faces put
together by likeness (one person, one group), and the face that moves most while they talk, clearly more than
anyone else's, is theirs: its mouth, and its head and hands (a microphone can hide a mouth, and someone talking moves
as they talk), each against everyone's, and against its own while others talk when the short has enough of that, so
someone who fidgets throughout is not taken for them. That face is then followed by likeness, as one given by `face:` is, on whichever camera a line is
seen through: on a wide shot of a four-person panel in 4K, the frame stays on them, zoomed in, where following by
the faces framed the banner between two people. The render says where their face came from; when no face is clearly
theirs (they say one line, or two mouths move alike), it says so and follows the faces as before. Give a `face:` then.

### Never half a face

Framed shot by shot, a face beside the one the frame is on is never left cut at the frame's edge: the frame moves
by the least that takes it out of the frame, or else into it, while the face it is on stays whole. Where neither
can be done, as when the recording itself cuts the face at its side, it stays.

### A slide shown whole

A 16:9 slide in a 4:5 or 9:16 short is a band of picture with room above and below it. Captions there go in
the larger of the two bands, near the picture: their middle half way down the band, but no further from the
picture than 1.6 times the captions' height (at 4:5, just under the slide; at 9:16, a little below it), so
they read as the slide's and stay off it. That is so wherever the whole picture is shown: `follow:fit`,
`wide`, and the shots with no face when the short is framed shot by shot. Captions with an `at:` of their own,
in the script or in its look, stay where it says.

`fit:` says where the picture sits, on a line or from `[frame fit:…]` on:

| `fit:` | The picture |
| --- | --- |
| `middle` | in the middle, two equal bands (unless said) |
| `top` | high, 6% of the height from the top, one band below as big as both |
| `bottom` | low, the band above it |
| `content` | what is on it (what differs from its background, looked for once a second through the line) cut out with a margin and made as big as fits: at most 2.5 times as big as the whole picture, at most 60% of the frame's height, and never any of it cut off. Around it is the slide's own background, not a blur of it. On a slide of a few words on black, the words fill the width. A picture whose content fills it, or that has none, is shown whole, and the render says so |
| `content-top`, `content-bottom` | its content cut out and made big as `content` does, then set high or low as `top` and `bottom` set the whole picture, so the captions have one band as big as both. With no content found, the whole picture high or low |

```
[frame fit fit:top]
HOST[start:9:15.66, end:9:24.68]: Six years ago ...
[frame fit:content-top]
HOST[start:2:10, end:2:16]: A policy can't be a suggestion.
```

## What is written

| File | What it is |
| --- | --- |
| `short-01-<title>.mp4` … | each short, 1080 wide |
| `short-01-<title>.jpg` … | a still from it |
| `short-01-<title>.framings.png` … | each framing tried, on the same frames, with its grade (not for a short framed shot by shot: its script says why) |
| `short-01-<title>.conv` … | its script: edit it and make the short again (below) |
| `shorts.json` | every short: where in the recording it came from, its title, its score and why, who speaks, how it was framed (and each shot, when framed shot by shot), its words; how its edges were found; what was said off the record and the stretches left out for it |
| `index.md` | the same, to read |
| `script.conv` | the recording's script, when it was made here |

## Edit a short as a script

Each short comes with its script, a `.conv` (the format's
[§11.5 Edit](https://github.com/constructive-io/conversation-format/blob/main/SPEC.md#115-edit)).
Change the text and make it again:

```sh
media shorts render out/short-01-postgres.conv out/short-01-postgres.mp4
media shorts render out/short-01-postgres.conv out/short-01-postgres.mp4 --transcribe   # words timed as said
media shorts render out/short-01-postgres.conv out/short-02-tests.conv     # each beside its script, as .mp4
media shorts render out/ --preview          # every script in the folder, and a small copy of each
```

Given scripts and no video's name, each short is made beside its script (`short-01-postgres.conv` makes
`short-01-postgres.mp4`); a folder is every `.conv` in it. It prints a line a short. One that fails says
so on its line and the rest are still made; the command then ends with an error, so a script knows.
`--preview` also makes a small copy of each, 540 wide, beside it as `short-01-postgres.small.mp4`: the
one to send to a phone.

```
[source ../talk.mp4]
[output 9:16 size:1080x1920 loud:-14]
[captions pop highlight:#01a1ff]
[frame follow:faces]
GUEST[start:1:26.81, end:1:34.21, follow:centre, zoom:1.2, offset:-0.6/0->0.6/0]: So I turned it on ...
[cut lead:0.4]
HOST[start:1:34.43, end:1:35.69, follow:group]: Memory leaks.
[join dissolve for:0.5]
GUEST[start:1:35.75, end:1:53.39, out:1:44.5, zoom:1]: Memory leaks, corruption, ... bounce <key zoom:1.3> things. And so basically that like by itself <key zoom:1.7 ease:hold> totally improved Postgres. ...
```

That is a pan across the room on the first line, the host heard 0.4 s
before he is seen (a J-cut), the whole group on his line, a dissolve, then a push-in to "things" that
holds and punches in at "totally".

The captions and a name card are written the same way:

```
[source ../talk.mp4]
[output 9:16 size:1080x1920 loud:-14]
[captions card accent:#e4572e font:"Inter Black"]
[name Jo Example | Guest, Example Labs for:3.2 accent:#2a6fdb at:upper]
[frame follow:faces]
GUEST[start:1:26.81, end:1:34.21]: So I turned it on ...
```

Three words at a time in capitals on a white box with an orange block behind it, the word being said in
orange; the guest's name on a blue slanted bar at the top for the first 3.2 s. Change the colours, the
font or the words and make it again: nothing is burned in until `render`. The engine's own colours are
plain (white, black and a yellow accent); a show's colours come from its script.

The example shows both marks; in a real short show one at a time. On a captioned short the words are what people follow; a name card over
them covers the picture and makes both hard to read. Leave `[name …]` out of a short with captions, and
use a name card where the captions are off (`[captions off]`) or before they start.

### Watch it while you edit: `media shorts edit`

`media shorts edit SHORT.conv` serves a page for one short's script (port 8794), before anything is made from
it. It listens on this machine only unless `--host` says otherwise:

```sh
media shorts edit out/short-01-postgres.conv                        # opens the page
media shorts edit out/short-01-postgres.conv --no-open              # prints its address and opens nothing
media shorts edit out/short-01-postgres.conv --port 9001
media shorts edit out/short-01-postgres.conv --host 0.0.0.0         # a phone on this network too; the address is printed
media shorts edit out/short-01-postgres.conv --host 100.64.0.1      # this machine's Tailscale address
media shorts edit out/short-01-postgres.conv --port 8801 --no-open  # leave it here and publish it with tailscale serve
```

At first the page is the picture, filling the window, with Play under it and the strip of pieces along the
bottom; the top line says how long the cut is and holds Undo, Look, Script, Render preview, the list of everything the page can do (`⌘K`) and the keys (`?`). A
piece's own controls appear when it is chosen (Esc lets go of it): a panel beside the picture with its words, and
a bar under the picture with the piece from its start to its end. The rest of a note's form appears once a note
is started. The arrows go from piece to piece, Home and End to the first and the last.

Everything ordinary is changed on the page, where it is seen: nothing there is typed as script. *Script* lists
the lines to read and to go to; it is not where they are changed.

- **The pieces.** Each placed line is a piece: who says it, its words, the recording it is cut from, where it
  starts and ends, and the `[cut]` or `[join]` written before it. They are shown in order as a strip, each as
  wide as it is long. The script line by line is behind *Script*, at the top: a click on a line chooses its piece.
- **Play.** The cut plays in the browser straight from the recordings, each piece from where it starts to where
  it ends and then the next, with nothing made first (Space). The pause between two lines that follow each other
  in one recording is played, as the render plays it. The captions are drawn in the window roughly: the words the
  render would show then, where it would put them, in the style's colours. The contrast, saturation and
  brightness of the short's grade tint the picture. Captions as they are really drawn, a log profile, warmth,
  joins, J-cuts and fillers taken out are the render's, and are shown by *Render preview*. The sound is the
  recording's own, so a line of a take is heard through its camera, not its microphone.
- **A recording that is not there.** A piece whose recording cannot be found, or that the browser cannot play, is
  still shown, with why, and the player holds for its length. A short cut from a take (`[source take:NAME]`) is
  played from each line's camera when the engine's database knows the take; when it does not, the pieces are
  listed and none is played.
- **The window.** The part of the picture the short shows is drawn over the recording: where the render puts it,
  read from the render's own function, not worked out again on the page. On the piece chosen it is moved by hand:
  dragged to move it (`offset:`), a corner dragged or the wheel to zoom (`zoom:`; a pinch on a trackpad is a
  wheel to the browser, two fingers on a touch screen are not read), or with the arrow
  keys and `+` `-` once it has the focus. A small readout beside it shows the numbers while it moves
  (`zoom 1.3x, offset -0.6, 0`). Let go, it is written on the line as `follow:centre, zoom:Z, offset:X/Y`, to three
  decimal places, which on a recording 1920 wide is within half a pixel of where it was left. A double click
  gives the line back to the render.
  - **Who it follows.** The tag in the window's corner opens the choices: let the render choose (`follow:faces`),
    everyone in the shot (`group`), a window set by hand (`centre`), the whole picture (`fit`), or a character of
    the script (`follow:NAME`). Anything but the window set by hand takes the line's `zoom:` and `offset:` off,
    since numbers written for the middle mean something else on a face.
  - **A line the render frames itself** (the faces, a group, a person) has no window until the short is made:
    it is drawn as a dashed outline in the middle that says so. Dragging it sets the window by hand. "Work out the
    framing" does what `media shorts frame` does, beside the page: it looks through the recordings and writes each
    shot's window into the script as plain numbers (splitting a line where the recording cuts), as one change that
    Undo takes back. The windows are then real, and moved like any other.
  - **A move.** `zoom:1->1.3` and `offset:-0.2/0->0.2/0` move the window from the line's start to its end, and the
    window is drawn moving as the piece plays. "Where it starts" and "Where it ends" say which end a drag sets;
    "Take the move away" keeps the start. How the move goes (`ease:`: gentle at both ends, at one speed, slow to
    start, slow to stop) is chosen beside it. For a piece shown whole, where the whole picture sits (`fit:`) is
    chosen in the same place.
  - **A change of framing at a word.** A `<key zoom:1.3>` among a line's words changes the framing as that word is
    said: a push-in on the point, a cut to someone. Each is a small mark on the bar under the picture, at its
    word, and among the words in the panel. *Add* (the button at the end of the bar, or `K`) puts one before the
    word said where the player is, a quarter closer than the picture is there. A mark pressed is chosen: the
    player stands where it falls and the window drawn is that key's, so dragging the window or a corner of it sets
    where the picture is from that word on (`zoom:` and `offset:` on the key, not on the line). The mark is
    dragged along the bar to another word; it snaps to words, since a key falls when its word is said. The
    window's tag then opens the key's own choices: its zoom, whether the picture glides to it or jumps
    (`ease:hold`), who it cuts to (`follow:`), and taking it away. A line that follows a face is framed by the
    render, so a key on it has a zoom and no window to drag. A line given a key says its own framing at its start,
    so the glide to the key starts at the line and the line before it is left as it was. A `<frame ...>` at a word
    with a move or a size of its own is shown, moved and taken away, and changed in the file.
  - **Keys at times.** A line whose framing is keys at times of their own (`zoom:1@0 1.3@2.5`,
    `offset:0/0@0 0.2/0@3`) is shown as it plays and not changed by a drag: change those in the file, or reset
    the line first.
  - **The lines after it.** A key holds until the next, so a zoom written on one line would be the next line's
    too. The page keeps every other piece framed as it was: the first line that would begin another way is given
    what it had, in its own keys and to the number (so a drag on one line may write `follow:faces, zoom:1,
    offset:0/0` on the next). The same is done when a piece is dropped, brought back or moved.
  - **A line that moves from the one before it.** A line with a key at a time of its own and none at its start
    (`zoom:2@2`) eases from what the line before it left, and so does each line under a `[frame]` that moves over
    several (`[frame zoom:1->1.4]`). Nothing the page may write keeps such a line as it was, so a change that
    would start its framing from somewhere else (to the line before it, or dropping, bringing back or moving a
    piece) is refused, and the page names the line: make that change in the file, or give the line a framing of
    its own first. Where a move ends can be set on a line that begins inside such a `[frame]`: its start is
    written as where the render had the window then. How long an ease that runs over several lines takes is not
    held: a piece dropped or moved before it changes that whatever is written.
- **The words.** The panel lists the line's words as the captions show them. A word pressed opens with what it
  shows: type the spelling the caption should have, and it is written `{shown|said}`. What is *said* is never
  changed here, because the words said are what time the captions against the recording: a word shown another way
  is still shown when it is said. *No caption* keeps a word said and shows nothing for it (`{|um}`); *With the
  next word* shows several words as one (`{19x|nineteen times}`); *As it is said* puts it back. The player goes
  to the word, and the caption drawn on the picture changes with it. A line with a span of its own
  (`{whisper: ...}`) is listed and left to the file.
- **Who says it, its captions, its colour, a name card.** The speaker's name at the top of the panel is a choice
  among the script's speakers. Under the words: the piece's own caption style (`caption:`, or as the short's),
  its own colour (`grade:off`, `grade:log`), and a name card shown as it starts (`[name TITLE | SUBTITLE for:S
  at:PLACE]` before its line: written, changed and taken away there; a card's other options are kept).
- **Split, copy, add.** *Split* (the scissors, or `S`) cuts the piece in two where the player is: two lines, the
  words said before that moment on the first and the rest on the second, each with its keys, the second framed as
  the first leaves it. *Copy* writes the piece again after itself. The `+` at the end of the strip adds a piece
  from a recording the script names: the recording plays in a card, the stretch is marked by dragging its two
  ends (or `I` and `O` where the player is), and its words are those kept beside the recording for that stretch
  (`NAME.words.json`), or typed when none are kept; with neither it has no caption. It is written after the piece
  chosen, or last. A short cut from a take gets its lines added in the file.
- **How two pieces join.** The mark between two pieces in the strip is pressed for how the second follows the
  first: as recorded (nothing written), a cut, or one of the format's joins with the way it goes; how long it
  takes; the sound let in early or left on late (`lead:`, `trail:`); and the first frame held until the picture
  settles. It is the `[cut]` or `[join ...]` before the line, written, changed or taken away.
- **The look.** *Look*, at the top, holds what is said once for the whole short: the captions (`[captions]`: the
  style, the colour of the words, the accent and the box, how far down they sit, their size, capitals, the shade
  under them, the font), what is made (`[output]`: the shape, the loudness) and the colour (`[grade]`: a log
  profile, contrast, saturation, brightness, warmth). The captions can also be dragged up or down on the picture
  itself. Each is the script's own mark, written again with what it already said kept; an option put back to the
  render's own is taken off the mark. A LUT, and a grade for one camera, stay as written.
- **Trim.** A piece's left or right edge is dragged in the strip; the readout shows where it would start and end
  and how long it would be, and the picture shows the frame under the edge. Inside the line's `start:` and `end:`
  the trim is written as `in:` and `out:`; past them, `start:` or `end:` moves, and the line's words are then timed
  over the longer stretch. Under "Fine tune" the same is typed (seconds or `m:ss.xx`), nudged by 0.1 s, or set to
  where the player is; so are the window's numbers, and the piece's place.
- **Drop, and bring back.** The small cross on a piece, or Delete with it chosen, drops it: its line becomes a
  comment, `# dropped: LINE`. A message says so, with Undo. Dropped pieces wait in a row above the strip, and one
  click brings one back as it was; so does deleting `# dropped: ` by hand. The cross beside a dropped piece takes
  its comment out of the script for good (Undo brings it back).
- **Move.** A piece is dragged along the strip to its new place (or Alt with an arrow key). It changes places
  with each piece on the way: the lines are written in each other's place, and every mark stays where it is, so a
  join, a name card or a `[frame]` written between them is still between them. A `[source]` between them is kept
  true by writing `source:FILE` on each line. A `[camera]`, `[sound]`, `[grade]` or `[look]` between them is
  refused, and the page says which line it is on, since a line moved past one is seen, heard or coloured another
  way: move that one in the file.
- **What is written.** Only the lines changed: every other line, comment, mark and key is as it was. What a
  change leaves is read by the format's reader before the file is replaced (through a file beside it, renamed
  over it); one the reader refuses is not written, and the page says why. "saved" shows on the piece for a moment
  after a change. Undo (Cmd or Ctrl with Z) takes back the changes made on the page, newest first, while the file
  is as the page left it. A script changed in an editor is read again within a moment, and a change asked of a
  script that has changed since is refused.
- **Say why.** The piece chosen has a thumb up, a thumb down and a comment. Once one is started the page asks the
  rest: where the note is kept, which choice of the edit it is about (the frame when the window was just changed,
  the span after a trim, the order after a move; or the opening, ending, camera, sound, caption, length, ...), and
  of which stretch (the whole piece, or one marked with `i` and `o`). It is kept in one of two places:
  - **This cut only**: a note in `SHORT.conv.media-notes.json`, beside the script. It goes no further.
  - **This footage, always**: a note in the recording's own notes, over the stretch of it the piece uses,
    where the next cut from that footage reads it (a thumb is a `moment`, weighed up or down: "What a cut is made
    from, and what its footage's notes say to the next one", below). With
    "turn the whole recording down" the recording gets the note `media view` writes for a file turned down.
  Each piece shows the notes standing on it, the cut's own and those people put on the stretch of the recording
  it uses, and each can be taken back. [Media notes](./MEDIA-NOTES.md) says how they are written.
- **Made for real.** "Render preview" makes the short as `media shorts render --preview` does, into the engine's
  work folder, and shows its small copy in a card when it is made (and again from the button beside Render
  preview); a short beside the script is left alone. The card gives the command that makes the short itself.

**What the page changes, and what is still changed in the file.**

| What a short's script says | On the page |
|---|---|
| A line's `start:`, `end:`, `in:`, `out:` | Drag an edge in the strip; Fine tune |
| The order of the lines | Drag a piece; Alt with an arrow |
| A line dropped, brought back, taken out | The cross, Delete; the row of dropped pieces |
| A line split, copied, added from a recording | Scissors or `S`; Copy; `+` at the end of the strip |
| Who says a line | The name at the top of the panel |
| How a word is shown (`{shown\|said}`, `{\|um}`) | Press the word |
| What is said | Not changed: it is what was recorded, and it times the captions |
| `follow:`, `zoom:`, `offset:`, a move (`1->1.3`), its `ease:`, `fit:` | The window and its tag |
| `<key ...>` at a word: added, moved, framed, eased, cut to someone, taken away | The marks on the bar; the window; its tag |
| `[cut]`, `[join KIND:WAY for: lead: trail: settle]` | The mark between two pieces |
| A line's `caption:` and `grade:` | Under its words |
| `[name TITLE \| SUBTITLE for: at:]` | Name card, under its words |
| `[captions STYLE colour: accent: box: at: size: shade: font: upper]` | Look; dragged on the picture |
| `[output ASPECT loud:]` | Look |
| `[grade log contrast: saturation: brightness: warmth:]` | Look |

Still changed in the file, each for a reason:

- **Keys at times** (`zoom:1@0 1.3@2.5`) and a **`[frame]` between lines**, with `hold:` and `x:`/`y:` written
  apart. A key at a time holds over the lines after it and is reached from the one before, however far back, so
  one drag would move the picture on lines that are not on screen. The page shows them as they play, refuses a
  change that would shift one, and offers the same moves in forms it can keep whole: a move on a line, and keys
  at words.
- **A `<frame ...>` at a word with a move, a size or a hold of its own**, and a **span** (`{whisper: ...}`). They
  are shown, and a frame is moved or taken away; what is inside them is more than the page's controls say.
- **Marks among a line's words other than keys**: `<break>`, `<sfx>`, `<name>`, `<overlay>`. They stay where
  they are when the words around them are changed.
- **Anything that names a file**: `[look FILE]`, `[overlay FILE]`, a grade's `lut:`, a `[source]`. The page is given the recordings the script already names and nothing else on the disk; it has no
  way to choose a file, by design. (A caption font is typed by its name.)
- **A take's cameras and microphones**: `[camera]`, `[sound]`, a line's `camera:` and `sound:`, a grade for one
  camera, and a line added to a short cut from a take. The page plays each line from one recording; which camera
  and which microphone a line is seen and heard through is the take's, on the take's own clock.
- **`[recipe]`, `[names]`, a name card's colours and font, a line's own `settle:`**. They are kept as written
  whenever the page writes the line or the mark beside them. An `[output]` size in pixels is kept too, and written
  again for the new shape when the shape is changed.

A window with `fit:content` is drawn as the whole picture.

The page is for a short's script. A reel (`.reel`) is edited in its file.

Only this machine can reach the page by default, at `127.0.0.1` (or `localhost`). `--host 0.0.0.0` listens on
every address, and the command also prints the address a phone on the same network can open. `--host 100.x.y.z`
listens on that address, such as this machine's Tailscale address. To leave the page on localhost and open it
from a phone or laptop on the tailnet over HTTPS, publish the port it is already serving:

```sh
media shorts edit SHORT.conv --port 8801 --no-open
tailscale serve --bg --https=8801 http://127.0.0.1:8801
```

The page is then `https://<this-machine>.<tailnet>.ts.net:8801`, the address Tailscale prints. A request is
answered when it names this server by localhost, by an address, or by that Tailscale name. When it says which
page it came from (`Origin`), that page has to be this one: the same host and port, over `http`, or over `https`
when the proxy says so (`X-Forwarded-Proto`; `X-Forwarded-Host` when the proxy puts the upstream address in
`Host`). A change is kept only from the page the server gave. That page carries a token (`media-token`, sent
back as `X-Token`), and a comment on a piece is still written to `SHORT.conv.media-notes.json` beside the
script. A page from anywhere else, or a request with no token or the wrong one, is refused. Only the recordings
the script names are sent. That HTTPS address is on the tailnet: anyone who can open it can change the script.

The page is built from `apps/pages` (React, on Constructive's own components, `@constructive-io/ui`) and kept,
built, in the package (`shorts/cutpage/`), so nothing but Python is needed to serve it and nothing is fetched from
anywhere. `pnpm --filter pages build` builds it again. To work on it, start the engine first
(`media shorts edit SHORT.conv --no-open`), then `pnpm --filter pages dev` and open the address Vite prints: the
Vite page takes its token from the engine's page as it is loaded, so one opened before the engine was up is
refused every change (403) until it is loaded again.

### Words written one way and said another

A script may write a word as it is shown and as it is said, `{written|said}` (the format's inline form): a film's
script written to be said keeps the caption's spelling beside it.

```
HOST[start:9:15.66, end:9:24.68]: Our {CVSS|C V S S} score fell {19x|nineteen times}.
HOST[start:1:44.6, end:1:52]: There were 1.5{M|} API keys exposed.
```

The captions show the written words, each timed by the words said for it: "CVSS" while "C V S S" is said, "19x"
for "nineteen times". A word said and not written (`{|um}`) has no caption. What is shown and not said, a whole word
(`{million|}`) or part of one (`1.5{M|}`, said "1.5"), is shown with the word before it, and the render lists it
(`line 12: shown and not said, check it reads right: M`), since the sound will not say it. Keys and marks at a word
count the words said.

### A show's look, in one file

When every short of a show has the same captions, name cards and logo, keep them in a look, a small file
of marks, and use it with one mark:

```
# looks/show.look
[captions card accent:#e4572e box:#f4f1ea font:fonts/Example-Black.ttf]
[names for:3 at:0.07]
[overlay logo.png at:top-right size:0.12 opacity:0.9]
```

```
[source ../talk.mp4]
[output 9:16 size:1080x1920 loud:-14]
[look ../looks/show.look]
[name Jo Example | Guest, Example Labs]
[frame follow:faces]
GUEST[start:1:26.81, end:1:34.21]: So I turned it on ...
```

A look holds `[captions …]`, `[names …]` (how every name card after it looks: a name card's options,
without the name), `[overlay …]` and `[grade …]`, one to a line, with `#` comments. Its marks are read as if they
were written where the `[look]` is, so what is written after it wins: `[captions chip]` changes the
style and keeps the look's colours; `[name … at:upper]` moves one card; `[overlay off]` takes the logo
off. A second show is a second look file, and its shorts differ by one line.

A file named in a look (a font, a picture) is found from the look's folder; one named in a script, from
the script's. When something in a look is wrong, the render says which file and which line.

### Colour

`media shorts` looks at each camera of the shorts it makes for footage shot flat, and writes `[grade log]` into
their scripts when it is (or `[grade log camera:WIDE]` for each flat camera of a take whose others are not), with a
note saying why: `# grade: WIDE is flat, as a log profile records (black 16%, white 70%, strong colour 14%, 3
frames)`. Nothing a recording says of itself tells log from any other footage, so up to three frames of each are
looked at, small: a camera is flat when the darkest 2% of its picture is no darker than 10% grey (ordinary footage
has something black in it), its brightest 2% no brighter than 80%, and its strongest colours weak (the spread
between a pixel's channels, at its 90th percentile, under 0.2). Measured on real footage, two cameras in a log
profile had 16% black and colour 0.11-0.15; a handheld camera and an edited talk had 0-4% and 0.30-0.47.
`--no-grade` writes no grade. `--look FILE` writes `[look FILE]` (named from the short's folder) into every
script, after the grade, so the look's own grade and captions win; the plain `[captions pop]` is then left out.

Cameras set to a log profile record a flat, grey picture, kept for grading later. `[grade log]` grades it
for a phone: black and white taken in to where a log profile puts them, an S-curve, and the colour
brought back. It is the engine's own curve, the same for every camera and no maker's LUT. For a show's own
look, `[grade lut:looks/show.cube]` runs the picture through a `.cube` LUT. Then `contrast:` and
`saturation:` (0 to 3, 1 leaves them), `brightness:` and `warmth:` (-1 to 1, 0 leaves them; warmth from blue
to orange) adjust it by hand.

```
[look ../looks/show.look]                # [grade log saturation:1.1] can live in the look
[grade off camera:SCREEN]                # a screen capture needs no grade
HOST[start:12:04.5, end:12:09, grade:off]: This line as it was shot.
```

A later `[grade]` changes what it names and keeps the rest; `[grade off]` ends it. With `camera:LABEL` in
a short from a take, it is that camera's grade, over the rest for its lines. A line's `grade:` is its own.
The grade is made on each line's picture at the output's size, so it costs little. The render says which
lines were graded, and how.

### Sound made again

Voices are often cleaned or converted apart from the picture, or mixed again at the sound desk, and kept as a
file of their own: a WAV as long as the recording, on its timeline. `[sound FILE]` hears the lines after it
through that file, and `under:` plays the recording's own sound that many dB below it, so the room is still there
under cleaned voices:

```
[source ../talk.mp4]
[sound ../cleaned/mix.wav under:-14]     # the cleaned voices, the room 14 dB under them
GUEST[start:4:24.29, end:4:53.63]: We tested it on the biggest machine we could rent. ...
[sound best]                             # the recording's own sound again
HOST[start:4:54, end:4:58]: Wow.
```

The file is found from the script's folder, and its start is the recording's start: a line at 4:24.29 is heard
from 4:24.29 in it. A file that started later, as a sound desk's recording often does, says where with `at:`
(seconds or m:ss, a minus for one started before the recording): with `[sound desk.wav at:1:02.5]` a line at
4:24.29 is heard from 3:21.79 in it. A line the file does not reach is said in the notes and heard silent.
`under:` is from -60 to 0, and left out the recording's own sound is not heard at all. A new
`[source]` is heard as itself again. The render says what each line was heard through. Each is cut, faded at
the joins and made as loud as `[output loud:]` together, as any short's sound is.

In a take, the microphones are its own recordings: `[sound LAV2]` (below). A file of sound is laid on the take's
timeline (`at:` in take time), and what plays under it is each line's own microphone, as `[sound best]` would
choose it:

```
[source take:panel-01]
[sound ../cleaned/desk.wav at:-62.5 under:-14]     # the desk's mix, started before the primary; the lavs under it
```

There a file named with `under:` or `at:` ends with a sound file's ending (`.wav`, `.mp3`, `.flac`, `.m4a`, …) or is
a path, so it is not taken for a recording's label; one named with neither is a file when it is named so and is
beside the script, and otherwise a recording of the take.

### The ums taken out

`--fillers LEVEL` takes the ums, uhs and stutters out of each line as the short is made, as `media fillers --level`
would (`gentle`: sure fillers only; `standard`: also stutters, and pauses over 1.5 s brought down to 0.8 s;
`tight`: also phrases said twice, and pauses over 0.8 s brought down to 0.5 s). The script is not changed:

```
media shorts render short-01.conv short-01.mp4 --fillers standard
media shorts render short-01.conv short-01.mp4 --fillers standard --remove "you know"   # and these words
```

Each run of lines that follow each other in one recording, heard through one microphone, is listened to once
(with a little room either side) as `media fillers` listens: two passes of Whisper, one shown a sentence full of
fillers so it writes them down, and the acoustic model to time them. What comes out has its ends found in the
sound, and is listened back to: a cut that would take a word is put back. Each line is then cut into the pieces
left, each joined to the last by a cut crossfaded as `media fillers` crossfades it. A piece shorter than a second
between two cuts is not left as a flash: the cuts either side are joined, or the shorter is put back. The keys,
marks, name cards and overlays at a word stay with that word, and the captions are timed as before, piece by
piece, so they keep with the speech. A word of the script heard inside what was taken out (an "um," that a
word-for-word transcript wrote down) is not captioned. In a 9:16 short, a jump where something was taken out is
hidden as a change of framing: the piece after it is shown 1.15 times closer, and back at a later jump, each
framing held at least 3 s.

A line heard through a file of sound (`[sound FILE]`) or through a take's microphones mixed is left as it is. The
render says what was taken out (`fillers`: each stretch, its line and what it was) and adds a note. Without
`whisper-cli`, or `torch` with `transformers`, the short is made with the fillers in, and a note says why.

Off by default for `media shorts render`; on, at `standard`, for a run (`fillers` under `[run]`, below).

### Several recordings in one short

A night's recap tells its story from more than one recording: the opening, a talk, an interview after. Write
`[source FILE]` again where the lines change recording; it holds for the lines after it:

```
[source ../intro.mp4]
[output 9:16 size:1080x1920 loud:-14]
[look ../looks/show.look]
HOST[start:16.13, end:24.40]: Tonight's question is what changes when agents use our databases.
[cut]
[source ../talk.mp4]
SPEAKER[start:1:30, end:1:41.75, follow:centre, zoom:2, offset:0.2/0.6]: One agent can send thousands of requests a second.
[cut]
[source ../interview.mp4]
GUEST[start:51.35, end:57.10, follow:faces, zoom:1]: We just happen to have to build a database to do what we do.
```

One line from another recording needs no mark of its own: `source:FILE` on the line cuts that line from it, and the
lines after it come from the `[source]` before it again. It is found from the script's folder too, timed by its own
words file and heard as itself (a `[sound FILE]` before it is the other recording's):

```
[source ../talk.mp4]
SPEAKER[start:1:30, end:1:41.75]: One agent can send thousands of requests a second.
GUEST[start:51.35, end:57.10, source:../interview.mp4]: We just happen to have to build a database to do what we do.
SPEAKER[start:1:44, end:1:50]: So the database has to say no.
```

A line's own source is a file, never a take, and a short cut from a take takes no such line. A comma parts a line's
keys, so a file with one in its name is named with a `[source]` mark instead.

It is one short, made in one pass: the captions run across all of it in one style, and the sound is made loud
once, after each recording's sound is turned up or down (at most 12 dB) toward the middle of their loudness,
measured over the lines heard from each, each line counting by how long it is, so a talk recorded quietly is not
quieter than the interview after it;
the render says by how much. Each line's words are timed by its own recording's words file
(`intro.words.json` beside `intro.mp4`), the pause between two lines is played only when they are from the
same recording, and each recording is framed on its own picture, at its own size. A short is cut from one take
or from recordings, not both; `--video` stands in for the `[source]` of a short cut from one recording only (a `[source]` is found from the
script's folder, `--video` from where the command runs), and
`--words` gives one recording's words, so with several keep each beside its recording.

A framing key holds across lines, and so across recordings: a `zoom:2` written for the talk is still in force on
the interview's first line unless that line says otherwise. Write each recording's first line's framing
(`follow:faces, zoom:1`).

### A logo or a mark over the short

`[overlay logo.png at:top-right size:0.12]` lays a picture over the short from where it is written to
the end; a PNG keeps its clear parts clear. `at:` is a corner or a side (`top-left`, `top`, `top-right`,
`left`, `middle`, `right`, `bottom-left`, `bottom`, `bottom-right`; `top-right` unless said), a little in
from the edge, or `at:0.8/0.1` for where its middle goes, as shares of the width and height. `size:` is
how much of the width it takes (0.15 unless said), `opacity:` 0 to 1, and `for:2` shows it for two
seconds. Inside a line, `<overlay stamp.png at:middle for:1>` shows one from that word, and `[overlay
off]` (or `<overlay off>`) takes off every overlay showing there. Overlays are drawn by Pillow like the
captions, over them and under the name cards.

| To | Write |
| --- | --- |
| cut a line shorter | `in:` / `out:` on it (inside its `start:` and `end:`) |
| change the order | move the lines |
| zoom in on a line | `zoom:1.3`; a push-in over it, `zoom:1->1.3` |
| pan | `offset:-0.5/0->0.5/0` (with `follow:centre` it crosses the room) |
| move at a word | `<key zoom:1.25>` before the word; `ease:hold` (or `<frame zoom:1.6>`) is a punch-in |
| move at a time | `zoom:1@0 1.3@2.5 1.1@4`, seconds into the line |
| follow someone else | `follow:GUEST`, `follow:faces`, `group`, `centre`, `wide`, `fit`; `<key follow:HOST>` at a word cuts to them |
| say which face is theirs | `GUEST: { persona: guest, face: middle }` in `@characters`: a seat, a moment (`52`, `4:22 left`), or a still (`faces/guest.jpg`) |
| frame a shot yourself | `follow:centre, zoom:2, offset:0.2/0.6`: x and y say where in the room the frame sits, from -1 to 1 |
| place the whole picture | `fit:top` or `fit:bottom` on a line (`[frame fit:top]` for the lines after it): a slide shown whole sits high or low, leaving one big band for the captions; `fit:middle` is the default |
| make a slide's words bigger | `fit:content`: what is on the slide, cut out from its background and made as big as fits, none of it cut off; `fit:content-top` (or `content-bottom`) sets them high (or low), one band left for the captions |
| have each shot of hand-picked lines framed in numbers | `media shorts frame short.conv`: split at the recording's cuts (a take's: each line's camera's), `zoom:` and `offset:` written, slivers at cuts moved onto them |
| join two lines | `[join dissolve for:0.4]`, `dip:white`, `whip:left`, `slide:up`, `wipe:right`, `zoom`, `circle:open`, `radial`, `blur`, `pixelize` |
| hear the next line first, or this one over the next | `[cut lead:0.4]` (a J-cut), `[cut trail:0.4]` (an L-cut); on any join |
| open on a slide, not on its fade-in | `[cut settle]` (any join): the next line holds its first settled frame until its picture stops changing; `settle:0.6` for a set time; `settle:auto`, `no` or seconds on a line, which wins (the first line has no join before it) |
| captions | `[captions pop]`, `lines`, `card`, `chip`, `off`; `font:`, `size:`, `colour:`, `accent:` (or `highlight:`) |
| one line's captions otherwise | `caption:chip` on the line (`pop`, `lines`, `card`, `chip`), or `caption:off` for none there, as over a slide full of words; the script's colours, font and place are kept, and the render lists each such line |
| words on a box | `[captions card accent:#e4572e]`: capitals on a white box (`box:#f4f1ea` for another), a block of the accent set off behind it, the word being said in the accent |
| the said word on a chip | `[captions chip accent:#2a6fdb]`: white words with a soft shadow, the word being said on a rounded chip; the bottom of the picture is shaded behind them (`shade:no` for none, `shade:0.4` for less) |
| capitals, or not | `upper`, `upper:no` (a card is in capitals unless `upper:no`) |
| move the captions up or down | `at:0.6`, a share of the height from the top (`card` and `chip` sit at `0.7`), or `at:upper`, `middle`, `lower` |
| say who is talking | `[name Jo Example \| Host, Example Studio for:3]`: a name card from here for 3 s; `at:` (`upper` unless said), `accent:` (the captions' unless said), `colour:`, `box:` (the bar set off behind it, white unless said), `font:`, `upper:no`. Inside a line, `<name …>` shows it from that word |
| time the captions by the words | a words file beside the recording (`talk.words.json` for `talk.mp4`), or `--transcribe` once to make it |
| a caption spelt otherwise than it is said | `{CVSS\|C V S S}`, `{19x\|nineteen times}`; `1.5{M\|}` shows what the speaker swallowed, and the render lists it |
| a show's look, kept in one file | `[look ../looks/show.look]`; marks after it win |
| how every name card after it looks | `[names for:3 at:0.07 accent:#e4572e]`: a name card's options, without the name |
| a logo in a corner | `[overlay logo.png at:top-right size:0.12]`; `for:`, `opacity:`, `at:0.8/0.1`; `[overlay off]` takes it off |
| footage shot flat (a log profile) | `[grade log]`: the engine's own curve, contrast and colour brought back |
| a LUT | `[grade lut:looks/show.cube]`, a `.cube` file, found from the folder of the file it is written in |
| colour by hand | `[grade contrast:1.1 saturation:1.2 brightness:0.03 warmth:0.2]`; 1 (or 0) leaves each as it is |
| one camera of a take, or one line | `[grade log camera:WIDE]`, `[grade off camera:SCREEN]`; `grade:off`, `grade:log` or `grade:warm.cube` on a line |
| hear cleaned voices or a stem instead | `[sound ../cleaned/mix.wav under:-14]`: the file on the recording's timeline, its own sound 14 dB under; `[sound best]` its own again |
| a file of sound that starts later than the recording | `[sound desk.wav at:1:02.5]` (`at:-3` for one started sooner); in a take, take time |
| cut from several recordings | `[source ../talk.mp4]` again where the lines change recording; captions and loudness run across the whole short |
| one line from another recording | `source:../interview.mp4` on the line; the lines after it from the `[source]` before it |
| the size and loudness | `[output 1:1 loud:-16]` |

How it is made, in one pass of ffmpeg:

- **The cut list** is the lines in the order written. Two lines that follow each other in the recording,
  with nothing written between them, play through the pause between them (up to 5 s), so a short plays
  as it was said; write `[cut]` between them to cut the pause out.
- **Words** are timed by when each was said when the recording's words are known: a words file
  beside it (`talk.words.json` for `talk.mp4`, as `media captions talk.mp4 out.mp4 --save-words
  talk.words.json` keeps them), one named with `--words FILE`, or, with `--transcribe`, the recording
  heard once and its words kept there. The words heard are matched to the script's, so a word mended
  in the script is still timed; one that doesn't match is placed between its neighbours. Without them,
  a line's time is spread over its letters, which drifts on a long line, and a line whose text is cut
  short in the script times its words wrongly: keep the whole line's words. The render says which.
- **Off the record.** A line that says "off the record", "we don't talk about this publicly" and the
  like (the list above) is warned of when the short is made; it is made all the same.
- **Money.** A line that talks of a company's money is warned of too, for a short cut from a pitch or an
  investor update that may be shared wider than its film: a raise ("fundraising", "raised $2M", "raising a
  seed round"; not "raise your hand"), a round ("seed round", "funding round", "Series A", "pre-seed"), burn
  ("burn rate", "our burn"), runway, a valuation ("valued at", "post-money", "cap table"), investors, and a sum
  ("$40,000", "$2M", "two million dollars"). The list is `constructive_media/money.py`. What is on screen is
  read too: one frame from the middle of each line goes to the [reading slot](./ADAPTERS.md#reading) (the
  built-in reader, on this machine), and a slide that shows "$40 billion" is warned of though nobody says it.
  What was read is kept, so a short made again reads nothing again; `--no-screen` reads nothing. Nothing is
  fetched for it: until the built-in reader's models are here (`media read` any picture once fetches them), the
  short says in a line that its slides were not read. One frame a
  line can miss a slide shown for a moment, and small print can be misread: look at the slides of a short cut
  from a deck before it is shared. A short whose slides cannot be read (no reader installed) says so in a line.
- **A zoom carried into a new framing.** A key holds across lines, so a `zoom:2` written on one line holds
  into the lines after it. That is often meant (one push-in over two lines), and sometimes a surprise: the
  next line is a close-up, and the zoom cuts off a forehead. The render warns when a zoom of 1.3 or more, or
  an offset of 0.3 or more from the middle, written on an earlier line (or a `[frame]` mark before it) is
  carried into a line that follows someone or something else than when it was written (`faces` after
  `centre`, another person) or that is another moment of the recording, cut to. It names the line the key
  came from; write `zoom:1` and `offset:0/0`, or the line's own framing, on it. A line shown whole (`fit`,
  `wide`) is not warned of, since a zoom does nothing there, and each key is warned of once.
- **The grade.** The render's line for each short says the grade it was made with (`grade log`, `grade lut
  show.cube, saturation 1.1`, `grade log on 2 of 5 lines`) or `no grade`, so a short of log footage made
  without its `[grade]` or its look is seen at once.
- **Captions** are drawn as pictures by Pillow and laid over in the same pass, with the shade under
  them, and the overlays and the name cards over them. A line with `caption:` of its own is drawn in that
  style (and shaded only through the lines whose style shades, `chip` unless `shade:` says), and `caption:off`
  leaves it bare; `--no-captions` leaves every line bare. `card` and `chip` show up to three words (18 letters) at a time
  and change picture as each word is said; `pop` and `lines` show pieces of three and eight words.
- **Framing** is one timeline of keys across the short: a value holds until the next key and is
  reached with its ease (`in-out` unless said). A key at a word falls when the word is said (above). The window is moved over the picture every frame (a `perspective` warp), so moves
  are smooth. `x` and `y` move the window by half its size per unit from whoever it follows, or across
  the room it has when it follows `centre`.
- **Following someone by name** with `face:` on the character is by likeness to that face ([above](#following-one-person-by-their-face)); in a take, without it, by likeness to the face their voice comes from (the same). Otherwise, it needs the engine to tell whose face is whose: each voice matched to
  the face whose mouth moves while it speaks, across all the lines of the short, so a listener can be
  followed too. That is `media reframe`'s matching; without it, a name is followed by the faces, and
  the render says so. Either way the frame is held for each shot ([Shot by shot](#shot-by-shot)), so it
  does not jump while they sway.
  A short framed by following whoever is talking is written that way: each line `follow:` its own
  speaker.
- **Settling.** A film made of slides fades into each slide as a line starts, so a short that opens or cuts
  on that line shows the slide before it dissolving away. `[cut settle]` (or `settle` on any join, or
  `settle:auto` on a line) holds the line's first settled frame from its start until then: its first second is
  looked at small and grey thirty times a second, and the frame after the last change bigger than the
  picture's steady change (three times it, and at least a little) is the settled one. It is held, and the
  picture runs on from there; the line's sound and its captions play as they are, since they are laid on
  apart. `settle:0.6` holds for a set time instead; a hold is never more than half the line. The render says
  how long each line was held: on a narrated film's slides, a third of a second to half a second.
- **Joins** are xfade's transitions; a transition overlaps the two pictures by its length. **The
  sound** is laid out apart from the picture: each line's sound runs to the middle of its join, moved
  by `lead:` or `trail:`, with a crossfade.

`[recipe …]` is read but not yet used: the fast way's picks are counted, not weighed by a recipe.

## A short from a shoot with several cameras and microphones

A panel is seldom one file. A wide camera and a close one, a microphone on each guest and a feed from the
sound desk each make their own, started at different moments. The engine holds them as one **take**, each
placed on one timeline, and a short can be cut from the whole of it: each line seen through the camera that
shows it best and heard through the speaker's own microphone.

First the take, once:

```sh
media ingest shoot/                               # every file
media transcribe                                  # what each says, word by word
media group --prefix panel                        # files rolling at the same moment become a take: panel-01
media sync panel-01                               # each placed on the take's timeline, checked by what is said
media takes panel-01                              # its recordings, their labels and offsets
media wear panel-01 LAV1 "Jo Example" --new       # who wore which microphone
media wear panel-01 LAV2 "Sam Example" --new
```

Then let `media shorts` pick and cut them:

```sh
media shorts take:panel-01 out/ --count 3                 # 9:16, each line through its best camera and microphone
media shorts take:panel-01 out/ --shortest-shot 3         # hold each camera at least 3 s
media shorts take:panel-01 out/ --widen 12                # a long answer cut to the wide after 12 s (9; 0 never)
media shorts take:panel-01 out/ --script out/script.conv  # pick again from a script you have corrected
```

- **What was said, once.** Every recording with sound has its own transcript, and each hears everyone, so
  the same sentence is written down three times. Each line is kept from the microphone that heard it
  loudest against its own loud level; a stretch no microphone won clearly is filled from the other
  transcripts, microphones first, then cameras. Who said it is whom `media microphones` (or a person)
  named for it, else the wearer of the microphone that won it, else the voice `media diarize` heard.
  Only lines some camera saw are kept. That is `out/script.conv`, `[source take:panel-01]`, each line
  with the microphone it was written from; correct it and pick again with `--script`.
- **The picks** are made from it as from one recording: whole sentences, never anything said off the
  record (see [The fast way](#the-fast-way)).
- **The camera for each line.** Each camera rolling through a picked line is looked at every half second
  and graded by the same grader that frames one recording: how well a frame of the short's shape holds
  the faces in it. Someone talking at length (their run of lines lasts 3 s or more, nobody else speaking
  within a second) goes to the camera that frames a face tightest and best; quick back and forth, or
  two talking at once, to the one that sees the most people. A camera is held at least
  `--shortest-shot` seconds (2), and is not cut to for less.
- **A long answer, cut to the wide.** An editor does not hold a close-up through a minute of one person: after
  `--widen` seconds (9) of someone talking alone on the tight camera, at the end of the next sentence, the short
  cuts to the wide, the camera that sees more of the people (or the same people, their faces clearly smaller:
  counted again at the recording's own size, since faces across a stage in 4K are too small to find in the copy a
  camera is graded on). It is held at least 3 s, and goes back to the tight camera at the end of the sentence after
  that. A line is split where its camera changes, between the words either side, each part a line of its own with
  its own times and `camera:`, under a note saying why; never a shot under `--shortest-shot`. `--widen 0` holds the
  tight camera throughout.
- **The script says why.** Each short's `.conv` has every line's `camera:` and `sound:`, under a note:

  ```
  @characters
  JO_EXAMPLE: { persona: jo-example, mic: LAV1 }
  SAM_EXAMPLE: { persona: sam-example, mic: LAV2 }
  ---
  [source take:panel-01]
  [output 9:16 size:1080x1920 loud:-14]
  [captions pop]
  [frame follow:faces]
  # TIGHT: tight on JO_EXAMPLE talking alone: a face 31% of the picture's height; heard through LAV1: JO_EXAMPLE's mic:
  JO_EXAMPLE[start:12:04.50, end:12:11.20, camera:TIGHT, sound:LAV1]: So the first thing we changed ...
  # WIDE: wide: the talk goes back and forth, 3 faces in frame; heard through LAV2: SAM_EXAMPLE's mic:
  SAM_EXAMPLE[start:12:11.40, end:12:12.10, camera:WIDE, sound:LAV2]: On Fridays?
  ```

  Change a `camera:` or a `sound:` and make it again with `media shorts render`. A line's label is one
  word: a label with a space is written with `.` in its place, a pattern that fits it.

Or write the script yourself. Its `[source]` is the take. Its times are in take time: the clock of the take's primary,
which `media takes` shows first (a moment before the primary started is before zero: `start:-62.5`).

```
@characters
HOST:  { persona: jo-example, mic: LAV1 }
GUEST: { persona: sam-example }
---
[source take:panel-01]
[output 9:16]
[captions card]
[frame follow:faces]
[camera WIDE]
HOST[start:12:04.5, end:12:09]: So what changed when you moved?
GUEST[start:12:09.2, end:12:21, camera:TIGHT]: We stopped losing data on Fridays.
[sound mix]
HOST[start:12:21, end:12:24]: Every Friday?
```

```sh
media shorts render panel.conv panel.mp4 --preview
```

What it says, line by line:

```
  line 10 (HOST): seen through WIDE (named), heard through LAV1 (HOST's mic:)
  line 11 (GUEST): seen through TIGHT (named), heard through LAV2 (worn by GUEST)
  line 13 (HOST): seen through WIDE (named), heard through the microphones mixed (led: LAV1 71%, LAV2 29%)
```

- **What a line is seen through.** `[camera LABEL]` for the lines after it, `camera:LABEL` for one line.
  A label is what `media takes` shows, a file's name, or a pattern that fits one recording, as `media
  take` reads one. With none (or `auto`), the primary, or the camera rolling then when the primary is
  sound only. A camera that was not rolling through a line gives way to that one, and the render says so
  in its notes. Framing (`follow:`, `zoom:`, shot by shot) works on whichever camera a line is seen
  through, as on one recording.
- **What a line is heard through.** `[sound best]`, the default: the character's `mic:` in
  `@characters`; else the microphone `media wear` says they wore (their name or persona is the wearer's,
  as `jo-example` is Jo Example's); else the microphone that heard the line loudest against its own loud
  level, as `media microphones` measures it; else the take's board feed, or the one microphone nobody
  wore; else any other microphone recording then, the one that heard the line best (a line too short to
  measure is measured with a little of what is around it); and only then the camera's own sound, which
  hears the room. In a take that has microphones, a line heard through a camera's own sound is a
  `warning:` in the notes (a run scores the cut down for it). A microphone kept only in the cloud is heard
  from the sound copy kept when it was heard (`docs/HEARINGS.md`), at the same offset, when that copy is
  of the file as it was last seen and as long as the recording: nothing is brought down. When a microphone
  that could have been heard is kept only in the cloud with no such copy, or not placed by `media sync`,
  the line is refused instead, unless the take is loaded with `camera_sound="allow"` (a run's
  `camera_sound = "allow"`). A line whose `sound:`
  names a camera is heard through it as asked, with the same warning when a microphone was recording.
  `[sound mix]` mixes the take's microphones to follow whoever speaks,
  as `media render --mix` does. `[sound LAV2]` hears every line after it through one recording, and
  `sound:` does any of these for one line. A microphone that was not recording through a line gives way
  to the next choice, said in the notes. When lines are heard through different microphones, each is
  turned up or down (at most 12 dB) toward the others' level, so a guest on a recorder set low is not
  quieter than the host; then the whole short is made as loud as `[output loud:]`.
- **Words.** Captions are timed by the transcript of the recording each line is heard through, moved
  into take time, so a word shows as it is heard; `--words FILE` gives words in take time instead.
- **What goes wrong.** A line no camera saw whole is refused, with which cameras saw how much of it:
  trim it with `in:` and `out:`. A pause played through after a line its camera stopped in is cut
  instead. A label the take lacks, or two recordings a label could be, is an error naming them.

## Many cuts, unattended

`media shorts run plan.toml` makes cuts until its budget is spent, by the local editor, with no one in the
loop. The plan is a TOML file you write and edit:

```toml
seed = 7
folder = "out"                       # where everything goes (default: beside the plan)

[dry]                                # when the run is running dry, and what it does then (these are the defaults)
recent = 40                          # the last picks looked at
share = 0.8                          # dry when this share of them were repeats or had nothing to cut
widen = 2.0                          # then the editor reads stretches this many times as long
rounds = 1                           # new rounds a run starts at most (0: none)
stop = true                          # stop when that is used up; false: rest two minutes and pick on

[budget]
hours = 12
outputs = 0                          # 0: no limit on the count
disk_gb = 25                         # at most this much written
free_gb = 40                         # start nothing new while the disk has less than this free
floor_wait_min = 30                  # and stop when that lasts this long

[run]
workers = 4                          # cuts made at once (default: a quarter of the cores)
lock = "/tmp/gpu.lock"               # taken with mkdir around each cut's questions; none by default
yield_s = 8                          # after letting go, wait this long so others waiting get in
memory_gb = 8                        # start no cut while less memory than this is free (0: no check)
large_at_once = 1                    # cuts of footage larger than 4K made at a time (0: no limit)
encoder = "auto"                     # the machine's hardware encoder when its ffmpeg has one; libx264 by default
hardware = true                      # read the recordings through the video decoder too
judge = true                         # the editor rates each cut, 1 to 10
local_only = true                    # never read a file kept only in the cloud
fetch_cloud = false                  # true: bring down a take's microphone kept only in the cloud with no whole
                                     # sound copy, give it back after
camera_sound = "refuse"              # "allow": cut a take whose microphone cannot be heard with the cameras' sound
fillers = "standard"                 # the ums taken out of each cut as it is made: off, gentle, standard, tight
remove = []                          # words taken out with them, as `media fillers --remove` takes them: none

[text]                               # the editor: the text slot as set, unless named here
extra = { keep_alive = "30m" }       # sent with every question (here: keep a local model loaded)

[vary]                               # what each cut is drawn from: a list evenly, a table by weight
aspect = { "9:16" = 4, "4:5" = 1 }
seconds = [20, 60]                   # each cut's length is drawn inside this
look = ["looks/show.look", "looks/other.look"]
model = { true = 5, false = 1 }      # the editor on, or picked by counting
widen = [9]                          # a take's cut to the wide

[[source]]
name = "panel"
take = "panel-01"                    # or file = "talk.mp4" with script = "talk.conv" and words = "talk.words.json"
ranges = ["12:00-48:00"]             # only these stretches (take time)
weight = 2
vary = { frame = { "follow:HOST" = 2, "" = 1 } }   # a source's own variations

[[source]]
name = "written"
convs = "drafts/"                    # scripts someone else wrote: each made as it is
skip = ["not-for-posting"]           # scripts whose path holds any of these are left alone

[[reel]]
name = "party"
scout = "party/scout"                # a `media reel scout` folder, or footage = ["party/"]
music = "beds/"                      # a bed, or a folder of them
vary = { seconds = [20, 35] }
```

What it does:

- **Picks, one cut at a time.** Each cut draws its source (by `weight`), its variations and a stretch of
  the source for the editor to read (six times its longest length, two to eight minutes), all from the
  plan's `seed` and the cut's number, and keeps them in `jobs.json`:
  the same plan draws the same, and any cut can be made again from what was kept. The editor (`The editor`
  above) chooses the cut's sentences, the opening pass reorders them, and then the editor rates the cut from 1
  to 10 for a hook, one idea, standing alone and a finished ending. With `lock` set, these questions are asked
  holding that folder (made with `mkdir`, the way a shell loop `until mkdir LOCK; do sleep 20; done` takes
  it), and it is let go of after each cut, never held for the run. With no model set, cuts are counted and
  nothing is locked.
- **Never the same cut twice, and no asking where there is nothing left.** What a round has cut from a source
  is not shown to the editor again, and the stretch to read is drawn where enough of the source is left for
  the cut: a stretch whose three longest runs of what is left add up to less than four fifths of the cut's
  shortest length (what is said off the record not counted), or with no sentence left to open on, is never
  drawn, and what was read before of which nothing came, for a cut no longer, counts a tenth. A draw for a
  longer cut than any stretch has left is given the plan's shortest length; a source with no stretch left even
  for that, in the longest stretch the plan reads, is picked over for the round, as is one whose last twelve picks all came to nothing. The model is
  not asked, and the lock not waited for, about a stretch it could make no cut of: that pick is counted
  instead, which costs nothing and may open on more than a model may. A pick whose stretches still share more
  than `overlap` (0.6) of the shorter one's time with an earlier pick of the same source is kept as a
  duplicate and not made. A reel is cut to music it has not been cut to yet, at that shape and length, while
  there is some. A cut picked by counting needs one run of sentences of the right length, which what is left
  in pieces may not hold: such a draw is skipped (`counting found nothing to cut`), at no cost to the model.
- **It notices when it runs dry.** When `share` of the last `recent` picks came to nothing (repeats, or
  nothing to cut), the run widens: the editor reads stretches `widen` times as long, and the sources are
  drawn by how much of each is left as well as by weight, so the ones used least come up most. If the next
  `recent` picks are dry too, the round ends. A round also ends when every source is picked over. A new
  round has a new seed and may cut the same stretches again, in other variations; a run starts `rounds` of
  them at most. When they are used, or a round picked nothing new at all, picking stops, the cuts that wait
  are made (scripts in a `convs` folder are looked for once more), and the run stops, hours unspent:
  `it ran dry: …` in `run.log`, at the top of the page and in what the command prints. With `stop = false`
  it rests two minutes and picks on, as before. A plan of `convs` folders only has nothing to run dry of
  and waits for scripts until its budget.
- **Why picks were not made is counted.** Each pick not made keeps a `reason` in `jobs.json`, and the
  page's first line, a line at the end of `run.log` and the command's answer (`not_made`) count them: `its
  stretch is cut already`, `the same as another cut`, `the same reel again`, `too little left to ask about`,
  `no sentence left to open on`, `every sentence left is too long`, `the model answered nothing`, `the model
  chose nothing`, `the model's answer could not be read`, `the model spent its tokens thinking`, `the
  model's picks could not be used`, `the model could not be asked`, `counting found nothing to cut`, `its
  source is left out`, `its footage is not here`, `the pick failed`. A model's answer that cannot be used
  falls back to counting, and the pick is skipped only when counting finds nothing either.
- **Before zero.** A take's time starts before zero when a microphone was recording before the first
  camera: cuts are counted and made there as anywhere.
- **Made side by side.** `workers` cuts are made at once, the best rated first (a little less for each cut
  already made from the same source), each in a process of its own under `cuts/ID/`: its script written
  from the pick (`[frame]`, captions and a `#` note of the job, the seed, the editor's reasons and rating),
  framed and made as a small copy (`.small.mp4`, 540 wide) with its stills (`.sheet.jpg`, a fifth, a half and
  four fifths in). The full size is made later, from the script, with `media shorts render`; `keep_full`
  keeps it now. `backlog` (six per worker) is how many picks wait before picking pauses.
- **Left alone.** A cut that fails or runs past `timeout_min` is told of and skipped. It stops at its
  budget: `hours` of running (counted across runs), `outputs` cuts, `disk_gb` written. While the disk has
  less than `free_gb` free (swap and other programs make it come and go), nothing new is started; the run
  stops when that lasts `floor_wait_min`. With `memory_gb`, a cut waits to start until that much memory is
  free, and with `large_at_once`, only that many cuts of footage larger than 4K are made at once: a cut is
  made with a decoder for each of its lines, and at 6K a few such cuts fill the memory. It also stops when
  someone makes `STOP` in its folder, letting the cuts being made
  finish (the file is taken away then, so the next run goes on). Run it again and it continues: a cut being
  made when it stopped is made again. Only files on this disk are read: a recording a cloud drive keeps only
  as a placeholder (`cloud.in_cloud`) is left out, and in a take it keeps its words but is never seen or
  heard (`Shoot.load(fetch=False)`). A script in a `convs` folder whose footage is not here yet is looked at
  again every five minutes.
- **Heard through the take's microphones.** A take's lines are never heard through a camera's own sound in
  silence. A take whose microphone (a lav, a board feed) is kept only in the cloud is left out, said in
  `run.log` and in a Sound section at the top of the review page, rather than cut with the cameras' sound in
  its place; with `fetch_cloud = true` the run brings that microphone down instead (keeping `free_gb` free)
  and gives it back to the cloud drive when it stops (`cloud.evict`, only what it brought down), and with
  `camera_sound = "allow"` it cuts with the cameras' sound and says so. A microphone of a take that `media
  sync` has not placed is said the same way. A script in a `convs` folder cut from one camera's file of a
  take that has microphones placed is made as a cut from the take: its lines moved into take time, seen
  through that camera and heard through the microphones (`shoot.as_take`), unless it says what it is heard
  through itself (`[sound …]`, `sound:`), names another file for a line (`source:`) or has more than one
  `[source]`: that script is made as it was written.
- **The review page.** `index.html` and `index.md` are written as each cut is made: the cuts best first,
  each with its three stills (a link to the small copy), its length, where it came from and its
  variations, the editor's rating and reasons, and the engine's warnings. The rank is the rating (as tens;
  50 unrated), less 40 for anything said off the record, 30 for a line heard through a camera's own sound in a
  take with microphones, 25 for money, 8 each for a framing problem, a zoom
  carried into a new shot, or a sliver, 5 for a cut picked by counting; plus 3 for a length a phone suits
  (25 to 50 s). The page also says how many cuts an hour, how many by the end, and how much is written.
- **Checked as it is made.** Each finished cut is looked over by machine before anyone sees it (`media shorts
  check`, below): what is found is kept with the cut (`findings` in `jobs.json`), shown with it on the page,
  and taken from its score. `[run] checks = "quick"` leaves out the one check that hears the cut (its
  captions; the cut is heard holding the run's `lock`), and `checks = "off"` makes none.
- **The numbers.** The page has them under Numbers, and `run.log` when the run stops: `media shorts report`,
  below.
- **Changed while it runs.** The plan is read again when its file changes: new weights, variations, sources,
  budget and lock are used from the next cut on (`workers` waits for the next run).
- **Seeing what it would do.** `media shorts run plan.toml --dry-run --count 20` prints the first cuts it
  would draw (source, stretch, variations) and makes nothing: no folder, no log, and nothing brought down
  from the cloud (it says what a run would bring down). A source it would leave out is named with the reason.
- **Encoding.** `encoder = "auto"` makes the cuts with the machine's hardware encoder (VideoToolbox on a
  Mac) and `hardware = true` reads the recordings through its video decoder, which leaves the processor
  to framing and captions; either falls back to libx264 in software, with a note. `media shorts render
  --encoder auto --hardware` does the same for one short.

### Going through the cuts: `media shorts review`

A run makes more cuts than anyone can watch. `media shorts review out/` serves a page over the run's folder
(on this machine, port 8793) to go through them fast, and keeps what you say of each:

```sh
media shorts review out/                    # 60 cuts not judged yet: 30 from the top, 15 unsure, 15 at random
media shorts review out/ --count 20         # fewer
media shorts review out/ --all              # every cut not judged yet, best first
media shorts review out/ --pairs            # two cuts of one recording side by side: which one?
media shorts review out/ --host 0.0.0.0     # a phone on the same network can open it too
media shorts review out/ --report           # the numbers, and nothing served (--json for all of them)
```

- **One cut at a time.** Its small copy plays as large as the window lets it, with a line under it to seek on;
  beside it, in a panel that can be put away (`d`), its title, score and rank, where it came from (source and
  spans), its shape and look, the editor's rating and reasons, the engine's checks and warnings, the lines its
  script says, and its three stills (a click on one goes to that moment). Under it, a strip of every cut being
  gone through, each with what was said of it: a click shows that one.
- **Keys, or taps.** `k` keep, `m` maybe, `x` kill: the answer is kept and the next cut plays. Before it,
  `1`–`5` give it stars (`0` takes them back), `w` picks one reason and `n` writes a note (Enter keeps it).
  `j`/`←` goes back and `l`/`→` on, Home and End to the first and the last; space plays and pauses, `r` starts it
  again, Shift with an arrow moves two seconds. A cut that has its answer shows it over the picture; stars, the
  reason or the note changed on it are kept at once, and answering again counts the new answer. In pairs, `a`
  or `b` is the better one, `s` the same; A plays, then B. `u` goes to the next one not answered yet. `?` lists
  the keys, and `⌘K` (Ctrl-K) lists everything the page can do, to search and choose. Whether the page goes on after
  an answer, and whether each cut plays as it is shown, are in the options menu.
- **What is gone through.** The menu at the top right changes it without starting the command again: a sample
  (as below), every cut not judged, pairs, or what was judged already, the last answered first, to look at
  again or answer again. A sample and pairs can be drawn again from what is not answered yet. The command's
  flags say which the page opens on.
- **The cut's script.** *Edit cut* (`e`) opens the cut's script in the cut editor (`media shorts edit`, above)
  in another tab: this server starts one beside itself, for a page open on the machine the review runs on.
  The menu beside it copies the script's path, and the commands that edit it and make it again
  (`media shorts render SCRIPT --preview` writes the small copy the review plays).
- **Which cuts.** Half from the top of the score, a quarter where the score is least sure (nearest the run's
  middle score), a quarter at random: each part spread so no source, and no shape and look, gives more than
  twice its share, and shown mixed, so the order says nothing of the score. A cut judged before is not shown
  again. Pairs are of the same recording, those sharing the most of their time first (the same moment cut two
  ways), each cut in one pair at most.
- **The reasons.** `chips.txt` in the run's folder, one a line, when there is one; otherwise dull, weak opening,
  bad ending, cut mid-word, face cut off, captions wrong, too long, too short, repeats another, wrong look, audio
  bad, needs someone's OK, confidential, great hook, would post this. *Edit the reasons* on the page (in the
  reasons card and in the options menu) adds, renames, reorders and removes them and writes that file; going
  back to the usual ones deletes it, after a card that says so. Answers already given keep their reason.
- **Where the answers go.** `verdicts.jsonl` in the run's folder, a line for each answer, never changed after:
  the cut, the answer (`keep`, `maybe`, `kill`; for a pair, `a`, `b` or `same` and the winner), stars, reason,
  note and when; and what made the cut, so the answers stand on their own: its rank and score then, the part of
  the sample it was shown from, its source, the recording and its fingerprint (as `media heard` keys it, when the
  file is on this disk), its spans and the stretch read, its length, shape and look, and its variations from
  jobs.json (with the editor and its rating). A cut counts by its last answer.
- **What was wrong, at the moment playing.** *Wrong here* (`h`) pauses the cut and offers: wrong person framed
  (then who should have been, by default the one talking), wrong camera, bad sound, start later, end earlier;
  and look here / not here, then a click on the picture (a right click on the picture offers those two for the
  place clicked). The correction is kept for that moment, marked on the line under the picture and listed
  beside the cut. Each can be taken back, from the message that confirms it or from that list: a `withdraw`
  note on the cut, carried back to the footage the correction reached, and a `withdrawn` line in
  `verdicts.jsonl`.
- **Notes on the cut and on its footage.** Every answer and correction is also a note on the cut
  ([media notes](./MEDIA-NOTES.md)), in the notes file its render wrote beside its small copy, and is carried back
  to the recordings it was cut from: a keep or a kill weighs the stretches it used up or down, a pair the better
  cut's over the worse's (half as sure), the wrong person framed becomes `look` hints (on whom should be framed,
  away from whom was), the wrong camera a `camera` hint against it, start later and end earlier `cut` hints at
  each end, bad sound a `quality` on the microphone, a click a `look` at that place. The next cut from that
  footage reads them (below). A cut made before renders wrote notes is given them from its script first.
- **The numbers (`--report`, and *Numbers* on the page).** How many judged, of how many; the keep rate of the
  top 30 by score (the number that matters: it should rise as the picking gets better); the keep rate of each
  part of the sample, and by source, shape and look; how often each reason was given; the stars on keeps; the
  average score of what was kept and killed; and in pairs, how often the higher score won.
- **Who can reach it.** Only this machine by default. With `--host 0.0.0.0` anyone on the network can watch the
  cuts; an answer, a correction or a change to the reasons is kept only from the page the server gave (it
  carries a token), and only when the page was reached by an address, never by a name another page could point
  here. The cut editor is opened only from the machine the review runs on. The page's own files are served by
  their exact names, and a cut's small copy and stills by the cut's id: nothing is found by a path.
- **The page itself** is built from `apps/pages/src/review/` on Constructive's UI components into
  `python/constructive_media/shorts/reviewpage/` (`pnpm --filter pages build:page review`), like the cut
  editor's.

### What a cut is made from, and what its footage's notes say to the next one

Every short `media shorts render` makes (and every cut of a run, and `media shorts` itself) gets a notes file
beside it, `SHORT.mp4.media-notes.json` ([media notes](./MEDIA-NOTES.md)): what it is (its hash, length, size),
and its `origin`, each recording it shows or is heard through with the stretch of it each stretch of the short is,
as the render laid them (joins, holds and fillers taken out included), and the part of each picture it shows
(keyed when the frame follows someone). The script's lines, who says them and the person each character is, and
who the frame follows, are in its recipe. What the engine found making it (fillers taken out, a line of a take
heard through a camera's own sound) and what the checks found are notes on it. Its small copy gets the same.

```sh
media shorts notes out/        # a run's cuts made before this: notes read from their scripts, marked approximate
```

A cut run and a single pick read the notes of what they cut from first (beside each recording, in the engine's
store, and of a take, its recordings', in take time):

- never used: a stretch to `avoid`, someone with `permission` not given, anything `private` at `never-post`;
- weighed: `moment` notes, a kept or killed cut's carried back, up or down by how sure: counting scores by them,
  the editor's picks are ranked by them, and a run reads liked stretches more often; a start or an end a `cut`
  hint calls bad weighs a pick down;
- moved: a good start or end (`cut` 1) a little before (after) a short's start (end) gives it the room, and one a
  few seconds in moves it to the line nearest it;
- framed: a `look` or `interest` on a person frames that person's character while it stands; one against a
  person frames away from them; a place in the picture (`look`, `crop`) sets the frame on it, or to the side away
  from it; in a take, a `camera` hint chooses or keeps out a camera;
- who is talking: a person's `speaker` note gives the line to that persona's character;
- heard: a take's line on a microphone with bad sound there is heard through another.

Each note that steered a cut is a `# notes:` line at the head of its script, with its id.

### Checked by machine: `media shorts check`

Faults that need no taste are found by a machine, so a person's minutes go to taste. `media shorts run` checks
each cut as it makes it; the command checks one cut, or the cuts of a run made before:

```sh
media shorts check short-01.conv                 # the short beside it (short-01.mp4, or its small copy)
media shorts check short-01.conv short-01.mp4    # or the video named
media shorts check out/                          # every cut of a run not checked yet
media shorts check out/ --no-model               # only what needs no model
media shorts check out/ --again --workers 4      # all of them again, four at a time
```

A finding is a check, a time in the cut and a reason, one a line. A check that needs a model none is set for is
not made, and a line says so; the rest still are.

| Check | A finding when | It costs |
|---|---|---|
| mid-word | the cut starts, ends or jumps at least 0.08 s inside a word (one heard as no longer than a second) of the recording the line is heard through, **and** the recording's own sound does not pause there: a second or so of it is read around the point, and it pauses when, within 0.08 s either side, some 0.03 s is on average 15 dB or more under the level the sound around reaches. Word times alone are a tenth of a second out as often as not, so the sound must say it too. Where the recording's sound cannot be read (it is not here, the line is heard through a take's microphones mixed or a file of sound laid over), the cut's own sound must be at speech level right at the point instead (within 12 dB of the level its louder quarter reaches, over 0.06 s). The words are the ones kept beside the recording (`RECORDING.words.json`), a take's, or else those of the last hearing kept of it ([docs/HEARINGS.md](./HEARINGS.md)): a recording is never heard for this check, and with no words anywhere it is not checked. | 5 |
| face cut off | the face finder (the `faces` slot) looks at up to 24 frames: one just after each line starts (0.1 s in, where a fault of framing shows first; twelve at most), the rest spread evenly through the cut, a second apart at the closest; all read in one pass. A face is cut off when it is at least a tenth of the frame's height, is who the frame is of (the largest face in it, or one at least half that one's area: somebody small at the side is not), its box reaches the frame's edge, **and** the face itself is there, not its hair, a cap or the back of its head. That is told by the finder's five points, in the face's own size (eyes to mouth): the eyes within 0.9 of the top, a point within 0.1 of a side, or the mouth within 0.4 of the bottom. A finder that gives no points is taken at its box. | 8 |
| no face | at least a tenth of those frames show no face (three of 24), in a cut that shows one in at least half of them: the frame has lost who it followed, or shows their back. A slide or a cutaway shown on purpose is flagged too. | 8 |
| captions | the cut is heard (the `transcription` slot; kept, so a cut is heard once) and under six in ten of the words its captions show were heard: the captions are wrong, or the sound is too poor to hear the words in. Under four in ten, the cut is held back. Fewer than eight words shown are not compared. | 15 |
| silent | the cut has no sound, or none is heard in it (held back); or there is none for three seconds. | 40 |
| loudness | it is more than 3 LU from the loudness its script asks for (`[output loud:]`). | 5 |
| dark | its frames are nearly all black for 0.15 s or more (ffmpeg's `blackdetect`) **and** nothing in them is lit: a frame from the stretch (its middle, and near both ends of one over 0.3 s; twelve frames a cut at most) has under a thousandth of it brighter than half, and is grainy as a camera's dark is (its brightness spreads by 1% of full scale or more) or black outright. That is a body filling the frame, a lens covered, a picture gone. A slide drawn dark is passed over: its words are lit, and its empty background is even. | 5 |

- **What it is not.** What the engine already warns of when it makes a cut (money, words off the record, a
  camera's own sound, a carried zoom) is not looked for again; those stay the render's notes, and the score
  counts them as before. A cut with no lines (a reel) is checked for its sound and picture only.
- **Where the findings go.** A run keeps them with each cut in `jobs.json`. Checked afterwards, they are added
  to `checks.jsonl` in the run's folder (`--findings FILE` for another place), a line a cut, the last line for
  a cut being the one that counts; the run's own files are only read. `media shorts review` shows a cut's
  findings with it, ranks by the score less what they cost, and never draws a cut held back into the top of a
  review (it is still drawn at random, so a check that is wrong is seen to be).
- **How good each check is** is a number, not a claim: `media shorts report` sets the findings against the
  answers given in a review.

### The numbers: `media shorts report`

```sh
media shorts report out/           # a few lines
media shorts report out/ --json    # all of it
```

What a run made (by kind, and how many an hour); what it did not make, by reason (the reasons in `jobs.json`
with the times, titles and names taken out, so alike reasons count together); how many cuts have each kind of
finding, how many are held back, and which checks were not made and why; how the scores spread (lowest,
quartiles, highest, how many at 70 and 80 or more). Once a review has answers: the keep and kill rates, of all
and of the top 30 by score; for each kind of finding, how many of the cuts judged that had it were not kept,
beside those without it (a check a person keeps what it flagged is wrong); and for the reasons a person gave
that a check looks for (cut mid-word, face cut off, captions wrong, audio bad), how many of those cuts the
check had flagged and how many it missed. The same lines are on a run's page and in its `run.log` when it
stops. Nothing is written.

## Better, and slower

The fast way counts; it does not understand. The editor reads the conversation for hooks and order
([The editor](#the-editor)); a model reading it for tension and humour (`media highlights`) and captions
a word at a time (`media captions`) each make a short better at the cost of time, and take the place of
their fast counterparts as they come. Following whoever is talking (`media reframe`) already has: it is
one of the framings graded.
