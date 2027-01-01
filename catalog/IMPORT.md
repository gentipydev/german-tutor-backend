# Importing pieces

The door for content made outside the repo: the content pipeline, or any
file of exercises you have. One command reads it, checks every line, finds
duplicates and inserts what passes as **drafts**. Nothing is ever published
by the import.

```
uv run python scripts/pieces.py import FILE.jsonl --batch NAME --db local --dry-run
uv run python scripts/pieces.py import FILE.jsonl --batch NAME --db hosted
uv run python scripts/pieces.py check --batch NAME --db hosted      # read the reports
uv run python scripts/pieces.py publish --batch NAME --db hosted    # after you looked at them
```

`--batch` names this delivery (`tatoeba-a1-2027-01`). It is kept on every
piece, so a delivery can be checked, published, looked at in the dashboard
(filter `batch`) or exported together.

## The file

UTF-8, one JSON object per line (JSON Lines). Each line is one piece:

| field | | |
|---|---|---|
| `type` | needed | a type of the catalog: `gap`, `build`, `article`, `match`, `words`, `choice` … |
| `v` | default 1 | the type's version. It must be one the catalog has (`gap@1`). |
| `data` | needed | the piece's data, exactly as `catalog/types/<type>/v<n>/schema.json` says: no `kind`, no `null`, the right answer first |
| `level` | | `A0` … `C2` |
| `tags` | | a list of texts (`"topic:food"`, `"grammar:word_order.question"`); `"practice"` offers the piece under its grammar card (below) |
| `lemmas` | | the words it is about, for search (left out: a `words` piece's words, an `article`'s noun) |
| `pattern_key` | | the mistake pattern it practises (`word_order.verb_second`: the brain's catalog) |
| `external_id` | | your own id for it. The same id is never imported twice. |
| `origin` | default: `scraped` with a `source`, else `generated` | `scraped` (made from someone else's text), `generated`, `authored` |
| `licence` | needed for `scraped` | the piece's own licence, by its exact name (below). Left out, it is the sources' licence when they all share one. |
| `attribution` | needed for `scraped` | what the app shows as "Quelle". Left out, it is the sources' attributions, joined. |
| `source` | | one object or a list: `{"url", "title", "licence", "attribution"}`: everything it was made from. All of them are kept. |
| `notes` | | anything for the reviewer |

A line with any other field is refused: a typo is not silently dropped.

```json
{"type":"gap","v":1,"level":"A1","external_id":"tatoeba-10059618-gap-1","data":{"sentence":"___ wir hier etwas!","options":["Essen","Isst","Esse"],"en":"Let’s eat here."},"tags":["topic:food"],"lemmas":["essen","wir","hier","etwas"],"licence":"CC-BY-SA-4.0","source":[{"url":"https://tatoeba.org/en/sentences/show/10059618","title":"Tatoeba, sentence 10059618","licence":"CC-BY-2.0-FR","attribution":"wolfgangth on Tatoeba (https://tatoeba.org)"},{"url":"https://de.wiktionary.org/wiki/essen","title":"Wiktionary, German edition: essen","licence":"CC-BY-SA-4.0","attribution":"Wiktionary contributors (https://de.wiktionary.org)"}]}
```

`catalog/import/sample.jsonl` is a whole file to try: 23 lines of A0 to A2
material from the content pipeline (gaps, sentences to build, articles,
matches, word sets). Two of its lines are duplicates on purpose (line 22
repeats line 1; line 23 is an article the course already has), so its report
shows how those look. The sentences are from Tatoeba (CC BY 2.0 FR), the word
facts from Wiktionary (CC BY-SA 4.0); each line names its sources.

## Licences

By their exact names, with the version:

`CC0-1.0`, `CC-BY-2.0-FR`, `CC-BY-3.0`, `CC-BY-4.0`, `CC-BY-SA-3.0`,
`CC-BY-SA-4.0`, `public-domain`, `own-work`, `permission`

(the list is `catalog/common.json`; a new name is added there first). A
`scraped` piece is taken only with a licence of an allowed family and its
attribution. Allowed by default: CC0, CC BY, CC BY-SA, public domain, own
work, written permission (the server's `ALLOWED_LICENCES` changes that). A
piece under CC BY or CC BY-SA shows its attribution in the app as a small
"Quelle" line.

## What the import checks

For every line, the same checks every piece gets (`app/pieces/checks.py`):
the type's schema, its rules (one gap, a tile per slot, the right article …),
the licence. A line with an error is **refused** and named in the report with
the reason; the others are still taken.

Warnings don't refuse: a noun the catalog hasn't met, a word the German word
list doesn't know, a level above B1 (allowed; the catalog's depth is A0 to
B1), a `words` piece (it belongs to one topic: set `topic_id` before
publishing).

**Duplicates** are not taken: the same `external_id`, or the same type and
data (spaces and Unicode spelling evened out), as an earlier line of the file
or as any piece already in the database.

## After the import

1. `check --batch NAME`: runs the checks now and prints what isn't ready.
2. Look at them: in the dashboard (table `pieces`, filter `batch`), or in the
   app's gallery (`lib/main_pieces_gallery.dart`: paste a draft's id).
3. `publish --batch NAME`: publishes the drafts whose check passed; the rest
   stay drafts and are counted. One piece: `publish --id ID`.
4. A published piece is live at once (it was checked). To use it in a topic,
   add a row to `topic_pieces` (AUTHORING.md).

To undo a delivery before publishing: `delete from pieces where batch = 'NAME'
and status = 'draft';`

## A delivery

The content pipeline writes a folder: one file per batch and a
`manifest.json` that names them. One command takes it whole:

```
uv run python scripts/pieces.py deliver FOLDER --db local --dry-run    # what would happen
uv run python scripts/pieces.py deliver FOLDER --db hosted             # drafts, checked
uv run python scripts/pieces.py deliver FOLDER --db hosted --publish   # and what passed goes live
```

```json
{"name": "grammar-2026-12-21",
 "files": [{"file": "grammar-A1.jsonl", "batch": "grammar-2026-12-21-a1", "lines": 380, "sha256": "…"}],
 "retire": ["tatoeba-170-gap-2"]}
```

- A folder that isn't whole (a file missing, or not the one the manifest was
  written for) writes nothing.
- The same delivery twice changes nothing: an `external_id` that is there
  already is left alone. If its content is another now, the command says so;
  `--update` takes the new content (a new `rev` of the same piece).
- `retire`: pieces delivered before that a reviewer has rejected since.

`catalog/import/practice/` is a whole delivery to try: fourteen exercises for
grammar cards, at least one of every kind a card practises with.

## Exercises for a grammar card

An exercise is offered under a grammar card (Grammatik in the app) when it is
live and has

- `pattern_key`: the card's pattern (`case.accusative`);
- `level`: `A0`, `A1`, `A2` or `B1` (a learner gets their own level's; those of B1
  only an app that knows B1's course, and only while it is on: `app/core/course.py`);
- the tag `practice`;
- a type a card practises with: `gap`, `build`, `choice`, `article`,
  `grammar.sort`, `grammar.endings`, `grammar.change`, `grammar.place`.

No table puts them in order: the app draws a round of six from what is there.
`show` (on a gap, a build, a choice, a change) is what the rule does in the
finished sentence, and why; the app shows it after the answer. Its words are
counted from 0, split at every space:

```json
{"sentence": "Ich fahre mit ___ Bus.", "options": ["dem", "den", "der"], "en": "I'm going by bus.",
 "show": {"sign": "link", "words": [{"at": 2, "word": "mit"}, {"at": 3, "word": "d[em]"}],
          "de": "mit + Dativ", "en": "mit takes the dative"}}
```

| `sign` | |
|---|---|
| `light` | its words light up |
| `article` | each word takes its `article`'s colour |
| `link` | a line runs from the first word to the others, which it decides |
| `bracket` | a line under the sentence from one word to a later one |
| `place` | a word stands in its place, named by its `tag` (`"2"`, `"Ende"`) |

### Wohin oder wo? (`grammar.place`)

For the prepositions with two cases (`case.two_way_preposition`): one verb, two
sentences, and the app's own drawings. `into` crosses the edge of the place
(accusative), `inside` moves there all the time (dative); they differ in the
article alone (or in the one word that holds it: `in den`, `im`).

```json
{"thing": "mouse", "place": "table", "relation": "unter",
 "into": {"de": "Die Maus läuft unter den Tisch.", "en": "The mouse runs under the table.",
          "show": {"sign": "link", "words": [{"at": 3, "word": "unter"}, {"at": 4, "word": "de[n]"}],
                   "de": "Wohin? Akkusativ: den Tisch", "en": "Where to? Accusative: den Tisch"}},
 "inside": {"de": "Die Maus läuft unter dem Tisch.", "en": "The mouse is running around under the table.",
            "show": {"sign": "link", "words": [{"at": 3, "word": "unter"}, {"at": 4, "word": "de[m]"}],
                     "de": "Wo? Dativ: dem Tisch", "en": "Where? Dative: dem Tisch"}},
 "ask": "picture", "answer": "inside"}
```

- `thing`: `ball`, `cat`, `child`, `mouse`, `bird`. `place`: `table`, `garden`,
  `cupboard`, `house`, `kitchen`. Both sentences name them (Ball, Katze, Kind,
  Maus, Vogel; Tisch, Garten, Schrank, Haus, Küche).
- `relation` is the preposition, and the part of the place the drawing marks.
  A place has only some: table `auf unter über`; garden `in über`; cupboard
  `in auf hinter`; house `in über hinter`; kitchen `in`. (Twelve pictures in
  all. Another one is a new drawing in the app, and so an app update.)
- `ask`: `picture` shows the sentence of `answer` and asks which of the two
  pictures fits; `article` plays the picture of `answer` and asks which word
  fits.
- Choose a verb that can do both (rollen, laufen, springen, fliegen, klettern):
  with legen and liegen the verb would tell them apart, and the check refuses
  two sentences that differ in more than the article.

## For the content pipeline

- Write `v: 1` (the catalog's version), not the interim `0`.
- `checks.py` is a library with no database and no files: import it, give it
  the type's `schema.json` and `meta.json`, and a line that passes there
  passes here.
- Types the catalog doesn't have are refused with "… is not in the catalog":
  they need a type first (`catalog/ADDING_A_TYPE.md`). A verb's forms are a
  `grammar.endings`.
- Endings to show in a grammar example use the `light` motion with the part
  in [brackets]: `"focus": ["komm[st]"]` (the type `grammar.example`).
