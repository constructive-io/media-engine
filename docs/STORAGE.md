# Where things go

Everything the engine writes on its own goes in one of a few places, each with
one meaning. A command told where to write (`--out`, a path you give it) writes
there; this is where everything else goes.

| What | Where | Kind | Let go of |
| --- | --- | --- | --- |
| Temporary folders, one per command and what it is doing | `<tmp>/constructive-media/PID-WHAT-…` (`CONSTRUCTIVE_MEDIA_SCRATCH_DIR`) | tmp | when the command ends; a killed command's by the next one |
| Caches: proxies, frames, sound copies, pulls, renders | `~/.constructive-media/work/` (`CONSTRUCTIVE_MEDIA_WORK_DIR`) | cache | `media tidy` trims `proxies` and `frames` to a cap |
| Spaces: a folder for each piece of work | `~/.constructive-media/work/spaces/YYYY-MM-DD_NAME/` | cache | `media tidy` lets the least lately used go past a cap, never one kept |
| Models you downloaded | `~/.constructive-media/models/` (`CONSTRUCTIVE_MEDIA_MODELS_DIR`) | data | never |
| Libraries, boilerplates, skills, indexes the engine fetched | `~/.constructive-media/libraries/`, `boilerplates/`, `skills/`, `indexes/` | data | never |
| Notes of files whose own folder cannot be written to ([media notes](./MEDIA-NOTES.md)) | `~/.constructive-media/notes/` | data | never |
| What the engine keeps a record of | the database (`CONSTRUCTIVE_MEDIA_DATABASE_URL`) | data | never |
| Application storage of a tool built on the engine (the periodic watch runner): buckets with a policy each | `~/.<app>/{config,cache,data}` by the Node package `media-store`; one config, `config/media-store.json`, read by both languages (`store://bucket/key`, `constructive_media/store.py`) | cache or data, per bucket | a cache bucket is trimmed to its cap, least lately used first; a data bucket by its days, or never |
| Settings | environment variables (`settings.py`); a file you source is yours to keep where you like | config | never |
| Logs | none: a command says what it did on the screen, and `--json` for a program | logs | |

The engine follows **appstash's storage spec, version 1** (`SPEC.md` in the
appstash package of constructive-io/dev-utils), the on-disk format Constructive's
tools share: `~/.<tool>/{config,cache,data,logs}` and `<tmp>/<tool>`. Here
**work = cache**: the work folder is the engine's cache, spaces are in it, and
the scratch folder is the tmp. The folders keep the names they had; this is what
each one is, not a move. A tool in another language that follows the spec sees
and cleans what the engine made, given the work folder as its cache.

Where the engine's policy differs from the spec's reference (policy, not format):

- **Recent window for caches: one day**, not ten minutes: an entry of a cache
  used or changed in the last day never goes. For spaces both use one day.
- **Default caps: 20 GB** for `proxies`, `frames` and `spaces` each
  (`CONSTRUCTIVE_MEDIA_WORK_CAP_GB`, `CONSTRUCTIVE_MEDIA_WORK_CAP_<KIND>_GB`); the
  reference has no cap unless one is given. Every other cache kind is measured
  and reported, never trimmed.
- **Caches the database names** (`proxies`, `frames`) are trimmed only when the
  database can be reached, and the rows that name an entry's files are cleared
  before the entry goes. A frame of a shot detection has not looked at yet is
  never let go.
- **Review verdicts keep a space**: one holding `verdicts.jsonl` is kept, which
  the spec allows (a tool may keep more, never less).
- **Old film folders**: the engine also sweeps the `stage-PID-…` folders films
  made in the system's temporary folder before the scratch folder; that is the
  engine's own history.
- The scratch root must be a real folder of the user's own, never a link, and
  `CONSTRUCTIVE_MEDIA_SCRATCH_DIR` may not hold spaces or quotes.

## Spaces

A space is the place for a piece of work: the cut being made, the shorts being
tried, the voice being auditioned. Make one and go into it:

```sh
cd "$(media space harbour-shorts --note "three shorts from the harbour talk")"
export CONSTRUCTIVE_MEDIA_SPACE=harbour-shorts
```

`media space NAME` makes `spaces/YYYY-MM-DD_NAME/` in the work folder, or reuses
the newest of that name, and prints only its path. Its `space.json` says what it
is: the name and note, when it was made and last used, what made it (the
command, and the agent and its session when an agent ran it:
`CONSTRUCTIVE_MEDIA_AGENT`, `AI_AGENT`, a session id an agent sets), the
commands that wrote into it with what they read (`remake`, `sources`), whether
it is kept, and each file the engine wrote, with its modification time then
(`made`: relative paths with `/`, seconds as a number). It is written with
`"version": 1`; a record of a newer version is never written over or trimmed.
While a command changes the record it holds the folder `.space.lock` in the space
(a lock older than 30 seconds was left by a command that died, and is taken
away).

With `CONSTRUCTIVE_MEDIA_SPACE` set to a name or a space's folder, a command
given no `--out` writes its default output into the space instead of where it
would have: `media render` (`renders/NAME.mp4`), `media export`
(`exports/NAME`), `media pull` (`pulls/`), `media audition`
(`audition/WHO-EMOTION`), `media ab` and `media eval`. `media generate` does
not: what a model makes stays in the work folder's `generated`, recorded as an
asset. Unset, nothing changes.

A command run inside a space, or with one set, notes there what it wrote: every
file that changed while it ran at a path it was handed or named on its command
line, or beside one with the same name before its ending (`talk.mp4`,
`talk.reel`, `talk.small.mp4`, `talk.lines/`, `talk-scout/`). What in the space
was not the engine's when the command began is never noted as its.

`media spaces` lists them, the most lately used first: what is being worked on.
`--json` gives the same to a program.

A space is cache, and `media tidy --yes` lets the ones used least lately go when
the spaces outgrow their cap (`CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB`, else
`CONSTRUCTIVE_MEDIA_WORK_CAP_GB`, 20 GB). It never lets go of one:

- kept by hand: `media space NAME --keep` (`--unkeep` to undo);
- whose `space.json` cannot be read, or is of a newer version;
- adopted (below);
- holding review verdicts (`verdicts.jsonl`, as `media shorts review` keeps them);
- holding any file, but those named with a leading `.`, that the engine did not
  write as it is now: one not in `made`, or changed more than a millisecond after
  it was noted there, is a person's (a hand-edited `.conv`, a recording made by
  hand). A `.DS_Store` or what is under `.git/` never keeps a space;
- holding something that cannot be looked at, or a folder that is a link;
- used in the last day.

A space goes whole: held by its lock, read and checked again, renamed to
`.removing-NAME-PID` in the spaces folder, then removed. What a removal that was
stopped left is cleared by the next.

Anything that went out, a final, is copied out of its space: a space is not
where finished work is kept.

`media space --adopt PATH [NAME]` takes a folder that is already somewhere as a
space where it is. Its record goes in the spaces folder and names its real path;
nothing is written into it, moved, or ever removed by `media tidy`. It is listed
with the rest, and a command can write into it by its name.
