# Adapters

The engine never imports a database driver, a model library or an effects
library by name. It asks for whatever fills a **slot** and is handed an object
that does the job.

- Swapping a model is a setting, not a code change.
- Built-in adapters are MIT, Apache-2.0 or BSD, and so is everything they
  import. The registry refuses to register a built-in under any other license.
- A tool under another license is still usable. Its adapter lives in a separate
  package, under its own license, and the engine finds it at run time.

## Slots

| Slot | Fills | Built in |
| --- | --- | --- |
| `database` | the PostgreSQL driver | `pg8000` |
| `transcription` | speech to text, with word timings | `whispercpp` |
| `detection` | objects and people in a frame | `onnx`, `torchvision`, `words` |
| `segmentation` | what each part of a picture shows, told apart by the names it is given | `words` |
| `speaker` | a voice as numbers, alike for one person and apart for two | `onnx` |
| `faces` | the faces in a photograph, each as numbers alike for one person and apart for two | `onnx` |
| `appearance` | how someone in a still looks, as numbers alike for the same clothes and build | `colors`, `clip` |
| `speech` | text to speech | `http`, `mlx`, `kokoro` |
| `denoise` | a voice with the noise under it taken off | `ffmpeg` |
| `separation` | a recording pulled apart into the voice and what was under it | |
| `voice_conversion` | one voice re-spoken in another | |
| `image` | a picture made from a description | `mflux` |
| `video` | a piece of video made from a description | `diffusers` |
| `audio` | a sound made from a description | `moss` |
| `music` | music made from a description, to go under a script | `acestep` |
| `lip_sync` | a face re-timed to new speech | |
| `effects` | audio effects | `ffmpeg` |
| `text` | text generation and judgement | `http` |
| `embedding` | text and image embeddings | `http` |
| `browser` | a page opened, watched and printed | `chrome` |
| `visuals` | a moving picture drawn in time with a recording | `vim3d` |
| `render` | a scene file made into numbered frames | `vim3d` |
| `reading` | the words on a page or a frame, line by line | `onnx`, `http` |

Slots fill in as the engine lands; see the [roadmap](./ROADMAP.md). `media adapters`
lists what is installed on your machine, built in and plugged in.

## Using one

```python
from constructive_media import adapters, effects

backend = adapters.get("effects")            # the default, or the one settings choose
backend = adapters.get("effects", "ffmpeg")  # by name

effects.apply("line.wav", "line-wet.wav", effects.Effects(reverb="hall", gain=-3))
```

Which adapter fills a slot is decided, in order, by the name passed in, then
`CONSTRUCTIVE_MEDIA_ADAPTER_<SLOT>`, then the slot's default:

```sh
export CONSTRUCTIVE_MEDIA_ADAPTER_EFFECTS=ffmpeg
```

Where an adapter can load more than one model, `CONSTRUCTIVE_MEDIA_MODEL_<SLOT>`
chooses it:

```sh
export CONSTRUCTIVE_MEDIA_MODEL_DETECTION=dfine_s
```

An adapter's libraries are imported the first time it is used, never before.

## Writing a plugin

A plugin is an ordinary Python package. It declares an entry point:

```toml
[project.entry-points."constructive_media.adapters"]
my_plugin = "my_plugin:adapters"
```

and that entry point returns its adapters:

```python
from constructive_media.adapters import Adapter, lazy

def adapters():
    return [
        Adapter(
            slot="effects",
            name="my-effects",
            factory=lazy("my_plugin.effects:MyEffects"),
            license="GPL-3.0-only",   # the SPDX identifier, stated honestly
            summary="What it does, in a line",
        )
    ]
```

Install the package next to `constructive-media` and the adapter is available
by name. A plugin cannot replace a built-in adapter, and one that fails to load
is skipped with a warning rather than stopping the engine.

What an adapter must do is set by its slot:

| Slot | Interface | In short |
| --- | --- | --- |
| `database` | `constructive_media.db.Driver` | `connect(database)` returns a connection whose cursors take `%s` parameters and return tuples |
| `transcription` | `constructive_media.transcription.Transcriber` | `transcribe(audio, language, prompt)` returns what was said as segments, with a start and an end for every word |
| `detection` | `constructive_media.detection.Detector` | `detect(images, confidence)` returns the detections for each image, boxes as shares of the frame |
| `faces` | `constructive_media.faces.Finder` | `find(images, confidence)` returns the faces in each image, the image turned the right way up: each a box and five points as shares of the image, a score, and its numbers at unit length. Its `model` is kept beside every face, and faces found by two models are never compared |
| `appearance` | `constructive_media.watch.appearance.Describer` | `describe(image, boxes)` returns numbers at unit length for each box of a picture, alike for the same clothes and build. Its `model` and `size` are kept beside every sighting: 256 numbers go in `appearance`, 512 in `reid`, and numbers from two models are never compared |
| `speaker` | `constructive_media.speakers.Embedder` | `embed(sounds)` returns one row of numbers for each stretch of sound, at unit length, close together for one voice |
| `voice_conversion` | `constructive_media.conversion.Converter` | `convert(source, target, like=clip)` writes what `source` says as a WAV file at `target`, in the voice heard in `clip`, and returns where it wrote it. The words, their timing and their tune are the recording's; the voice is the clip's. Its `name` and `model` are printed beside what it made |
| `separation` | `constructive_media.separation.Separator` | `separate(source, folder)` writes the parts of `source` into `folder`, each a WAV file, and returns where each is by its name. One part is `voice`; the others are `rest`, or a name each. Its `name` and `model` are printed beside what it made |
| `lip_sync` | `constructive_media.lipsync.Syncer` | `sync(video, speech, target)` writes `video` to `target`, an MP4 file, with the mouth of the face in it saying `speech`, and returns where it wrote it. The picture runs as long as the speech; sound in what it writes is ignored. Its `name` and `model` are printed beside what it made |
| `visuals` | `constructive_media.visuals.Visualizer` | `draw(channels, target, fps=, width=, height=, scene=)` writes a silent MP4 to `target` with one frame for each value in `channels` (`loudness`, `bass`, `mid`, `treble`, `onset`, `travel`, all as long as each other), and returns where it wrote it. `scene` is a file in the adapter's own words, or none for its own. The engine lays the recording under it. Its `name` and `model` are printed beside what it made |
| `render` | `constructive_media.render.Renderer` | `render(job, engine=, frames=)` writes the frames of `job.scene` from the first to the last of `frames` (both rendered; None for the scene's own range) as `job.frame_path(n)`, numbered by the scene's own frame numbers, and returns each frame it wrote (`Rendered`: frame, path, seconds) and notes in words. It says the scene files it reads (`kinds`), its `engines` (the default first), the `formats` it writes and its `limits`, and raises `RenderError(code, message, frame)` when it cannot. One that reads a scene another cannot may also `export(scene, target, frames=, fps=, aspect=, channels=)` it as a `.glb`, which makes it a bridge |
| `reading` | `constructive_media.reading.Reader` | `read(image)` returns a `Reading`: the text in the order it was read, and its lines, each with its box (left, top, width and height as shares of the picture) and a confidence from 0 to 1 when the reader can tell, else None. `cut_off` is true when it stopped for want of room, as a model in a loop does. Its `name`, `model` and `recipe` (anything else that shapes what it reads, such as a prompt) are kept beside every reading |
| `effects` | `constructive_media.effects.EffectBackend` | `apply(source, target, effects)` writes the audio with the effects applied, and answers a WAV file of floats with one, so a track that passes full scale on its way into a mix is not clipped. It may also say how long its effects ring, with `ring(effects)`, and a mix leaves that much room |
| `image`, `video`, `audio` | `constructive_media.generate.Maker` | `make(request, target)` writes the picture, the piece of video or the sound a request describes to `target`. Its `name` and `model` go on record beside what it made. It may say what a request costs, with `price(request)`. One that asks a service and is answered later has `submit(request)`, `poll(job)` and `fetch(job, target)` in place of `make` (`constructive_media.generate.Later`), and `media collect` brings in what it made |

## Evals

Every slot that makes something can be checked. An eval looks at one piece of
work and scores it from 0 to 1; it has a bar, the share of pieces that must
pass, and a number of tries, after which a piece is marked for a person
instead of being made again. Nothing is tried forever.

The engine brings four:

| Slot | Eval | Passes when |
|---|---|---|
| `speech` | `said` | the take, listened back to, is not garbled and does not begin with the end of the voice's recording. This is the check every line of a script gets; a line has 5 tries |
| `transcription` | `words` | a line whose words are known is heard with at most 15% of them wrong |
| `reading` | `words` | a page whose words are known is read with at most 5% of them wrong ([READING.md](./READING.md#checking-a-reader)) |
| `detection` | `things` | a picture whose things are known: what is found agrees with what is there at 0.6 or more, counting what is missed and what is made up ([Checking a detector](#checking-a-detector)) |

`media eval SLOT --voice PERSONA` says made-up lines in a voice, once each
with no second try, runs every eval of the slot on them and adds the run to
`evals.jsonl` in the engine's home, with the adapter's and the model's names.
`--adapter NAME` picks which adapter of the slot is checked, so two can be put
side by side. It exits 1 when the slot is below a bar.

```sh
media eval speech --voice ada --adapter mlx
media eval transcription --voice ada --adapter whispercpp
```

Lines said by a synthetic voice test the plumbing more than they measure real
accuracy: a transcriber hears a made voice more easily than a room of people.

A plugin adds evals on top of the engine's, never in place of them. Its entry
point is in the `constructive_media.evals` group and returns an `Eval`, a list
of them, or a function returning either:

```toml
[project.entry-points."constructive_media.evals"]
my_eval = "my_plugin:evals"
```

```python
from constructive_media.evals import Eval, Score

def no_long_silence(case):
    # case: meant, heard, reference, audio (the take's path)
    ok = ...
    return Score(ok, 1.0 if ok else 0.0, "" if ok else "a long silence")

def evals():
    return [Eval(slot="speech", name="no-long-silence", judge=no_long_silence, bar=0.9)]
```

A plugin's speech eval runs on every take of every line that passed the
engine's own check. A take it fails is said again, as any failed take is, with
the eval's name and reason as the reason. An eval that raises fails the take
and does not stop the script.

## Transcription

`whispercpp` runs OpenAI's Whisper through
[whisper.cpp](https://github.com/ggml-org/whisper.cpp). whisper.cpp is a
program you install (`brew install whisper.cpp`, or build it); the engine runs
its `whisper-cli` and `whisper-vad-speech-segments` and needs no Python package
for it. The model you choose is downloaded on first use and checked against a
pinned hash. `CONSTRUCTIVE_MEDIA_MODEL_TRANSCRIPTION` takes a name the adapter
knows (`large-v3-turbo`, `large-v3`, `medium`, `small`, `base`, `tiny`, and
their English-only and smaller-file variants) or the path of any model file in
whisper.cpp's format.

The adapter does five things on purpose, each because the plain way measured
worse:

- **Only speech is heard.** The stretches where nobody speaks are found first
  and left out. Given a whole noisy recording, the same model wrote two fifths
  more words, the extra ones over noise.
- **Speech is handed over in pieces that fit Whisper's thirty-second window and
  end on a pause.** A word that straddles the edge of a window is a word lost.
  A stretch with no pause in it is left whole, never cut mid-sentence.
- **Nothing already written is fed back in**, which is what sends Whisper into
  repeating one line for minutes.
- **Word times come from the model's attention** rather than its own timestamp
  guesses. It costs about a fifth more time.
- **A vocabulary is shown where it is safe.** `media vocabulary` holds the names
  and terms no general model will guess, and they are shown to the model
  before it listens. That costs something: shown a vocabulary, Whisper stops
  marking time as it writes. So only pieces that fit one window are shown it,
  and the two smallest model families never are.

Measured on one Apple silicon desktop, model already downloaded. The scripted
recording is 6.6 minutes and 1,051 words of synthetic speech read from a known
script; the other two are real recordings of people talking, with nothing to
check the words against:

| Model | Scripted speech, 6.6 min | Dense talk, 6.9 min | Sparse, noisy talk, 5.5 min |
| --- | --- | --- | --- |
| `large-v3-turbo` (default) | 9.0 s, 1.1% of words wrong | 12.3 s | 5.8 s |
| `base` | 5.3 s, 1.0% of words wrong | 6.7 s | 4.4 s |
| `base`, whole file at once | 5.1 s, 3.1% of words wrong | 5.4 s | 4.3 s |

On clean scripted speech the small model keeps up. On real talk it does not:
`base` wrote down 81% of the words `large-v3-turbo` found in the dense
recording and 70% in the noisy one. The Python `openai-whisper` package with
its `base` model, run the usual way on the same two recordings, took 10.1 s and
14.4 s and found 82% and 73%.

What a vocabulary does, with `large-v3-turbo`: on the scripted recording,
wrong words fell from 12 to 5, and in a shorter script built around two made-up
names, those names came out right 8 times of 8 instead of 2. On the dense
recording it changed about one word in a hundred. With `base` it lost or
changed a fifth of the words in the noisy recording, which is why `base` and
`tiny` are never shown one. `media transcribe --no-vocabulary` leaves it out,
and `--vocabulary-of PROJECT` listens for another project's terms in place of
the recording's own.

One thing is not fixed. A piece heard with nothing before it is sometimes
written without capitals or punctuation: 14 of the dense recording's 159
segments, 9 of 127 with a vocabulary shown. The words and their times are
unaffected, and the engine breaks such a run at its longest pauses instead of
at sentences.

Whatever the adapter, the engine tidies what comes back before storing it:
segments are cut into sentences, captions for sounds (`[MUSIC]`) are dropped,
so is the vocabulary read back as if it were speech, and so is a line repeated
over and over.

## Detection

Two detectors are built in.

`onnx`, the default, runs transformer detectors through ONNX Runtime. It knows
two [D-FINE](https://github.com/Peterande/D-FINE) models and three
[RF-DETR](https://github.com/roboflow/rf-detr) models by name and downloads
the one you choose on first use, checked against a pinned hash. It also runs
any model exported in the same shape: point `CONSTRUCTIVE_MEDIA_MODEL_DETECTION`
at a folder holding `model.onnx` and its `config.json`, and the
`preprocessor_config.json` it was published with if its pictures are not 640
pixels square.

All of them are trained on COCO's 80 classes: people, cars, trucks, buses,
motorcycles, bicycles, animals, bags, furniture and things on a table. A class
outside those, such as a parcel or a tripod, is not found by any of them. Two
families name a few classes differently (`motorbike` and `motorcycle`, `sofa`
and `couch`, `tvmonitor` and `tv`). The built-in detector answers with one
name for each, the one COCO gives it, so what is found can be asked for by one
name whichever model found it.

`torchvision` runs any detection model torchvision can build by name. Use it
when PyTorch is already part of your setup.

The `onnx` models were measured here, through this adapter, on 500 pictures
drawn at random from COCO's validation set, on the CPU of one Apple silicon
desktop, reading the files included. AP is COCO's box AP over all classes, and
then over people and over road vehicles alone (bicycle, car, motorcycle, bus,
truck). Published is what each model's authors report on the whole set:

| Model | Frames a second | AP | People | Vehicles | Published AP |
| --- | --- | --- | --- | --- | --- |
| `dfine_n` (default) | 45 | 44.1 | 54.4 | 46.7 | 42.8 |
| `dfine_s` | 26 | 50.0 | 60.0 | 51.9 | 48.5 |
| `rfdetr_nano` | 30 | 50.0 | 58.0 | 51.4 | 48.4 |
| `rfdetr_small` | 17 | 54.7 | 62.5 | 55.9 | 53.0 |
| `rfdetr_medium` | 11 | 56.0 | 64.3 | 55.8 | 54.7 |

RF-DETR also answers with fewer boxes for one thing: at the usual bar of 0.35
it gave 6 to 7 boxes a picture where D-FINE gave 11 to 12, for a higher AP.
That is what a cut feels: on the same 500 pictures, `media eval detection`
(below) has `dfine_n` and `rfdetr_small` each find 2 in 3 of the things
marked, but 57% of the boxes `dfine_n` gave were of nothing marked, against
29% of `rfdetr_small`'s.

### Finding things by name

The detectors above know the classes they were trained on and nothing else.
`words` is given names and looks for those, so a thing no list has can still
be found:

```sh
media detect --find "tripod, microphone, cardboard box"
media detect --find "traffic cone" --match site-visit --confidence 0.3
```

It runs [OWLv2](https://huggingface.co/google/owlv2-base-patch16-ensemble)
(Apache-2.0) through ONNX Runtime, downloaded on first use (614 MB) and
checked against a pinned hash. A name is a word or a few, as you would say
it; the detection is kept under the name you gave. `--find` looks in the
frames `media detect` has already searched and keeps what it finds beside
what was found before; looking again for a name replaces that name's answer.
Any detector that takes names can be used in its place (`--adapter`): a
plugin's adapter does when it has `things` and `looking_for(things)`.

It is slower than the others and wrong more often, so use a trained detector
for a class it has. Measured here on 163 pictures from COCO marked with eight
things COCO's 80 classes do not have (box, camera, microphone, tripod, guitar,
ladder, speaker, traffic cone; 455 of them, from the LVIS annotations), on the
CPU of one Apple silicon desktop, at about a second a picture:

| Bar | Found | Boxes made up |
| --- | --- | --- |
| 0.20 | 61% | 58% |
| 0.30 | 49% | 38% |
| 0.35 (the default) | 47% | 30% |
| 0.40 | 44% | 23% |

At the default bar it found 20 of 24 tripods, 41 of 49 speakers, 41 of 54
traffic cones and 25 of 39 microphones, but 23 of 169 boxes: things that fill
a fair part of the frame are found far more often than small ones in a crowd,
and the boxes were stacked by the dozen in a few pictures. Read it as "is there one in this shot, and about where", not as a
count. Check it on your own pictures before relying on it: mark a few dozen
and run `media eval detection --pictures marked/ --adapter words`, which
looks for every name you marked.

### Checking a detector

```sh
media eval detection --pictures marked/
CONSTRUCTIVE_MEDIA_MODEL_DETECTION=rfdetr_small media eval detection --pictures marked/
```

```
detection (onnx, rfdetr_small): things: 397 of 500 pictures passed, bar 80%: failed
2352 of 3511 things found (67%); 957 boxes made up (29% of what it gave); 57 ms a picture
  person: 739 of 932 found, 214 made up
  car: 106 of 155 found, 54 made up
  ...
```

`marked/` holds your own pictures, each with a `.txt` of the same name beside
it that says what is in it, one thing a line: its name, then the centre, width
and height of its box as shares of the picture.

```
person 0.42 0.55 0.20 0.70
dining table 0.50 0.85 0.90 0.25
```

That is the layout labelling tools export as YOLO, with the name written out
in place of a number. A picture with nothing in it has an empty file. Mark
everything in a picture that the detector should find, and nothing else: a
thing it finds that is not marked counts as made up.

A box counts when the detector is at least 0.35 sure of it (`--confidence`),
as in `media detect`. It finds a marked thing when it has the same name and
the two overlap by at least half of the ground they cover together; each
thing is found once. A picture's score is 1 when everything in it was found
and nothing made up, and it passes at 0.6. The count by name is what tells you
whether a model can do your job: a name it never finds, such as a thing COCO
has no class for, shows as `0 of N found`. The run is added to `evals.jsonl`
in the engine's home with the detector's name and model, so two can be
compared on the same pictures. A detector that takes names is told to look
for every name marked in the folder, or for those given with `--find`. No picture is made up for this eval: without
`--pictures` there is nothing to check.

The published numbers answer which model is better on COCO. Fifty pictures of
your own, marked, answer which is better on what you film.

`torchvision` was measured on 60 frames on the same desktop, and its accuracy
is the published one:

| Model | Frames a second | Published AP |
| --- | --- | --- |
| `fasterrcnn_resnet50_fpn_v2` (default) | 9 on the GPU, 1 on the CPU | 46.7 |
| `fasterrcnn_mobilenet_v3_large_320_fpn` | 65 on the GPU, 9 on the CPU | 22.8 |

## Segmentation

A detector draws a box round a thing. `segmentation` colours the ground in: it
is for what has no edges of its own to box, as a lawn, a pavement or bare
earth in a picture taken from above. `media segment` is given a picture and
names, and writes the patches of each name as GeoJSON polygons:

```sh
media segment block.png --find "grass lawn, trees, paved sidewalk, sand, road with cars, building roof" \
  --keep "grass lawn, trees, paved sidewalk, sand" \
  --bbox=-122.4190,37.7783,-122.4162,37.7805 --tile 400 \
  --out block.geojson --picture block-told-apart.png
```

Every name competes for every pixel, and a pixel goes to the name that fits it
best if it fits at least `--confidence` well (0.3). So name what is to be told
*from* what you want as well (the road, the roofs), and keep only what you want
with `--keep`. A name is a word or a few, as you would say it; two words often
tell more than one ("grass lawn", "road with cars").

`--bbox` is the picture's corners in degrees (west, south, east, north), for a
picture taken from above with north up: the shapes are then longitude and
latitude and each carries its `area_m2`, so they lie on a map beside public
data. Without it they are shares of the picture, across and down from its top
left. `--tile` looks at a large picture in overlapping squares that many
pixels a side and lays the answers together; choose it so that what you are
looking for fills a fair part of a square (a lawn in a square 100 m across,
not in a whole district). `--picture` writes the picture with each name's
ground coloured in, to look at before trusting the shapes.

The shapes are drawn coarse on purpose: one label for each square of `--cell`
pixels (8), lone squares given to what is round them, stair steps
straightened, and patches and holes of fewer than `--smallest` cells (6) left
out. What is written is small enough to keep and to build on: a scene can
raise grass on one name's polygons and scatter trees on another's.

The built-in adapter, `words`, runs
[CLIPSeg](https://huggingface.co/CIDAS/clipseg-rd64-refined) (Apache-2.0)
through ONNX Runtime, downloaded on first use (545 MB) and checked against a
pinned hash. It needs what the detectors need (`pip install ".[detection]"`). It takes about a second and a half a name a square on a CPU: a
picture 1600 pixels a side, seven names, in squares of 400, took under three
minutes on eight cores. It was not trained on pictures from above and is
wrong at the edges by a few metres, so read what it gives as "there is a lawn
here, about this shape" and look at `--picture`. In one orthophoto of a city
square, 30 cm to a pixel, it told the lawns, the playgrounds, a sand court,
the paving and the street trees apart; rows of small clipped trees over paving
it gave to the paving.

Another model is a setting (`CONSTRUCTIVE_MEDIA_MODEL_SEGMENTATION`, a folder
holding `model.onnx`, `vocab.json` and `merges.txt`), and another way of
telling a picture apart is an adapter: anything with `name`, `model` and
`segment(image, names, tile)` that returns a `Segments`
(`constructive_media.segmentation`), chosen with
`CONSTRUCTIVE_MEDIA_ADAPTER_SEGMENTATION` or `--adapter`.

## Reading

A reader is given a picture, a page of a document or a frame of a video, and
says what is written on it. Two are built in, and neither is believed alone:
`media read` reads a page with more than one and compares them word by word
([READING.md](./READING.md)).

`onnx`, the default, runs [PP-OCRv6](./MODELS.md#reading-the-words-on-a-page-or-a-frame)
(Apache-2.0) through ONNX Runtime: one model finds the lines on the page, the
other reads each. Everything between them is the engine's own, in numpy, scipy
and pillow: the usual way of running these models brings OpenCV, which the
[licensing rule](./LICENSING.md) keeps out. It says where every line is and how
sure it is, never loops, and counts in its notes any line it left out as read
too unsurely. It makes
character mistakes a large model does not (a 0 for an O, an S for a $), and it
reads a page in rows, top to bottom, whatever its columns: a witness, and a
reader of its own when nothing else is there.

`http` asks any vision or OCR model on a server that answers `chat/completions`
with a picture in the message: mlx-vlm's server, Ollama, llama.cpp's server,
vLLM. Nothing is imported for it. There is no default server:

```sh
export CONSTRUCTIVE_MEDIA_URL_READING=http://127.0.0.1:8090/v1
export CONSTRUCTIVE_MEDIA_MODEL_READING=mlx-community/olmOCR-2-7B-1025-mlx-8bit
media read page.png --reader http
```

Each of these models reads best when asked as it was trained. The prompt is
chosen by a word in the model's name: olmOCR, PaddleOCR-VL, LightOnOCR and
GLM-OCR are known; any other is asked for the page as plain text, mistakes
included. `CONSTRUCTIVE_MEDIA_EXTRA_READING={"prompt": "..."}` sets your own.
A model that runs out of room before it finishes has very likely gone round in
a loop, and its reading says so.

The same reader reads a frame of a video: `media shorts render` reads one frame
of each line of a short for money shown on a slide, and `media shorts sentences
--screen` says what is on screen behind each sentence. Frames read are kept in
the work folder, so nothing is read twice.

Several readers are named at once as `ADAPTER[:MODEL][@URL]`:
`onnx`, `onnx:ppocrv6_small`, `http:a-model`, `http:a-model@http://127.0.0.1:8091/v1`.

### Serving a reader on a Mac

[mlx-vlm](https://github.com/Blaizzy/mlx-vlm) (MIT) runs these models on Apple
silicon and serves them. Install it apart from the engine, in an environment of
its own: it brings OpenCV, so it is run as a server and never imported.

```sh
uv venv ~/.mlx-vlm && VIRTUAL_ENV=~/.mlx-vlm uv pip install mlx-vlm
~/.mlx-vlm/bin/python -m mlx_vlm.server --host 127.0.0.1 --port 8090 \
    --model mlx-community/olmOCR-2-7B-1025-mlx-8bit
```

The model is fetched from Hugging Face the first time and kept there. Give each
model a port of its own when two are to read the same pages, and keep the host
at `127.0.0.1`: the server answers anyone who can reach it. Ollama serves the
models it has (`ollama pull glm-ocr`) on `http://127.0.0.1:11434/v1` the same way.

Measured on one Apple silicon desktop, on a scanned legal document of 87 pages
at 200 dots an inch: typewritten, with stamps, handwriting, small print and a
table. Trust is what came of comparing every reader with the others word by
word, and the disagreements with the page:

| Reader | Model | License | A page | Trust |
| --- | --- | --- | --- | --- |
| `http` | olmOCR 2, 7B, 8-bit | Apache-2.0 | 15 s | The faithful one: in every disagreement on the body pages it had the page's own wording, its typing errors included. Leaves out page numbers; guesses at handwriting |
| `http` | PaddleOCR-VL 1.6, 5-bit | Apache-2.0 | 1.5 s | Fast and good on tables, but quietly puts the page right (a "from" the page misspells read as "form", a name spelled as it is more often spelled), and looped on 4 pages of 87. A second opinion |
| `http` | LightOnOCR 3, 1B, 8-bit | Apache-2.0 | 4 s | Clean, but looped on 2 pages (rows of dots in a contents page) |
| `http` | GLM-OCR, bf16 | MIT | 6 s | On a trial of nine pages it dropped lines without a trace, looped on the contents page and changed a digit |
| `onnx` | `ppocrv6_small` | Apache-2.0 | 1 s on the CPU | Never loops or drops a line; character mistakes, and rows rather than columns. A witness |

What came of it: never trust one reader, have two from different families read
each page and a third witness, look at the page wherever they disagree, and
look harder at a page whose count of words is far from the others'. No reader
read handwriting reliably.

Readers that are not built in, each a plugin's to add: Apple's Vision
framework (fast and good on clean print, Mac only), readers whose weights carry
use restrictions, and hosted services.

## Faces

`onnx`, the one built in, runs two of OpenCV's models through ONNX Runtime,
without OpenCV: [YuNet](https://huggingface.co/opencv/face_detection_yunet)
(MIT) finds each face and five points on it, and
[SFace](https://huggingface.co/opencv/face_recognition_sface) (Apache-2.0)
turns the face, cut out and turned upright by those points, into 128 numbers.
A photograph larger than 1,400 pixels is also looked at in four overlapping
quarters, so a face too small to find in the whole is found in a quarter.

Measured on 19 family photographs of 1,632 to 2,048 pixels on one Apple
silicon desktop, on the CPU: 40 to 95 ms a photograph, the file read
included, and 64 faces found, the most in one photograph 13, at the back of a
crowd. The clear faces made seven groups at a likeness of 0.5, the blurred
ones in the crowd were left out of them, and naming two faces of one group had
the other four suggested as the same person and no face of anyone else.

What is done with the numbers is the engine's, whatever fills the slot:
[Photographs](./PHOTOS.md).

## Speakers

`onnx` runs speaker models through ONNX Runtime. It knows three
[WeSpeaker](https://github.com/wenet-e2e/wespeaker) models by name and
downloads the one you choose on first use, checked against a pinned hash. It
also runs any model of the same shape, one that takes 80-band filterbank
frames and gives one row per sound: point `CONSTRUCTIVE_MEDIA_MODEL_SPEAKER` at
a folder holding `model.onnx`.

Measured on the CPU of one Apple silicon desktop, on windows of a second and a
half:

| Model | File | Speed |
| --- | --- | --- |
| `campplus` (default) | 29 MB | 420 times real time |
| `resnet34` | 27 MB | 165 times |
| `resnet221_lm` | 95 MB | 36 times |

The adapter only turns sound into numbers. What the engine does with them is
the same whatever fills the slot:

- **It listens where the transcript says someone spoke**, a second and a half
  at a time, and groups what it hears. A line goes to the voice most of it
  sounds like.
- **Nobody has to say how many people there are.** A group is split while its
  two halves sound like different people. `media diarize --voices 3` says it
  outright when you know.
- **A short "yes" is given to a voice only when it is clearly that voice**, and
  is otherwise left unknown. A wrong name on a line is worse than none.
- **When it is unsure whether there are two people or one, it says two.** Two
  voices that turn out to be one person are put right by giving both the same
  name. Two people merged into one voice cannot be put right without going
  over the recording again.
- **Names are yours to give.** A voice is `voice1` until `media name` says who it
  is. Going over a recording again keeps its names. A voice named in one
  recording, or like a persona's clip in the voice library, is offered in the
  next with how alike it is, up to three people, as an offer only: `media name`
  says yes, and `--new --character` makes someone nobody knew a character who is
  offered wherever they are heard again. The library's clips are heard once for
  each speaker model and kept in the work folder.

Measured on real recordings of people talking, checked against voices that had
been named by hand:

- One recording, an hour and three quarters: gone over in 15 seconds,
  decoding included. Of what each voice was given, 99.3% belonged to one
  person. One line in fourteen was left unknown, most of them too short to
  try, under 0.4 seconds.
- ECAPA through PyTorch, which this replaced, took 379 seconds on that
  recording for the model alone where CAM++ takes 8, and agreed with the named voices less often: 94.2%
  against 99.1%.
- Five recordings of one event, on good microphones and poor ones: no two
  people were merged into one voice in any of them, and between 93% and 100% of
  each voice's time belonged to one person. Where 9, 5, 4, 4 and 5 people could
  be told apart by hand, it found 12, 6, 5, 6 and 5 voices: someone who speaks
  at length is now and then found twice.
- That last default was learned the hard way. Set by one recording on a good
  microphone, the bar for "two people" merged different people on three of the
  other four. On a poor microphone the room is in every voice, and two people
  measured as alike as 0.64 where on a good one they measured 0.47 at most.
  `--alike` moves the bar.
- Pieces shorter than a window, cut from the middle of longer speech so the
  answer was known: at 0.4 seconds, 77% were clear enough to place and 97.6% of
  those were placed right; at 0.8 seconds, 95% and 99.6%. A real "yes" is
  harder than a piece cut from a sentence.
- One person on two microphones measured 0.55 and up; two different people,
  0.47 at most. That gap is why a name is suggested across recordings, and it
  comes from one event, which is why it is only suggested.

## Speech

A synthesizer is given words and a voice and writes a recording of them being
said:

```python
from constructive_media import speech

voice = speech.Voice("ada", emotion="warm", profile="the-name-the-server-knows-her-by")
speech.synthesizer().say("The lantern is lit at dusk.", "line.wav", voice=voice, seed=507)
```

A line can be asked for at a speed of its own (`speed:` in a script, `--speed`
on `media say`). A synthesizer that can be told how fast to speak says so
with `paces = True`, and its `say` then also takes `speed`, a pace against
its own where 1 changes nothing; it is passed only for a line asked for at
another. The takes of a synthesizer without it are stretched in time by
ffmpeg, pitch kept, as each is made (`audio/pace.py`): nothing has to be
added to an adapter for a script's speed to work.

A voice belongs to a persona and has an emotion. A line asks for a persona and
an emotion; when the persona has no voice for that emotion its neutral voice
speaks, and failing that the first it has. No voice is kept in this
repository, and no recording: a voice is a row that says which adapter speaks
it and what that adapter knows it by.

```sh
media voice "Ada Field" the-name-the-server-knows-her-by --new
media voice ada-field another-name --emotion whisper --seed 31
media voices
```

The built-in adapter reaches any server that answers the `audio/speech`
request, which many programs that run a speech model do. Nothing is sent until
you name the server and the model:

```sh
export CONSTRUCTIVE_MEDIA_URL_SPEECH=http://localhost:8080/v1
export CONSTRUCTIVE_MEDIA_MODEL_SPEECH=the-name-the-server-knows-it-by
```

`CONSTRUCTIVE_MEDIA_KEY_SPEECH` holds a key for a server that wants one.
`CONSTRUCTIVE_MEDIA_EXTRA_SPEECH` is a JSON object sent with every request,
such as `{"speed": 0.95}`. The server is asked for a WAV file; whatever else it
sends is made into one.

A speech model does not always say what it was given, and what it gets wrong
changes with the seed. So a line is said, listened back to through the
`transcription` slot, checked, and said again with another seed until a take
passes (`constructive_media.audio.line`). The seed is sent as `seed`, which is
not part of the usual request: a server that takes it gives another reading
each time, and one that refuses it can be spared it with
`CONSTRUCTIVE_MEDIA_EXTRA_SPEECH={"seed": null}`. A server that says a line the
same way whatever the seed cannot mend a bad take by saying it again.

A take that reads right is then judged by its sound
(`constructive_media.audio.listen`): a moment that comes twice is a stutter,
and a line still speaking in its last twentieth of a second was stopped in the
middle of a word (`ending`: the digital silence at its end is dropped, and the
last 50 ms taken together are above -36 dB after 100 ms above -40 dB). Either
is said again with another seed. A line of one word is not judged by its
ending. An ending between -45 and -36 dB, and a quiet of 0.2 seconds or more
between two words with nothing written between them, are written on the line
in the manifest as `listen`, for a person, and are never a reason for another
take.

Those levels are the take's own, before a mix is brought to its loudness, and
they are settings, for a voice model that speaks much quieter or louder than
most:

| Variable | What it is | Default |
| --- | --- | --- |
| `CONSTRUCTIVE_MEDIA_LISTEN_STOPPED_DB` | The last 50 ms above this, in dB, is a line stopped: it is said again | `-36` |
| `CONSTRUCTIVE_MEDIA_LISTEN_UNSURE_DB` | Above this and not above that, the ending is noted; never over `LISTEN_STOPPED_DB` | `-45` |
| `CONSTRUCTIVE_MEDIA_LISTEN_SPEAKING_DB` | The 100 ms before must be above this for the line to have still been speech | `-40` |
| `CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S` | Seconds of quiet between two words that is a pause to note | `0.2` |
| `CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_DB` | The level a line is under to be quiet there | `-45` |

Each is a level from -90 to 0, or a length over 0; anything else is refused
when the command starts. They are read by `Settings` (`Settings.listen`) and
handed to `listen.ending` and `listen.quiets` by `audio.line.speak`, which
takes `settings=`. A line said at a speed of its own (`speed:`) has its quiets
made longer or shorter with it, so the length of a pause is divided by the
speed; the levels of an ending are judged on the take as it will be heard.

`media say scene.conv out/scene.flac` does this for every line of a
[`.conv`](https://github.com/constructive-io/conversation-format) script and mixes the
result (`constructive_media.audio.scene`).

A voice cloned from a clip keeps where the clip is and the words said in it.
A server that clones is sent them by naming them in the extra fields, since
servers do not agree on what to call them:

```sh
export CONSTRUCTIVE_MEDIA_EXTRA_SPEECH='{"voice": null, "ref_audio": "{reference:base64}", "ref_text": "{said}"}'
```

`{reference}` is the clip's path, `{reference:base64}` the clip itself,
`{said}` its words, `{persona}` and `{emotion}` whose voice it is. A field that
names something a voice does not have is left out, so one setting serves
cloned voices and the server's own. Making a clip, auditioning a voice and
sharing voices in a library are in [VOICES.md](./VOICES.md) and
[LIBRARIES.md](./LIBRARIES.md).

### On a Mac, with no server

The `mlx` adapter runs a speech model in the engine's own process on Apple
silicon, through [mlx-audio](https://github.com/Blaizzy/mlx-audio):

```sh
pip install "constructive-media[audio]" mlx-audio
export CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH=mlx
media say --voice ada "The lantern is lit at dusk." out/line.wav
```

Left to itself it loads Qwen3-TTS, which clones a voice from its clip and the
words said in it; `CONSTRUCTIVE_MEDIA_MODEL_SPEECH` names another model
mlx-audio can load, as a folder or a repository on Hugging Face. The first
line waits for the model to be fetched, a few gigabytes.

A voice with no clip and a `profile` is one of a model's own, asked for by
that name. The Qwen3-TTS that clones has none, so such a voice is said by the
one that does, which is fetched and loaded the first time one speaks:

```sh
media voice ada vivian --new      # aiden, dylan, eric, ono_anna, ryan, serena, sohee, uncle_fu, vivian
media say --voice ada "The lantern is lit at dusk." out/line.wav
```

A model you name yourself is asked for its own voices too, unless
`"named_voices"` in `CONSTRUCTIVE_MEDIA_EXTRA_SPEECH` names another.

A line is said at a
temperature of 0.3, which keeps a clone close to its clip;
`CONSTRUCTIVE_MEDIA_EXTRA_SPEECH='{"temperature": 0.5, "language": "french"}'`
changes what it is said with. Two models on one graphics processor at once can
stop a machine dead, so every `media` on a machine takes turns: a line is said
while holding one lock under the engine's home.

A model on a graphics processor can also stop without failing: it neither
raises nor finishes, and a script left to render overnight is found in the
morning one line in. For anything that runs with nobody watching, give a line
a limit:

```sh
export CONSTRUCTIVE_MEDIA_EXTRA_SPEECH='{"patience": 120}'
```

The model is then run in a process of its own. A line that has not been said
120 seconds after its turn on the graphics processor came is stopped, process
and all; it counts as a line that failed, so it is said again with another
seed, by a new process. Waiting a turn behind another `media` is not counted,
and neither is loading the model.

mlx-audio is MIT, and is not one of the engine's extras because it brings two
packages under MPL-2.0 with it, tqdm and certifi. You install it yourself,
knowing that; the engine needs neither.

Any other model that runs in the engine's own process is an adapter too, built
in when everything it needs is within [the rule](./LICENSING.md) and a plugin
when it is not. It is handed the voice's clip and the words said in it, and
can be chosen per voice, by the voice's `engine`.

### A small, quick model

The `kokoro` adapter runs [Kokoro](./MODELS.md#speech-text-to-a-voice), a
model of 82 million weights, through mlx-audio on Apple silicon. On one
desktop it said the first sentence of an answer in about 160 thousandths of a
second once warm, and `media talk --measure` came to 1.2 seconds from the end
of a sentence to the first sound. It does not clone: it speaks in a voice of
its own, or in a [mix of them](./VOICES.md#one-that-leans-towards-a-recording).

```sh
pip install "constructive-media[audio]" mlx-audio misaki spacy
python -m spacy download en_core_web_sm
export CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH=kokoro
media talk --profile af_heart
```

A voice's `profile` is the name of one of the model's own, as in `af_heart`,
or the path of a table that `media mimic` wrote, a `.safetensors` file. A
voice whose `engine` is `kokoro` is spoken by this adapter whatever
`CONSTRUCTIVE_MEDIA_ADAPTER_SPEECH` says, and then
`CONSTRUCTIVE_MEDIA_MODEL_SPEECH` and `CONSTRUCTIVE_MEDIA_EXTRA_SPEECH` are
left for the adapter they were set for. When it is the one chosen, the model
is `mlx-community/Kokoro-82M-bf16` unless another is named, and
`CONSTRUCTIVE_MEDIA_EXTRA_SPEECH='{"speed": 1.1, "language": "british"}'`
changes how fast it speaks and what a table that does not say is read as.
A line's own `speed:` is given to the model as that much of the speed set
here, and nothing is stretched.

None of what it needs is one of the engine's extras, and
[LICENSING.md](./LICENSING.md#dependencies) says what each is under. The model
is handed sounds, not letters, and [misaki](https://github.com/hexgrad/misaki)
turns one into the other with a dictionary. A word the dictionary does not
have, a name or the name of a program, misaki hands on to espeak-ng through a
package that is GPL-3.0, and without that package the model leaves the word
out of the sentence and says nothing about it. This adapter does not need the
package. Such a word is read by its spelling, by `speech/sounding.py`: roughly,
as a stranger would read it aloud, and it is heard. Somebody who has installed
the GPL package gets what misaki does with it, and other languages than
English, which this adapter does not read by itself.

A number is the same story with a smaller ending. misaki writes `1984` out in
words with `num2words`, which is LGPL, and cannot be imported without it.
Where it is not installed, `speech/numerals.py` stands in its place and says
the same words for English: *nineteen eighty-four* for a year, *twenty-first*
for `21st`, *three point one four*.

### An adapter whose voices can be mixed

[`media mimic`](./VOICES.md#one-that-leans-towards-a-recording) mixes a
model's own voices until they lean towards a recording. It needs three things
more of a synthesizer than `say`, and a name for the kind of file it writes.
An adapter without them is told so when a voice is asked of it:

```python
suffix = ".safetensors"

def voices(self) -> list[str]:
    """The voices it has of its own, by name."""

def table(self, voice) -> array:
    """One of them as its numbers: the same shape for every voice."""

def write(self, table, target, *, of=()) -> Path:
    """Write a table down as a file whose path is a profile `say` speaks from."""
```

The engine adds tables together in the shares it is trying and never looks
inside one. The `kokoro` adapter has all of it.

### An adapter that can blend

[`media blend`](./VOICES.md#a-voice-between-two-voices) makes a voice between
other voices, and it needs two things more of a synthesizer than `say`. Both
are optional, and an adapter without them is told so when a blend is asked of
it:

```python
def embed(self, recording) -> list[float]:
    """A voice as the numbers this model hears it by, from a recording of it."""

def say_as(self, text, target, *, embedding, seed=None) -> Path:
    """Say `text` in the voice that `embedding` is."""
```

The engine does the arithmetic between them and never looks inside a row: it
asks only that every row from one adapter is the same size. The `mlx` adapter
has both, for a model with a speaker encoder of its own, which the default
has.

## Voice conversion

A model that converts a voice takes a recording of somebody speaking and a
clip of somebody else, and gives back the first one's words, with their timing
and their tune, in the second one's voice. Nothing is written down on the way
and nothing is trained. Two things in the engine use whatever fills the slot:

```sh
media revoice take.wav out/take-as-ada.wav --voice ada     # a recording, said again
media talk --voice ada --quick af_heart                    # a conversation: a quick voice, said again in a cloned one
```

Nothing built in fills it. An adapter is a plugin, installed beside the engine
and chosen by name:

```sh
export CONSTRUCTIVE_MEDIA_ADAPTER_VOICE_CONVERSION=seedvc
```

`seedvc` is [Seed-VC](https://github.com/Plachtaa/seed-vc), whose code and
weights are GPL-3.0. Its adapter is a plugin in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
under that license.

An adapter is asked for one recording at a time and may be asked by more than
one thread. It writes a WAV file, at whatever rate its model works at. What it
cannot do it says by raising
`constructive_media.conversion.ConversionError`, which a command prints as one
line. `media revoice` hears the recording and the result beside the clip with
the [`speaker`](#speakers) slot and prints both numbers, so a conversion that
did nothing is seen to have done nothing.

`conversion.Respoken(first, quick, converter)` is the two put end to end as a
`speech` adapter: `first` says the words in the voice `quick`, and `converter`
says them again in the voice it is asked for, which has to be one made from a
clip. That is what `media talk --quick` speaks with.

## Pictures and video

`media generate image` and `media generate video` hand a description to
whatever fills the `image` or the `video` slot. Both built-in adapters run a
model on your own machine. Neither is among the engine's extras, for the
reason mlx-audio is not: each brings packages outside
[the rule](./LICENSING.md#dependencies) with it. You install them yourself,
knowing that.

`mflux` runs the [mflux](https://github.com/filipstrand/mflux) programs (MIT),
which run image models on Apple silicon through MLX:

```sh
pip install mflux        # or: uv tool install mflux
media generate image "a harbour at dawn, fog over the water"
media generate image "the same harbour at night" --from harbour.png --size 1024x1024
```

It is run as a program, `mflux-generate-flux2`, and
`mflux-generate-flux2-edit` for a request that starts from a picture; nothing
in the engine imports it. A picture is 1344x768 and four passes unless you
say, which takes FLUX.2 klein 4B about eighteen seconds on an Apple M4 Max;
eight passes take twenty-seven and are a little richer.
`CONSTRUCTIVE_MEDIA_EXTRA_IMAGE` is a JSON object of what to make a picture
with: `program` (where the program is, when it is not on the path), `steps`,
`quantize`, `guidance`, and `base_model` for a model given as a repository or
a folder.

The same model can be taught a face, a thing or a manner from photographs.
mflux does the teaching, with its program `mflux-train`, and what it learns
is a file of about 80 MB that is kept beside the model, not in it:

```sh
media train ada photos/ada --word adamrsh --about "a woman" --by "Ada Marsh"
media generate image "adamrsh, a woman at a harbour at dawn" --like ada
media train                # what has been taught
```

- **The photographs** are fifteen to forty of the one subject, unalike: near
  and far, other light, other clothes, other rooms. What is the same in every
  one is taken for part of the subject. The folder is read and never written
  to.
- **The words.** A photograph with a `.txt` of the same name beside it is
  shown with those words; one without, with the word and `--about`. The word
  is a made-up one the model has no meaning for. It comes to mean the
  subject, and it goes in the description of any picture that is to be of
  them.
- **How long.** About five seconds a photograph at 768 pixels on an Apple M4
  Max, thirty times through unless `--epochs` says: forty photographs is an
  hour and a half. `--dry-run` checks everything and says how many steps it
  comes to. Too few times through and a picture is of nobody in particular;
  too many and every picture is one of the photographs: `--every 10` keeps
  what had been learned after ten, twenty and so on as `NAME-10`, `NAME-20`,
  to choose between without teaching again. `--side`, `--rank` and `--rate` are there for when the defaults
  do not hold; the model is taught at 8 bits unless `quantize` in
  `CONSTRUCTIVE_MEDIA_EXTRA_IMAGE` says otherwise.
- **Beside everything else.** One model is taught at a time, and what is said
  or drawn meanwhile does not wait for it: teaching takes about 8 GB, and the
  rest needs its own on top of that. Leave video for when it is done.
- **Where it goes.** `NAME.safetensors` under the engine's home, in
  `trained/`, with `NAME.json` beside it: the word, the model, how it was
  taught, and who said the photographs may be learned from, which `--by` is
  asked for every time. `--out` keeps it somewhere else, such as a library of
  your own. `--like` takes the name or the file, and `ada:0.8` puts less of
  it in.
- **What is taught** is the base of FLUX.2 klein 4B (`flux2-klein-base-4b`,
  Apache-2.0, about 8 GB fetched the first time), and the quick model draws
  with what the base learned. Taught as it comes, a model made to draw in a
  few steps draws a blur. `base_model` in the settings names another model
  to teach.
- **How much of it.** `--like ada` puts all of it in. If a face comes out
  too hard or too smooth, `ada:0.8` or a file from earlier in the teaching
  (`--every 5` keeps one every five times through) is the thing to try.

A likeness is the person's. Keep what was taught where their other private
things are kept, and out of anything public.

`diffusers` loads a Wan model in the engine's own process with
[diffusers](https://github.com/huggingface/diffusers) (Apache-2.0) on PyTorch
(BSD-3-Clause), and writes what it makes with ffmpeg:

```sh
pip install torch diffusers transformers ftfy
media generate video "fog lifting off a harbour at dawn" --seconds 2
```

A piece is 832x480, two seconds at 16 frames a second and fifteen passes
unless you say. On an Apple M4 Max that piece took four and a half minutes,
and one second took under two.
`CONSTRUCTIVE_MEDIA_EXTRA_VIDEO` is a JSON object of `steps`, `fps`,
`guidance` and `negative`, the words for what to keep out. It runs on
`CONSTRUCTIVE_MEDIA_DEVICE`, or the best the machine has.

That adapter starts from words alone. **A still made to move** is the `ltx`
adapter, a plugin:

```sh
pip install ./media-engine-plugins/plugins/ltx-video
media generate video "fog drifting over the water" --from harbour.png --adapter ltx
```

`ltx` runs [LTX-Video](https://github.com/Lightricks/LTX-Video), from words
or from a picture and words, with the picture as the first frame. The
adapter's code is MIT. The model is published under Lightricks' own terms,
which differ by version, forbid a list of uses and, for the later versions,
point companies above a size to a paid license. That puts it outside
[the rule](./LICENSING.md), so it is in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
whose README sets the terms out. On an Apple M4 Max two seconds from a
picture took about a minute and four about two, with about 26 GB of weights
on disk and about 29 GB of memory in use.

`--adapter` asks another adapter for one piece.
`CONSTRUCTIVE_MEDIA_MODEL_VIDEO` and `CONSTRUCTIVE_MEDIA_EXTRA_VIDEO` belong
to the adapter `CONSTRUCTIVE_MEDIA_ADAPTER_VIDEO` names, or to `diffusers`
when it names none: an adapter asked for with `--adapter` while another is
chosen runs on its own defaults.

Both hold the lock every `media` on a machine shares while a model runs: two
models on one graphics processor at once can stop a machine dead.

What an adapter does not decide is the record. Every request is a row, with
its words, model, settings and seed, whether it worked or not, and
`media generations` lists them. The same request is made once: asked again,
`media generate` prints the file it has, and `--again` makes another. What is
made is a derived file of the kind `generated`, so `media lineage` answers
for it, and `media synthetic` lists the clips of a cut that nobody filmed.

An adapter for a service that takes minutes has `submit`, `poll` and `fetch`
in place of `make`. `media generate` hands the request over and returns, and
`media collect` asks every service whether it has finished and brings in what
it made; `--wait SECONDS` keeps asking that long. One that can say what a request costs has `price`, and
`media generate --max-usd` refuses a request priced above it.


## Sounds

`media generate audio` hands a description to whatever fills the `audio`
slot, and so does a script: a sound a `.conv` file gives a `prompt:` and no
`file:` is made from its words the first time the script is rendered, and
handed back every time after.

```
@sounds
SEA: { prompt: "calm sea against a wooden quay, slow small waves", duration: 8 }
```

`moss` runs [MOSS-SoundEffect](https://huggingface.co/mlx-community/MOSS-SoundEffect-MLX-4bit)
(Apache-2.0) through [mlx-speech](https://pypi.org/project/mlx-speech/) (MIT),
on Apple silicon. mlx-speech wants Python 3.13 or newer, and the engine asks
for less, so the model is run by a Python of its own, which you make:

```sh
uv venv --python 3.13 ~/tools/sounds
uv pip install --python ~/tools/sounds/bin/python mlx-speech
export CONSTRUCTIVE_MEDIA_EXTRA_AUDIO='{"python": "~/tools/sounds/bin/python"}'
media generate audio "rain on a tin roof, steady" --seconds 6
```

Where the engine itself runs on Python 3.13 with mlx-speech beside it, there
is nothing to set. Nothing in the engine imports it. A sound is four seconds
unless you say, or a script's `duration:` does, and comes out as a WAV file,
one channel at 24 kHz. On an Apple M4 Max a sound of three or four seconds
takes about four, most of it the model being loaded; the weights are about
6 GB and are fetched the first time.

The same words with the same seed are the same sound. A request with no seed
is given one worked out from its words, so a script makes the same sounds on
every machine. `media generate audio … --again` makes another.
`CONSTRUCTIVE_MEDIA_EXTRA_AUDIO` is a JSON object of `python` (the
interpreter that has mlx-speech), `seconds` (how long a sound is when nobody
says) and `codec` (the model that turns what the first writes into sound).

`media say scene.conv out.flac --without-generated` leaves such sounds out
of a render and says which they were.

## Music

`media generate music` hands a description to whatever fills the `music`
slot, and so does a script: a sound with a `prompt:` and no `file:` that is
on the `music` track, by its declaration or by the `[music …]` that plays it,
is made as music, while a sound on any other track is still made by `audio`.
What is made is a sound like any other, on record as `audio`.

```
@sounds
BED: { prompt: "warm felt piano, soft pads, slow, hopeful, no vocals", duration: 60, track: music, loop: true }
---
[music BED fade-in:2]
```

`acestep` runs [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5)
(MIT). ACE-Step wants Python 3.11 or 3.12 and brings PyTorch and much else, so
it is run by a Python of its own, in a clone of its repository:

```sh
git clone https://github.com/ACE-Step/ACE-Step-1.5 ~/tools/acestep
(cd ~/tools/acestep && uv sync)
export CONSTRUCTIVE_MEDIA_EXTRA_MUSIC='{"python": "~/tools/acestep/.venv/bin/python"}'
media generate music "warm felt piano and soft pads, slow, hopeful, no vocals" --seconds 60
```

Nothing in the engine imports it. A piece is thirty seconds unless you say,
or a script's `duration:` does, from ten to six hundred, and comes out as a
WAV file, two channels at 48 kHz, with no voice in it. The model is
`CONSTRUCTIVE_MEDIA_MODEL_MUSIC`, `acestep-v15-turbo` unless you say; its
weights, about 10 GB, are fetched the first time, into the folder `checkpoints`
names or else `music/acestep` in the engine's models folder, and kept there. On an Apple M4 Max a minute of music takes about
twenty seconds once they are there.

The same words with the same seed are the same music, and a request with no
seed is given one worked out from its words. `media generate music … --again`
makes another. Describe what is heard: the genre, the mood, the instruments,
a tempo, and "no vocals". `CONSTRUCTIVE_MEDIA_EXTRA_MUSIC` is a JSON object of
`python`, `seconds` (how long a piece is when nobody says), `steps` (passes
of the model, 8 for the turbo models), `shift` (how they are spread, 3 for
the turbo models) and `checkpoints` (where the weights are kept).

A service that makes music from words would fill the same slot, as a plugin:
one that answers later has `submit`, `poll` and `fetch`, and `media collect`
brings in what it made.

## Text

A `text` adapter is asked one thing at a time: `write(prompt, *, limit, as_json)`
gives back what a model wrote. One that can also answer as it goes has
`reply(messages, *, limit)`, which is handed a conversation (each message a
`role` and its `content`) and gives what is said next in pieces, each as it is
written. [`media talk`](./TALK.md) says the first sentence aloud while the
rest is still coming. The built-in `http` adapter reads a server's stream; an
adapter with no `reply` is handed the conversation as one prompt, and its
answer arrives whole.

## Denoise

A denoiser is given a recording of a voice and writes it again with less of
the noise that was under it:

```python
from constructive_media.denoise import denoiser

denoiser().clean("recording.wav", "cleaned.wav", floor=-52.0)   # floor: how loud the noise is, when it is known
```

The built-in one is ffmpeg's own (`afftdn`), which takes a steady hiss down
by ten decibels or so and leaves the voice nearly as it was. It is the last
thing `media clean` reaches for, after the filters that cost a voice nothing; see
[VOICES.md](./VOICES.md#clean-a-recording-first). A model that does better is
an adapter in this slot.

## Separation

A model that separates takes a recording of several things at once, somebody
speaking or singing over music, and gives each back as a recording of its own.
It is not denoising: a denoiser takes off what is steady, and music is not.

```sh
media separate song.wav parts      # parts/voice.wav, parts/rest.wav
```

Nothing built in fills the slot. The models that do it well learned from
music that could be used for research and nothing else, and their weights
carry that with them, so an adapter is a plugin, installed beside the engine
and chosen by name:

```sh
export CONSTRUCTIVE_MEDIA_ADAPTER_SEPARATION=demucs      # or --adapter demucs, for one recording
```

`demucs` is [Demucs](https://github.com/adefossez/demucs). Its code is MIT.
Its weights are not: their authors say they "are not covered by the MIT
license, and are provided only for scientific purposes". The adapter is in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
and its README has what the authors have said, in their words. Read it before
you use what the adapter makes.

An adapter is handed a recording and a folder and writes a WAV file for each
part, at whatever rate its model works at. One part is always `voice`. The
others are `rest`, for everything else as one, or a name for each thing the
model keeps apart. What it cannot do it says by raising
`constructive_media.separation.SeparationError`, which a command prints as
one line. `separation.apart(recording, folder)` is what the command calls:
it checks what the adapter gave back, writes the parts where they were asked
for, and measures how loud each is beside the recording, so a part with
nothing in it is seen to have nothing in it.

## Visuals

The engine listens to a recording and writes down, once a frame, how it
sounds; a visualizer draws a picture that moves with those numbers, and the
engine lays the recording under it.

```sh
media visualize song.wav out/song.mp4 --scene stage.vim3d
media visualize talk.mp4 out/talk.mp4 --from 60 --to 70 --size 1920x1080 --features out/talk.json
```

The channels, each one value a frame and, but `travel`, from 0 to 1:

| Channel | What it is |
| --- | --- |
| `loudness` | how loud, the loudest moment 1 |
| `bass`, `mid`, `treble` | the same for the sound below, between and above the two `--bands` (250 and 2000 Hz) |
| `onset` | high where a new sound starts, falling away after |
| `travel` | the loudness added up, a second at full loudness being 1: for what should keep turning while there is sound |

| Flag | Default | What it does |
| --- | --- | --- |
| `--scene FILE` | the adapter's own | what to draw, in the adapter's own words |
| `--fps` | 30 | frames, and channel values, a second |
| `--size WxH` | 1280x720 | the picture, two even numbers |
| `--from`, `--to` | the whole recording | the stretch to draw |
| `--floor DB` | 50 | decibels under the loudest moment that count as silence; the recording's own quietest twentieth is 0 when it is louder, so music that is never still moves the picture across the whole range |
| `--attack`, `--release` | 0.03, 0.25 | seconds a channel takes to rise to a louder sound and to fall back |
| `--bands LOW,HIGH` | 250,2000 | where bass ends and treble starts, in Hz |
| `--features FILE` | none | also write the channels as JSON, for anything else to draw with |
| `--renderer NAME` | none | have a renderer of the `render` slot draw it instead, as `blender`: see below |
| `--engine`, `--samples` | the renderer's | with `--renderer`: its engine (`cycles`, `eevee`) and samples a pixel |
| `--keep FOLDER` | none | with `--renderer`: keep the render job's frames and `result.json` there |

**Final frames to music in one command.** With `--renderer blender`, the scene
and the channels go to Blender as a render job: Vim3D runs the scene with the
channels loaded and exports every frame's motion, Blender renders it, and the
recording goes under the picture.

```sh
media visualize song.wav out/song.mp4 --scene stage.vim3d                                      # Vim3D: seconds
media visualize song.wav out/song.mp4 --scene stage.vim3d --renderer blender --samples 48      # Blender: final
```

`vim3d` fills the slot, built in: [Vim3D](https://github.com/pyramation/vim3d)
is a vi-style 3D scene program (BSD-3-Clause) whose scenes are text, so a
scene says which channel moves what. The engine's adapter (MIT) drives the
`vim3d` program, which is built from its repository (`cd src && make`) and
found on the PATH or by `CONSTRUCTIVE_MEDIA_EXTRA_VISUALS='{"binary": "…"}'`.
With no `--scene`, its own stage is drawn: three balls on a floor that jump
with the bass, the mids and the treble, under a light that brightens with
loudness.

Vim3D's scene format is defined in its
[SPEC.md](https://github.com/pyramation/vim3d/blob/master/docs/SPEC.md), and its
[`vim3d-scenes`](https://github.com/pyramation/vim3d/tree/master/.agents/skills/vim3d-scenes)
skill teaches an agent to write and check scenes; `scenes/constructive.vim3d`
there is the Constructive mark. In a scene,
`register <object> <param> <channel> 1 <scalar> <offset>` sets the
object's `<param>` each frame to the channel's value times `<scalar>` plus
`<offset>`:

| Param | What moves |
| --- | --- |
| `tx`, `ty`, `tz` | where it is |
| `rx`, `ry`, `rz` | how it is turned: by how much the channel moved, so `travel` keeps something turning while there is sound |
| `diffr`, `diffg`, `diffb`, `specr`, `specg`, `specb`, `ambr`, `ambg`, `ambb` | its colour, 0 to 1; lights take these too |
| `shine` | how shiny it is |

A recent Vim3D records off screen at any size, with no window showing,
though it still needs a desktop (or Xvfb on Linux); it exports with no window
or screen at all, so the bridge to Blender needs neither. When the `vim3d`
found can check scenes (`vim3d --check`), the engine checks each scene before
drawing or exporting it, and a mistake fails as a `scene` error with its line
in the scene (`stage.vim3d:12: 'registr' is not a command`). Paths in a scene are read from its own folder, and a `record` or
`export` line in it is left out: the size and the frames are the command's.

## Rendering

A scene file made into numbered frames, by whichever renderer the job names.

```sh
media draw stage.vim3d out/preview --frames 0-89 --video                      # Vim3D: a preview in seconds
media draw stage.vim3d out/final --frames 0-89 --video --renderer blender     # the same scene, by Blender
media draw shot.glb out/final --renderer blender --engine cycles --samples 128 --frames 1-240 --format exr
media draw job.json
```

Two renderers fill the slot, for two different jobs:

| | `vim3d` (built in) | `blender` (a plugin) |
| --- | --- | --- |
| Pick it for | quick previews, scenes made by procedural edits, pictures moved by sound | final frames: real light, shadows, reflections |
| Reads | Vim3D scenes (`.vim3d`, or no suffix) | glTF (`.glb`, `.gltf`) and USD (`.usda`, `.usd`, `.usdc`, `.usdz`); and Vim3D scenes, by the bridge |
| Engines | `opengl` | `cycles` (the default) or `eevee` |
| Writes | PNG | PNG or EXR |
| Speed | hundreds of frames a second | a second or more a frame, on a GPU |
| Needs | the `vim3d` program; a desktop or Xvfb to record (off screen, no window shows); nothing to export | Blender; no window, no screen |
| License | MIT, and Vim3D is BSD-3-Clause | GPL-3.0, as Blender is: so a plugin |

Which renders a job is the job's choice: `--renderer`, or `renderer` in a job
file; then `CONSTRUCTIVE_MEDIA_ADAPTER_RENDER`; then the one installed
renderer that reads the scene. Nothing is chosen by name in the engine.

**Animate in Vim3D, render once in Blender.** Vim3D works out the motion either way: under Blender it
exports every frame's positions, baked into the glTF as keyframes, and Blender only lights and renders
them. All the frames of an 8 s scene take about a second in Vim3D and about a second each in Blender, so
tune what moves in Vim3D, check the look on one Blender frame, and render the range in Blender once.

**The bridge.** A Vim3D scene can be rendered by Blender: the job has Vim3D
`export` the scene as it is drawn, frame by frame (each object's triangles and
colours, each light, each node's matrix, the camera), writes that as a glTF
binary in `bridge/`, and Blender renders it. Frame N in Blender is frame N in
Vim3D. Vim3D's lights do not fade with distance and Blender's do, so each is
given the strength that lights the scene's middle as brightly as `lux` (400)
says; Vim3D's `{"vim3d": {"lux": 3000}}` in the render setting makes it
brighter. Vim3D's colours are the screen's (sRGB) and glTF's are linear, so
the bridge converts them, and Blender shows a scene with a background colour
in its Standard view: a brand colour comes out as itself. Textures are not
carried over, and a light's colour that changes as the scene plays is carried
by KHR_animation_pointer.

**A job** is a scene, a folder and settings. As a file:

```json
{"scene": "stage.vim3d", "folder": "out/final", "renderer": "blender",
 "settings": {"engine": "cycles", "width": 1920, "height": 1080, "start": 0, "end": 89,
              "samples": 64, "format": "png", "fps": 30, "video": true}}
```

| Flag | Setting | Default | What it does |
| --- | --- | --- | --- |
| `--renderer NAME` | `renderer` | as configured, else by the scene | which renders it |
| `--engine` | `engine` | the renderer's | Blender's `cycles` or `eevee`; Vim3D's `opengl` |
| `--size WxH` | `width`, `height` | 1280x720 | each frame's size |
| `--frames N` or `FIRST-LAST` | `start`, `end` | the scene's own | one frame, or a range with both ends rendered |
| `--samples N` | `samples` | the renderer's | samples a pixel (Vim3D draws once and says so) |
| `--format` | `format` | png | `png` or `exr` |
| `--fps` | `fps` | 30 | frames a second, for the animation and the video |
| `--video` | `video` | off | also encode `video.mp4` from PNG frames |

**What a job leaves** in its folder: `frames/frame_000001.png`, … named by
the frame's own number; `video.mp4` when asked; `job.json`, the job as given;
and `result.json`, written when the job starts and again when it ends:

```json
{"status": "done", "renderer": "blender", "model": "blender", "engine": "cycles",
 "bridge": {"from": "vim3d", "scene": "out/final/bridge/stage.glb", "start": 0, "end": 89, "seconds": 1.4},
 "frames": [{"frame": 0, "path": "out/final/frames/frame_000000.png", "seconds": 1.04, "bytes": 412337}],
 "video": "out/final/video.mp4",
 "timings": {"render": 94.7, "per_frame": 1.04, "encode": 0.9, "total": 99.4},
 "errors": [], "notes": ["Cycles on the GPU (METAL: Apple M4 Max (GPU - 40 cores))"]}
```

Every error has one shape, whichever renderer made it: `{"code", "message",
"frame"}`, where `code` is `scene`, `settings`, `limit`, `renderer`,
`timeout`, `frames`, `encode` or `bridge`, and `frame` is the frame it
happened on, or null. A failed job's status is `failed` and `media draw`
returns 1.

**A scene from a prompt.** `media scene "PROMPT" OUT.vim3d` has the `text`
model write a Vim3D scene: retrieval for 3D. Before it writes, the engine puts
in front of it Vim3D's own command table (`vim3d --commands`, so never a stale
copy), the rules that most often go wrong, and the library scenes most like
the prompt (by the `embedding` slot, else by shared words) as worked examples.
Then every answer is checked: `curve` lines are written out as points,
`vim3d --check` names each mistake by its line, and Vim3D's export shows how
much of the scene the camera sees. Each problem goes back to the model until
the scene is clean or `--attempts` run out (the last try is kept beside it as
`.unchecked.vim3d`).

```sh
media scene "eight glowing cubes orbit a white sphere, each turning to face it" ring.vim3d --frames 120
media draw ring.vim3d out/ --frames 0-119 --video                     # see it in a second
media draw ring.vim3d out/final --frames 0-119 --video --renderer blender
media scene "the logo bounces to the beat" beat.vim3d --music          # for media visualize
```

| Flag | Default | What it does |
| --- | --- | --- |
| `--frames`, `--fps` | 150, 30 | how long the scene runs; curves are made a point a frame |
| `--attempts` | 4 | how many times the model may try |
| `--examples` | 3 | library scenes shown to it |
| `--library FOLDER` | none | more scenes to learn from (each opening with a comment saying what it is) |
| `--music` | off | the scene may use the recording's channels, for `media visualize` |

The model may write `curve NAME line X1 Y1 Z1 X2 Y2 Z2 POINTS [ease in|out|inout]`,
`curve NAME circle CX CY CZ R POINTS [from DEG to DEG]` or
`curve NAME helix CX CY CZ R HEIGHT TURNS POINTS`; the engine writes the points
out, so the saved scene is plain Vim3D. A small local model will do: with
`gpt-oss:20b` a scene took two attempts and two minutes.

**Splitting across machines.** Frames are named by their own number, so one
machine renders `--frames 0-119` and another `--frames 120-239`, their
`frames/` folders are poured into one, and `media draw FOLDER --encode --fps 30`
makes the one `video.mp4` from them. It refuses frames with gaps between them,
or of two sizes.

**Settings and limits.** Each renderer's settings are one object, under its
name, in `CONSTRUCTIVE_MEDIA_EXTRA_RENDER`. Each takes `limits`: `seconds`
for the job (3600), `frames` in it (10000), `pixels` in a frame (7680x4320)
and `bytes` written (20 GB).

```sh
export CONSTRUCTIVE_MEDIA_EXTRA_RENDER='{
  "blender": {"binary": "/Applications/Blender.app/Contents/MacOS/Blender", "engine": "cycles",
              "device": "gpu", "limits": {"seconds": 7200, "frames": 2000}},
  "vim3d":   {"binary": "~/vim3d/src/vim3d", "lux": 3000}}'
```

For Blender: `binary`, `engine` (`cycles` or `eevee`, for a job that names
none), `device` (`auto`, `gpu` or `cpu`) and `limits`. For Vim3D: `binary`
(else its visuals setting's, else the PATH), `lux` and `limits`. The Blender
plugin is in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins/tree/main/plugins/blender-render).

## Reframing

A wide video cut down to a tall one (or square) that follows the people in it,
for vertical clips:

```sh
media reframe talk.mp4 talk-tall.mp4 --from 60 --to 120                       # follow whoever is talking
media reframe talk.mp4 talk-tall.mp4 --from 60 --to 120 --words talk.conv     # by who said what when
media reframe talk.mp4 talk-square.mp4 --aspect 1:1 --follow faces
```

A window of the tall shape is moved across the picture the way a camera operator
would move it. The cuts in the stretch are found first (`video.cuts`): across a
cut the window jumps, never pans. Faces are looked for a few times a second by
whatever fills the `faces` slot; each face carries numbers alike for one person,
so a face is the same person from frame to frame and from shot to shot. When no
face is seen, people found by the `detection` slot stand in for them.

| `--follow` | What the window follows |
| --- | --- |
| `speaker` (default) | whoever is talking. With `--words` (a placed `.conv`, which `media transcript` writes, or JSON of `{start, end, speaker}`), each voice is matched to the faces whose mouths move most while it speaks; one person seen from the front and in profile can be two faces of one voice. Without words, the face whose mouth moves most, held a moment before the window turns, so a nod is not a turn |
| `faces` | everyone, when they fit in the window together, else the largest face |
| `centre` | the middle of the picture, still |

People close enough to fit in the window together are kept together whatever
is followed. Within a shot the window holds still while its subject stays near
the middle, then eases after them (`--smooth`, seconds to settle) no faster
than a window's width a second; when the subject changes to someone far off,
it cuts to them rather than sweeping across the room.

| Flag | Default | What it does |
| --- | --- | --- |
| `--aspect` | 9:16 | the window's shape: 9:16, 1:1, 4:5 or 16:9 |
| `--from`, `--to` | the whole video | the stretch to write |
| `--smooth` | 0.6 | seconds the window takes to settle on someone who moved |
| `--margin` | 0.12 | room kept around people who fit together, as a share of the window |
| `--zoom` | 1 | closer than the whole height (1.3 is a third closer), the face a third of the way down |
| `--size WxH` | the window's own | the size written; nothing is enlarged unless asked |

The report says how many looks were taken, the people found and how often each
was seen, which voice went with which faces, the shot changes, and each cut the
window made and why. On a 60 s stretch of a 720p panel with three people and 21
shot changes it took 12 s.

In Python, `reframe.plan(video, …)` works out where the window goes, frame by
frame, without writing anything, and `reframe.draw(plan, target)` writes it;
`reframe.reframe` is the two together. `media shorts` uses the plan as one of
the framings it grades.

## Lip sync

A model that syncs lips takes a piece of video with a face in it and a
recording of speech, and writes the video again with the mouth saying the
recording. The rest of the picture is left as it was.

```sh
media lipsync face.mp4 line.wav out/face-says-line.mp4
```

Nothing built in fills the slot. The models that do it well carry terms of
their own, and so do the face models they find the face with, so an adapter
is a plugin, installed beside the engine and chosen by name:

```sh
export CONSTRUCTIVE_MEDIA_ADAPTER_LIP_SYNC=latentsync      # or --adapter latentsync, for one video
```

`latentsync` is [LatentSync](https://github.com/bytedance/LatentSync). Its
code is Apache-2.0. Its weights are published under the Open RAIL++-M
License, which says what they may not be used for, and the face models it
fetches from InsightFace are, in their makers' words, "for non-commercial
research purposes only". The adapter is in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
and its README has each of those in their makers' words, what it needs and
how long it takes. Read it before you use what the adapter makes.

What is written runs as long as the speech does, and the speech under it is
the recording as it was handed in, not a copy that has been through the
model. A video longer than the speech is cut to it. One that is shorter is
made to last by the adapter, each in its own way, and the command says when
that happened, because what a face does once its video has run out is worth
looking at. It also says when the picture came back another size. A face
that moves a little to begin with comes out better than a still.

Nothing is put on record: the command writes a file, as `media say` does.

The face is somebody's. A model that moves a mouth will move anybody's, and
a person shown saying what they never said is the harm this is known for.
Use a face that is yours to use: one a model made, or one whose owner said
yes to these words.

An adapter is handed the video, the recording and the name of an MP4 file to
write. What it cannot do it says by raising
`constructive_media.lipsync.LipSyncError`, which a command prints as one
line. `lipsync.sync(video, speech, output)` is what the command calls: it
checks that there is a picture and a sound, checks what the adapter gave
back, and lays the speech under it.

## Effects

`Effects` carries the request in the vocabulary of the
[`.conv` format](https://github.com/constructive-io/conversation-format): `reverb`
(`room`, `hall`, `cathedral`, `plate`), `reverb-mix`, `delay`,
`delay-feedback`, `delay-mix`, `compress`, `gain`. A value outside the format's
range is an error; nothing is silently ignored.

The built-in backend runs the `ffmpeg` program. ffmpeg has no algorithmic
reverb, so a space is a few echo taps: more, longer and quieter for a bigger
room. It reads as a space. For a studio reverb, install a plugin.

## Browser

A page is the easiest way to draw a slide, a caption or a lower third, so the
engine films one: see [STAGE.md](./STAGE.md). A browser opens a page and keeps
every picture it paints, with the time it was painted, until the page says it
is done; and it prints a page as a PDF.

The built-in adapter runs a Chrome or a Chromium that is already on the
machine, with no window, as a separate program driven down a pipe in the
DevTools protocol. Nothing is installed, no port is opened, and nothing of the
browser is part of this package. It looks in the usual places for Chrome,
Chromium, Edge and Brave. To name one, or to give it more flags:

```sh
export CONSTRUCTIVE_MEDIA_MODEL_BROWSER=/usr/bin/chromium
export CONSTRUCTIVE_MEDIA_EXTRA_BROWSER='{"flags": ["--no-sandbox"]}'    # in a container that needs it
```
