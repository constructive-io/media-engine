# media-client

A thin typed wrapper around the media engine's command line. It spawns `media watch ...`, parses the JSON or text it
prints, and handles timeouts and failures in one place (`MediaError`). Only commands the watch analyzer uses are
wrapped: `probe`, `index`, `add`, `look`, `trace`; `run(args)` is there for anything else.

```ts
const media = new MediaClient({ command: ['media'], env: { MEDIA_STORE_CONFIG: '/path/to/media-store.json' } });
const { value } = await media.probe([{ key: 'k', path: 'store://inbox/items/k/a.jpg', camera: 'lobby', at: 1797123183 }]);
```

Paths may be `store://bucket/key`; the engine resolves them through the shared media-store config. A target may be on another
machine (`via: ['ssh', 'host']`). The JSON-over-subprocess contract is the same one a persistent worker (JSON-RPC over stdio)
or a job queue would serve later; callers would not change.
