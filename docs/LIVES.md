# Lives

A family tree, kept in any program, can be saved as a GEDCOM file (`.ged`).
`media life` reads one and writes down what it says of one person, in order,
as a sheet a story is written from and checked against.

```sh
media life tree.ged                                   # who is in the file
media life tree.ged "Ada Marsh" --out ada.md          # her life, as the file has it
media life tree.ged "Ada Marsh 1921" --with told.md --out ada.md   # and what her daughter remembers
media write narrator "the life of Ada Marsh" --notes ada.md --words 600 --out ada.conv
media say ada.conv                                    # said aloud, in the narrator's voice
```

Nothing is installed for it, no database is needed, and no model is asked
anything until `media write`. GEDCOM 5.5.1 and 7 are both read, as far as
they agree.

## What is on a sheet

| Part | What it holds |
| --- | --- |
| May be living | Everybody named on the sheet with no death written, born less than a hundred years ago or with no birth written |
| Who | Their name, other ways it is written, when and where they were born and died |
| Where they come from | Parents and grandparents (`--generations N` for more or fewer), with the work each did |
| Brothers and sisters | In the order they were born |
| The family they made | Each partner, the wedding if the file has one, the children |
| What happened, in order | Their own events, their weddings, their children born, a parent or partner dying, each with their age then |
| What the file does not say | A birth with only a year, no wedding, no work, lines with no record, and what no record holds |
| What else is recorded | Each `--records FILE`: what records found since say, that the tree does not have yet |
| What was told | Each `--with FILE`, under its own heading |

Every line of what happened ends with how many records are behind it, and
names up to three:

```
- **3 May 1921**: born in Hull, England. [2 records]
  - From: Register of Births: Volume 9d, page 211
  - From: Parish book of Saint Mary
- **1946**, aged about 25: worked as Keeper of the light, in Spurn Point, England. [no record named]
```

`[no record named]` is a thing somebody typed into the tree with nothing
cited for it. It may well be true. A story says it more softly, or you find
the record.

## Records, and what was told

A file holds what records hold: dates, places, names, work. It does not
hold what somebody was like. That comes from people, and it is a different
kind of knowing, so it is kept apart: write what is remembered in a file of
your own, one for each person who told it, and join it on with `--with`.
The file's name is its heading (`her-daughter.md` becomes "What was told:
her daughter"), and the sheet says above it that this is remembered, not
recorded. A story then says "her daughter remembers" and not "she did".

Research goes on after a tree is saved. What a newspaper, a register or a
yearbook says, that the tree does not have yet, goes in a file as well, each
line naming its record, and is joined with `--records`. It is kept apart
from both: it is recorded, but not in the file.

## Whose life it is

A file does not say who is alive. Anybody with no death written who could
be is named at the top as maybe living, and the command says so when the
person asked for is one of them. A story about a living person is theirs to
agree to before it is shared, and so is a part in it for anybody else still
living. Their voice and their face are theirs as well: tell the story in
your own voice, or a narrator's.

## From a sheet to a story

`media write WHO "..." --notes ada.md` gives the sheet to the text model as
what is known. The sheet's first paragraph tells it to add no date, place,
feeling or reason that is not there. It is still a draft by a model, and a
model fills a gap with something likely: a small one, tried on a real tree,
made up two names and settled a birthplace the sheet called unsettled. Read
the draft against the sheet line by line before it is said, or write the
script yourself from the sheet and keep the model for the wording. Several narrators
make a conversation (`ada,otto`), and a script is a `.conv` like any other,
so it takes music, sounds, slides and pictures as any does.

## Finding somebody

Some of a name is enough when only one person has it. When several do, the
command lists them with their years and ids: add the year they were born
(`"Ada Marsh 1921"`) or give the id (`I1`).

## Proof the story

The sheet is a worksheet. It counts records and lists what the file does not
say so that whoever makes the story knows where they stand; none of that is
for the people the story is told to. A line that says "no record I have found
says when she took the light over", or "the tree says one town and her obituary another,
so there is no pin on the map", is the maker talking to themselves in the
middle of somebody's life.

```sh
media proof story.conv --page .
```

It reads what the script says aloud and what the page shows, and points at
every line that is:

| Kind | Such as |
| --- | --- |
| the workings | "the tree says", "no record", "according to", "I have not found" |
| a doubt | "is not settled", "I can't tell you", "nobody wrote down", "probably" |
| the film talking about itself | "no pin on the map", "as you can see", "this slide" |
| a stock phrase | "a testament to", "little did she know" |

Then a score of a hundred: the share of lines that are nothing but story. It
ends with an error under a hundred (`--pass N` lets a lower score through),
so a build can stop on it. Where the sheet is unsure, say the part that is
sure — the city, the year — or leave it out, and keep the question in your
notes for a person to answer.

No model is asked anything. It knows the common ways such lines are written
and finds those; a line written some other way gets past it. Read the whole
story aloud once, as the person it is for, before anybody else sees it.

