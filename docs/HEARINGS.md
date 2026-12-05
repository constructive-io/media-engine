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
or voiced. What still reads the original: a command's first look at the file (its size and its
first and last megabyte, and ffprobe's look at its header: a few megabytes, even from the
cloud), and anything that needs its picture (stills, framing, rendering). Like everything in
the work folder, the copies can be deleted: the words are kept in the database, and voices are
then found in the original.

## What looks first

`media transcribe` (the database's transcripts), `media transcript`, `media captions`,
`media shorts` and `media shorts render --transcribe`, `media highlights`, `media hear-again`
(both hearings) and `media fillers` (its two passes of Whisper). Each says
"heard before" in one line when it finds a hearing, and "heard … in N s; kept" when it makes
one.

Hearing again: `--again` on `media transcript`, `media captions` and `media shorts` (not on a
take, whose words are its recordings' transcripts: `media transcribe --force`); `--force` on
`media transcribe`; and `media relisten` always hears anew. The new
hearing is kept in place of the old one made the same way. `media fillers` has no switch of its
own: `media heard` names what it kept, and `CONSTRUCTIVE_MEDIA_HEARINGS=off` hears anew.

## Switched off

`CONSTRUCTIVE_MEDIA_HEARINGS=off` keeps nothing, and every recording is heard every time. With
no database, or one whose `media-video` module predates the hearings table, nothing is kept
either, and that is said once.
