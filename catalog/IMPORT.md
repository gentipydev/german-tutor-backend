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
| `tags` | | a list of texts (`"topic:food"`, `"grammar:word_order.question"`) |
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
list doesn't know, a level above A2 (allowed; the catalog's depth is A0 to
A2), a `words` piece (it belongs to one topic: set `topic_id` before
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

## For the content pipeline

- Write `v: 1` (the catalog's version), not the interim `0`.
- `checks.py` is a library with no database and no files: import it, give it
  the type's `schema.json` and `meta.json`, and a line that passes there
  passes here.
- Types the catalog doesn't have (the conjugation card) are refused with
  "… is not in the catalog": they need a type first
  (`catalog/ADDING_A_TYPE.md`).
- Endings to show in a grammar example use the `light` motion with the part
  in [brackets]: `"focus": ["komm[st]"]` (the type `grammar.example`).
