# The piece catalog

Everything the app can draw in a topic or a grammar card is a **piece type**:
one kind of exercise, scene or animation, with a strict, written data format
and a version. Content is **pieces**: rows of data in Supabase, each naming
its type and the version it needs.

This folder is the one place a type's format lives. The database
(pg_jsonschema), the backend (`app/pieces/`), the app (a read-only copy),
the import and the content pipeline all check against these same files.

A new kind of exercise is a new type, and an app update. New content of an
existing type never needs a release.

## What is where

```
catalog.json              the index: every type version, its status, revision and schema hash;
                          the hash of the whole catalog. Written by `pieces_catalog.py index`.
common.json               rules that hold for every type; the licence names
types/<type>/v<n>/
    schema.json           the format of a piece's data: a strict JSON Schema
    meta.json             what the type is and does; its named rules
    template.json         a valid piece to start from
    examples/valid/       pieces that must be accepted
    examples/invalid/     pieces that must be refused, each with the error it must produce
    CHANGELOG.md
topic/v<n>/               the same for a topic's own fields, and the rules on its composition
grammar_card/v<n>/        the same for a grammar card
lexicon/nouns.json        the nouns the catalog knows, with their articles
```

Check everything after any change:

```
uv run python scripts/pieces_catalog.py index
uv run python scripts/pieces_catalog.py lint
```

## Words

- **Piece type**: one kind of thing the app can draw. Today's fifteen step
  kinds keep their names (`words`, `hear_pick`, `grammar` …). A new type may
  belong to a family, with one dot: `grammar.example`. Names match
  `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$`.
- **Version** (`v`): a positive integer per type. A type can have several at once.
- **Piece**: one row of content: an id, its type and version, its data, where
  it came from and whether it may be shown.
- **Composition**: what puts pieces in order: a topic, a grammar card (a
  scene, two examples, then three or four exercises). It has a few fields of
  its own. **No piece holds another piece**: one more exercise is
  one more piece and one more row, never an edit inside a larger document.
- **Bound** piece: it belongs to exactly one topic, because its items have
  recordings named after that topic (`words`, `dialogue`) or it points at
  such items (`listen`, `hear_pick`, `hear_build`, `hear_word`). Every other
  piece is **free**: self-contained, usable anywhere.

## A piece's data

It is what `schema.json` describes, and nothing else:

- the step **without** a `kind` field (the type is the piece's own column);
- a field that doesn't apply is **left out**, never `null`;
- everything a learner reads is German; `en` fields are English, for the
  help levels (A0 and A1);
- every list of options has its **right answer first** (the app shuffles);
- `___` (three underscores) marks a gap or a slot;
- ids of words and lines match `^[a-z][a-z0-9_]{0,30}$`. Recordings and
  learners' review cards are named after them: **they never change**.

## Schemas

Draft-07, each file complete in itself. Three validators read them: the
database (pg_jsonschema), the backend (Python) and the app's tests (Dart).
They agree only on a core, so a schema uses **only these keywords** (`lint`
refuses any other):

`$schema $id title description type properties required additionalProperties
items minItems maxItems uniqueItems minLength maxLength pattern enum const
minimum maximum allOf anyOf oneOf not if then else definitions $ref`

- Every object names its fields and takes no others
  (`additionalProperties: false`), with its required fields listed.
- `items` is one schema (not a list). `$ref` only to `#/definitions/…` of the
  same file, and nothing but a description beside it.
- A `pattern` covers the whole text (`^…$`) and uses only character classes
  and counts.
- pg_jsonschema 0.3.3 accepts a schema that names a later draft but silently
  ignores its newer keywords. That is why the list above is closed.

## Rules

What a schema can't say is a **named rule**: listed in the type's `meta.json`
with a plain sentence and a severity, written under the same name in
`app/pieces/checks.py`.

- `error`: blocks. The piece isn't served.
- `warning`: only reports.
- scope `piece`: about one piece. Scope `composition` (in `topic/v1/meta.json`):
  about a topic and its pieces together: the format's order, ids unique
  across the topic, every line or word a piece points at exists, the level's
  numbers (as a warning).

`checks.py` is pure (no database, no files): the backend's periodic check,
`scripts/pieces.py`, the admin route, the tests and the content pipeline all
run that one implementation.

## Versions

**Everything carries a version**: the catalog (its `format` and `hash`), each
type version (`revision`), each piece (`rev`, raised on every change of its
data), each topic (`rev`, raised when its fields, its composition or one of
its pieces changes), each content set (its hash), and what an app can draw
(the `X-Pieces` header).

**A new version of a type** (`v2` beside `v1`) when
- a field is removed or renamed,
- a field's type or meaning changes,
- a required field is added,
- an allowed range narrows,
- or an app that draws the old version would draw the new data wrongly.

**The same version, a new revision** (raise `revision` in `catalog.json`, add
a line to the type's `CHANGELOG.md`) only when
- an optional field is added that older apps can ignore without the learner
  seeing anything wrong,
- or the wording of the docs changes.

**Every piece names exactly one type and version.** It never changes type. A
new version of its type means a new revision of the piece: converted
(`app/pieces/convert.py`) or rewritten.

**Old versions stay.** A version is `active`, `deprecated` (still drawn and
served; nothing new should use it) or `retired` (never served). It stays
`deprecated` while any piece uses it or any app in use can only draw it;
`scripts/pieces.py usage` says which. It is retired only when neither is true.

`status` and `revision` are set by hand in `catalog.json`; `index` keeps
them and rewrites the hashes.

## Depth

**Full depth** — the types the course uses (A0 to B1): `words`, `dialogue`, `gap`, `build`,
`article`, `match`, `listen`, `hear_pick`, `hear_build`, `hear_word`,
`grammar`, `choice` (grammar cards use it) and a grammar card's own:
`grammar.scene`, `grammar.example`, `grammar.sort`, `grammar.endings`,
`grammar.change`, `grammar.place`. Complete meta, every rule, at
least five valid examples across the levels the type is meant for, invalid
examples for the likely mistakes, a template a beginner's exercise can start
from.

**Carried over** — the types only the preparations of B1 to C2 use: `reading`, `expressions`,
`argue`. Version 1 with a schema that accepts exactly what the backend's
models accepted, their rules, one valid example each. Nothing more yet.

## Examples

An example is a file `{"title", "level", "data"}`. An invalid one adds
`"error"`: `{"by": "schema" | "rule", "rule": name, "path": where,
"contains": text}` — what must refuse it. A bound type's examples carry a
`"context"`: the topic id and the pieces of that topic the example points at
(its words, its dialogue). A topic's examples carry their `"pieces"`.

The examples are the conformance suite. Both repos run every one: valid ones
accepted, invalid ones refused for their reason.

## What never to edit

- An id that learners' data points at: topic ids, word and line ids, grammar
  pattern keys, station names.
- A published type version's meaning. Make a new version.
