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
| `shorts.json` | every short: where in the recording it came from, its title, its score and why, who speaks, how it was framed, its words |
| `index.md` | the same, to read |
| `script.conv` | the recording's script, when it was made here |

## Better, and slower

The fast way counts; it does not understand. A model reading the conversation for hooks, tension and
humour (`media highlights`) and captions a word at a time (`media captions`) each make a short better
at the cost of time, and take the place of their fast counterparts as they come. Following whoever is
talking (`media reframe`) already has: it is one of the framings graded.
