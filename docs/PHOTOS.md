# Photographs: a collection dated, its people named, and put in order

Most collections of family photographs are thousands of files with camera
names (`DSC01987.JPG`) in folders that say a year, if anything. This puts such
a collection on record where it is, works out when each photograph was taken,
finds the faces in each and groups the ones that look like one person, and
then gives you a page to go through it on: name a group of faces at once,
confirm the faces the engine thinks are someone's with one key each, fix a
date, and copy or rename the photographs into order. Every move can be put
back.

## Getting started

```sh
pip install ".[detection]"                                 # the engine, and what finding faces needs
export CONSTRUCTIVE_MEDIA_DATABASE_URL=postgres://localhost:5432/media
pgpm deploy --database media --yes --package media-image   # once: the tables photographs are kept in

media photos add ~/Pictures/Family          # on record, dated, faces found and grouped
media photos serve                          # the page, at http://127.0.0.1:8790
```

The page comes with the engine; there is nothing else to install. The two
face models (about 26 MB) are downloaded the first time faces are looked for.
`media photos serve --port 8791` serves it on another port, and `--no-open`
leaves the browser alone. On the page you add folders, name faces, confirm
suggestions, fix dates, sort, settle look-alikes, and put any batch back;
everything it does can also be done from the command line, below.

Nothing leaves your machine. The page is served to this machine only, the
photographs stay where they are, and the faces, names and dates are rows in
your own database.

## What happens to a folder

`media photos add FOLDER` does five things, and only what is new is done the
second time:

1. **On record.** Every photograph in the folder and the folders in it is
   added as an asset, as `media ingest` adds any file.
2. **Dated.** When each was taken is read, in this order, and the first that
   answers is kept with where it came from and how finely it is known:

   | From | Says | Example |
   | --- | --- | --- |
   | the camera | the moment, to the second | the date written into the file (EXIF) |
   | the file name | the day or the moment; a year or decade said in words | `IMG_20050612_143005.jpg`, `Marjorie circa 1954.jpg`, `kitchen 1950s.jpg` |
   | a folder | the day, month, year or decade | `1987-12 Christmas`, `Dec 1987`, `Summer 1992`, `1980s` |
   | the file | the day the file was last changed | often only the day it was copied |

   A camera whose clock was never set says the 1980s, or the day it was
   switched on, about everything it took; a scanner says the day of the scan.
   So a camera's or a file name's date more than a year from the year its
   folder names is passed over for the folder's. A date a person gives
   (`media photos date`, or on the page) is kept over all of these.

   The file's own date is only a guess: a scan of an old print says the day
   it was scanned or copied. The page marks it as a guess, it counts as
   undated when looking for photographs to date, and organizing files it
   under `undated` until a better date is found or given.
3. **Faces found.** Each photograph is looked at once by the `faces` model,
   in the whole and, when it is large, in four overlapping quarters, so the
   faces at the back of a family group are found too. Each face is kept with
   its box, five points and its numbers. A face that is small, blurred or
   turned away is kept but marked unclear: it can be named by hand, but it is
   not grouped or guessed at.
4. **Grouped.** The clear faces nobody has named are put in groups that look
   like one person.
5. **Suggested.** Each unnamed face is offered the person whose named faces
   it is most like, if anyone's is close enough.

On one Apple silicon desktop this takes about a twentieth of a second a
photograph, reading the file included: a collection of 20,000 in under half an
hour, once.

## Naming

A person always says who is who. The engine only suggests.

On the page, under **Faces**:

- **Groups** lists the groups, largest first. Name a group and every
  face in it is that person's; click a face that does not belong first to
  leave it out. "Nobody to name" sets a group aside (strangers in a crowd).
- **Suggestions** lists the suggested faces, likeliest first: `Y` yes, `N`
  no, `I` not a face, arrows to move, `Enter` to see the photograph. A "no"
  is remembered and never offered again. "Yes to all shown" names them
  together, after a card says how many and as whom.
- **The photograph** shows a box on every face. Click one to name it, to take
  its name off, or to say it is not a face. `M`, or a drag with Shift held,
  marks a face it missed.

Each named face is kept as an example of that person, and a face is compared
with each of them, not with their average: someone at five and at fifty share
little but their name, and a collection that spans decades has both. So the
more faces you name, across the years, the better the suggestions get.

The same names are the people of `media.personas`, the rows a voice is named
with by `media name`, so a person is one person across photographs and
recordings.

From the command line:

```sh
media faces people                    # who is named, and the groups still to name
media faces name 3 "Ada Lovelace" --new
media faces group                     # group the unnamed faces again
media faces suggest                   # offer them again
media faces find --again              # look at every photograph again (names are kept)
```

## Dates

```sh
media photos dates                    # read every date again, and list where each came from
media photos date "Christmas 87" 1987-12-25
media photos date DSC0042 "Dec 1987"
media photos date DSC0042 --clear     # take back a date a person gave
```

A date is written as finely as it is known: `1987-12-25 18:30`,
`1987-12-25`, `1987-12`, `Dec 1987`, `1987` or `1980s`. The page has the same
box beside each photograph.

## Putting them in order

```sh
media photos organize --into ~/Pictures/In\ order          # show the plan; nothing changes
media photos organize --into ~/Pictures/In\ order --apply  # copy
media photos organize --rename --apply                     # or rename where they are
media photos undo                                          # put the last batch back
media photos undo --list
```

Copying is the default and the safe choice: the originals are not touched,
and a pattern that turns out wrong costs a folder to delete. Renaming renames
each photograph in its own folder, and its record follows it.

A pattern names each photograph. The defaults are
`{year}/{date} {people} {name}` to copy and `{date} {people} {name}` to
rename, which give `2005/2005-06-12 Ada and Ben DSC01987.jpg`.

| Word | Is |
| --- | --- |
| `{year}` | the year, the decade (`1980s`) or `undated` |
| `{month}`, `{day}` | of the date, where it is known that finely |
| `{date}` | the date as finely as it is known: `2005-06-12`, `2005-06`, `2005`, `1980s` |
| `{time}` | `1430`, where the camera gave the time |
| `{people}` | who is in it, left to right, named by a person: `Ada, Ben and Cy`, or `Ada, Ben +3` |
| `{name}` | the file's name now, without its extension, or the date it begins with when `{date}` already says that day |
| `{folder}` | the folder it is in now |
| `{camera}` | the camera that took it |

The extension is kept. Two photographs that would get one name are numbered
(`... (2).jpg`), and a file is never written over. `--who NAME` and `--match`
narrow it to one person's photographs, or one folder's.

Each `--apply` is one batch, kept in `media_image.moves`. `media photos undo`
renames a rename back, and removes a copy only while it is still the file that
was copied: a copy someone has since edited is left where it is.

## Sorting: from a pile to a collection

Organizing copies or renames everything at once, by a pattern. Sorting is the
other way, for a collection gone through over weeks: each photograph is
*done* once a person has gone through it (its faces named or set aside, its
date set or let be), and a done photograph is moved into one sorted folder
under a name that lasts:

```
Sorted/
  1954/1954-Margie-51aa09e2f3.jpg
  2005/2005-04-09-Ada-Ben-Cy-+2-9f2c41ab07.jpg
  undated/undated-Dee-0e7d22c1a9.jpg
Duplicates/
  2005/2005-04-09-Ada-Ben-Cy-+2-9f2c41ab07.jpg     the same photograph, kept twice
```

- **The date**, as finely as it is known: `2005-04-09`, `2005-04`, `2005`,
  `1950s`, or `undated`. A file's own date is not a date here.
- **Who is in it**, left to right: up to three first names, then how many
  more. A person's name in files is the first word of their name unless they
  are given another (`media photos short "David Example" David-D`, or on the
  People page), so two Davids can be told apart.
- **Its id**: the first ten characters of the file's hash when it was first
  seen. It never changes, even when the file does, so a sorted photograph
  that is moved, renamed by hand or turned the right way up by another
  program is found again by the id in its name when its folder is added.

What is not sorted is still to do. The other files of a sorted photograph
(the same bytes in another folder) are moved into `Duplicates` beside the
sorted folder, to be looked over and deleted by a person; nothing is deleted.
A sorted photograph whose people or date change is renamed where it is.

```sh
media photos done --ready                 # every photograph whose clear faces are all named or set aside
media photos sort ~/Pictures/Family/Sorted          # the plan; nothing changes
media photos sort ~/Pictures/Family/Sorted --apply  # moved, as one batch
media photos undo                         # put back, sorts and set-aside files too
```

On the page, **Sort** lists what is ready, what is done, what still has faces
to name and what has no date, each with the name it would get, and sorts what
is chosen or everything done in one batch. In a photograph, **Done** (or Enter)
marks it gone through and goes on to the next; nothing moves until it is
sorted. Every sort is shown on a card first: where the files will go, under
what names, and what will be left alone. "Sort each photograph as soon as it
is marked Done" (Sort & move, Folders and sorting) makes Enter move the file
there and then, with Undo in the message that says so.

### Look-alikes: one picture kept more than once

A print scanned twice, a copy made smaller to email, a JPEG saved from a
TIFF, the same photograph with a date written on it: the files differ, so no
hash finds them. `media photos alike --find` finds them by how they look:

1. **A fingerprint.** Each photograph is made tiny (9 by 8, grey) and each
   pixel compared with its neighbour: 64 answers that hardly change however
   it was resized, saved or lightened. They are kept for every quarter turn,
   so a copy scanned on its side is found too.
2. **Its edges.** Pages of text, or portraits against one studio backdrop,
   have alike fingerprints too. So each close pair is compared again by its
   edges, larger, allowing a small shift for a different crop: the same
   picture lines up, a different page does not.

A pair whose fingerprints are close and whose edges line up well is **sure**;
one less close is **maybe**, for a person to look at. Every set comes with
its best copy starred and why: the most pixels, the least squeezed, TIFF or
PNG over JPEG, the sharpest at one size, a camera's date, the most names. A
set whose copies differ a little (a caption, writing, a crop) says so, and is
never settled without a person choosing, because the copy with the writing
may be the one to keep.

Keeping a copy gives it every name, date and done mark of the others, and
takes the others off record. Their files go into a folder or the trash, a
choice made each time. A file set aside is remembered by its hash, so if it
turns up again it is a copy of the one kept, not a new photograph. If a copy
set aside was sorted and the one kept was not, the one kept takes its place
in the sorted folder. "Not the same photo" is kept too, and never asked again.

```sh
media photos alike --find                              # list the sets, sure first, the best copy starred
media photos alike --keep-sure --aside ~/Pictures/Duplicates   # keep the starred copy of every sure set
media photos alike --keep-sure --trash                 # the same, the others to the trash
media photos empty ~/Pictures/Duplicates --apply       # to the trash: only files that are copies kept elsewhere
media photos undo                                      # put any of it back
```

On the page, **Look-alikes** shows each set side by side: click a copy (or
press `1`–`9`) to keep it, `Enter` to settle the set, `K` if they are not the
same photograph. "Keep the best of every sure set" does the lot at once, and
"Empty the duplicates folder" moves to the Trash only files that are copies
of a photograph kept elsewhere, each checked by its hash. Each of these shows
a card first, with the files named and where they will go.

### Keeping what people said

The names, dates and done marks people give are the only part that cannot be
made again: faces are found the same way every time, and their numbers,
groups and suggestions are worked out from them. `media photos export FILE`
writes all of it to one file, a line for each photograph, known by its whole
file's hash, so duplicates share a line and a moved file is still found.
`media photos import FILE`, after `media photos add`, puts it back on any
machine and in any database: each name goes to the face found in the same
place, or is drawn where none is.

## The page

`media photos serve` serves it at `http://127.0.0.1:8790` and opens it. It is
light or dark as the machine is; `?` lists its keys, and `⌘K` (Ctrl-K) lists
everything the page can do, to search and choose. Should the engine stop, the
page says so and carries on when it is started again.

The header says how far the collection is (how many of the photographs are
sorted) and holds the five parts of the page:

- **Photos**: every photograph in the order it was taken, however many there
  are; only those on screen are drawn, from small copies made once. One
  photograph fills the window, with a strip of the rest under it: `←` `→` go
  through them (Home and End for the first and the last), Enter is done, `T`
  sets the date, `D` opens what is known of it
  (its people, the name sorting would give it, its file). `G` is the grid:
  click, Shift-click or ⌘/Ctrl-click to select, and what is selected is dated,
  marked done or sorted together. A date with `?` after it came from a folder
  or the file, not the camera. A number on a photograph is how many of its
  faces are not named yet; a ✓ is done, a double ✓ sorted. **Filter** (`F`)
  narrows them to a person, a year, a folder, the undated, those with faces
  to name, or what is not sorted yet.
- **Faces**: the groups to name and the suggestions to confirm, as above.
- **People**: everyone named. Open one to change their name, or what they are
  called in file names, by clicking it; to see every face of theirs; and to
  go to their photographs.
- **Sort**, as above.
- **Look-alikes**, as above: each set side by side, the best copy starred,
  kept a key at a time or every sure set at once, the rest to a duplicates
  folder or the Trash.

**Sort & move**, in the header on every part, is everything that touches
files or the whole collection: mark the ready photographs done, sort
everything done, copy or rename by a pattern (the same as `media photos
organize`), look for look-alikes, keep the best of the sure sets, empty the
duplicates folder, add a folder (`media photos add`), look for faces in what
has not been looked at, read the dates again, export and import what people
said, and show the sorted folder in the file manager.

Nothing there moves a file at once. Each opens a card that says, before
anything is done, what will happen in a sentence, the files and where each
goes, what will not happen (nothing is deleted, nothing is written over), and
how it is undone; a folder is typed or chosen with the system's own dialog,
and a path that cannot be used is refused in words there. What was done is
then said in a message with **Undo** and a button that shows the folder.
**History and undo** lists every batch ever moved, copied or renamed, and
puts any of them back, after asking again.

What takes long (adding a folder, looking for faces, looking for look-alikes)
goes on while the page is used, and says how far it is at the foot of the
window.

The address says which part is open (`#photos`, `#faces`, `#people`, `#sort`,
`#alike`), and `#photo/ID` opens one photograph over the rest.

It is served on 127.0.0.1 only and answers only to a browser that asks for it
by that name. Every change it makes carries a token the page was given when it
was served, so no other page open in the same browser can make one. It shows
in the file manager only a photograph on record, the folder one is in, or a
folder it put files in.

The page is built from `apps/pages/src/photos` (`pnpm --filter pages
build:page photos`) into the package, which carries the built files; nothing
is fetched from anywhere when it is served.

The small copies and cut-out faces are kept in the work folder
(`photos/thumbs` and `photos/faces`) and can be deleted at any time.

## Models

The `faces` slot ([adapters](./ADAPTERS.md#faces)) is filled by `onnx`:
OpenCV's YuNet finds faces (MIT) and its SFace puts each into numbers
(Apache-2.0), both run through ONNX Runtime. They are downloaded once, about
40 MB, and checked against a pinned hash ([models](./MODELS.md#faces-who-is-in-a-photograph)).

Better models exist. InsightFace's are the best known, and their code is MIT,
but their weights are for non-commercial research only, so they can only come
in as a plugin. Faces found by two models are never compared: each model's are
grouped and suggested apart, and `media faces find --again --adapter NAME`
looks at everything with another.

## The schema

`media-image` (`media_image`) depends only on `media-core`.

| Table | Holds |
| --- | --- |
| `photos` | Each photograph's size the right way up, its camera, when it was taken with how finely and from what, and when it was looked at for faces |
| `faces` | Every face: its box and points as shares of the photograph, its numbers and the model they are in, whether it is clear, whose it is (only ever set by a person), whose the model thinks it is and how alike, who a person said it is not, its group, and whether it was set aside |
| `moves` | Every file copied, renamed, sorted or set aside, by batch, and when it was put back |
| `copies` | Every file a photograph was found as, with its whole hash |
| `people` | What a person is called in file names, where it is not their first name |
| `alike` | Pairs of photographs that look like one picture: how alike, whether sure, and what a person said |
| `merged` | Files set aside for a better copy, by hash, and the copy kept |

`photos` also keeps each photograph's whole hash, its lasting id, when it was
done, the folder it was sorted into, its fingerprint and its sharpness.

## What it does not do yet

- **Write dates into the files.** A date is kept in the database and used to
  name copies; the EXIF in the files is not changed.
- **HEIC.** Photographs from recent iPhones are put on record but not read;
  Pillow cannot open them without a plugin whose library is LGPL.
- **Heavy crops.** A copy cut down to one face from a group, or a collage,
  is not found as a look-alike: its fingerprint is of a different picture.
