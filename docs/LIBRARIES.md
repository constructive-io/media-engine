# Libraries: voices, sounds and faces in repositories of their own

A script names a persona and a bank and nothing else:

```conv
@include weather
@characters
ADA: { persona: ada }
---
[ambience RAIN]
ADA: The rain came in at four.
```

Whose voice `ada` is, and which file `RAIN` plays, are answered by the machine
that renders it. That keeps a script free of paths, models and recordings, and
it means two machines render the same script only if they were given the same
answers.

A library is how the answers are passed around. It is a folder, most often a
git repository, that holds voices to clone, banks of sounds and faces, with
one file that says what is in it. The engine holds none of this; the
[`.conv` format](https://github.com/constructive-io/conversation-format) does
not change for it.

```sh
media library add owner/lighthouse-voices  # a repository on GitHub, or any git address, or a folder
media library voices lighthouse            # give its voices to the personas here
media library clip ada recording.wav --by "Ada Marsh" --kind own   # in a library of your own: put a voice in
media say scene.conv out/scene.flac        # `@include weather` is found in it
media film out/scene.flac out/scene.mp4    # and so is Ada's face
```

## What a library holds

```
media-library.json
voices/ada/neutral.flac      a clip to clone from: 15 to 28 seconds, one voice, one mood
voices/ada/neutral.txt       the words said in it
banks/weather.sounds         a bank a script can @include
sounds/rain.flac             the files banks play
faces/ada.png                a picture for a persona
```

```json
{
  "library": "lighthouse",
  "version": "0.1.0",
  "license": "CC-BY-4.0",
  "summary": "The keepers of the light, and the weather they keep it in.",
  "voices": [
    {
      "persona": "ada",
      "name": "Ada Marsh",
      "emotion": "neutral",
      "reference": "voices/ada/neutral.flac",
      "consent": { "by": "Ada Marsh", "kind": "own", "on": "2026-11-26" }
    },
    {
      "persona": "ada",
      "emotion": "whisper",
      "reference": "voices/ada/whisper.flac",
      "seed": 31,
      "consent": { "by": "Ada Marsh", "kind": "own", "on": "2026-11-26" }
    }
  ],
  "banks": ["banks"],
  "sounds": ["sounds"],
  "faces": { "ada": "faces/ada.png" },
  "prose": { "ada": { "folder": "prose/ada", "consent": { "by": "Ada Marsh", "kind": "own" } } },
  "personas": {
    "ada": { "name": "Ada Marsh", "kind": "person", "bio": "Keeps the light. Dry, exact, fond of weather." }
  }
}
```

| Of a voice | Is |
| --- | --- |
| `persona` | who speaks with it, as a script writes them: lower case, with hyphens |
| `emotion` | which of their voices it is. `neutral` unless said |
| `reference` | the clip to clone from. [How to make one](./VOICES.md#make-a-clip-to-clone-from) |
| `said` | the words said in the clip, when they are not in a `.txt` beside it |
| `profile` | the name a speech server knows the voice by. Instead of a clip, for one of a server's own voices; with a clip, the name to send with it |
| `engine` | the speech adapter that speaks it, when it is not the configured one |
| `seed` | always say this voice's lines with this seed |
| `name`, `tags` | for people reading the library |
| `consent` | whose voice it is, and by what right it is here. Asked of every voice |

`personas` says who each one is, for whoever writes for them:

| Of a persona | Is |
| --- | --- |
| `name` | what they are called |
| `kind` | `person` or `character` |
| `bio` | a few words on who they are and how they talk |

`prose` is how a persona writes: a folder with a `style.md` and passages of
their own, with a consent as a voice has. `media write` writes scripts from
it. See [PROSE.md](./PROSE.md).

Every path is inside the library. Nothing in a library is run: its manifest is
read, and that is all.

## Consent

A voice is somebody's. Every voice in a library says whose, and by what right
the library holds it, and **a library with a voice that does not is refused**:

```json
"consent": { "by": "Ada Marsh", "kind": "own", "on": "2026-11-26", "note": "…" }
```

| `kind` | Means |
| --- | --- |
| `own` | the voice of whoever recorded it, who is named in `by` |
| `permission` | the person whose voice it is, named in `by`, gave leave for it to be used this way |
| `licensed` | the recording came under a license that allows this. `note` says which, and where it is from |
| `synthetic` | nobody's voice: it was designed or generated. `note` says how |

The engine can check that this is written down. It cannot check that it is
true. That is yours to answer for, and the law on a person's voice differs
from place to place. Do not put a voice in a library on the strength of it
being easy to record.

## Check one

```sh
media library check           # this folder
media library check ../lighthouse-voices --json
```

Needs no database and no model. It reads the manifest and everything it
names: every clip is there, has its words and its consent, and is fit to
clone from; every bank reads; every sound a bank plays is there; every face
is a picture. Every problem is said at once, and it exits 1 when there are
any, which makes it a check to run before every commit and in CI.

## Find one

```sh
media library search               # every library the indexes list
media library search voices weather  # those with every word in them: a name, a summary, a tag, what they hold
media library add lighthouse       # by the name it is listed under
```

An *index* is a list of libraries and where each one is, so that a library
can be found by what it holds and added by its name. It is a folder, most
often a repository, with one file at its top:

```json
{
  "index": "harbour",
  "summary": "Libraries kept by the harbour office.",
  "libraries": [
    {
      "name": "lighthouse",
      "source": "harbour-office/lighthouse-voices",
      "summary": "The keepers of the light, and the weather they keep it in.",
      "license": "CC-BY-4.0",
      "holds": ["voices", "banks", "faces"],
      "tags": ["weather"]
    }
  ]
}
```

It is called `media-index.json`. `name` is what the library calls itself and
`source` is what `media library add` would be given: `owner/name` on GitHub, or
an address that starts `https://`, `ssh://`, `git@` or `file://`. `holds` is
any of `voices`, `banks` and `faces`. `media library check FOLDER` reads an
index as it reads a library, and says everything wrong with it.

Which indexes a machine reads is a setting, with commas between and the first
to name a library believed:

```sh
export CONSTRUCTIVE_MEDIA_LIBRARY_INDEX=constructive-io/media-engine-libraries,~/indexes/ours
export CONSTRUCTIVE_MEDIA_LIBRARY_INDEX=none      # read none: libraries are added by address only
```

An index at an address is cloned under the engine's home and looked at again
once a day, or with `--refresh`. One that cannot be reached is passed over,
and what was fetched before is still used.

An index says where a library is, and nothing more. It does not vouch for it:
a library found by name is read and checked as any other is, it is refused
when what is at the address calls itself something else, and what a project
writes down with `media library lock` is the address and the commit, so the same
render is made on a machine that reads no index at all. Anyone can keep one:
it is a file in a repository.

## Use one

```sh
media library add lighthouse               # by name, from an index
media library add owner/name               # cloned under ~/.constructive-media/libraries
media library add https://example.com/voices.git --ref v1.2.0
media library add ../lighthouse-voices     # a folder, used where it is, to try a library as you write it
media library list
media library update lighthouse            # to where its main branch is now, or --ref
media library remove lighthouse
```

A library is kept at the commit it was added at until you update it, so a
render does not change because somebody else pushed. One that has problems is
not added, and an update that would bring problems is undone.

Once added:

- **Banks.** `@include NAME` looks beside the script first, then in the
  libraries. A project's own bank wins over a library's of the same name.
- **Sounds.** A file a bank plays is looked for beside the script, in
  `--sounds`, then in the libraries.
- **Faces.** A film gives whoever has no picture of their own the one a
  library has for them.
- **Voices** are given when you say so, since they are written to the
  database:

  ```sh
  media library voices lighthouse
  media library voices lighthouse --only ada,grace
  ```

  A persona who is not here yet is added. One who already has a voice from
  somewhere else keeps it, unless `--replace`. Somebody given a voice, with
  nothing written about them here yet, is given the library's words on who
  they are. What you have written yourself, with `media persona --bio`, is
  never written over.

## Make the same render on another machine

```sh
media library lock     # writes media-libraries.json: each library, where it is from, its commit
media library install  # on the other machine: adds each at that commit
```

Commit `media-libraries.json` with the project. Voices are then given with
`media library voices`, as above.

## Write one

Start from the template in
[media-engine-boilerplates](https://github.com/constructive-io/media-engine-boilerplates),
with `media init library NAME`. It has the layout above, a check that runs in
CI, and a `.gitignore` that keeps recordings out. Then:

1. Record, and put each voice in with `media library clip`, below. Or run
   `media record` in the library: a page in your browser gives you words to read
   in each mood, checks every take, and cuts the one you choose into the clip with
   the consent you give. Its takes are kept in `originals/takes/`. The page is
   built from `apps/recorder` (`pnpm --filter recorder build`).
2. `media library check`, then `media library add .` and `media audition ada`.
3. Commit the clips and their words. Keep the recordings they were cut from
   somewhere else: a library of clips is small, and stays quick to clone.

### Put a voice in

```sh
media library clip ada originals/ada.wav --by "Ada Marsh" --kind own --on 2026-01-31
media library clip ada originals/ada-quiet.wav --by "Ada Marsh" --kind own --emotion whisper
media library clip grace originals/grace.wav --by "Grace Tull" --kind permission --from 41 --to 63
```

Run in the library's folder (or with `--library FOLDER`), it takes a recording
of one person and leaves a voice in the library:

- the recording is cleaned when that helps and does the voice no harm
  (`--no-clean` to leave it), as `media clean` would;
- 15 to 28 seconds of it are cut where the most talk ends in the quiet after a
  sentence, or where `--from` and `--to` say, and made a clip as
  `media reference` would: `voices/ada/neutral.flac`;
- the clip is listened to and its words are written beside it
  (`--said "…"` gives them, `--no-listen` leaves them to you);
- the voice is written into `media-library.json` with its consent, taking the
  place of the same persona in the same mood;
- the table of voices in `README.md` is written again, between the lines
  `<!-- voices -->` and `<!-- /voices -->`, when the README has them;
- the library is checked, and what is wrong with it is said.

`--by` and `--kind` are never guessed: whose voice it is, and by what right it
is here (`own`, `permission`, `licensed`, `synthetic`; the last two with a
`--note` saying which licence or how it was made). `--on` is the day they
said yes. Read the words against the clip before you commit: a word misheard
there is said in every line the voice speaks.

A library is private until you make it otherwise. Before one is made public,
read every `consent` in it again, as a promise to strangers.
