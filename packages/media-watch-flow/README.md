# media-watch-flow

A periodic runner for fixed cameras: stills arrive in an inbox, each gets a cheap look, and the place's
rules decide to **discard** it or **escalate** it to an [FBP](https://github.com/constructive-io/fbp)
graph. Each escalation is its own graph (JSON a person can read, draw in `@fbp/graph-editor` and test
on a fixture), and a graph may hand the item on to a heavier one.

```sh
media-watch-flow run --config watch-flow.json        # one pass; schedule it every minute
media-watch-flow graphs                              # check every graph against the node library
media-watch-flow graph neighbor-cameras --fixture f.json [--chain]
media-watch-flow escalate <item> [--graph name]
media-watch-flow status | retain [--dry-run] | produce | triage
```

## One pass

1. **Produce.** The recorder's new, finished person events since the cursor (Frigate's
   `/api/events`) become items: a couple of single full-size frames from the recording
   (`/recordings/<t>/snapshot.jpg`) and a row. Never a clip.
2. **Drops.** Pictures dropped in the store's `drop/` folder (`~/.media-watch-flow/data/drop`) with a sidecar (`door.jpg` + `door.json` with
   `camera` and `at`, or a folder with `item.json`) become items the same way.
3. **Triage.** One `media watch probe` for every waiting item: each still is put on record as a frame
   of its camera, people are found, described (CLIP) and their faces found and fingerprinted
   (YuNet/SFace), all into the engine's tables. The rules (`rules.json` `triage`) then decide:
   `flagged`, `quiet_hours`, `linger`, `returns` (alike clothes with each camera's own look taken
   out, pgvector), `unknown_face`. The first match names the graph; every match is in the reason.
4. **Escalate** a few queued items (`escalation.max_per_run`), following `next` from graph to graph.
5. **Retain.** Stills of discarded items go after `discarded_days`; stills and clips of escalated
   ones after `escalated_days`. Sidecars, decisions, sightings and fingerprints stay.

A lock keeps runs from overlapping; with less than `min_free_gb` free nothing new is fetched.

## State

All state is in Postgres, deployed with pgpm (`media-watch` module, change
`schemas/media_watch/tables/inbox`): `media_watch.inbox` (item, sidecar, probe, facts, decision,
reason), `media_watch.objects` (bucket, key, size, sha256 of every file kept),
`media_watch.escalations` (every graph run and its result) and `media_watch.cursors`. Fingerprints
are the engine's own pgvector columns.

Files are objects in an S3-style store: `storage.driver: fs` keeps a bucket as a folder;
`storage.driver: s3` speaks the S3 API through `@constructive-io/s3-utils` (RustFS locally, from
`pgpm docker start --rustfs` and `pgpm env --rustfs`, or any S3). Switching is a config change.

## The node library (`watch:`)

| Node | Does |
| --- | --- |
| `neighbors` | cameras someone could have walked to or from (topology), and the window to look in |
| `index` | single stills across the recorder's events on those cameras (`media watch index`), skipping what is on record |
| `look` | people, appearance and faces in new stills, then tracks (`media watch look`) |
| `trace` | the item's person across cameras (`media watch trace`) |
| `path` | a trace in short: steps, cameras, whether it reached the `inside` cameras |
| `clip` | a padded clip of the item's camera, kept as an object (escalations only) |
| `sample` | stills from a clip at a higher rate (`media watch add`) |
| `faces` | clear faces, named or not, and how long the person stayed |
| `escalate` / `done` | end the graph: hand on to `graph`, or stop |
| `package` | an incident package as objects: stills, path stills, summary, timeline, SHA-256 manifest, notification text. Sends nothing |

With `@fbp/evaluator`'s core nodes (`json:select`, `flow:branch`, `flow:merge`). The evaluator is
lazy: an arm a `flow:branch` did not take is never run, so clips and heavy models are only fetched when
the cheap check inside the graph asks for them.

## Where steps run

`executors` names machines (`local`, or a command prefix such as `["ssh", "host"]`); a graph's
`meta.executor` or a node's `executor` prop picks one, else `executors.default`.

## Storage

Nothing lives in a folder you chose by hand. Files are objects in [media-store](../media-store) buckets inside appstash's own
folders for the app (`~/.media-watch-flow/{config,cache,data}`):

| Bucket | Kind | Holds |
| --- | --- | --- |
| `inbox` | data, 14 days | the stills of each ticket (`items/...`); thrown-out ones go after 3 days (retention), escalated after 14 |
| `incidents` | data, kept | incident packages |
| `frames` | data, 7 days | the engine's stills from `index`/`add` (what `--into store://frames` writes) |
| `clips` | cache, 1 GB | pulled clips, least lately used first |

```sh
watch-flow setup [--yes]       # data-folder override (optional), cache cap, free-disk floor, retention, the recorder
watch-flow storage info        # paths, free disk, objects and bytes per bucket
watch-flow storage prune [--dry-run]   # retention + the cache cap, now
watch-flow storage clear-cache
watch-flow storage migrate [--dry-run] # move the old data folder in, checking every SHA-256
```

The engine is called through [media-client](../media-client) and given `store://bucket/key` paths; it resolves them from the same
`config/media-store.json`.

## Tickets, triggers and routes

The inbox is the ticket table: each row has a **source**, a **kind**, a time and a payload. A **trigger** makes tickets: `poll` asks a
source for what is new (Frigate is the one real source), `schedule` makes a ticket every `every_s` seconds (a stub, off by default).
A **route** says what a kind does: `{ "triage": true }` runs the place's rules (discard or escalate to a graph); `{ "graph": "name" }`
sends the ticket straight to that graph. A kind with no route fails with that reason. `watch-flow triggers [--run]` shows and runs them.
This is a prototype of what a job queue does; it is meant to be replaced by Constructive's.
