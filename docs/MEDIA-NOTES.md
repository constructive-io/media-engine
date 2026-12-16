# Media notes

A small JSON file beside a picture, a recording or a video that says what the file is, what it was made from,
and what people and models have said about it: who is in it, who is speaking, what is seen, where a good crop is,
where the camera should not look, which moment makes a good opening, how a cut was rated and what was wrong with
it. Spec `media-notes/1`.

```sh
media notes harbour-talk.mov                     # what is true of it now, in plain words
media notes harbour-talk.mov --log               # every note, oldest first
media notes add harbour-talk.mov speaker --when 1:00-2:10 --who "Ada Example"
media notes add harbour-talk.mov look --when 5:00-6:00 --box 0,0,0.2,1 --sign - --why "a private screen"
media notes add short-01.mp4 verdict --value '{"value": "keep", "stars": 4}'   # and onto the footage it came from
media notes find footage/ --who ada --kind speaker
media notes trace short-01.mp4                   # what it was made from, and what was made from it
media notes merge footage/                       # fold a sync service's conflicted copies back in
media notes check footage/                       # every notes file held to this spec
media notes index footage/                       # mirrored into the database, when there is one
```

The file is the record. It travels with the media (a synced folder, a drive, a copy to someone else), any
program can read it without the engine or its database, and the engine's tables are an index of it that can be
built again from the files.

- [Principles](#principles)
- [The file](#the-file)
- [Subject: which file this is](#subject-which-file-this-is)
- [Origin: what it was made from](#origin-what-it-was-made-from)
- [Notes](#notes)
- [Groups and clocks](#groups-and-clocks)
- [Kinds](#kinds)
- [Notes about an edit, and how they flow back](#notes-about-an-edit-and-how-they-flow-back)
- [Reading: the current view](#reading-the-current-view)
- [Writing safely](#writing-safely)
- [Privacy](#privacy)
- [How existing recognition maps to notes](#how-existing-recognition-maps-to-notes)
- [How the engine uses them](#how-the-engine-uses-them)
- [Implementations and conformance](#implementations-and-conformance)
- [Decided, and left for later](#decided-and-left-for-later)

## Principles

1. **Beside the file, in plain JSON.** It goes where the file goes, and needs nothing to read.
2. **Content is identity.** A file is known by its hash. Paths and names are hints, so a moved or renamed file
   keeps its notes, and a cut names the footage it came from in a way that finds it again.
3. **A log, not a record.** Notes are appended. A change of mind is a new note that replaces or withdraws an old
   one, so nothing anyone said is lost, and a model can be taught from what people corrected.
4. **Every note says who said it and how sure.** People outrank models. A newer note from a person outranks an
   older one.
5. **Everything has a place in time and in the picture.** Times are in the file's own clock. Places are fractions
   of the picture as it is displayed, so they survive resizing.
6. **Open.** Any kind of note can be added. Readers keep and skip kinds they do not know. The spec defines a core
   set so tools agree on the common ones.
7. **Hints both ways.** "Look here", "keep this out of frame", "cut here", "never use this" are notes of one shape,
   with a sign.
8. **What is said of an edit reaches the footage.** A note on a cut is copied, in the source's clock and frame, to
   every file the cut was made from, so the next cut from that footage knows.
9. **The database is an index.** The engine mirrors notes into `media.notes` for questions across many files, and
   can rebuild the table from the files.

## The file

### Name and place

- **`<the whole file name>.media-notes.json`**, in the same folder: `harbour-talk.mov.media-notes.json`,
  `talk.mp4.media-notes.json`, `1990-07 lake 04.jpg.media-notes.json`. The extension stays in, so `talk.mp4` and
  `talk.mov` never share notes. The suffix is unusual on purpose: `find . -name '*.media-notes.json'` finds them all.
- **A group of files** (a take: several cameras and microphones recorded together; an album) has one file of its
  own, `<name>.<kind>.media-notes.json`: `panel.take.media-notes.json`, in the folder that holds most of its
  members. It lists them with their hashes and offsets ([Groups and clocks](#groups-and-clocks)) and holds notes
  in the group's own clock.
- **Where a folder cannot be written to**, the notes go in the engine's store, by hash:
  `~/.constructive-media/notes/9f/qh1-9f2c….media-notes.json` (`<home>/notes/<first two digits>/<scheme>-<digits>`,
  the hash's colon written as a dash so every file system takes the name). A group with a hash is kept there the
  same way (`set-….media-notes.json`). Readers look beside the file first, then in the store, and read both.

### Top level

```jsonc
{
  "spec": "media-notes/1",
  "subject": { … },      // which file this is about
  "origin":  { … },      // what it was made from; left out for an original
  "people":  { … },      // optional: names for the people it mentions, for readers with no database
  "notes":   [ … ]       // the log, oldest first; empty at first
}
```

A key this version does not know is kept by every writer and skipped by every reader, at every level. A reader of
`media-notes/1` refuses a file that says another version, and says which.

## Subject: which file this is

```jsonc
"subject": {
  "kind": "video",                  // video | audio | photo | take | album | other
  "name": "harbour-talk.mov",       // as last seen: a hint
  "bytes": 48213337088,
  "hash": "qh1:d6afda1a…",          // the engine's quick hash
  "sha256": "…",                    // optional: the whole file, when someone paid for reading it
  "dropbox_hash": "…",              // optional: a sync service's own content hash, known without downloading
  "seconds": 1812.43,               // video and sound
  "size": [3840, 2160],             // pixels as displayed, rotation applied
  "rate": 23.976,                   // frames a second
  "taken": { "at": "2026-01-01T18:40:00-08:00", "from": "camera" },
  "first_seen": "2026-01-02T08:00:00Z"
}
```

- **`qh1:`** is `ingest.quick_hash`: sha256 of the size in decimal, the first MiB, and the last MiB when the file
  is over 2 MiB. It costs the same for a 50 GB file as for a short clip, and it is the same as
  `media.assets.content_hash` with `qh1:` in front, so the two join. It answers "have I seen this file", not "was
  it tampered with".
- **`set:`** names a group: sha256 of its members' hashes, sorted, one to a line.
- A subject needs `hash`, or, while the hash is not known, `dropbox_hash` or `name`. A file kept only in the cloud
  is never read to be hashed: its notes file is started from its name and size, and the hash is filled in once the
  file has been read for anything else. Until then a match is by name and size and counts as unsure.
- **A file changed in place** (its hash is not the one its notes name) does not inherit the notes. The old notes
  file moves to the store under the old hash, and a new one starts with
  `"origin": {"made_by": "changed in place", "from": [{"hash": "<old>", "role": "previous"}]}`.

## Origin: what it was made from

```jsonc
"origin": {
  "made_by": "media shorts render",       // the command a person would run
  "engine": "constructive-media 0.31.0",
  "at": "2026-01-02T08:41:00Z",
  "recipe": { "conv": "short-01.conv", "conv_hash": "sha256:…", "seed": 1205,
              "variation": { "aspect": "9:16", "look": "card" } },
  "from": [
    { "hash": "qh1:d6af…", "name": "harbour-talk.mov", "role": "picture",
      "spans": [ { "src": [1130.12, 1138.18], "out": [0.00, 8.06] },
                 { "src": [1148.20, 1150.20], "out": [8.06, 10.06] } ],
      "frame": [0.21, 0.00, 0.56, 1.00] },
    { "hash": "qh1:5d42…", "name": "lav-ada.wav", "role": "sound",
      "spans": [ { "src": [412.30, 420.36], "out": [0.00, 8.06] } ] }
  ]
}
```

- `spans` pair a stretch of the output (`out`) with the stretch of the source it shows (`src`), so any time in the
  output can be traced back. When the two differ in length (a stretch slowed or sped), times map in proportion.
- `frame` is the part of the source picture the output shows, `[x, y, w, h]` in fractions of the source. When the
  crop moves (a face followed), it is keyframed by output time, `[{"out": 0.0, "box": […]}, …]`, read in a straight
  line between keys.
- `path` (optional) is where the source was when the output was made: a hint for finding it again.
- Roles: `picture`, `sound`, `music`, `caption`, `overlay`, `reference`, and `previous` for a file changed in
  place. A file used for its picture and its sound is listed once for each.
- The same facts are in the engine's `media.derivations` and `media.derivation_sources`. The file is the copy that
  travels.

## Notes

### The envelope

Every note has the same fields; `value` holds what its kind says.

```jsonc
{
  "id": "01JG7Q3W5Y…",                // a ULID: unique, and sorts by when it was made
  "at": "2026-01-02T09:12:44Z",       // when it was said (RFC 3339, with a zone)
  "by": "person:ada",                 // who said it
  "kind": "interest",                 // what it is about
  "when": [19.4, 26.0],               // optional: a span in the subject's clock; one instant is [t, t]; none = the whole file
  "where": { … },                     // optional: a place in the picture
  "who": ["persona:ben-example"],     // optional: the people it is about
  "value": { "rank": 1 },             // what it says, by kind
  "sign": 1,                          // optional: 1 do, look here, good; -1 don't, keep out, bad
  "sure": 0.8,                        // optional: 0 to 1; a person is 1 unless they say otherwise
  "why": "Ben is the one talking",    // optional, in words
  "context": { … },                   // optional: the decision of an edit it is about
  "via": { … },                       // optional: copied from a note on another file
  "replaces": ["01JG7P…"],            // optional: the notes this one replaces
  "withdraws": ["01JG7N…"]            // optional: notes taken back with nothing in their place
}
```

### Who said it: `by`

| Form | Means | Counts as |
| --- | --- | --- |
| `person:<id>` | a person | always above a model |
| `model:<name>@<version>` | a model's output: `model:faces@2`, `model:diarize@1` | ranked by `sure` (0.5 when it does not say) |
| `rule:<name>@<version>` | a fixed check: `rule:loudness@1` | as a model |
| `engine:<command>` | a fact the engine recorded while working: `engine:transcript` | as a model, sure 1 |
| `app:<name>` | an app saying it on someone's behalf, with `"for": "person:<id>"` | as that person when `for` is set, else as a model |

`media notes add` writes `person:` and the id in `CONSTRUCTIVE_MEDIA_PERSON`, or `person:me` when it is not set.

### Places in the picture: `where`

Fractions of the picture as displayed, rotation applied: `0,0` is the top left, `1,1` the bottom right.

```jsonc
{ "box": [x, y, w, h] }                          // a rectangle
{ "point": [x, y] }                              // a spot: eyes, the thing to centre on
{ "track": [ { "t": 19.4, "box": […] }, … ] }    // a box that moves, in order of t; read in a line between keys
{ "crop": { "aspect": "9:16", "box": […] } }     // a frame for a given shape
{ "face": "face:<id>", "box": […] }              // a face the engine found, with the box it had
```

One place to a note. A `face` names a face in the engine's database (`media_image.faces`); it may stand alone, but
is written with the box it had, so a reader with no database still knows where it is. In a take, `camera` says
which camera the place is on: `{ "camera": "qh1:…", "box": […] }`.

### People: `who`

- A person is **`persona:<slug>`**: the slug of `media.personas`, the same person whether they are named in a
  photograph (`media faces name`), heard in a recording (`media name`) or followed in a short (`follow:NAME`).
  One person is one id everywhere.
- Someone the engine grouped but nobody has named is **`cluster:<id>`** (`cluster:faces-…` for a group of faces,
  `cluster:voice-…` for a voice). Naming them is a note that `replaces` the cluster's notes; nothing is rewritten.
- `people` at the top level maps ids to names for readers with no database: `{"persona:ada-example": "Ada Example"}`.
  These are names of real people in a real file: see [Privacy](#privacy).

## Groups and clocks

```jsonc
"subject": { "kind": "take", "name": "panel", "hash": "set:7f7f…",
  "members": [ { "hash": "qh1:34c2…", "name": "wide.mov",    "role": "camera", "offset": 0.0 },
               { "hash": "qh1:2a8b…", "name": "tight.mov",   "role": "camera", "offset": 4.5 },
               { "hash": "qh1:5d42…", "name": "lav-ada.wav", "role": "lav",    "offset": -12.84,
                 "person": "persona:ada-example" } ] }
```

- `offset` is the member's time 0 in the take's clock: the seconds added to the member's own time to reach the
  take's (`media.take_assets.offset_s`, what `media sync` found). A note at take time `t` is at the member's
  `t - offset`.
- A note whose `where` names a `camera` applies to that camera alone.
- A reader looking at one file also reads every group file beside it, in the folder above it, and in the store
  that lists it as a member, each note put in the file's clock. A stretch that falls before the member began is
  cut to its start, and one wholly before it is left out.

## Kinds

Every kind can carry `when`, `where`, `who`, `sign`, `sure` and `why`. What `value` must hold is checked; more may
be added.

**Who and what is there**

| kind | value | for |
| --- | --- | --- |
| `person` | `{"seen": true}`, `{"heard": true}`; needs `who` | someone on screen or heard, with where |
| `speaker` | `{}`; needs `who` and `when` | who is talking, line by line |
| `object` | `{"label": "robot arm", "count": 2}` | a thing seen, from a detector or a person |
| `scene` | `{"label": "stage"}` or `{"place": "a harbour"}` | where it is, what sort of shot |
| `words` | `{"file": "talk.words.json", "hearing": "sha256:…"}` | a pointer: the words stay in their own file |
| `topic` | `{"label": "boats"}` | what a stretch is about |
| `tag` | `{"label": "anything"}` | free-form |
| `description` | `{"text": "…"}` | a sentence or two, for search and for the editor |
| `date` | `{"at": "1990-07", "from": "a letter"}` | a photograph's date as a person fixed it |

**Where to look**

| kind | value | for |
| --- | --- | --- |
| `interest` | `{"rank": 1}` | the most interesting thing or person to look at here; `sign: -1` the least |
| `look` | `{}`; needs `where` or `who` | frame on this (`1`) or keep it out of frame (`-1`) |
| `crop` | `{"aspect": "9:16"}`; needs `where.box` | a good frame for this shape; `-1` a known bad one |
| `still` | `{"use": "thumbnail"}`; needs `when` | a good single frame: thumbnail, cover, poster |
| `camera` | `{"camera": "qh1:…"}` | in a take: show this camera here (`1`) or not this one (`-1`) |

**Where to cut**

| kind | value | for |
| --- | --- | --- |
| `moment` | `{"label": "opening"}`: `opening`, `ending`, `highlight`, `laugh`, `quote`, `reaction`, or any word | a stretch worth using for that; `-1` one to stay away from |
| `cut` | `{"at": "in"}`, `"out"` or `"any"`; needs `when` | a good (`1`) or bad (`-1`) place to start or end |
| `avoid` | `{"reason": "off-record"}` | never use this stretch; with `who`, never show this person |
| `quality` | `{"aspect": "sound", "level": "bad"}`: `sound`, `focus`, `shake`, `light`, `noise`, `wind`, `words` | the stretch is poor |
| `filler` | `{"word": "um"}` | a filler, for edits that cut them |

**What people made of an output**

| kind | value | for |
| --- | --- | --- |
| `verdict` | `{"value": "keep" \| "maybe" \| "kill", "stars": 1-5, "reasons": ["weak opening"]}` | a rating of the whole file |
| `pair` | `{"better": "qh1:…", "worse": "qh1:…"}` | which of two cuts of one moment is better; written on both |
| `correction` | `{"what": "frame" \| "camera" \| "span" \| "caption" \| "sound" \| "look" \| …, "was": …, "should": …}` | an edit was wrong, and how it should be |
| `posted` | `{"where": "…", "url": "…", "at": "…"}` | the file went out |
| `result` | `{"views": 1200, "watch": 0.62, "at": "…"}` | how it did after |

**What a person thinks of it, and what the file says of itself**

| kind | value | for |
| --- | --- | --- |
| `rating` | `{"stars": 1-5}` | how good a file is, or a stretch or a place in it; `why` says why |
| `comment` | `{"text": "…"}` | something a person has to say about it, on the whole file or a stretch or a place |
| `metadata` | `{"source": "exif" \| "container" \| …, "fields": {…}}` | what the file says of itself, copied out so a reader needs no library |

- A file has **one rating at a time, and each stretch of it one of its own**: a later rating of the whole file
  takes the place of an earlier, and a later rating of a stretch takes the place of an earlier where they overlap.
  The two are different questions, so a three-star video keeps its five-star minute, and both are weighed when a
  cut is picked. A `moment` is the same: one said of the whole file leaves those said of its stretches. The stars
  of a place in the picture (`where`) are a question of their own too, apart from the file's and from another
  place's. There is no rating of no stars: `withdraw` it. A `rating` is a person looking through
  their own files; a `verdict` is the judgment of a cut the engine made, and says keep or kill.
- **Comments stand together.** Each is its own question, so a later one never overrules an earlier, whatever each
  says and wherever it is put; take one back with `withdraw`, or change it with `replaces`. A comment must say
  something: text of nothing but spaces, tabs and line ends is refused.
- **`metadata`** is written by `media notes metadata FOLDER|FILE` as `engine:metadata`, one note for each `source`.
  `exif` is a photograph's (read with Pillow when it is installed): `width`, `height`, `make`, `model`, `lens`,
  `taken` and `changed` (the camera's clock, `2026-01-01T16:20:05`, with `zone` when the camera wrote one),
  `exposure` (seconds), `aperture`, `iso`, `focal_length`, `focal_length_35mm`, `exposure_bias`, `flash`,
  `white_balance`, `orientation`, `software`, `artist`, `copyright`, `description`. `container` is a recording's or
  a video's (read with `ffprobe`): `seconds`, `format`, `video_codec`, `width`, `height`, `audio_codec`,
  `sample_rate`, `channels`, and the tags it carries (`taken`, `make`, `model`, `software`, `title`, `artist`,
  `album`, `description`, `copyright`). More fields may be added, and a field the file does not say is left out.
  **Where it was taken is left out** unless asked for (`--gps`, written as `gps`): a notes file goes where its
  file goes, and to whoever it is sent to. Facts of your own go in a kind of your own (`x-…`).

**Permission and privacy**

| kind | value | for |
| --- | --- | --- |
| `permission` | `{"ok": true \| false \| "ask", "for": "public" \| "private"}`; needs `who` | may this person be shown |
| `private` | `{"level": "house" \| "no-ai" \| "never-post"}` | limits on use; a level a reader does not know is the strictest |

**Taking back**

| kind | value | for |
| --- | --- | --- |
| `withdraw` | `{}`; needs `withdraws` | notes taken back with nothing in their place |

A note with `withdraws` says nothing else: it is never itself part of the current view, whatever its kind. Writers
use the kind `withdraw` for it.

**Kinds of your own** are written `x-<owner>-<name>` (`x-example-merch`). Any other kind is accepted, kept and
skipped, and `media notes check` points it out.

## Notes about an edit, and how they flow back

### Context: the decision being judged

```jsonc
{ "kind": "correction", "by": "person:ada", "when": [3.2, 9.0],
  "value": { "what": "frame", "was": "follow:persona:ada-example", "should": "follow:persona:ben-example" },
  "why": "the frame follows the wrong person; Ben is talking",
  "context": { "conv": "short-01.conv", "line": 14, "decision": "frame", "recipe": "sha256:…" } }
```

`context.decision` names the editor's choice it is about: `span`, `opening`, `ending`, `camera`, `frame`,
`aspect`, `look`, `sound`, `caption`, `music`, `order` or `length`. That is what tells the engine which choice was
wrong, not only that the cut was.

### Carried back to the sources

A note added to a file with an `origin` is copied to each source the note touches: put in the source's clock (by
`spans`) and frame (by `frame`), and marked with where it came from:

```jsonc
{ "kind": "look", "sign": -1, "who": ["persona:ada-example"], "when": [1133.32, 1138.18], "by": "person:ada",
  "via": { "from": "qh1:<the cut>", "note": "<the note's id>", "mapped": "origin.spans" } }
```

| On the output | On each source |
| --- | --- |
| `verdict` keep or kill | `moment` `{"label": "cut", "verdict": …, "stars": …, "reasons": …}`, `sign` 1 or -1, over the stretches used; a maybe is not carried |
| `pair` | `moment` `{"label": "pair", …}`, 1 on the better cut's sources and -1 on the worse's, half as sure |
| `correction` frame | `look`: 1 for what it should have been, -1 for what it was; `follow:<person>` becomes `who`, a place becomes `where` |
| `correction` camera | `camera`: 1 for `should`, -1 for `was` |
| `correction` span (`was` and `should` as [start, end] in the output's clock) | `cut` hints at each end that moved: 1 where it should be, -1 where it was; a time outside the cut is carried past the nearest stretch |
| `avoid`, `camera`, `crop`, `cut`, `filler`, `interest`, `look`, `moment`, `object`, `permission`, `person`, `quality`, `rating`, `scene`, `speaker`, `still`, `topic` | the same kind, mapped |
| anything else (`description`, `words`, `date`, `tag`, `comment`, `metadata`, `posted`, `result`, `private`, other corrections, kinds of your own) | stays on the output |

- Only `picture` and `sound` sources are written to. A note about the picture (`camera`, `crop`, `interest`,
  `look`, `object`, `scene`, `still`, `person` seen, `quality` of focus, shake or light) goes only to picture
  sources; one about the sound (`filler`, `person` heard, `quality` of sound, noise or wind) only to sound sources;
  the rest to both. A file used for both gets one copy.
- A note's span becomes one note for each stretch of a source it falls on: a cut that jumps in the source splits it.
  Stretches one after the other, the next starting no more than 3 s after the last ends, are one stretch, so a
  short of many lines makes a note or two on its footage, not one a line.
- A place maps through the source's frame at the middle of the note's span. A `face` is the output's own and is
  not carried; a `look` or `crop` that cannot be placed is not written.
- A copy keeps the original's `at`, `by`, `who`, `sign`, `sure`, `why` and `context`, and gets a new id.
- Withdrawing the note on the output withdraws its copies: a `withdraw` note goes to each source, naming the
  copies there. A note that replaces one replaces its copies the same way.
- A copy on a file that was itself made from others is carried on, as far back as the files' origins go.
- A source is looked for at its `path`, then by name beside the output and in the folders given (`--near`). One not
  found gets its copy in the store under its hash, and is found there when its notes are read.

### A script that is not made yet

`media shorts edit SHORT.conv` takes notes on a cut before there is a file of it, so before there is an `origin`
to carry anything back by. Each note says where it is meant to stand:

- **On this cut only.** The note goes in the notes file beside the script, `short-01.conv.media-notes.json`, whose
  subject is the script by name (`{"kind": "other", "name": "short-01.conv"}`) and has no hash: a script changes
  with every edit, and its notes are still its notes. That file has no `origin`, so nothing in it is carried
  anywhere, and a short rendered later starts a notes file of its own. `when` is where the piece was in the cut
  as it was laid then (line after line; none for a line that was dropped).
- **On the footage.** The note is written straight into the recording's own notes, `when` being the stretch of
  the recording the line uses (of a take: on the camera the line is seen through and the recording it is heard
  through, each in its own clock). It is a note on the recording like any other, with no `via`: there is no cut
  to name. The whole recording turned down is a `moment` `{"label": "pick"}`, `sign` -1, with no `when`.

Both carry `context`: the script, the line and the decision.

```jsonc
{ "kind": "moment", "by": "person:ada", "when": [3.0, 5.5], "value": { "label": "pick" }, "sign": -1,
  "why": "she trails off here",
  "context": { "conv": "short-01.conv", "line": 13, "decision": "ending",
               "source": "../talk.mp4", "src": [10.0, 12.5] } }
```

A thumb is a `moment` `pick`, 1 or -1, with the comment as its `why`; a comment alone is a `comment`. On a
cut-only note `context.source` and `context.src` name the recording as the script names it and the stretch of it
(in the script's clock) the note was said of: lines move and are trimmed, so the page finds a note's piece again
by that stretch, and by `line` only when there is none.

## Reading: the current view

To know what is true now, a reader:

1. **Drops** notes withdrawn, and notes replaced by a later one (later by `at`, then by id), and the copies of
   either (`via.note`). A model, a rule or the engine cannot withdraw or replace what a person said; that withdraw
   is ignored. Notes carrying `withdraws` are not themselves part of the view. Taking back a withdrawal is done
   by saying the thing again.
2. **Groups** the rest by the question they answer: the kind, the camera in `where`, and what that kind is about:

   | kind | the same question when the same |
   | --- | --- |
   | `person` | `who`, and which of `seen`/`heard` it says |
   | `speaker`, `scene`, `words`, `description`, `date`, `filler`, `verdict`, `result` | (the kind alone) |
   | `object`, `topic`, `tag`, `moment` | `value.label` |
   | `interest` | `value.rank` (1 when not given) |
   | `look`, `avoid` | `who` |
   | `crop` | `value.aspect` |
   | `still` | `value.use` |
   | `camera` | `value.camera` |
   | `cut` | `value.at` |
   | `quality` | `value.aspect` |
   | `pair` | the two cuts, either way round |
   | `correction` | `value.what` |
   | `posted` | `value.where` |
   | `permission` | `who` and `value.for` |
   | `private` | `value.level` |
   | any other kind | `who` |

3. **Ranks** each group: a person (or an app speaking for one) above any model, rule or engine; between people the
   newer; between the others the surer (0.5 when a model does not say, 1 for the engine), then the newer; then the
   later id. A note loses only where it overlaps a note ranked above it **that says something else** (its `sign`,
   `value`, `where` without the camera, or `who`). Two notes that agree both stand. A note about the whole file
   runs from minus to plus infinity; one that loses part of its span stands over the rest, and an instant inside a
   disputed stretch goes.
4. **Keeps the disagreements**: each loss, with the winner, the loser and the stretch. A model people keep
   overruling in one kind is something to learn from.

`notes.view(notes, when=(a, b), kinds=[…])` in the engine, and `view(file, {when, kinds})` in the TypeScript
package, give the notes that stand (with the stretches they stand over), those overruled and by what, those
withdrawn or replaced, and the disagreements. `notes.gather(file)` first collects every note about a file: beside
it, in the store, and in each group it belongs to.

## Writing safely

- **Append only.** A change is a new note that replaces the old. Writers never reorder, edit or drop notes, and
  write back keys they do not know as they were read.
- **One writer at a time.** A writer takes `<file>.lock`, a folder (making one is atomic), waits up to 10 s for
  another to finish, and takes a lock older than 60 s as left by a writer that died.
- **Atomic.** The whole file is written to a temporary file beside it, flushed, and renamed over it. Each note is
  written on a line of its own, so a change to the file reads as lines added.
- **Conflicted copies.** A sync service that saw two writers at once leaves a copy, such as
  `talk.mp4.media-notes (Ada's conflicted copy 2026-01-02).json` (Dropbox writes the parenthesis before the last
  extension), or `talk.mp4 (… conflicted copy …).media-notes.json`. `media notes merge FOLDER` folds each into its
  file: every note of both once by id, in order of `at`; what the copy's subject knows that the file's does not is
  taken. Then the copy is removed: the one case where a notes writer deletes a file, and only a notes file.
- **Small.** A notes file stays under 1 MiB; a write that would pass it is refused. Bulky machine output (a box
  every frame, every word, face numbers) stays in the database or a file of its own that a note points to
  (`value.file`). A detector writes a summary: what, how many, over which stretches.
- **Nothing downloaded.** Writing notes for a file kept only in the cloud reads nothing of it: name and size come
  from the file system.

## Privacy

Notes files hold a household's data: people's names, who may be shown, opinions of them. They live in private
folders. The engine never uploads them, and a file copied to someone else goes without its notes unless that is
asked for. Engine code, tests and documents use made-up people only.

## How existing recognition maps to notes

The engine already finds people and things, each command keeping what it found in tables shaped for itself. Notes
are the one shape all of it can be said in, beside the file, and the one place where a person's word in one
command reaches every other. `constructive_media.notes.recognition` turns the tables' rows into notes
(`export(asset_id)` for one file, or the `*_notes` functions on rows) and the other way (`name_faces_from_notes`).

**One name for each person.** `media.personas.slug` is the person, written `persona:<slug>`, and every table that
says whose something is already points at `media.personas`: a face (`media_image.faces.persona_id`), a voice
(`media.voices`), a line said (`media_video.segments.persona_id`), a voice found in a recording
(`media_video.speaker_clusters.persona_id`), a microphone in a take (`media.take_assets.persona_id`), and a
character of a `.conv` script (`persona:`). So a person named once is the same id in a photograph, a recording and
a video.

| What the engine keeps | Command | As notes |
| --- | --- | --- |
| A face a person named (`media_image.faces.persona_id`, `named_at`) | `media faces name`, `media photos serve` | `person` `{"seen": true}`, `who` the persona, `where` the face's box and `face:<id>`, by the person |
| A face the model suggests (`suggested_id`, `likeness`) | `media faces suggest` | the same by `model:<faces model>`, `sure` the likeness |
| Faces nobody named that look alike (`group_no`) | `media faces group` | `person` with `who` `cluster:faces-<first face of the group>`; naming the group is a note that replaces these |
| Someone a person said a face is not (`not_ids`) | the photos page | `person` with `sign` -1 |
| A face set aside (`ignored`) | the photos page | nothing |
| When a person said a photograph was taken (`media_image.photos`, `taken_source` person) | `media photos` | `date` |
| When the camera, the name or the folder says it was taken | `media photos add` | the subject's `taken` |
| The same picture kept twice (`media_image.alike`, `merged`) | `media photos alike` | one subject: the copies' hashes are the same picture, and their notes are read together (left for later) |
| Who said each line (`media_video.segments`, `speaker_clusters`) | `media transcript`, `media diarize`, `media name` | `speaker` over each run of lines by one voice: the persona when the voice or the line was named, else `cluster:voice-<id>`; a line named by hand is a person's word, a voice found by its sound is the model's, as sure as the voice holds together |
| Things in frames (`media_video.detections`) | `media detect` | `object` summaries: one a thing a stretch it stays in view, with how many at once, the box of its surest sighting and the model's sureness; every box stays in the table |
| Flags (`media_video.flags`) | `media flag`, `media fillers`, the checks | `filler` (filler, false start, repetition, long pause); `quality` (crosstalk, buried or distorted sound, words heard wrong); `avoid` (off the record, and any flag whose action is avoid); `cut` -1 (a start mid-sentence, an end cut short); `tag` profanity. A flag a person turned down says nothing; one they accepted is theirs |
| Choices of shots (`media_video.decisions`) | `media keep`, `media prefer`, `media cut` | `moment` 1 or -1 over the shot; a preference as a pair is, half as sure |
| What was said of a clip of a cut (`media_video.clip_notes`), and what never to use again (`exclusions`) | `media note`, `media compile --after` | `verdict` and `correction` span on the cut; `avoid` on the shot's file (left for later) |
| What was made from what (`media.derivations`, `derivation_sources`) | every render | `origin` |
| A take's members and offsets (`media.take_assets`) | `media sync`, `media wear` | a take's `members`, with `offset` and the microphone's `person` |
| Where a file was seen, by fingerprint (`media_video.sightings`) | `media heard` | where a source is looked for by its hash |
| A file's content hash (`media.assets.content_hash`) | `media ingest` | `subject.hash` with `qh1:` in front |
| Who to follow in a short (`face:`, `follow:NAME` in a `.conv`) | `media shorts render` | a `look` with `who` the persona; a `correction` frame says who it should have been |

**A naming in one place is a hint everywhere.** A person named on the photos page is `persona:<slug>`, so:

- in a video of the same people, a `person` note with a box at a time is a face to follow by: what `face: 4:22`
  says in a script, found without the script; and where photographs and video are measured by the same faces
  model, a named photograph's face is a likeness to look for as well;
- a voice named in one recording (`media name`) names the voice in the next (`media.voices`), and its `speaker`
  notes say who to frame while they talk;
- a `look` or `correction` frame on a short (`follow:` the wrong person) reaches the footage, and the next cut from
  it frames who was meant;
- `permission` and `avoid` with `who` keep a person out of every cut, whichever file they were said on.

Each table stays where it is and keeps working. The notes are what travels with the file and what every command
can read; the tables are where the bulk and the numbers stay.

## How the engine uses them

- **`media view FOLDER`** serves a page to go through a folder on, to this machine only. It opens on one
  picture, recording or video at a time with the rest in a strip under it: the arrows move (Home and End go to
  the first and the last), Space plays, `1` to
  `5` give stars and `0` takes them back, `P` picks and `X` rejects (a `moment` `pick`, `sign` 1 or -1). `G`
  shows the folder as a grid instead, where a click, Shift and a click, Cmd or Ctrl and a click and Cmd-A choose
  many files, and stars, a pick, a reject or a tag are given to all of them at once; Enter or a double click
  goes back to one file. Only `G` changes the view: Esc lets go of a mark or closes what is open. `T` and `C` add a `tag` and a `comment`, and `D` opens the side panel with them, with
  everything said of the file and with what the file says of itself. In a video a drag on the timeline marks a
  stretch (its ends drag too; `I` and `O` mark at the playhead), and Shift and a drag mark a place in the
  picture: what is said next is said of that. `F` narrows what is shown by stars, picks, kind and tag, `N` goes
  to the next file nothing is said of yet, `?` lists every key, and `⌘K` (Ctrl-K) lists everything the page can
  do, to search and choose. Stars, a pick or a reject are stamped on the picture as they are given, and shown
  at once (taken back, with the reason, if the engine refuses). The first reject is explained at its button:
  it only marks the file. When the last file is rated the page says so, and `Export & move` is what comes next. Everything is a note beside the file, written as `CONSTRUCTIVE_MEDIA_PERSON`; the page keeps
  nothing else and needs no database.
  The header says how many files are rated (stars, a pick or a reject) and how many are to go, and shows only
  those when asked. Its `Export & move` menu is where files are copied and moved, and the same is offered for
  one file in the `…` menu by its name and on a right click: copy what was picked to a folder (`media share`),
  move what is selected to another folder with its notes, move what was rejected to the cutting room floor
  (`media sweep`), and bring it back. Each first shows exactly which files would go where, what will not
  happen and how to undo it, and does nothing until confirmed; afterwards it says what happened, shows the
  place in the file manager and, for a move, offers to undo it: the files go back, and what the move itself
  said of a file (a reject written to send it to the floor) is taken back, and nothing else. The page never deletes a file: the floor is
  where a file not wanted goes. A rejected file stays in the folder until it is moved there, and what is on the
  floor is still listed, under `On the floor`, as it was named before it went. A folder is typed as a whole
  path or chosen in the system's own dialog where there is one (macOS; `zenity` or `kdialog` on Linux).
- **`media sweep FOLDER`** moves every file of a folder that was turned down (`X`) out of it, to the cutting room
  floor: a folder named `Cutting Room Floor` beside the folder swept or beside a folder it is in (the nearest
  there is, else `CONSTRUCTIVE_MEDIA_FLOOR`, else a new one beside the folder; `--floor` names one). A folder
  that is shared is shared with all that is under it, so the floor belongs outside it. A file's place there is
  its path from the folder the floor is in (`shoots/harbour/gulls.mov` → `Cutting Room Floor/shoots/harbour/
  gulls.mov`), and its notes file goes with it: the notes know a file by its content, so they hold wherever it
  is. With `--below 3` what has one or two stars goes as well (a pick never does). What has no stars and no
  answer stays. A sweep also brings back what is on the floor and is no longer turned down, by the rule it went
  by (`.floor.json` there says when and why each file came); `--back` brings everything back; `--dry-run` says
  and moves nothing. Nothing is ever written over. When the engine's database knows a file by its path, it is
  told the new one. A script that names a file by its path (`[source ../talk.mp4]`) is not rewritten: what a
  cut uses should not be turned down as a whole file.
- **`media share FOLDER --to ELSEWHERE`** copies what was picked, or has four stars or more (`--stars N`,
  `--picks`, `--tag WORD`), into another folder under the same names and folders, and copies no notes file:
  what was said of a file, and of the people in it, is not handed over with it. Nothing turned down is copied,
  and the folder itself is left as it was. Run again it copies what is new or changed; what it put there before
  and is no longer chosen is said, and taken out with `--prune` (never a file it did not put there, or one
  changed there since). What it put where is kept in the engine's home (`shares/`), not in the folder shared. A
  picked stretch of a video is not cut out: the whole file is shared, or none of it. From the page of
  `media view` the files selected there can be shared as well, whatever their stars (never one rejected).
- **Stars, comments and what a file says of itself:** `media notes add FILE rating --stars 4`, `media notes add
  FILE comment --text "…"` (either with `--when`, `--box` or `--point` for a part of it), and `media notes metadata
  FOLDER`. `media notes find FOLDER --stars 4` finds what has four stars or more. A cut run and a single pick
  weigh a stretch by its stars as they do by a kept or a killed cut: five as far up as a keep, one as far down as
  a kill, three not at all.
- `media notes` reads, adds, finds, traces, merges, checks and indexes notes files, and `media notes add` carries a
  note on a cut back to its footage.
- `media.notes` (in `media-core`) mirrors them for questions across many files: `media notes index FOLDER`.
- **`media shorts render`** writes each short's notes file beside it (the engine's store when the folder cannot be
  written to) with its `origin`: each recording shown or heard, `spans` as the render laid them (joins, holds and
  fillers taken out included) and, for a picture, its `frame`, keyed every half second while it moves. The recipe
  holds the script (`conv`, `conv_hash`), each line's place in the short and who says it (`lines`), each
  character's persona (`cast`), who the frame follows (`framing`), and a run's seed and variation. Fillers taken
  out and a take's line heard through a camera's own sound are `engine:shorts-render` notes on it, what the checks
  found `rule:shorts-check@1` notes. A small copy has the same origin. A short made again over one with notes moves
  those to the store by the old hash, and the new names it `previous`. `media shorts notes RUN` writes the notes
  of a run's cuts made before this, from the origin a render kept, or from the script (`"approximate"`).
- **`media shorts edit SHORT.conv`** serves a page for a script before it is made: its pieces played from the
  recordings, and changed there by hand (its pieces, framing, caption words, joins and look). What is said of a piece is a `moment` `pick` (a thumb) or a
  `comment`, with `context`, kept beside the script (this cut only) or written on the recording over the stretch
  the piece uses (this footage, always): [a script that is not made yet](#a-script-that-is-not-made-yet).
- **The review page** (`media shorts review`) writes `verdict` and `pair` notes, and corrections said at the moment
  playing: the wrong person framed (`correction` frame: `was` who the frame followed, `should` who was talking or
  who is chosen), the wrong camera (`correction` camera, `was` its hash), start later and end earlier (`correction`
  span), bad sound (`quality` of sound), and a click on the picture (`look` with a `point`, 1 or -1). Each flows
  back to the footage; a correction taken back on the page is a `withdraw` of it, which flows back the same way
  and takes its copies with it. `verdicts.jsonl` stays the run's log.
- **Photographs:** a face named, set right or drawn (`media faces name`, `media photos serve`) is a `person` note
  with the face's box and id, by the person; named again, it replaces the old one, un-named it withdraws it.
  Photographs' notes go in the engine's store by default (libraries are large, and their folders are left alone);
  `CONSTRUCTIVE_MEDIA_PHOTO_NOTES=beside` or `--beside` writes them beside each photograph.
- **Cut runs and single picks** (`media shorts run`, `media shorts`) read the notes of what they cut from (of a
  take, each recording's, in take time) before choosing: `avoid`, `permission: false` (where the notes say the
  person is, else the whole file) and `private: never-post` (or a level not known) are never used; `moment` notes
  weigh a stretch up or down by sign and sureness (counting scores by them, the editor's proposals are ranked by
  them, a run reads liked stretches more often); a `cut` -1 near a pick's start or end weighs it down, a `cut` 1
  near it moves it there (a moment of room, or to the nearest line within a few seconds); `look` and `interest`
  with a person frame that person's character (by the persona the script gives), against a person frame away from
  them, with a place set the frame on it or away from it, as `crop` does for its shape; a take's `camera` notes
  choose or keep out a camera; a person's `speaker` note gives a line to that persona; `quality` of sound sends a
  take's line to another microphone. Every note that steered a cut is a `# notes:` comment at the head of its
  script, with its id.
- **`media notice FOLDER|FILE`** says in each file's notes what the database already holds of it, through
  `recognition`: who said each line and the voices heard, things seen, flags, shots kept or preferred, faces
  named. A file is found by its path, where `media heard` saw it, or its hash; one kept only in the cloud is never
  read. Run again it says nothing twice. No model is run for it.

Later: taggers that run local models (faces in video, a detector, the text model's topics and moments) writing
machine notes; the best keeps and clearest kills as the editor's examples; `clip_notes` and `exclusions` exported.

## Implementations and conformance

| What | Where |
| --- | --- |
| The JSON Schema (draft 2020-12) | [`python/constructive_media/notes/media-notes.schema.json`](../python/constructive_media/notes/media-notes.schema.json); `notes.schema_path()` |
| The engine's library, standard library only | `constructive_media.notes`: `parse`, `read`, `view`, `gather`, `flow_back`, `add`, `append`, `merge`, `identify`, `new_id`; `notes.recognition` |
| A TypeScript reader, no dependencies, no file system | [`packages/media-notes`](../packages/media-notes): `parse`, `view`, `flowBack`, `memberNotes`, path helpers, `newId` |
| The conformance files both are held to | [`tests/fixtures/media-notes`](../tests/fixtures/media-notes) |
| The database mirror | `media.notes`, in `media-core` |

The conformance files:

- `valid/`: files every reader must accept.
- `invalid/`: each a file every reader must refuse, the JSON paths its problems are at (`paths`), and whether the
  schema alone sees it (`schema`). A span's start after its end, a box past the picture's edge, an id used twice
  and a note that replaces itself are for the parsers to see.
- `view/`: a log (`notes`), an optional `when` and `kinds`, and the view expected: `standing` (each id with the
  stretches it stands over, `null` for the whole file, `null` ends for open ones), `overruled` (with the ids that
  beat it), `withdrawn`, `replaced` (with the id that replaced it), and `disagreements`.
- `flow/`: an output, a note on it, what its sources hold already (`held`), and the notes each source gets. Ids of
  new notes are `01JF` and a count from 1, in the order made: source by source as `origin.from` lists them, then
  each note made for it, then each stretch.
- `groups/`: a take, and its notes as each member sees them.

Numbers compare within a millionth. Mapped times are rounded to the millisecond and places to a millionth.

## Decided, and left for later

- **The name** is `<file>.media-notes.json`: rare enough that `find` finds only these.
- **Takes and albums** get a file beside the folder that holds most of their members, and the store by hash when
  that folder cannot be written to.
- **Ids are ULIDs**: they sort by time and need no coordination. Two writers never make the same one.
- **`media notes add`**, not `media note`: that command is the timeline's (`media note TIMELINE CLIP VERDICT`).
- **`posted` and `result`** are defined, and nothing writes them yet.
- **Notes from another household** on the same footage: the hash makes it possible to read them; whose notes
  count, and how much, is not decided, so no reader takes them in yet.
