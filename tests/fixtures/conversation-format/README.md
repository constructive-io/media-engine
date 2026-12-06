# conversation-format fixtures

The conformance files of the [`.conv` format](https://github.com/constructive-io/conversation-format),
copied as they are from its `__fixtures__` folder at commit `0fba64a`;
`scenes/respell.*` comes from the change that added `{written|said}`, and
`scenes/caption-line.*`, `scenes/fit-content.*`, `scenes/source-line.*`, `scenes/sound-at.*` and their
`errors/` files (`caption-line.*`, `fit.errors.json`, `source-line*`, `sound-at.*`, `sound-file.errors.json`) from
the one that added `source:` and `caption:` on a line, `[sound FILE at:]` and `fit:content-top`/`content-bottom`;
`scenes/speed.*` and `errors/speed.*` come from the one that added `speed:` on a character, a line and a span. They are
MIT licensed; the license is beside this file.

- `scenes/X.conv` must parse to exactly `scenes/X.json`.
- `errors/X.conv` must report exactly the problems in `errors/X.errors.json`.
- `banks/` holds the sound banks the scripts include.

Any implementation of the format passes the same files. Do not edit them here:
when the format changes, copy them again.
