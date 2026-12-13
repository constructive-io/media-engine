"""The storage contract shared with the Node package media-store."""

import argparse
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import store


def write_config(folder: Path, **extra) -> Path:
    config = {
        "version": 1, "app": "demo", "driver": "fs",
        "dirs": {"config": str(folder / "config"), "cache": str(folder / "cache"), "data": str(folder / "data")},
        "buckets": {"inbox": {"kind": "data", "retainDays": 14}, "clips": {"kind": "cache", "capBytes": 1000}},
        **extra,
    }
    path = folder / "media-store.json"
    path.write_text(json.dumps(config))
    return path


class StoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.config = write_config(self.folder)
        patch = mock.patch.dict(os.environ, {store.ENV_CONFIG: str(self.config)})
        patch.start()
        self.addCleanup(patch.stop)

    def test_flat_key_matches_the_node_side(self):
        self.assertEqual(store.flat_key("clips/a b/\u00fc.mp4"), "clips%2Fa%20b%2F%C3%BC.mp4")
        self.assertEqual(store.flat_key("plain-1_2.jpg"), "plain-1_2.jpg")

    def test_data_bucket_keeps_keys_as_folders(self):
        self.assertEqual(store.resolve("store://inbox/items/k/a.jpg"), self.folder / "data" / "buckets" / "inbox" / "items/k/a.jpg")

    def test_cache_bucket_is_flat(self):
        self.assertEqual(store.resolve("store://clips/x/y.mp4"), self.folder / "cache" / "clips" / "x%2Fy.mp4")

    def test_root_overrides_data_but_not_cache(self):
        write_config(self.folder, root=str(self.folder / "elsewhere"))
        self.assertEqual(store.resolve("store://inbox/a.jpg"), self.folder / "elsewhere" / "inbox" / "a.jpg")
        self.assertEqual(store.resolve("store://clips/a"), self.folder / "cache" / "clips" / "a")

    def test_s3_objects_are_read_from_their_local_copy(self):
        write_config(self.folder, driver="s3")
        self.assertEqual(store.resolve("store://inbox/a/b.jpg"), self.folder / "cache" / "_s3" / "inbox" / "a/b.jpg")

    def test_a_bucket_alone_is_its_folder_and_is_made(self):
        folder = store.resolve("store://inbox")
        self.assertTrue(folder.is_dir())
        self.assertEqual(folder, self.folder / "data" / "buckets" / "inbox")

    def test_plain_paths_pass_through(self):
        self.assertEqual(store.resolve("/tmp/x.jpg"), Path("/tmp/x.jpg"))

    def test_unknown_bucket_and_escaping_keys_are_refused(self):
        with self.assertRaises(store.StoreError):
            store.resolve("store://nope/a")
        with self.assertRaises(store.StoreError):
            store.resolve("store://inbox/../x")
        with self.assertRaises(argparse.ArgumentTypeError):
            store.path_arg("store://nope/a")

    def test_a_missing_config_says_how_to_make_one(self):
        with mock.patch.dict(os.environ, {store.ENV_CONFIG: str(self.folder / "none.json")}):
            with self.assertRaisesRegex(store.StoreError, "media-store setup"):
                store.load_config()

    def test_default_location_follows_the_app_and_base_folder(self):
        env = {k: v for k, v in os.environ.items() if k != store.ENV_CONFIG}
        env.update({store.ENV_APP: "demo", "APPSTASH_BASE_DIR": str(self.folder)})
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(store.config_file(), self.folder / ".demo" / "config" / "media-store.json")


if __name__ == "__main__":
    unittest.main()
