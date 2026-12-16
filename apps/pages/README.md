# The pages

The pages the engine serves, as one Vite app. Each page is a folder under `src/`, built on its own into the
Python package, beside the server that serves it. `pages.json` is the table: the page, where its built files go,
and the command that serves it.

| Page | Served by | What it is for |
|---|---|---|
| `cut` | `media shorts edit` | A short as its script: trim, move, drop and frame its pieces |
| `view` | `media view` | Go through a folder: stars, picks, rejects, tags, comments |
| `review` | `media shorts review` | Judge a run's cuts: keep, maybe, kill, and why |
| `photos` | `media photos serve` | A collection of photographs: faces, people, dates, sorting |
| `talk` | `media talk` | Talk with a character, aloud or typed |
| `settle` | `media read --settle` | Settle what two readers of a page read differently |

```sh
pnpm install --frozen-lockfile        # at the root
pnpm --filter pages build             # every page, into the Python package
pnpm --filter pages build view        # one page
pnpm --filter pages dev:page view     # one page, against its engine (pages.json says where)
pnpm --filter pages lint              # types, and nothing left unused
```

The built files are committed. A fresh build must leave `git status` clean: build before you commit.

## How it is organised

- `src/<page>/`: `index.html`, `main.tsx`, `App.tsx` and the page's own parts. **A page never imports from
  another page's folder.** What two pages need lives in `shared/`.
- `src/shared/`: everything the pages have in common. A new page starts from these.

| In `shared/` | What it is |
|---|---|
| `Frame.tsx` | The page: one header line, the work under it, and the toasts. It also says when the engine is lost, and opens the list of everything (`⌘K`). Also `Loading` (the shape of what is coming) and `Failed`, what a page shows before it has anything and when it could not get it |
| `ProgressLine.tsx` | How far the work is: a bar and "20 of 107 sorted" |
| `Tip.tsx` | What a control does and the key that does the same, on hover and on focus |
| `Keys.tsx` | The list of keys, opened with `?`, and the type of its lines (`KeyGroup`, `KeyLine`) |
| `Palette.tsx` | Everything the page can do, in one list to search, opened with `⌘K`: made from the same lines as the keys |
| `Stamp.tsx` | `useStamp`: what was just said of the thing shown (stars, picked, done), stamped on it for a moment |
| `Coach.tsx` | A first-use hint tied to the control it explains, put away once and remembered in the browser |
| `Backdrop.tsx` | A picture's own colours, blurred and dim, behind it in the stage |
| `preload.ts` | Pictures made ready before they are asked for: the next one is there when the arrow is pressed |
| `changed.ts` | `useChanged`: whether a value changed while the same thing was shown, so only a change moves |
| `pressed.ts` | What every key handler asks first: is something being typed, is a card or a menu open |
| `toasts.tsx` | `say` (a small message), `refused` (what was not done, and why), `resultToast` (what was done, with Undo and "Show in the file manager"), `useUndoKey` (⌘Z for the last of them) |
| `narrow.ts` | `useNarrow`: whether the window is a phone's, where a side panel becomes a sheet |
| `card.tsx` | The card every destructive action is confirmed on: `ActionCard`, `PathField`, `FileList`, `FromTo`, `Assurances` |
| `Blank.tsx` | An empty state: an icon, what there is not, and what to do next |
| `Filmstrip.tsx` | The strip along the bottom: every item, only those on screen drawn, the one shown ringed |
| `Strip.tsx` | The cut's strip: pieces to scale, trimmed and moved by dragging |
| `Stage.tsx`, `player.ts` | A sequence of recordings played as one, and the picture it plays in |
| `Stars.tsx`, `notes.tsx`, `Hud.tsx` | Stars; a note on what is shown (thumb, why, scope); a small readout beside what is dragged |
| `api.ts`, `theme.ts`, `time.ts`, `words.ts`, `cn.ts`, `styles.css` | Requests with the page's token (and whether the engine still answers), light or dark, clock times, "1 file / 2 files", class names, the one stylesheet: the stage's tone and the few movements |

The parts themselves come from `@constructive-io/ui`. A control that is not there is built from its parts, not
from bare HTML.

## What is settled

**The header** is one line, 48 px: the title (the folder, run or script, cut short with its whole name on
hover), then how far the work is, then the page's tabs if it has any, and at the right its menus and actions, then
the list of everything (`⌘K`) and the keys button, always last. One action at most is filled in (the primary
one: what comes next); the rest are outlined or bare. On a narrow window the tabs take their own line, button labels give way to their
icons, and the progress bar goes before its words do.

**The work** fills the window under the header and does not scroll as a whole: the content is as large as the
window lets it be, details are a panel beside it that can be put away (and lies over the content on a narrow
window), and the strip is along the bottom. Options that are not needed all the time live in a menu, a popover
or a panel, not on the page. On a phone's window (`useNarrow`, under 640 px) a details panel is not squeezed
under the content: it comes up from the bottom as a sheet when its button or `D` asks for it.

**Changing things.** What is seen is changed where it is seen, not typed as text: something with a place or a
time is dragged (a window on the picture, an edge or a mark along a bar, captions up and down), with a small
readout beside it (`Hud`) while it moves; a value is chosen in a popover opened from the thing itself (a slider, a
few choices, a swatch). A slider writes once, when it is let go, not at every step. A text field is for words a
person writes (a caption's spelling, a name, a comment), never for the script's syntax. Whatever a page writes
goes through the engine's own writer and can be undone.

**Keys.** The same key means the same thing on every page that has the thing:

| Key | Does |
|---|---|
| `?` | The list of keys |
| `⌘/Ctrl` `K` | Everything the page can do, to search and choose |
| `←` `→` | The one before, the one after (all four arrows in a grid) |
| `Home` `End` | The first, the last |
| `Space` | Play or pause |
| `Esc` | Closes the one thing on top: a card, a menu, a mark, a panel, a selection. It never leaves a view |
| `Enter` | Confirms, or opens what is chosen |
| `G` | The grid, or back to one |
| `F` | Filters |
| `D` | The details panel |
| `1`–`5`, `0` | Stars, and none |
| `I` `O` | A stretch starts here, ends here |
| `⌘/Ctrl` `Z` | Undo the last change |
| `Delete` | Drop what is chosen (it can be brought back) |

Other letters are a page's own verbs (`K` keep, `P` pick, `X` reject or kill, `M` the microphone or the sound,
`T` a tag or a date, `N` the next one still to do (a note, where `U` is the next one), `E` edit, `H` wrong here). A key is never taken while something
is typed, and never while a card or a menu is open: use `typing` and `overlaid` from `pressed.ts`. Every key a
page takes is in its `KEYS` list and on the tooltip of the control that does the same. A button pressed with the
pointer gives the focus back (`letGo`, in the frame), and Space or Enter belong to a focused button only when
it was reached with Tab (`held`), so after a click or a closed menu they are still the page's. No page keeps a
focus helper of its own.

`⌘/Ctrl Z` works anywhere on a page, not only from a message. Where the engine keeps the changes (the cut page)
it takes back the last one. Where the page moves files (`view`, `photos`) `useUndoKey` takes back the last move
a toast offered Undo for, whether the toast is still up or not, and the one before it when pressed again; with
nothing to undo it says so. In a field it is the field's own undo.

**The list of everything.** `⌘K` (Ctrl-K) opens one list of everything the page can do, on every page, to search
by any words of it. It is made from the page's `KEYS` (pass them to the frame as `commands`), so the list and the
keys cannot disagree: a line with one plain key is chosen by pressing that key for the person, `press` names the
key where the line does not (`Shift+ArrowLeft`), `each` splits a line of several keys (`←` `→`) into one a key,
`run` does something that has no key (what is in the header's menus goes here), and `quiet` keeps a line out
(something done with the pointer). Choosing a line closes the list first, then does it. Anything that moves files
still asks on its card.

**The stage** is where the picture, the video or the crop is: class `stage`, not black. It has a tone of the
page's own, a little deeper than the page, in light and in dark; a picture's own colours lie over it, blurred
(`Backdrop`), so the room beside a picture that does not fill it is not two black bars. What is written on the
stage takes the stage's colour, not white.

**What is felt.** A key that says something of what is shown is felt where the eye is: `useStamp` stamps it on
the stage for under a second (the stars, Picked, Rejected, Done, Settled), and the mark on the strip's thumbnail
lands with a small movement (`mark-pop`, only when it changes: `useChanged`). Where the answer of the engine would
make a key feel slow, the page shows the change at once and takes it back, saying why, if the engine refuses.
The count in the header ticks when it changes. Every movement is short, is only where something changed, and is
still (or gone) with `prefers-reduced-motion`.

**First-use hints** are a `Coach`: a few words in a small bubble at the control they explain, shown at the
moment they matter (the first reject, not the first load), put away with one button and remembered in the
browser. They lie over the page and push nothing down; the keys go on working under them. Never a band across
the page.

**The engine lost.** When a request gets no answer at all, the frame says so once, over the page, which is kept
and cannot be pressed meanwhile; it asks again every few seconds and when the window is come back to. An engine
that answers again carries on; one that was started again has another token, so the page is loaded again as
its own. Pass the frame the command that serves the page (`serves`). No toast is shown for a request that found
no engine.

**Tooltips** are `Tip`, with the key as a chip; a native `title` is only for text that is cut short.

**Toasts** come up at the top, in the middle, under the header, clear of the controls at either side. A thing done is said in the past tense with what it
touched ("Moved 3 files", then where); when it can be undone the toast carries **Undo**, and when it made or
moved files, **Show in** the file manager. A thing refused is "That was not done", with the engine's reason.
Small confirmations use `say`.

**Cards.** Anything that moves, renames or removes files is asked on a card first (`ActionCard`): one sentence
saying what will happen, which files, where they go, what is left alone and how it is undone; Cancel, and the
confirm button last, red when the action takes something away. Nothing destructive happens from a key or a
single click without either a card or an Undo. A key that would move a file at once (Enter for Done, with
"sort as soon as it is marked Done" on; Keep on a set of look-alikes) shows its card the first time on a page,
with a tick, "Do not ask again", that holds only while the page is open: the next page asks again.

**Empty and loading.** `Loading` while the first answer is on its way (the shape of the page to come: the
stage, the line under it, the strip), `Failed` when it did not come, `Blank`
when there is nothing: each says what to do next. Nothing jumps when the content arrives.

**Words.** Sentence case everywhere ("Render preview", not "Render Preview"). Plain verbs. Counts go through
`count()`. A destructive item in a menu is last, after a separator.

**Selectors.** Parts carry `data-slot` names; the tests that drive the pages in a browser find things by them,
so a name stays when the look changes.
