# Reels

Short films led by music: the best-looking moments of a folder of footage (a party, a launch, a trip), cut
on the beats of a piece of music and framed for a phone. No one talks in them; the music carries them.

```sh
media reel scout footage/ picks/                                   # which moments are good: ranked, with a contact sheet
media reel make footage/ reel.mp4 --music bed.mp3 --length 30      # a 30 s 9:16 reel, and reel.reel beside it
media reel make picks/ reel-2.mp4 --music other.mp3 --length 20    # another from the same scout, no second look
media reel render reel.reel                                        # the reel made again after editing its script
```

Most footage from an evening is unusable: blurred, dark, shaking, the floor, the inside of a pocket. A
reel is the few seconds of it that look good, one after another on the beat. `media reel` finds them
with cheap measures of the pixels and of how the camera moves, and with faces when the faces slot is set
up; it asks no other model anything.

## Scouting

`media reel scout FOLDER… OUT` reads every clip once, eight times a second at a small size, and splits
it where it cuts (a cut is where the picture changes as much as at a cut in an edited film *and* the
camera's move could not be followed from the frame before, so a quick pan is not a cut). Faces are looked
for twice a second. A second copy of a file (the same size and bytes, as a sync service's conflicted copy
is) and an empty file are left out, and the notes say so. A film the engine made is not footage: a reel or
a short with its script beside it (`.reel`, `.conv`) or its small copy (`.small.mp4`) is passed over, so a
folder of shorts beside the footage does not end up in its reel.

Each shot is looked at three seconds at a time, half a second apart, and graded on five things, each
from 0 to 1:

| Grade | Counts for | Counts against |
| --- | --- | --- |
| look | a sharp picture (the variance of its Laplacian), exposed so that most of it is neither black nor white | blur, a dark room, blown highlights |
| light | colour (colourfulness, after Hasler and Süsstrunk), warm low light (golden hour, lamps) and neon or stage light | a grey, washed-out picture |
| motion | a held camera; a smooth, steady move (a pan, a push, a walk on a gimbal); a sustained move one way (a ride, a turn, a pan with someone); a face held in the frame while the world moves behind it (a selfie) | shaking, a whip pan, the picture lost |
| subject | faces, more of them, and one big enough to read; or, with no one in it, a scene worth looking at: its light and colour, texture and detail (decks, a ceiling of lights, water) | a blank wall |
| energy | what moves in the picture once the camera's own move is taken out: dancing, a crowd | a still room |

How the camera moved comes from lining each frame up with the one before (phase correlation): how far the
whole picture slid, and how plainly. Shaking is how far that slide strays from its own smooth path; a whip
pan is a fast slide, or one that could not be found at all while the camera moves. Motion that is meant is
told from motion that is not: a face big enough, seen in most of the looks and staying put in the frame, is
being held there (a selfie, a camera moving with someone), and a move that keeps one direction three
quarters of the time is sustained (a ride, a turn); neither is shaking or a whip pan. A held face also
counts as a steady camera; a sustained move is only not left out, since walking with the phone pointed at
the floor is sustained too. A held camera on
something that moves so much the frames cannot be lined up (riders flung off a spinning wheel) is the
subject's motion, not the camera's. Sharpness, colour, detail and energy are counted against the rest of
the folder (the share of its stretches each beats), so one camera's footage is not marked down for being
another's; light, exposure and steadiness are counted as they are.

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

Some stretches are left out whatever else they have, each with why: **blurred**, **too dark** (dark with
no lit colour in it: a neon-lit room is not), **blown out**, **shaking**, **whip pan or lost picture**,
and **nothing in it** (so little detail, and no face, that it is a floor, a wall or a pocket).

The best stretch of each shot is kept, and one more for each 8 seconds of it, never two that overlap. They
are ranked by grade with variety weighed in: a moment that looks like one ranked above it (a tiny grey copy
of the frame and its colours, compared), or that comes from a clip already used, waits its turn.

| File | What it is |
| --- | --- |
| `contact.jpg` | the best moments as stills, each with its rank, grade, what it shows (`golden light`, `neon`, `smooth move`, `2 faces`, `a crowd`, `lively`…), the clip and the time |
| `rejects.jpg` | a fair sample of what was left out, each with why, to check nothing good was lost |
| `scout.md` | the ranked list with every grade, and everything left out with why |
| `scout.json` | every moment, its measures and grades; `media reel make` reads it |

`--count` is how many the contact sheet shows (24); `--no-faces` looks for no faces, which is quicker but
grades no one. A 4K clip is read at about five times its length, faces and all, using the machine's video
decoder where it has one.

## Cutting to music

`media reel make SOURCES… REEL.mp4 --music FILE` cuts a reel. SOURCES are footage, scouted first (its
findings kept beside the reel in `REEL-scout/`), or a folder `media reel scout` wrote, used as it is.

1. **The beats.** The music is heard as how suddenly its sound rises, moment to moment (spectral flux). Its
   tempo is the beat length at which that rise most repeats, leaning towards 120 beats a minute as a
   listener does; the beats are the times that best fit both (dynamic programming, after Ellis, 2007). The
   first beat of each bar is the one, of each four, under which the sound rises most.
2. **Where in the music.** On the first beat of a bar, at the earliest stretch near the loudest the music
   gets for the reel's length, past a quiet opening. `--music-from SECONDS` says otherwise.
3. **How long each shot holds.** A whole number of beats, half a second to two: two-beat holds as a rule,
   a bar for the opening shot and for a smooth move, one beat now and then where the music is loud. The
   last shot holds to the first beat of a bar nearest `--length` (30 s), at least a second and a half, while
   the music fades out under it.
4. **Which, in what order.** Only moments graded at least 0.7 of the best are used (at least six): a
   folder short of good moments makes a reel whose shots hold longer, not one padded with weak ones. The
   best moment opens, the best `wide` scene comes second to set the place, and the second best closes.
   Between them the rest in rank
   order, except that no shot follows one from the same clip, or one it looks like, while another will do,
   and a clip used less so far goes first.
5. **Where in each moment.** The stretch the hold needs, around the moment's sharpest frame, inside its
   shot. Footage made at 48 frames a second or more plays a smooth move or a lively moment at half speed.
6. **The framing.** A picture already the reel's shape is shown whole. Otherwise the shot is looked at four
   times a second for faces; when one is seen in most of the looks, the frame is set on it as `media shorts`
   frames a face (a third of the way down; zoomed in on a small face, though no closer than 1.6x, since a
   reel wants the room as well as the person), and when the camera moves, the frame moves with the face,
   from where it was at the shot's start to where it is at its end. The face is followed from look to look
   by where it was and, when the faces slot gives each face's numbers, by whose it is, so someone walking in
   beside it is not taken for it. With no face, the frame goes across to the part of the picture with the
   most in it (edges and colour).
7. **The film.** Each shot is cut, framed and scaled in a pass of ffmpeg and ends on the frame nearest its
   beat, so the cuts stay on the beat; the shots are joined and the music laid under them with a fade in
   and a fade out, made as loud as a phone expects (-14 LUFS). No sound of the footage is kept.

`--aspect` is `9:16` (the default), `1:1`, `4:5` or `16:9`. When most of a 9:16 reel's shots are wide
footage of a scene with people small in it, `make` says so and suggests `--aspect 4:5` (a 9:16 window keeps
a third of each such frame); it never changes the shape unasked. `--script-only` writes the script and stops;
`--preview` also makes a small copy, 540 wide, to send to a phone.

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
- **One face is followed.** A shot of several people is set on one and stays with it; someone who walks in
  front of the camera is not seen coming.
- **No speed ramps.** A shot plays at one speed; slow motion only where the footage was made for it.
- **HDR footage** is shown as recorded, not tone-mapped, since the ffmpeg this runs may not have the
  filters for it: a phone's HDR clip can look flatter than on the phone.
