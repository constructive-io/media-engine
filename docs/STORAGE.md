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
| What the engine keeps a record of | the database (`CONSTRUCTIVE_MEDIA_DATABASE_URL`) | data | never |
| Settings | environment variables (`settings.py`); a file you source is yours to keep where you like | config | never |
| Logs | none: a command says what it did on the screen, and `--json` for a program | logs | |

The names follow the layout Constructive's tools share (`~/.<tool>/{config,cache,data,logs}`
and `<tmp>/<tool>`): the work folder is the cache, spaces are in it, and the
scratch folder is the tmp. The folders keep the names they had before; this is
what each one is, not a move.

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
it is kept, and each file the engine wrote, with when (`made`).

With `CONSTRUCTIVE_MEDIA_SPACE` set to a name or a space's folder, a command
given no `--out` writes its default output into the space instead of where it
would have: `media render` (`renders/NAME.mp4`), `media export`
(`exports/NAME`), `media pull` (`pulls/`), `media audition`
(`audition/WHO-EMOTION`), `media ab` and `media eval`. Unset, nothing changes.
A command run inside a space, or with one set, notes there what it wrote.

`media spaces` lists them, the most lately used first: what is being worked on.
`--json` gives the same to a program.

A space is cache, and `media tidy --yes` lets the ones used least lately go when
the spaces outgrow their cap (`CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB`, else
`CONSTRUCTIVE_MEDIA_WORK_CAP_GB`, 20 GB). It never lets go of one:

- kept by hand: `media space NAME --keep` (`--unkeep` to undo);
- holding review verdicts (`verdicts.jsonl`, as `media shorts review` keeps them);
- holding a script (`.conv`, `.reel`) the engine did not write as it is now:
  one not in `made`, or changed since it was written there, is a person's;
- whose `space.json` cannot be read;
- used in the last day;
- adopted (below).

Anything that went out, a final, is copied out of its space: a space is not
where finished work is kept.

`media space --adopt PATH [NAME]` takes a folder that is already somewhere as a
space where it is. Its record goes in the spaces folder and names its real path;
nothing is written into it, moved, or ever removed by `media tidy`. It is listed
with the rest, and a command can write into it by its name.
