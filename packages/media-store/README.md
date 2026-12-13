# media-store

Application storage for the media engine, kept in an [appstash](https://www.npmjs.com/package/appstash) folder the tool
owns (`~/.<app>/{config,cache,data}`), so no file lands in a sloppy place. Small, generic, and used by
`media-watch-flow`; Dropbox or uploads can be added later as other sources.

- **Buckets** with a policy each. `cache`: temporary or derived files, one entry per object, trimmed by size with
  appstash's `prune` (least lately used first; a read counts as a use; `ttlDays` optional). `data`: kept files, optionally
  removed after `retainDays` (by modified time).
- **Drivers**: `fs` (folders under appstash's cache and data) or `s3` (any S3 API such as RustFS, through
  `@constructive-io/s3-utils`; the s3 driver is not exercised by the tests).
- **Sources**: named, typed, each handled by an `Ingester` that turns what it finds into `Ticket`s (a key, a source, a
  kind, a time, a payload) through a `TicketSink` the consumer provides, and files into buckets. Frigate is the first;
  `registerIngester` is how another is added.
- **One config for Node and Python**: `<config>/media-store.json` (`setup` writes it). It records the resolved folders and the
  buckets, and the Python engine reads the same file (`constructive_media/store.py`), so `store://bucket/key` means the
  same file in both.

```ts
const store = MediaStore.open('my-tool');
await store.bucket('inbox').put('items/a.jpg', buffer);
const ref = await store.bucket('inbox').ref('items/a.jpg');   // store://inbox/items/a.jpg, for a command line
await store.prune();                                          // every bucket's policy, now
```

```sh
media-store setup [--yes] [--app name]   # data-folder override (optional), cache cap, free-disk floor
media-store info | prune [--dry-run] [--bucket b] | clear-cache [--bucket b]
```

## Layout (the contract with Python)

| Bucket kind | Path |
| --- | --- |
| cache | `<cache>/<bucket>/<flat key>` (a flat key keeps `A-Za-z0-9._-`, every other UTF-8 byte is `%XX`) |
| data | `<root or data/buckets>/<bucket>/<key>` |
| s3 driver | `<cache>/_s3/<bucket>/<key>`, fetched by the Node side first |

## What appstash gave and what it did not

Used: the folders (`appstash()`), cache trimming (`prune`), sizes and formatting. Missing, and written here: a generic
settings file for a tool (appstash's config store is for API contexts and credentials), an LRU that works per file
inside a tree (appstash trims whole entries, so cache objects are stored flat), and a "touch on read" helper.
