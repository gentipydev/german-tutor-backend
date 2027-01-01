# Content that waits for approval

Nobody sees any of this. The server, the seeds, the deliveries and the recorder read
`content/grammar`, `content/topics` and `content/path.json`, never this folder;
the new patterns are marked `draft=True` in `app/brain/catalog.py`, which keeps
them out of everything but the checks on the drafts (`tests/test_drafts.py`
holds all of that).

The first eight were approved on 2026-12-22. What waits now: six exercises of
the new type `grammar.place` (Wohin oder wo?, two pictures or two words to
choose from) for the card `case.two_way_preposition`, which stays as it is.

- `grammar/<pattern>.json`: a card, new or a fuller version of one that is live
  (then with the same pieces and ids).
- `practice/<pattern>.jsonl`: its exercises, one to a line, as an import reads
  them (`catalog/IMPORT.md`). Without a card beside it, they are more exercises
  for the card that is live.
- `topics/<id>.json`: a unit of the course, as in `content/topics`. The rules it
  brings wait here as well, and are approved with it.
- `path.json`: where each new rule goes on the grammar path: `before` another rule,
  or, without that word, after all that are there, in this order. And the
  `phrases` that come with them.

## Read them

```
uv run python scripts/drafts.py show                       # what there is
uv run python scripts/drafts.py show phrase.es_gibt        # one card, all of it
uv run python scripts/drafts.py show wohnen                # one unit, all of it
```

Change what you like in the files, then:

```
uv run python scripts/drafts.py lint
uv run pytest tests/test_drafts.py
```

## Approve one

Approve all you want in one go: the numbers in step 1 then change once.

```
uv run python scripts/drafts.py approve phrase.es_gibt
```

It moves the card to `content/grammar`, its exercises to `content/practice`, its
step to `content/path.json`, and takes the mark off its pattern. That changes
files only. Then:

1. Renew what the tests know of the live content.
   For a new card:
   - the number of cards, 42: `tests/test_grammar.py` (twice, and by level),
     `tests/test_grammar_v2.py`, `tests/test_grammar_checks.py`,
     `tests/test_pieces_models.py` (twice; a card has 1 scene, 2 examples and 4
     exercises), `tests/test_pieces_service.py`, `tests/test_pieces_tools.py`
     (294 there is 7 pieces for each card; with a new card at A0 the `position`
     further down goes up, too)
   - one less, 41: `tests/test_grammar_path.py`
   - patterns the tutor doesn't listen for, 16, and all patterns, 45:
     `tests/test_brain_sql.py`
   - the same numbers on a real database: `tests/integration/test_pieces_tools.py`,
     `test_pieces_service_sql.py`, `test_serving_sql.py`
   - core rules of a level, if its step says `core`: `tests/test_grammar_checks.py`

   For a fuller version of a live card:
   - its new rule text, if it is one of the first 26, in `tests/snapshots/grammar_content_2026_12_18.json`

   For both, what the apps get, byte for byte:
   `FREEZE=1 uv run pytest tests/test_frozen_answers.py tests/test_todays_app.py`
2. `uv run python scripts/pieces.py seed --name grammar_…` writes the migration
   for the cards and the snapshot. Then `uv run pytest` passes.
3. Run that migration on the hosted database, then push the backend.
4. `uv run python scripts/pieces.py import content/practice/<pattern>.jsonl --batch
   <pattern> --db hosted`, then `… publish --batch <pattern> --db hosted`: the
   exercises go live. The app needs no update.

A new card reaches every app that has the Grammatik, older ones too, as new
cards always did.

**Exercises alone** (no card beside them) are moved to the end of
`content/practice/<pattern>.jsonl`. Nothing of step 1 to 3 is needed then: run
the tests, then import and publish as in step 4. If their type is new
(`grammar.place`), its migrations, the backend that knows it and the app that
draws it have to be out first; an app that doesn't draw it never gets one.

A card that isn't good enough: delete its two files, its row in `path.json` and
its pattern in `app/brain/catalog.py`.
