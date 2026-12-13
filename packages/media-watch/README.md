# media-watch

Cameras that record a place: stills taken from their recordings at known
moments, and the people, vehicles and plates seen in them, followed from still
to still and grouped across cameras by how they look.

Depends on `media-core` only. Faces in the stills are `media_image.faces`; deploy
`media-image` beside it. See [docs/WATCH.md](../../docs/WATCH.md).

```sh
pgpm deploy --database media --yes --package media-watch
```
