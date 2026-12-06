# Heard once

Hearing an hour of speech takes minutes of a graphics card, and the words it gives are the
same every time for the same sound heard the same way. So the engine hears a recording once
and keeps the hearing. No command hears it again unless asked:

```sh
media transcript talk.mp4 talk.conv          # heard now, and kept
media captions talk.mp4 talk-captioned.mp4   # heard before: talk.mp4 (large-v3-turbo, 2026-01-01)
media shorts talk.mp4 out/                   # heard before, again
media captions talk.mp4 talk-captioned.mp4 --again   # heard anew, kept in place of the old
media heard footage/                         # what has been heard, and what not
media heard                                  # every hearing kept, newest first
```

## How a hearing is known

A hearing is kept in the engine's database (`media_video.hearings`) under two keys.

- **The recording's fingerprint.** Its size, and a hash of its first and last megabyte:
  the same as `media.assets.content_hash` (`ingest.quick_hash`), so the two join. Two
  megabytes are read whatever the size, so a 40 GB camera file costs what a short clip
  does, and a file kept only in the cloud is fingerprinted from two ranges without being
  brought down whole. A camera writes its header (when the clip was made, the clip's own
  identity) at the start and its index at the end, so two takes never share both. A file
  moved, renamed or copied into another folder has the same fingerprint and is found again;
  a file changed in its size or at either end is heard anew. Hashing the whole file, or its
  decoded sound, would be surer and would cost a full read of every file, every time it is
  looked at: minutes for one camera file, and the whole file down from the cloud.
- **The recipe.** A digest of what changes the words: the recogniser (`adapter`), its model,
  the language, the prompt (the names listened for, from a glossary or the vocabulary), and
  whatever else the adapter says changes them (`heard_with`; whisper.cpp's is whether only
  the speech is heard). They are kept beside it, readable.

What the recogniser wrote is kept as it wrote it, before any cleaning, so a better clean or a
glossary's mending later applies to it without hearing it again.

Where each fingerprint was last seen is kept too (`media_video.sightings`: the path, the size
and the time it was changed), so a file not touched since is known without reading a byte of
it, and `media heard --no-read` lists a folder without reading any file at all.

Only a recogniser that says it hears the same way every time is remembered (`remembers =
True`, as the whisper.cpp adapter says). Any other is asked every time, as before.

## The sound copy

A recording heard by a recogniser that hears at 16,000 samples a second (`listens_at`, as
whisper.cpp does) leaves a copy of its sound in the work folder
(`<work>/sound/<fingerprint>.flac`): one channel at 16,000 samples a second, in FLAC, about
80 MB an hour. That is exactly what Whisper listens to, losslessly, so the recogniser is given
the copy and writes the same words it would from the original. Another recogniser is given the
original, and leaves no copy.

Once there is a copy, a second hearing and the voices `media transcript` finds read it, not
the original, so a recording kept only in the cloud need not be brought down again to be heard
or voiced. A short cut from a take hears a microphone kept only in the cloud from its copy too,
when the file is the one last seen at its path (same size and time of change) and the copy is as
long as the recording; nothing of the original is read. What still reads the original: a command's first look at the file (its size and its
first and last megabyte, and ffprobe's look at its header: a few megabytes, even from the
cloud), and anything that needs its picture (stills, framing, rendering). Like everything in
the work folder, the copies can be deleted: the words are kept in the database, and voices are
then found in the original.

## What looks first

`media transcribe` (the database's transcripts), `media transcript`, `media captions`,
`media shorts` and `media shorts render --transcribe`, `media highlights`, `media hear-again`
(both hearings), `media fillers` (its two passes of Whisper) and `media scout`. Each says
"heard before" in one line when it finds a hearing, and "heard … in N s; kept" when it makes
one.

`media shorts check` only reads: for a recording with no words file beside it, it takes the words of the last
hearing kept of it, however it was heard, and with none kept it leaves its check of cut points unmade. It never
hears a recording.

Hearing again: `--again` on `media transcript`, `media captions` and `media shorts` (not on a
take, whose words are its recordings' transcripts: `media transcribe --force`, with `--verbatim` to write
them word for word, keeping the voices and the names a person gave each line); `--force` on
`media transcribe`; and `media relisten` always hears anew. The new
hearing is kept in place of the old one made the same way. `media fillers` has no switch of its
own: `media heard` names what it kept, and `CONSTRUCTIVE_MEDIA_HEARINGS=off` hears anew.

## Switched off

`CONSTRUCTIVE_MEDIA_HEARINGS=off` keeps nothing, and every recording is heard every time. With
no database, or one whose `media-video` module predates the hearings table, nothing is kept
either, and that is said once.

## Scouting a folder tree

`media scout` goes through every video under the folders it is given, one at a time, and
finds the clips worth cutting from all of them:

```sh
media scout footage/ more/ --out scouted/ --skip Archive --not-for-posting "*/updates/*"
media scout footage/ --out scouted/ --list        # what it would go through: length, size, where
media scout footage/ --out scouted/ --glossary names.txt --evict-after   # names mended; cloud files given back
touch scouted/STOP                                 # stop before the next recording
```

For each recording with speech in it:

1. it is heard, or found heard before, which leaves its sound copy;
2. its script is written from that copy (`media transcript`'s, who speaks when), and its
   words kept in `recordings/NAME/words.json`;
3. the editor picks candidate clips from its sentences, as `media shorts` does: the text model
   when one is set (local by default), counting otherwise; about one for every six minutes,
   between one and ten;
4. each candidate is written as a `.conv` in `candidates/`, ready for `media shorts render`,
   its `[source]` the original recording by its whole path, with three stills taken while the
   picture is at hand, and a line in `candidates.jsonl` (its score, why, its warnings, and
   whether the recording was kept only in the cloud);
5. `index.html` ranks every clip found so far, across every recording, best first, each clip
   once (one found again in another copy of a recording is listed with the better): where it is
   from, when, how long, its title, why it was picked, its stills, and what to look out for:
   money talked of, something said off the record, footage marked not for posting.

Candidates are ranked on one yardstick, whoever picked them: the counted score of their lines
(`shorts.score`), plus the text model's strength when it picked them.

Nothing is rendered. A person, or a runner, renders the ones chosen.

- **Started again**, it goes on where it stopped (`state.json`); what is done is not done
  again, and a recording heard before is not heard again.
- **The order** is the recordings already on this machine first, then those kept only in the
  cloud, smallest first; each group shuffled by `--seed`, the same way each run.
- **Stopping**: a file called `STOP` in the output folder stops it before the next recording;
  so does less free space on the disk than `--stop-below` (10 GB by default). A recording
  already on the machine costs only a few megabytes (its sound copy and stills).
- **Files kept only in the cloud** are brought down by being read, one at a time, and only when
  they leave `--floor` free (45 GB by default); the rest are listed as left out. With `--release COMMAND`, the
  command is run with the path of each one brought down, once its sound copy and stills are
  made, to give its space back. `--evict-after` gives it back with the engine's own helper
  instead (`cloud.evict`: macOS's `evictUbiquitousItem`, run as a few lines of Swift with
  `xcrun swift`, so the developer tools are needed), for a cloud-synced folder: Apple documents
  it for iCloud Drive, and another drive that keeps its files through macOS may accept it or
  refuse it (a refusal is said in a line). The file stays listed and comes down again when
  read. Where it cannot run (not macOS, no developer tools) it says so in a line and keeps
  what it brought down. Only a file that was kept only in the cloud when the run first saw it,
  and still was when the run reached it, is ever released (`state.json` keeps which).
- **A glossary**, `--glossary FILE` (the format of `media transcript --glossary`: `heard =>
  written`, or a name alone), gives the recogniser the names to listen for and mends what it
  mishears in each recording's words, its script and its clip titles: `bi coding => vibe
  coding`. The names are part of how a recording is heard, so a glossary that names something
  new has it heard anew, and one recording's script is written again when its glossary changes
  (`recordings/NAME/glossary.txt` keeps the one it was written with). A recording already
  scouted is not gone through again in the same `--out`: scout into a new one for a new
  glossary to reach those.
- **The graphics card** is shared: each recording's hearing and picking hold the engine's lock,
  and `--lock FOLDER`, a lock other programs on the machine take with `mkdir`, is held around
  them too, one recording at a time, so other jobs get their turn in between.
