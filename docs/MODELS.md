# Models

The engine ships no model. Each one below is downloaded by whoever runs it, the
first time it is asked for, into the folder `CONSTRUCTIVE_MEDIA_MODELS_DIR`
names. Every download is pinned to one revision of one published file and to
the SHA-256 its bytes must have; a file that does not match is refused. The
exact address and hash of each are in the module named under its heading.

Only models under MIT, Apache-2.0 or BSD terms are known by name here. A
model's license binds whoever downloads and runs it, not this repository, and
weights are trained on datasets that carry terms of their own; whether those
matter for your use is yours to decide. See [the licensing rule](./LICENSING.md).

A slot's model is chosen with `CONSTRUCTIVE_MEDIA_MODEL_<SLOT>`, by one of the
names below or, for most adapters, by the path of a file of your own.

## Transcription: speech to text

`transcription/whispercpp.py`. [Whisper](https://github.com/openai/whisper) is
OpenAI's, published under MIT; the files are the same weights in the format
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) reads.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `large-v3-turbo` (default) | Whisper large v3 turbo, 1.6 GB: the most accurate at a speed worth running everywhere | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `large-v3-turbo-q5_0` | Whisper large v3 turbo squeezed to 574 MB | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `large-v3` | Whisper large v3, 3.1 GB: the full model, several times slower than turbo | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `medium` | Whisper medium, 1.5 GB | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `medium.en` | Whisper medium, English only | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `small` | Whisper small, 466 MB | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `small.en` | Whisper small, English only | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `base` | Whisper base, 142 MB: fast on a machine with no graphics card | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `base.en` | Whisper base, English only | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `tiny` | Whisper tiny, 75 MB: the fastest and the least accurate | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |
| `tiny.en` | Whisper tiny, English only | MIT | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) |

One more model is fetched with any of them: `ggml-silero-v6.2.0.bin`,
[Silero VAD](https://github.com/snakers4/silero-vad) (MIT) in whisper.cpp's
format, from [ggml-org/whisper-vad](https://huggingface.co/ggml-org/whisper-vad).
It finds where the speech is, so that only speech is transcribed.

`media talk` listens to a microphone with the same model in another form:
[Silero VAD](https://github.com/snakers4/silero-vad) (MIT) as an ONNX file of
two megabytes, from [onnx-community/silero-vad](https://huggingface.co/onnx-community/silero-vad),
run through ONNX Runtime (`talk/hearing.py`). It says when someone has started
to speak and when they have stopped. Without NumPy and ONNX Runtime it is not
fetched, and speech is told from a room by how loud it is: see [TALK.md](./TALK.md).

## Detection: objects and people in a frame

`detection/onnx.py`. [D-FINE](https://github.com/Peterande/D-FINE) is published
under Apache-2.0, and so are its COCO models
([nano](https://huggingface.co/ustc-community/dfine-nano-coco),
[small](https://huggingface.co/ustc-community/dfine-small-coco)). The files
are those models exported to ONNX; the pages they are published at name the
model each was made from and state no license of their own.

[RF-DETR](https://github.com/roboflow/rf-detr)'s code and its COCO models from
nano to large are published under Apache-2.0
([nano](https://huggingface.co/Roboflow/rf-detr-nano),
[small](https://huggingface.co/Roboflow/rf-detr-small),
[medium](https://huggingface.co/Roboflow/rf-detr-medium)). The files are those
models exported to ONNX, on pages that state Apache-2.0. Its smallest and its
two largest detection models are under a license of their publisher's own and
are not named here.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `dfine_n` (default) | D-FINE nano, trained on COCO: the fastest | Apache-2.0 | [onnx-community/dfine-nano-coco-ONNX](https://huggingface.co/onnx-community/dfine-nano-coco-ONNX) |
| `dfine_s` | D-FINE small, trained on COCO: finds more, at about half the speed | Apache-2.0 | [onnx-community/dfine_s_coco-ONNX](https://huggingface.co/onnx-community/dfine_s_coco-ONNX) |
| `rfdetr_nano` | RF-DETR nano, trained on COCO: finds as much as D-FINE small, a little faster | Apache-2.0 | [onnx-community/rfdetr_nano-ONNX](https://huggingface.co/onnx-community/rfdetr_nano-ONNX) |
| `rfdetr_small` | RF-DETR small, trained on COCO: finds more than either D-FINE, at about a third of the speed of the fastest | Apache-2.0 | [onnx-community/rfdetr_small-ONNX](https://huggingface.co/onnx-community/rfdetr_small-ONNX) |
| `rfdetr_medium` | RF-DETR medium, trained on COCO: finds the most, at about a quarter of the speed of the fastest | Apache-2.0 | [onnx-community/rfdetr_medium-ONNX](https://huggingface.co/onnx-community/rfdetr_medium-ONNX) |

`detection/words.py` finds things by the names it is given.
[OWLv2](https://huggingface.co/google/owlv2-base-patch16-ensemble) is published
by Google under Apache-2.0. The files are that model exported to ONNX, with the
vocabulary it was published with; the page they are published at names the
model and states no license of its own.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `owlv2_base` (default) | OWLv2 base: finds things by the names it is given, at about a picture a second on a CPU | Apache-2.0 | [onnx-community/owlv2-base-patch16-ensemble-ONNX](https://huggingface.co/onnx-community/owlv2-base-patch16-ensemble-ONNX) |

`segmentation/words.py` colours in the ground a picture shows by the names it is
given. [CLIPSeg](https://huggingface.co/CIDAS/clipseg-rd64-refined) is published
by its authors under Apache-2.0 (their code is MIT). The files are that model
exported to ONNX, with the vocabulary it was published with; the page they are
published at names the model and states no license of its own.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `clipseg_rd64` (default) | CLIPSeg: colours in what it is given the name of, a square of a picture in about a second on a CPU | Apache-2.0 | [Xenova/clipseg-rd64-refined](https://huggingface.co/Xenova/clipseg-rd64-refined) |

The other detection adapter, `torchvision`, takes any detection model
[torchvision](https://github.com/pytorch/vision) knows by name, such as
`fasterrcnn_resnet50_fpn_v2` (its default here) or
`fasterrcnn_mobilenet_v3_large_320_fpn`. torchvision is BSD-3-Clause and
downloads the weights itself; it notes that pre-trained weights may carry terms
that come from the data they were trained on.

## Reading: the words on a page or a frame

`reading/onnx.py`. [PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR) is
PaddlePaddle's, published under Apache-2.0 with its ONNX files. Each name is a
pair of models published side by side: one that finds the lines on a page
(`…_det_onnx`, linked below) and one that reads each line (`…_rec_onnx`). Both
are fetched, with the `inference.yml` beside each, which holds the finder's
thresholds and the characters the reader knows.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `ppocrv6_small` (default) | PP-OCRv6 small, 31 MB: finds lines and reads them | Apache-2.0 | [PaddlePaddle/PP-OCRv6_small_det_onnx](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det_onnx) |

The better readers of documents are vision models, reached through a server
by the `http` reader and named by no one here: see [Models you bring](#models-you-bring).

## Speakers: whose voice is whose

`speakers/onnx.py`. The models are [WeSpeaker](https://github.com/wenet-e2e/wespeaker)'s,
trained on VoxCeleb and published under Apache-2.0, as ONNX files.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `campplus` (default) | CAM++: the fastest, and as good as any on a second or two of speech | Apache-2.0 | [Wespeaker/wespeaker-voxceleb-campplus](https://huggingface.co/Wespeaker/wespeaker-voxceleb-campplus) |
| `resnet34` | ResNet34: as good, at about a third of the speed | Apache-2.0 | [Wespeaker/wespeaker-voxceleb-resnet34](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34) |
| `resnet221_lm` | ResNet221: the surest that two voices are two, at a twelfth of the speed | Apache-2.0 | [Wespeaker/wespeaker-voxceleb-resnet221-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet221-LM) |

## Faces: who is in a photograph

`faces/onnx.py`. Both are OpenCV's own, from its
[model zoo](https://github.com/opencv/opencv_zoo), and both are used, one after
the other, for every photograph: YuNet finds the faces, and SFace puts each
into numbers. They are run through ONNX Runtime without OpenCV itself.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `yunet-2023mar` | YuNet: finds faces and five points on each, down to about ten pixels across | MIT | [opencv/face_detection_yunet](https://huggingface.co/opencv/face_detection_yunet) |
| `sface-2021dec` | SFace: a face as 128 numbers, close for one person and apart for two | Apache-2.0 | [opencv/face_recognition_sface](https://huggingface.co/opencv/face_recognition_sface) |

## Appearance: how someone in a still looks

`watch/appearance.py`. `colors` needs no model: two histograms of colour, of
the upper and the lower half of a person. `clip` is OpenAI's CLIP ViT-B/32,
its picture half only, exported to ONNX: the code and the weights are both
published under MIT. It describes what someone is wearing and carrying far
better than colours, and is used to follow a person across cameras over
minutes or hours (`media watch trace`), never to say who they are. Models
trained only for re-identification (OSNet and the like) are better still, but
the people-tracking datasets they are trained on are not published under a
license the rule allows, so they go in a plugin.

| Name | What it is | License | Published at |
| --- | --- | --- | --- |
| `clip-vit-b32-openai` | CLIP ViT-B/32's picture half: how someone looks, as 512 numbers | MIT | [Xenova/clip-vit-base-patch32](https://huggingface.co/Xenova/clip-vit-base-patch32) |

## Speech: text to a voice

The `http` adapter names no model: the server it reaches has its own. The
`mlx` adapter, which runs one on a Mac, loads Qwen3-TTS when no other is named:
`mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16`, a conversion for MLX of
[Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base), published
under Apache-2.0. It is fetched by mlx-audio the first time a line is said,
and it clones a voice from a clip of 15 to 28 seconds and the words said in it.

It has no voices of its own. A voice with no clip, only the name of one, is
said by `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-bf16`, a conversion of
[the same model with nine voices in it](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice),
also Apache-2.0, fetched the first time such a voice speaks.

The `kokoro` adapter loads `mlx-community/Kokoro-82M-bf16` when no other is
named, a conversion for MLX of
[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), published under
Apache-2.0 with the voices that come with it. It is about a third of a
gigabyte, it is fetched the first time a line is said, and it does not clone:
it speaks in one of its own voices or in a mix of them. The text it is given
is read by spaCy's `en_core_web_sm`, which is MIT and which you fetch.

## Pictures: a description to an image

`generate/mflux.py`. The `mflux` adapter runs the
[mflux](https://github.com/filipstrand/mflux) programs, which run image models
on Apple silicon. It asks for `flux2-klein-4b` when no other model is named:
[FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B),
published under Apache-2.0, which mflux fetches the first time a picture is
made. It makes a picture in four passes, and it can start from a picture as
well as from words.

`generate/train.py` teaches the same model from photographs, with mflux's
`mflux-train`. What it writes is yours and stays on your machine: nothing is
fetched but the model itself, and nothing is sent anywhere.

`CONSTRUCTIVE_MEDIA_MODEL_IMAGE` takes anything else mflux can run: a name it
knows, a repository or a folder. Some of those, the larger FLUX models among
them, are published under terms that do not allow commercial use. None is
named here, and which one runs is yours to choose and to check.

## Sounds: a description to a sound

`generate/moss.py`. The `moss` adapter asks for
`mlx-community/MOSS-SoundEffect-MLX-4bit` when no other model is named:
[MOSS-SoundEffect](https://huggingface.co/mlx-community/MOSS-SoundEffect-MLX-4bit),
published under Apache-2.0 in the layout MLX reads, which makes a sound from
words. What it writes is turned into sound by
[MOSS-Audio-Tokenizer](https://huggingface.co/mlx-community/MOSS-Audio-Tokenizer-MLX-8bit),
also Apache-2.0. Both are run by
[mlx-speech](https://pypi.org/project/mlx-speech/) (MIT) and fetched the first
time a sound is made. `CONSTRUCTIVE_MEDIA_MODEL_AUDIO` takes a folder or
another repository that holds the same kind of model.

## Music: a description to music

`generate/acestep.py`. The `acestep` adapter asks ACE-Step for
`acestep-v15-turbo` when no other model is named:
[ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5), whose code is
published under MIT and whose project says the same of its weights. It is run
by ACE-Step's own code, in a Python of its own, and fetched the first time
music is made. `CONSTRUCTIVE_MEDIA_MODEL_MUSIC` names another of its models.
No language model is loaded: the music is made from the words as they were
written.

## Video: a description to moving pictures

`generate/diffusers.py`. The `diffusers` adapter loads
`Wan-AI/Wan2.1-T2V-1.3B-Diffusers` when no other model is named:
[Wan 2.1 T2V 1.3B](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers),
published under Apache-2.0, in the layout
[diffusers](https://github.com/huggingface/diffusers) reads. It is the
smallest of the Wan models: 832x480 at 16 frames a second, from words alone.
diffusers fetches it the first time a piece is made.
`CONSTRUCTIVE_MEDIA_MODEL_VIDEO` takes a folder or another repository that
holds a Wan model of the same kind.

No model here makes a still move. The ones that do it well on one machine are
published under terms outside the rule: LTX-Video, for one, under licenses of
Lightricks' own that forbid a list of uses, are for research alone in its
first two versions, and point companies above a size to a paid license in its
later ones. Its adapter, `ltx`, is in
[media-engine-plugins](https://github.com/constructive-io/media-engine-plugins),
where its terms are set out version by version.

## Models you bring

Four slots reach a model through a server you run or rent, and know no model
by name. Which model answers, and under what terms, is yours to choose and to
check.

| Slot | What the server must answer | Set with |
| --- | --- | --- |
| `speech` | the `audio/speech` request | `CONSTRUCTIVE_MEDIA_URL_SPEECH`, `CONSTRUCTIVE_MEDIA_MODEL_SPEECH` |
| `text` | the `chat/completions` request | `CONSTRUCTIVE_MEDIA_URL_TEXT`, `CONSTRUCTIVE_MEDIA_MODEL_TEXT` |
| `embedding` | the `embeddings` request | `CONSTRUCTIVE_MEDIA_URL_EMBEDDING`, `CONSTRUCTIVE_MEDIA_MODEL_EMBEDDING` |
| `reading` | the `chat/completions` request, with a picture in it | `CONSTRUCTIVE_MEDIA_URL_READING`, `CONSTRUCTIVE_MEDIA_MODEL_READING` |

Readers worth serving for `reading`, each published under terms the rule allows
([Reading](./ADAPTERS.md#reading) says how to serve them on a Mac): olmOCR 2
(Apache-2.0), PaddleOCR-VL (Apache-2.0), LightOnOCR (Apache-2.0) and GLM-OCR
(MIT).

A model that runs inside the engine's own process under terms outside the rule
is reached through a plugin, never from this repository; see
[docs/ADAPTERS.md](./ADAPTERS.md).

## Left out on purpose

| Not named | Why |
| --- | --- |
| Ultralytics YOLO models | AGPL-3.0 |
| WeSpeaker's `resnet34-LM` | Published under CC-BY-4.0, which is outside the rule |
| InsightFace's face models (`buffalo_l` and the rest) | Its code is MIT, but "the pretrained models provided with this library are for non-commercial research only" |
| Chandra and other readers under OpenRAIL or similar terms | Their weights say what they may not be used for: a plugin's to name |

## Slots with no model yet

`voice_conversion`, `separation` and `lip_sync` have no built-in adapter, and
so no model is named for them here. `voice_conversion` is filled by a plugin
([voice conversion](./ADAPTERS.md#voice-conversion)), and so is `separation`
([separation](./ADAPTERS.md#separation)), by a model whose weights are for
research, and `lip_sync` ([lip sync](./ADAPTERS.md#lip-sync)), by a model
whose weights say what they may not be used for and whose face models are
for non-commercial research. `visuals` and `render` ([rendering](./ADAPTERS.md#rendering))
run no model: Constructive3D, built in, and Blender, a plugin, are programs.
