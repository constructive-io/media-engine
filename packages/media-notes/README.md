# media-notes

Read, check and reason over `media-notes/1` files: the notes file beside a picture, a recording or a video that
says what it is, what it was made from, and what people and models have said about it. The format is written
down in [docs/MEDIA-NOTES.md](../../docs/MEDIA-NOTES.md); the engine's own implementation is the Python
`constructive_media.notes`, and both are held to the same conformance files in
[tests/fixtures/media-notes](../../tests/fixtures/media-notes).

No dependencies and no file system: give it the JSON.

```ts
import { parse, view, flowBack, beside } from 'media-notes';

const file = parse(JSON.parse(text));            // throws NotesError, every problem with its JSON path
const now = view(file, { kinds: ['speaker'] });  // a person over a model, the newer person over the older
for (const one of now.standing) console.log(one.note.who, one.spans);

// A verdict on a short, carried back to the footage it was cut from, in the footage's own time.
const copies = flowBack({ id, at, by: 'person:ada', kind: 'verdict', value: { value: 'keep' } }, file);
```

| Export | Does |
| --- | --- |
| `parse(json)`, `checkNote(json)`, `warnings(file)` | check a file or one note; types for the whole format |
| `view(file \| notes, { when, kinds })`, `viewJson(view)` | the current view, with what was overruled and every disagreement |
| `flowBack(note, output, { held })` | the notes a note on an output adds to each of its sources |
| `memberNotes(group, member)`, `toMember`, `toGroup` | a take's notes in one member's clock |
| `outToSrc`, `timeToSrc`, `whereToSrc` | an output's time and place in a source's |
| `beside`, `mediaFor`, `inStore`, `groupFile`, `conflictedOriginal` | file names |
| `newId()` | a ULID for a new note |

Writing a notes file safely (a lock, a temporary file renamed into place, merging conflicted copies) needs a file
system, and is the engine's: `media notes add`, `media notes merge`.
