# Watch: footage from fixed cameras, made into answers

`media watch` turns the recordings of fixed cameras (a lobby, a door, a garage,
a street) into rows that answer the questions asked after something happens:
who was here, when, on which cameras, where did they go, and give me the
stills and clips of it. Nothing is identified by a model: a face, a track or a
group is a lead until a person names it.

```sh
pgpm deploy --database watch --createdb --yes --package media-image   # faces
pgpm deploy --database watch --yes --package media-watch              # cameras, stills, sightings

media watch camera lobby --name "Lobby" --source frigate --url http://127.0.0.1:5000
media watch pull --camera lobby --since 2h --into ~/watch-data --fps 1
media watch look                                   # people, vehicles, plates, faces; then followed
media watch timeline --since 2h                    # every track, camera by camera
media watch trace track:12 --topology place.json   # one person's path across cameras
media watch seen group:3                           # where and when a lookalike group was seen
media watch name track:12 "Visitor 1" --new        # a person says who it is
media watch export --camera lobby --since 2026-01-31T18:00 --until 2026-01-31T18:20 --into ~/incidents
```

Stills, clips and exports go where `--into` says, never into a repository.
Faces, their numbers and every sighting are rows in the database.

`--into` and a clip or still path also take `store://bucket` or `store://bucket/key`: a place in the application storage
that the Node package `media-store` manages (buckets with a policy each, in an appstash folder). Both languages read one
config file, `<config>/media-store.json` (found by `MEDIA_STORE_CONFIG`, or `MEDIA_STORE_APP` under the appstash base
folder; see `constructive_media/store.py`), so a bucket and key are the same file to the periodic runner and to this
engine. `media watch probe` takes `store://` paths in its stills the same way.

## How it works

1. **Stills.** A camera's recording is fetched for a stretch of time from its
   recorder (`--source frigate`: the open-source Frigate NVR's HTTP API, reached
   at `--url`, or through `--via`, a command such as `ssh a-host curl -s` for a
   recorder on another machine), or handed over as a clip (`media watch add`).
   Stills are taken at a steady rate, one a second by default. Each is an image
   asset, so everything the engine does with photographs works on it, and a
   frame of its camera with the moment it shows.
2. **People and vehicles.** Each still is looked at once by the `detection`
   slot. Every person and vehicle becomes a sighting with its box.
3. **How they look.** Each person is described twice by the `appearance` slot:
   by the colours of their upper and lower half (`colors`, no model, 256 numbers)
   and by CLIP's picture half (`clip`, 512 numbers), which carries clothes, build
   and what they carry far better. These are for following someone over minutes
   or hours; clothes change, so they never say who anyone is.
4. **Plates.** A vehicle big enough in the still is cut out and read by the
   `reading` slot; a line that reads like a number plate (four to eight letters
   and digits, with both) becomes a sighting of its own.
5. **Faces.** The stills go through `faces.store` exactly as photographs do
   ([PHOTOS.md](./PHOTOS.md)): found, put into numbers, grouped, and offered to
   the people already named. Each still's moment is written as when its
   photograph was taken. A face is the only long-term identity here, and only
   once a person has named it.
6. **Following.** Sightings on one camera are linked still to still into tracks
   (boxes that overlap, or are near and look alike, within a few seconds).
   Tracks of people that look alike are grouped across cameras; two tracks seen
   at once on one camera are never one person.

## Fetching only what is needed

Moving every second of every camera is what costs; a recorder already keeps it.
So a recorder that runs its own light detector (Frigate on its small streams,
person only) is used as the index:

- `media watch index` asks the recorder which people it saw on each camera
  between two moments and fetches single full-size pictures across each event
  (every `--every` seconds, at most `--most` an event), never a clip. A recorder
  that detects nothing is asked which recorded stretches moved instead, and
  pictures are taken across those. The engine then looks at the stills with its
  own, stronger models as usual.
- `media watch clips` names the stretches worth footage (a clear face nobody
  has named, someone who stayed `--linger` seconds or more on one camera, every
  step of `--trace`) and fetches only those, with `--pad` seconds either side.
  What was fetched and why is written to `clips/pulled.jsonl`. `--dry-run` lists
  them. Which of these signals matter, and how long is too long, is the place's
  own choice.

## Tracing someone across cameras

`media watch trace` rebuilds one person's path over minutes or hours. It starts
from one of their tracks and grows the path forwards and backwards in time: a
track joins when a person could have gone between it and a track already on
the path in the time between (by the topology below), and it looks like both
the track picked and that neighbour. Each camera's own look (light, walls,
angle) is taken out first by subtracting the mean of everyone it saw that day;
without it, two strangers on one camera look more alike than one person on two.
Two tracks on one camera more than `same_camera_most_s` apart (120 s by default)
are joined only through other cameras, and a track seen in a single still must
look a little more alike. Tuned on one real walk through five cameras; check
every step on its still before relying on it.

Which cameras connect, and how long it takes between them, is the place's own,
given as a JSON file:

```json
{
  "links": [
    {"cameras": ["door", "lobby"], "least_s": -5, "most_s": 120},
    {"cameras": ["lobby", "garage"], "least_s": 5, "most_s": 300}
  ],
  "unlinked_most_s": 900,
  "same_camera_most_s": 120
}
```

A negative `least_s` lets two cameras that see the same spot show someone at
once. Cameras with no link may follow each other within `unlinked_most_s`
(0 forbids it). Every step prints how alike it looked; check it on the stills.

## Where things are asked after

`media watch seen` takes a name, `track:N`, `group:N` (alike tracks), `faces:N`
(a group of faces nobody has named yet), `like:ID` (anyone who looks like one
sighting) or `plate:TEXT`, and prints visits: one camera, from first to last
sighting. `media watch export` copies a stretch's stills, fetches a clip from each
camera's recorder, and writes the timeline and a `manifest.json` with every
file's SHA-256, so what is handed over can be shown later to be what was
exported.

## What is left to the place

What counts as odd (someone staying too long, someone at night, someone
trying car doors), who may see what, how long anything is kept, and the signs
the law asks for are decisions of the place that runs the cameras, not of the
engine. The engine answers questions; a place's own rules read its
`--json` output.

## The tables

| Table | What it holds |
| --- | --- |
| `media_watch.cameras` | Each camera: its slug and name, where its recordings come from, and what the recorder calls it |
| `media_watch.frames` | Each still: its image asset, its camera, the moment it shows, and when it was looked at |
| `media_watch.sightings` | Each person, vehicle or plate in a still: its box, how sure, how it looks (`appearance`, `reid`), its track and group, and whose it is if a person said |

Faces are `media_image.faces`, joined by the still.


## Every minute: an inbox, a cheap look, and escalations as graphs

`media watch probe` takes a JSON list of stills (`{path, camera, at, key}`), puts each on record,
looks at the ones not looked at yet, and prints every still's people and faces as JSON. It is what the
periodic runner in `packages/media-watch-flow` calls for its cheap look; that package keeps the inbox,
the decisions and every escalation run in `media_watch.inbox`, `objects`, `escalations` and
`cursors`, and runs escalations as FBP graphs whose nodes wrap the commands above. See its README.
