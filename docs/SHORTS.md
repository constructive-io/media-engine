# Shorts

Short films cut from a long recording, for TikTok, Reels and YouTube Shorts (9:16), or at their own size.

```sh
media shorts talk.mp4 out/                                   # three 25–60 s shorts at 9:16
media shorts talk.mp4 out/ --count 5 --longest 45
media shorts talk.mp4 out/ --aspect original --longest 90     # the picture as it is
media shorts talk.mp4 out/ --script talk.conv                # a script you have already, or have corrected
```

## The fast way

`media shorts` asks no model anything, so it is quick and costs nothing: three shorts from a
23-minute conversation took 20 seconds, once its script was written.

1. **The script.** `media transcript` writes who said what and when; the first run makes it and
   keeps it as `script.conv` in the folder, so later runs start at once. A script you have corrected
   by hand (`--script`) is used as it is.
2. **The picks.** Every run of whole lines between `--shortest` and `--longest` seconds that starts
   where a sentence does is scored by what can be counted in it:

   | Counts for | Counts against |
   | --- | --- |
   | talk going back and forth between people | an opening that carries on from before ("and so…") |
   | questions asked | silences of more than two seconds |
   | an opening that starts a thought | a voice no one has put a name to |
   | words that carry a claim: numbers, firsts, "never", "actually", "the problem" | being far from the middle length |
   | a lively pace (2.2 to 3.8 words a second) | |
   | ending on a full stop | |

   The best that do not overlap are kept, and each says why it was picked.
3. **The framing.** For 9:16, 1:1 or 4:5, frames are pulled twice a second and the faces in them
   found (the faces slot), and four framings are tried and graded on every one of them:

   | Framing | What it does |
   | --- | --- |
   | `face` | stays with whoever it is on, as an operator would: moves only when they have been out of the middle for two looks running, and changes who it is on at a cut in the recording, when they are gone, or when someone much bigger is there |
   | `group` | keeps everyone in frame when they fit, else as `face` |
   | `middle` | the middle, held still |
   | `fit` | the whole picture, fitted inside the frame over a blur of itself |
   | `speaker` | follows whoever is talking: `media reframe` matches each voice in the script to the face whose mouth moves while it speaks, and eases the frame to them (see [Reframing](./ADAPTERS.md#reframing)) |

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
4. **The captions.** Each line in pieces of a few words, timed by their share of the line, drawn as
   pictures by Pillow and laid over the picture, since an ffmpeg built without libass draws no
   text. `--font` takes a .ttf or .otf; `--no-captions` leaves them off.
5. **The sound.** Made as loud as a phone expects: -14 LUFS (`--loud`).

Each short is one pass of ffmpeg.

## What is written

| File | What it is |
| --- | --- |
| `short-01-<title>.mp4` … | each short, 1080 wide |
| `short-01-<title>.jpg` … | a still from it |
| `short-01-<title>.framings.png` … | each framing tried, on the same frames, with its grade |
| `short-01-<title>.conv` … | its script: edit it and make the short again (below) |
| `shorts.json` | every short: where in the recording it came from, its title, its score and why, who speaks, how it was framed, its words |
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
without the name) and `[overlay …]`, one to a line, with `#` comments. Its marks are read as if they
were written where the `[look]` is, so what is written after it wins: `[captions chip]` changes the
style and keeps the look's colours; `[name … at:upper]` moves one card; `[overlay off]` takes the logo
off. A second show is a second look file, and its shorts differ by one line.

A file named in a look (a font, a picture) is found from the look's folder; one named in a script, from
the script's. When something in a look is wrong, the render says which file and which line.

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
| follow someone else | `follow:GUEST`, `follow:group`, `centre`, `wide`, `fit`; `<key follow:HOST>` at a word cuts to them |
| join two lines | `[join dissolve for:0.4]`, `dip:white`, `whip:left`, `slide:up`, `wipe:right`, `zoom`, `circle:open`, `radial`, `blur`, `pixelize` |
| hear the next line first, or this one over the next | `[cut lead:0.4]` (a J-cut), `[cut trail:0.4]` (an L-cut); on any join |
| captions | `[captions pop]`, `lines`, `card`, `chip`, `off`; `font:`, `size:`, `colour:`, `accent:` (or `highlight:`) |
| words on a box | `[captions card accent:#e4572e]`: capitals on a white box (`box:#f4f1ea` for another), a block of the accent set off behind it, the word being said in the accent |
| the said word on a chip | `[captions chip accent:#2a6fdb]`: white words with a soft shadow, the word being said on a rounded chip; the bottom of the picture is shaded behind them (`shade:no` for none, `shade:0.4` for less) |
| capitals, or not | `upper`, `upper:no` (a card is in capitals unless `upper:no`) |
| move the captions up or down | `at:0.6`, a share of the height from the top (`card` and `chip` sit at `0.7`), or `at:upper`, `middle`, `lower` |
| say who is talking | `[name Jo Example \| Host, Example Studio for:3]`: a name card from here for 3 s; `at:` (`upper` unless said), `accent:` (the captions' unless said), `colour:`, `box:` (the bar set off behind it, white unless said), `font:`, `upper:no`. Inside a line, `<name …>` shows it from that word |
| time the captions by the words | a words file beside the recording (`talk.words.json` for `talk.mp4`), or `--transcribe` once to make it |
| a show's look, kept in one file | `[look ../looks/show.look]`; marks after it win |
| how every name card after it looks | `[names for:3 at:0.07 accent:#e4572e]`: a name card's options, without the name |
| a logo in a corner | `[overlay logo.png at:top-right size:0.12]`; `for:`, `opacity:`, `at:0.8/0.1`; `[overlay off]` takes it off |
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
- **Captions** are drawn as pictures by Pillow and laid over in the same pass, with the shade under
  them, and the overlays and the name cards over them. `card` and `chip` show up to three words (18 letters) at a time
  and change picture as each word is said; `pop` and `lines` show pieces of three and eight words.
- **Framing** is one timeline of keys across the short: a value holds until the next key and is
  reached with its ease (`in-out` unless said). A key at a word falls when the word is said (above). The window is moved over the picture every frame (a `perspective` warp), so moves
  are smooth. `x` and `y` move the window by half its size per unit from whoever it follows, or across
  the room it has when it follows `centre`.
- **Following someone by name** needs the engine to tell whose face is whose: each voice matched to
  the face whose mouth moves while it speaks, across all the lines of the short, so a listener can be
  followed too. That is `media reframe`'s matching; without it, a name is followed by the faces, and
  the render says so.
  A short framed by following whoever is talking is written that way: each line `follow:` its own
  speaker.
- **Joins** are xfade's transitions; a transition overlaps the two pictures by its length. **The
  sound** is laid out apart from the picture: each line's sound runs to the middle of its join, moved
  by `lead:` or `trail:`, with a crossfade.

`[recipe …]` is read but not yet used: the fast way's picks are counted, not weighed by a recipe.

## Better, and slower

The fast way counts; it does not understand. A model reading the conversation for hooks, tension and
humour (`media highlights`) and captions a word at a time (`media captions`) each make a short better
at the cost of time, and take the place of their fast counterparts as they come. Following whoever is
talking (`media reframe`) already has: it is one of the framings graded.
