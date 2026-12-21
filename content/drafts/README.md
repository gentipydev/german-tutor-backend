# Grammar that waits for approval

Nobody sees any of this. The server, the seeds and the deliveries read
`content/grammar`, `content/topics` and `content/path.json`, never this folder;
the new patterns are marked `draft=True` in `app/brain/catalog.py`, which keeps
them out of everything but the checks on the drafts (`tests/test_drafts.py`
holds all of that).

- `grammar/<pattern>.json`: a card. Six are new; `question.word` and
  `case.pronoun` are fuller versions of cards that are live (the same pieces and
  ids, a rule that names every form, two more states in one scene).
- `practice/<pattern>.jsonl`: its exercises, one to a line, as an import reads
  them (`catalog/IMPORT.md`).
- `path.json`: where each new rule goes on the grammar path.

## Read them

```
uv run python scripts/drafts.py show                       # what there is
uv run python scripts/drafts.py show phrase.es_gibt        # one card, all of it
```

Change what you like in the files, then:

```
uv run python scripts/drafts.py lint
uv run pytest tests/test_drafts.py
```

## Approve one

```
uv run python scripts/drafts.py approve phrase.es_gibt
```

It moves the card to `content/grammar`, its exercises to `content/practice`, its
step to `content/path.json`, and takes the mark off its pattern. That changes
files only. Then, as it says when it is done:

1. run the grammar tests: they count the cards and the patterns, so for a new
   card four numbers go up by one (`tests/test_grammar.py`,
   `tests/test_grammar_v2.py`, `tests/test_grammar_checks.py`,
   `tests/test_pieces_models.py`)
2. `scripts/pieces.py seed --name …` writes the migration for the card
3. run that migration on the hosted database, then push the backend
4. `scripts/pieces.py import content/practice/<pattern>.jsonl --batch … --db hosted`,
   then `publish --batch …`: the exercises go live. The app needs no update.

A card that isn't good enough: delete its two files, its row in `path.json` and
its pattern.
