"""Where files live, as one storage config both the Node tools and this engine read.

The Node package `media-store` owns application storage: named buckets in an appstash-managed folder, each
with a policy (a cache trimmed by size, or data kept or removed by age). It writes one small JSON file,
`<config folder>/media-store.json`, that records the folders it resolved. This module only reads that file, so
a command can be given `store://bucket/key` instead of a path and both languages agree on where it is:

  * a cache bucket keeps one file per object, flat: `<cache>/<bucket>/<flat key>`
  * a data bucket keeps keys as folders: `<root or data/buckets>/<bucket>/<key>`
  * with the s3 driver, objects are fetched to `<cache>/_s3/<bucket>/<key>` by the Node side first

A flat key keeps A-Z a-z 0-9 . _ - and writes every other byte of the UTF-8 key as %XX.

The file is found by `MEDIA_STORE_CONFIG` (a path), else `MEDIA_STORE_APP` (default `media-store`) under the
appstash base folder (`APPSTASH_BASE_DIR`, else the home folder): `.<app>/config/media-store.json`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SCHEME = "store://"
ENV_CONFIG = "MEDIA_STORE_CONFIG"
ENV_APP = "MEDIA_STORE_APP"
CONFIG_NAME = "media-store.json"
_SAFE = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")


class StoreError(RuntimeError):
    """The storage config is missing, or a reference does not fit it."""


def config_file() -> Path:
    given = os.environ.get(ENV_CONFIG)
    if given:
        return Path(given).expanduser()
    app = os.environ.get(ENV_APP, "media-store")
    base = Path(os.environ.get("APPSTASH_BASE_DIR") or Path.home())
    return base / f".{app}" / "config" / CONFIG_NAME


def load_config(path: Path | None = None) -> dict[str, Any]:
    file = path or config_file()
    try:
        config = json.loads(file.read_text())
    except FileNotFoundError:
        raise StoreError(f"no storage config at {file}; run the Node side's `media-store setup` "
                         f"(or set {ENV_CONFIG})") from None
    if config.get("version") != 1:
        raise StoreError(f"{file} is version {config.get('version')}; this engine reads version 1")
    return config


def flat_key(key: str) -> str:
    return "".join(chr(b) if b in _SAFE else f"%{b:02X}" for b in key.encode("utf-8"))


def _check_key(key: str) -> None:
    if key.startswith("/") or ".." in key.split("/"):
        raise StoreError(f"object key {key!r} must be relative and stay inside its bucket")


def bucket_dir(bucket: str, config: dict[str, Any] | None = None) -> Path:
    config = config or load_config()
    policy = config["buckets"].get(bucket)
    if policy is None:
        raise StoreError(f"no bucket named {bucket!r} (have: {', '.join(config['buckets'])})")
    dirs = config["dirs"]
    if config.get("driver") == "s3":
        return Path(dirs["cache"]) / "_s3" / bucket
    if policy["kind"] == "cache":
        return Path(dirs["cache"]) / bucket
    return Path(config.get("root") or Path(dirs["data"]) / "buckets") / bucket


def object_path(bucket: str, key: str, config: dict[str, Any] | None = None) -> Path:
    config = config or load_config()
    _check_key(key)
    folder = bucket_dir(bucket, config)
    if config.get("driver", "fs") == "fs" and config["buckets"][bucket]["kind"] == "cache":
        return folder / flat_key(key)
    return folder / key


def resolve(ref: str | os.PathLike[str]) -> Path:
    """`store://bucket` is the bucket's folder, `store://bucket/key` an object; anything else is a plain path."""
    text = os.fspath(ref)
    if not text.startswith(SCHEME):
        return Path(text).expanduser()
    bucket, _, key = text[len(SCHEME):].partition("/")
    if not bucket:
        raise StoreError(f"{text!r} names no bucket")
    config = load_config()
    if not key:
        folder = bucket_dir(bucket, config)
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    return object_path(bucket, key, config)


def path_arg(text: str) -> Path:
    """An argparse `type`: a path, or a `store://` reference resolved through the shared config."""
    try:
        return resolve(text)
    except StoreError as error:
        import argparse

        raise argparse.ArgumentTypeError(str(error)) from None
