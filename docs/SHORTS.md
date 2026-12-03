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
```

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
| captions | `[captions pop]`, `lines`, `off`; `font:`, `size:`, `colour:`, `highlight:` |
| the size and loudness | `[output 1:1 loud:-16]` |

How it is made, in one pass of ffmpeg:

- **The cut list** is the lines in the order written. Two lines that follow each other in the recording,
  with nothing written between them, play through the pause between them (up to 5 s), so a short plays
  as it was said; write `[cut]` between them to cut the pause out.
- **Framing** is one timeline of keys across the short: a value holds until the next key and is
  reached with its ease (`in-out` unless said). A key at a word is timed by spreading the line's time
  over its letters, so a line whose text is cut short in the script times its words wrongly: keep the
  whole line's words. The window is moved over the picture every frame (a `perspective` warp), so moves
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
