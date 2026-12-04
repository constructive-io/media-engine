# Reels

Short films led by music: the best-looking moments of a folder of footage (a party, a launch, a trip), cut
on the beats of a piece of music and framed for a phone. No one talks in them; the music carries them.

```sh
media reel scout footage/ picks/                                   # which moments are good: ranked, with a contact sheet
media reel make footage/ reel.mp4 --music bed.mp3 --length 30      # a 30 s 9:16 reel, and reel.reel beside it
media reel make picks/ reel-2.mp4 --music other.mp3 --length 20    # another from the same scout, no second look
media reel render reel.reel                                        # the reel made again after editing its script
```

Most footage from an evening is unusable: blurred, dark, shaking, the floor, the inside of a pocket, someone
giving a talk. A reel is the few seconds of it that look good, one after another on the beat. `media reel`
finds them with cheap measures of the pixels, of how the camera moves and of the sound, and with faces when
the faces slot is set up; it asks no other model anything.

## Scouting

`media reel scout FOLDER… OUT` reads every clip once, eight times a second at a small size, and splits
it where it cuts (a cut is where the picture changes as much as at a cut in an edited film *and* the
camera's move could not be followed from the frame before, so a quick pan is not a cut). Faces are looked
for twice a second, and the clip's sound is heard half a second at a time. A second copy of a file (the same
size and bytes, as a sync service's conflicted copy is) and an empty file are left out, and the notes say so.
A film made from the footage is not footage: a reel or a short with its script or cut list beside it
(`.reel`, `.conv`, `.cut`) or its small copy (`.small.mp4`) is passed over, so a folder of shorts beside the
footage does not end up in its reel.

**Each folder is an event, and is graded against itself.** A good shot at a dark party is darker than a poor
one on a beach, so brightness, sharpness, colour, detail, how much moves, how hard the camera jolts and how
fast it pans are each counted as the share of the event's footage they beat, not on one scale for every
event. Give `scout` one folder an event; two folders given are two events.

Each shot is graded half a second at a time, each step measured over the second and a half around it, on
five things, each from 0 to 1:

| Grade | Counts for | Counts against |
| --- | --- | --- |
| look | a sharp picture (the variance of its Laplacian), exposed as well as the rest of its event | blur, darker than its event, blown highlights |
| light | colour (colourfulness, after Hasler and Süsstrunk), warm low light and neon or stage light; a light itself in the frame (a spotlight, a laser's source, a lamp, in a dark room); the light's colour changing while the camera holds still (a laser fan going from red to blue) | a grey, washed-out picture |
| motion | a held camera; a smooth, steady move (a pan, a push, a walk on a gimbal); a sustained move one way (a ride, a turn, a pan with someone); a face held in the frame while the world moves behind it (a selfie) | shaking, jolts, a whip pan, the picture lost |
| subject | faces, more of them, one big enough to read, and looking at the lens; or, with no one in it, a scene worth looking at: its light and colour, texture and detail (decks, a ceiling of lights, water) | a blank wall |
| energy | what moves in the picture once the camera's own move is taken out, counted in full only while the camera holds still: someone walking through, dancing, lights sweeping | a still room |

**The camera's shake and the subject's motion are told apart.** How the camera moved comes from lining
each frame up with the one before (phase correlation): how far the whole picture slid, and how plainly.
Shaking is how far that slide strays from its own smooth path; a jolt is how sharply it changes from one
frame to the next; a whip pan is a fast slide, or one that could not be found at all while the camera moves.
What moves once the camera's slide is taken out is the subject's motion, and it is never held against a shot:
a friend laughing, wind in someone's hair, riders flung off a wheel. With the camera moving, what is left
after its slide is taken out is as much blur as life, so it counts for less; with the camera held still and
much moving in the picture, the step shows `moving in a still frame` and its energy is high.

Motion that is meant is told from motion that is not: a face big enough, seen in most of the looks and
staying put in the frame, is being held there (a selfie, a camera moving with someone), and a move that
keeps one direction three quarters of the time is sustained (a ride, a turn); neither is shaking or a whip
pan. A held face also counts as a steady camera; a sustained move is only not left out, since walking with
the phone pointed at the floor is sustained too. A selfie being jostled (a big face in half the looks) and a
clip made at 100 frames a second or more (played at half speed, with little blur in each frame) may shake
twice as much before they are left out.

How squarely a face looks at the lens comes from its landmarks (the nose against the middle of the eyes);
which way its eyes' line leans says whether it is upright. The faces slot gives both.

A scene counts as a subject at 0.8 of its own grade (its light, times half and a quarter each of its
detail and sharpness, so a dull floor or a plate of food earns little however sharp: the light carries it),
so a good-looking room with no one in it ranks beside a shot of people rather than below them all. A scene
with no face close and plenty of detail is marked `wide`.

| Grade | Weight |
| --- | --- |
| look | 0.22 |
| light | 0.22 |
| motion | 0.18 |
| subject | 0.22 |
| energy | 0.16 |

Some steps are left out whatever else they have, each with why:

| Why | When |
| --- | --- |
| **blurred** | too little detail sharp enough to see |
| **too dark** | dark with no lit colour or light in it, or under half its event's usual brightness |
| **blown out** | nearly half the picture crushed or clipped |
| **shaking** / **whip pan or lost picture** | as above, unless the motion is meant |
| **nothing in it** | so little detail, and no face, that it is a wall or a pocket |
| **pointed at the floor or the ceiling** | no face, and less sharp and less detailed than nearly all of its event |
| **something over the lens** | half the picture blank (a back, an arm, a hat) and darker than the rest of the shot |
| **the phone turned** | the faces in it on their side |
| **someone talking** | speech kept up around it (most of the 20 seconds, the camera held) in a shot of 20 seconds or more: a talk, better cut as a short |

Speech is heard in the sound: most of it in the voice's band, gaps as between words, and a voice well above
the clip's own quietest (close to the microphone, not a crowd across the room). A word, a laugh or a shout
at a party is not a talk; speech kept up still costs a step up to a third of its grade, and the step shows
`talking`.

**Moments.** A moment is grown from a shot's best step, a half second at a time to the side that is better,
while what it takes in is nearly as good (0.85 of the best), from 1.5 to 5 seconds long. It never takes in a
step left out, nor the step just after a whip pan (the camera settling), so a moment starts once a whip pan
is over. A shot gives one moment, and one more for each 4 seconds of it, each at least two thirds as good
as its best, never two that overlap. Each run of steps left out is given too, as one moment left out with
its reasons. They are ranked by grade with variety weighed in: a moment that looks like one ranked above it
(a tiny grey copy of the frame and its colours, compared), or that comes from a clip already used, waits its
turn.

| File | What it is |
| --- | --- |
| `contact.jpg` | the best moments as stills, each with its rank, grade, what it shows (`golden light`, `neon`, `a light in the frame`, `colour changing`, `smooth move`, `2 faces`, `facing the lens`, `moving in a still frame`, `lively`…), the clip and the time |
| `rejects.jpg` | a fair sample of what was left out, each with why, to check nothing good was lost |
| `scout.md` | the ranked list with every grade, and everything left out with why |
| `scout.json` | every moment, its measures and grades; `media reel make` reads it |

`--count` is how many the contact sheet shows (24); `--no-faces` looks for no faces, which is quicker but
grades no one. A 4K clip is read at about five times its length, faces and all, using the machine's video
decoder where it has one.

### How well it agrees with a person's eye

Measured against a person's hand-labelled picks and avoids (89 picks and 54 avoids, from nine events: raves,
a beach trip, house parties, a beer tent, a talk night) and five reels they cut by hand:

| | before | now |
| --- | --- | --- |
| a pick outscores an avoid of the same event | 83% | 86% |
| a pick outscores an avoid of any event | 80% | 86% |
| picks left out | 8 of 89 | 2 of 89 |
| avoids left out | 14 of 54 | 16 of 54 |

The same rules graded on one scale for every event score 84% and 83%: grading each event against itself is
worth two to three points of that.

### HDR footage

A phone's HDR clips (HLG or PQ, in BT.2020's wider colours) look flat and grey shown as ordinary video. Each
one is brought down to ordinary video (BT.709) as it is scouted and as the reel is made: the signal turned
into light by its own curve, BT.2020's colours turned into BT.709's, the highlights rolled off smoothly to
white and the result put back on BT.709's curve. The conversion is worked out once as a 3D look-up table and
applied with ffmpeg's `lut3d`, which every ffmpeg has, so it needs no `zscale` or `libplacebo`. Light at 400
nits is shown as white; on party footage that put frames within a few levels (out of 255) of where a
hardware decoder's own conversion puts them. The notes say which clips were HDR.

## Cutting to music

`media reel make SOURCES… REEL.mp4 --music FILE` cuts a reel. SOURCES are footage, scouted first (its
findings kept beside the reel in `REEL-scout/`), or a folder `media reel scout` wrote, used as it is.

1. **The beats.** The music is heard as how suddenly its sound rises, moment to moment (spectral flux). Its
   tempo is the beat length at which that rise most repeats, leaning towards 120 beats a minute as a
   listener does; the beats are the times that best fit both (dynamic programming, after Ellis, 2007). A look
   at the sound is 93 ms long, so each beat is then found again in the samples: where the sound's level, a
   millisecond at a time, climbs most steeply within 80 ms of it. The middle of how far those lie from the
   beats is how far every beat is moved, measured for each piece of music rather than fixed, so the cuts land
   on the beat and not a frame early.
2. **The drop.** A drop is a beat where the music comes back in: the bar after it at least 1.5 times as loud
   as the bar before, loud, and kept up, landing hard (of two such beats close together, the one that both
   jumps most and hits hardest). Drops also set which beat of four is each bar's first.
3. **Where in the music.** Two bars before a drop, the drop whose music is loudest for the reel's length. With
   no drop, on the first beat of a bar at the earliest stretch near the loudest the music gets, past a quiet
   opening. `--music-from SECONDS` says otherwise.
4. **How long each shot holds.** Counted in beats, and the beats turned into frames from their own times, so
   nothing drifts. The two bars before the drop are two shots of four beats. The best moment lands on the drop
   and holds four. Then two-beat cuts as a rule (about a second at 120 to 130 beats a minute), four on the
   best shots and smooth moves, no more than one shot in three. The last shot holds eight beats while the
   music fades out under it for two seconds. At a fast tempo (two beats quicker than 0.6 s) every hold
   doubles; at a slow one the last shot is a bar.
5. **Which, in what order.** Only moments graded at least 0.75 of the best are used (at least six): a
   folder short of good moments makes a reel whose shots hold longer, not one padded with weak ones. Wide,
   calm scenes open before the drop, the best moment lands on it, and the second best closes. Between them
   the rest by grade, each held back 0.03 for every time its clip is already in the reel (a strong second
   moment of a good clip beats a weak first one of another), and no shot follows one from the same clip, or
   one it looks like, while another will do. With no drop, the best opens and the best `wide` scene comes
   second to set the place.
6. **Where in each moment.** The stretch the hold needs, inside the moment when it fits, around its sharpest
   frame, else inside its shot. A clip made at 100 frames a second or more (a phone's slow motion; its file
   says so even when its frames come about thirty a second) plays at half speed, where a shaking hand becomes
   a smooth float. Footage made at 48 frames a second or more plays a smooth move or a lively moment at half
   speed. Frames are never blended.
7. **The framing.** A picture already the reel's shape is shown whole. Otherwise the shot is looked at four
   times a second for faces. When two to five people close to the camera (faces at least 0.15 of the
   picture's height) are spread wider than the reel's window in most of the looks (a selfie of two, a group
   shot), any crop cuts someone off, so the whole frame is shown over a blur of itself (`follow:fit`); a
   crowd behind is cropped into as any scene is. Otherwise, when one face is seen in most of the looks, the frame is set on it as
   `media shorts` frames a face (a third of the way down; zoomed in on a small face, though no closer than
   1.6x, since a reel wants the room as well as the person), and when the camera moves, the frame moves with
   the face, from where it was at the shot's start to where it is at its end. The face is followed from look
   to look by where it was and, when the faces slot gives each face's numbers, by whose it is, so someone
   walking in beside it is not taken for it. With no face, the frame goes across to the part of the picture
   with the most in it (edges and colour).
8. **The film.** Each shot is cut, framed and scaled in a pass of ffmpeg (an HDR clip brought down to ordinary
   video first) and ends on the frame nearest its beat, so the cuts stay on the beat; the shots are joined and
   the music laid under them with a fade in and a fade out, made as loud as a phone expects (-14 LUFS). No
   sound of the footage is kept.

`--aspect` is `9:16` (the default), `1:1`, `4:5` or `16:9`. When most of a 9:16 reel's shots are wide
footage of a scene with people small in it, `make` says so and suggests `--aspect 4:5` (a 9:16 window keeps
a third of each such frame); it never changes the shape unasked. When a shot's crop is blown up more than
1.5 times (a 1080p landscape clip cropped to 9:16 at 1080x1920 is blown up 1.8 times), `make` names it: it
will look soft, and `follow:fit` or a wider `--aspect` keeps it sharp. `--script-only` writes the script and
stops; `--preview` also makes a small copy, 540 wide, to send to a phone.

## The script

Every reel is written as a script beside it, `REEL.reel`: plain text, a shot a line, to read, change and
make again with `media reel render REEL.reel` (or `media reel render REEL.reel other.mp4`).

```
# A reel of 18 shots, 29.9 s, cut on the beats of bed.mp3 (128.09 beats a minute).
[reel aspect:9:16 fps:30]
[music beds/bed.mp3 from:67.97 fade-in:0.2 fade-out:1.5 loud:-14]
[footage "~/footage/a party"]

# 0:00.00 for 1.88 s (4 beats): score 0.95; neon, smooth move, 2 faces; framed on a face, moving with it
clip-0030.mp4 0:30.18-0:32.06 follow:centre x:-0.28->-0.46 y:0.00

# 0:01.88 for 0.94 s (2 beats): score 0.86; warm light, steady, 1 face; zoomed 1.6x to a face
clip-0028.mp4 0:12.29-0:13.23 follow:centre zoom:1.6 x:0.32 y:-0.40
"open air.mov" 0:04.00-0:05.00 follow:fit speed:0.5
```

A line that starts with `#` is a note; the reel writes one above each shot saying where it falls, how many
beats it holds, its grade, what it shows and how it was framed. Words in brackets set the whole reel:

| Line | Says |
| --- | --- |
| `[reel aspect:9:16 fps:30]` | the reel's shape (`9:16`, `1:1`, `4:5`, `16:9`) or `size:1080x1920`, and its frame rate |
| `[music FILE from:S fade-in:S fade-out:S loud:LUFS]` | the music, where in it to start (seconds, or `m:ss.ss`), its fades, how loud the reel is made |
| `[footage FOLDER]` | where a shot's file is looked for when it is not a whole path (else beside the script) |

Every other line is a shot, in the order they play: its file (in quotes when it has a space), the stretch
of it to play as `IN-OUT` (`m:ss.ss`, or seconds), and then:

| Key | Does |
| --- | --- |
| `follow:centre` | a window of the reel's shape, `zoom` times closer than the whole height (1 or more), placed by `x` and `y` from -1 (left, top) to 1 (right, bottom); 0 is the middle |
| `x:-0.4->0.2` (or `y:`) | the window slides from the one place to the other over the shot, at an even pace |
| `follow:fit` | the whole picture, fitted inside the frame over a blur of itself |
| `speed:0.5` | plays at that speed: 0.5 is half speed, 2 twice |

A shot lasts `(OUT - IN) / speed` seconds, and the music runs under them all. The words `follow`, `zoom`,
`x`, `y` and `fit` mean what they mean in the `.conv` scripts `media shorts` writes, so a framing reads the
same in both. To change a shot, change its numbers or swap its line for one from `scout.md`; to keep the
cuts on the beat, keep each shot as long as it was (move `IN` and `OUT` together). An error names its line.

## Known limits

- **Pixels and motion are not taste.** Sparkly shoes on a dance floor can be the shot of the night or the
  floor; nothing here can tell. Look at `contact.jpg`, and take out a shot by deleting its line.
- **Crew with their gear is not told from guests.** Someone close to the lens handling a camera or a light
  is sharp, lit and moving, and grades well. Telling them apart needs a model that knows a camera or a
  light stand when it sees one; the engine's detector knows the COCO classes, which have neither, so there
  is no cheap measure for it yet.
- **Something over the lens is found when it is flat.** A hat or a hand against the lens is blank and dark
  and is left out; a patterned back or a jacket close up has texture and often is not.
- **A phone turned mid-clip is found by its faces.** Faces on their side leave a step out. A turn with no face
  in it is not seen as a turn, though the whip pan it usually makes is.
- **Talk and chatter.** A talk is speech kept up through a long held shot. A short clip of someone talking to
  the camera only costs some of its grade, and a moment of a talk where someone laughs or the room shows can
  be lost with it.
- **Light and movement look alike.** A laser fan sweeping a still frame counts as `moving in a still frame`
  as much as someone walking through it does.
- **One face is followed.** A shot of several people is set on one and stays with it, unless they are spread
  too wide for the frame, when it is shown whole; someone who walks in front of the camera is not seen
  coming.
- **No speed ramps.** A shot plays at one speed; slow motion only where the footage was made for it.
