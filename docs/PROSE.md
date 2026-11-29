# Prose

A voice says a line the way a person sounds. Prose is the other half: what
the line is, written the way they write.

```sh
media library prose ada letters/ log.txt --by "Ada Marsh" --kind own   # in a library: keep how she writes
media library add .                                                    # use the library here
media write ada "why I count the turns of the clock"                   # a script in her manner
media write ada,otto "Otto has come to count the oil drums" --out drums.conv
media say drums.conv out/drums.flac                                    # and said, in their voices
```

## Nothing is trained

A few thousand words is too little to teach a model anybody's manner without
teaching it those very pages. So the pages are shown to it instead. The text
model, whichever one is [configured](./ADAPTERS.md), is told who the persona
is and how they write, shown a few passages of their own, and asked for the
words. Nothing is built, nothing is kept but text, and the same prose goes
with a better model the day there is one.

## What a library holds

Prose is kept in a [library](./LIBRARIES.md), beside the persona's voice:

```
prose/ada/style.md    a few sentences on how she writes
prose/ada/01.txt …    passages of her own, 120 to 320 words each
```

```json
"prose": { "ada": { "folder": "prose/ada",
                    "consent": { "by": "Ada Marsh", "kind": "own", "on": "2026-11-26" } } }
```

Somebody's words are theirs as their voice is, so prose has a
[consent](./LIBRARIES.md#consent) as a voice has, and `media library check`
asks for it.

## Keep how somebody writes

`media library prose PERSONA TEXT…` reads everything given, files or folders
of `.txt` and `.md`: letters, a diary, transcripts of talk. It cuts them into
passages where paragraphs and sentences end, and keeps the twelve
(`--count N`) that carry the most of the writer: long ones, dense with words
of their own, a text at a time in turn so that one long text does not speak
for all of them. The same texts give the same passages. The texts themselves
are not copied.

`style.md` is yours to write: how long the sentences are, what words they
reach for and never use, how they begin and end, what they do with a joke.
`--card FILE` puts one in. `--describe` has the text model write one from the
passages; read it and put it right, because a model's account of a manner is
a first guess.

`--by` and `--kind` are never guessed, as for a voice.

## Write

`media write WHO "what about"` prints a `.conv` script, or writes it to
`--out`. One persona gives a monologue, a line to a paragraph. Several, with
commas between, give a conversation; a line the model gives to somebody
nobody asked for is left out, and that is said.

| Flag | Does |
| --- | --- |
| `--words N` | about how long (default 300) |
| `--notes FILE` | what is known, to write it from: the facts, a brief, an outline |
| `--passages N` | how many of each persona's passages the model is shown (default 4) |
| `--seed N` | which passages are shown. The same request with the same seed is shown the same ones |
| `--title TEXT` | written at the top of the script |
| `--json` | the script and what it was written from |

A persona whose library has no prose is written from what `personas` says of
them, and that is noted. What comes back is a draft: read it before it is
said.

A bigger model writes nearer to the passages. A small one keeps the rhythm
and loses the sense now and then.
