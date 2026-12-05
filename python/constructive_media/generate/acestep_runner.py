"""One piece of music from one description, by ACE-Step. Run apart from the engine.

This file is a program, not part of the package that holds it: the `acestep`
adapter runs it with an interpreter that has ACE-Step installed, which the
engine's own need not be. So it imports nothing of the engine's.

    python -P acestep_runner.py '{"prompt": "slow warm piano", "seconds": 30, "seed": 7,
                                  "model": "acestep-v15-turbo", "steps": 8, "shift": 3.0,
                                  "lyrics": "", "bpm": null, "key": "", "checkpoints": null,
                                  "out": "bed.wav"}'

`model` is the name of an ACE-Step model, fetched into `checkpoints` the
first time (ACE-Step's own folder when that is null). With no `lyrics` the
music has no voice in it. The last line it prints is JSON: what was written,
or `{"error": …}` beside a status that is not 0.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path


def device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def made(asked: dict) -> dict:
    if asked.get("checkpoints"):
        os.environ["ACESTEP_CHECKPOINTS_DIR"] = str(Path(asked["checkpoints"]).expanduser())
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.model_downloader import get_project_root

    dit = AceStepHandler()
    status, ready = dit.initialize_service(project_root=str(get_project_root()), config_path=asked["model"],
                                           device=device())
    if not ready:
        raise RuntimeError(f"ACE-Step could not load {asked['model']}: {status}")

    lyrics = str(asked.get("lyrics") or "")
    params = GenerationParams(
        caption=asked["prompt"], lyrics=lyrics or "[Instrumental]", instrumental=not lyrics,
        duration=float(asked["seconds"]), seed=int(asked["seed"]),
        inference_steps=int(asked["steps"]), shift=float(asked["shift"]),
        bpm=int(asked["bpm"]) if asked.get("bpm") else None, keyscale=str(asked.get("key") or ""),
        # No language model: the music is made from the words as they are given, and nothing is
        # written into them on the way. It also leaves a model out of what is loaded.
        thinking=False, use_cot_metas=False, use_cot_caption=False, use_cot_language=False,
    )
    how = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[int(asked["seed"])], audio_format="wav")
    out = Path(asked["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    # Beside the output, not in the engine's scratch: this program imports nothing of the engine's.
    with tempfile.TemporaryDirectory(prefix="acestep-", dir=out.parent) as folder:
        done = generate_music(dit, None, params, how, save_dir=folder)
        if not done.success or not done.audios:
            raise RuntimeError(done.error or done.status_message or "the model made nothing")
        sound = done.audios[0]
        written = Path(str(sound.get("path") or ""))
        if not sound.get("path") or not written.is_file():
            raise RuntimeError("the model made nothing that can be heard")
        rate = int(sound.get("sample_rate") or 48_000)
        waveform = sound.get("tensor")
        samples = int(waveform.shape[-1]) if waveform is not None else 0
        if not samples:
            raise RuntimeError("the model made nothing that can be heard")
        written.replace(out)
    return {"out": str(out), "rate": rate, "seconds": round(samples / float(rate), 3)}


def main(given: list[str]) -> int:
    try:
        print(json.dumps(made(json.loads(given[0]))))
    except BaseException as error:
        if isinstance(error, KeyboardInterrupt):
            raise
        print(json.dumps({"error": f"{type(error).__name__}: {error}"}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
