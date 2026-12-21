# Adding a piece type, or a new version of one

A new kind of exercise, scene or animation is a new **type**; a change to an
existing type that an older app would draw wrongly is a new **version** of
it (README.md says exactly when). Either needs an app update, so that some
app can draw it. New content of a type that exists never needs any of this.

Do the steps in order. Each ends with a command that must pass.

`<type>` is the type's name (`gap`, or with a family `grammar.example`),
`<n>` its version. Backend repo unless a step says "app".

## 1. The catalog's files

Make the folder `catalog/types/<type>/v<n>/` with:

- **`schema.json`**: the format of a piece's `data`. Draft-07; only the
  keywords of README.md; every object closed (`additionalProperties:
  false`) with its required fields; lengths, enums and patterns written
  out; no `kind` field; a field that doesn't apply is left out, never null.
  Say in the schema whatever it can say (three options, different options,
  "this field needs that one" with `if/then`). Copy the conventions of a
  neighbour: `types/gap/v1/schema.json`.
- **`meta.json`**: `type`, `v`, `title` (German, as the app names it),
  `description`, `category` (`presentation`, `exercise`, `scene`,
  `animation`), `binding` (`bound` when its items have recordings named
  after its topic, or it points at such items; else `free`), `depth`,
  `scored`, `questions` (`count`: `none`, `one`, `each_pair`, `each_choice`,
  `each_question`, `five`; and a sentence), `station` (one of the app's
  stations), `needs` (`drawings`, `audio`, `network`, `tutor`: `no`,
  `optional`, `required`), `levels`, `reduce_motion`, `screen_reader` (what
  the widget really does: write them last, from the widget), `items`,
  `points_at`, `german` (the paths of its German texts, for the spelling
  warning: `"sentence"`, `"words[].de"`, `"tiles[]"`; where the other
  options are wrong on purpose, only the right one: `"options[0]"`),
  `rules`.
- **`rules`** in the meta: what the schema can't say, each with a `name`,
  a `severity` (`error` blocks, `warning` reports), `scope` `piece`, and a
  plain sentence a non-programmer can act on.
- **`template.json`**: a valid piece a beginner's exercise can start from.
- **`examples/valid/*.json`**: at least five, across the levels the type is
  meant for (`{"title", "level", "data"}`; a bound type adds `"context"`:
  the topic id and the pieces it points at).
- **`examples/invalid/*.json`**: one per likely mistake, each with the
  `"error"` it must produce: `{"by": "schema", "path": …, "contains": …}`
  or `{"by": "rule", "rule": name}`.
- **`CHANGELOG.md`**: `## v<n>` and a line for revision 1.

A new **version** of an existing type: copy `v<n-1>/` to `v<n>/`, change
it, and say in the CHANGELOG what changed and why an older app can't draw
it. Set the old version's `status` in `catalog.json` to `deprecated` once
nothing new should use it.

## 2. The rules

Write each rule named in the meta in `app/pieces/checks.py`, under the same
name:

```python
@rule("one_gap", "gap")            # v=2 for a second version
def _one_gap(data, ctx):
    gaps = data["sentence"].count(SLOT)
    if gaps != 1:
        yield "sentence", f"it has {gaps}"     # where, and the detail
```

Rules run only on data that matches the schema, so they may trust its
shape. `checks.py` stays pure: no imports from the backend, no files, no
database (a test holds that). A rule that needs outside knowledge takes it
from `ctx` (the brain's patterns, the nouns, the live cards).

A rule about a piece **and its topic** (what it points at) is a composition
rule: name it in `catalog/topic/v1/meta.json` with scope `composition`, and
write it with `@_topic("…")`. If it is about a pointer, add its name to
`POINTER_RULES` so a piece's own examples can test it.

```
uv run python scripts/pieces_catalog.py index
uv run python scripts/pieces_catalog.py lint
```

`lint` must say "the catalog is right". It checks the schema's keywords,
that the meta's rules and the written rules are the same, that every valid
example is accepted and every invalid one refused for its reason, and the
template.

## 3. The backend's model

The backend serves steps through its Pydantic models
(`app/topics/schemas.py`), which hold version 1 of the fifteen step types.

- **A new type that is a step of a topic**: add its model to the `Step`
  union there, its station to `STATION_OF` (`app/topics/stations.py`), its
  count to `questions_in`, and its place in the topic's format
  (`TopicContent._its_format` and the composition rule
  `pieces_of_its_format` in `checks.py`: the same order in both).
  `tests/test_pieces_models.py` then holds the model and the files
  together: add the type to nothing, it reads the catalog.
- **A type that is not a step of a topic** (a grammar card's scene, its own
  exercises): it needs no step model. It is served by its composition's own
  code, as the data its checks let through; name it in
  `tests/test_pieces_models.py` `WITHOUT_A_MODEL`.
- **A new version**: either teach the models the new version, or write a
  converter (step 4) so that `v<n>` data can be given as the version the
  models hold (`app/pieces/live.py` `MODELLED`).

```
uv run pytest tests/test_pieces_catalog.py tests/test_pieces_models.py
```

## 4. A converter, if older apps should still get it

`app/pieces/convert.py`: when a piece of `v<n>` can be shown by an app
that only draws `v<n-1>` without the learner seeing anything wrong:

```python
@converter("gap", 2, 1)
def _gap_2_to_1(data):
    return {k: v for k, v in data.items() if k != "hint"}
```

Test it with the type's examples (`tests/test_pieces_convert.py`): every
valid `v<n>` example converts to data that is valid `v<n-1>`. Without a
converter the piece is simply left out for apps that can't draw it (and
with it its topic, unless the piece is optional there).

## 5. The database

```
uv run python scripts/pieces_catalog.py migration --new add_<type>_v<n>
```

writes a migration that upserts `piece_types` from the catalog (only the
rows that differ change). Add its header: what it adds, and the way back.
If the type is new **and a step of a topic**, nothing else is needed in the
database: `pieces.type` refers to `piece_types`.

```
supabase db reset          # locally: every migration from the start
uv run pytest tests/integration
```

## 6. The app: the registry entry and the widget

App repo.

```
uv run python scripts/pieces_catalog.py sync ../german-tutor-mobile     # (from the backend)
dart run tool/pieces_gallery_data.dart
```

- **The model and its parser**: a class for the piece's data and a parser
  that reads what the schema requires and ignores keys it doesn't know,
  throwing `FormatException` for data that is incomplete.
- **The widget**: built in the app's own style (flat glass cards with a
  hairline, the settling curve, light and dark, large text, reduce motion,
  a screen reader, English help for A0 and A1). Now write the meta's
  `reduce_motion` and `screen_reader` from what it does.
- **The registry**: one entry in `Pieces.all` (`lib/pieces/pieces.dart`:
  type, v, parse, holds, station, count, needs, says, and `available` if
  it needs something on the phone) and its builder under the same name in
  `PieceViews.all` (`lib/pieces/piece_views.dart`). A type that isn't a
  step of a topic registers where its composition is drawn (see how
  `grammar.example` does it).
- An app that should **not** draw an active type version says so in
  `Pieces.notDrawn`, with the reason.

```
flutter test test/pieces --update-goldens     # once: the new examples' pictures
flutter test test/pieces
```

`catalog_test.dart` holds the entry to the meta; `conformance_test.dart`
parses and draws every valid example (look at the new pictures in
`test/pieces/goldens/`) and refuses every schema-invalid one;
`gallery_test.dart` puts every example on the gallery's stage.

## 7. Look at it

```
flutter run -t lib/main_pieces_gallery.dart
```

Every example of the new type, light and dark, with reduce motion and with
large text. Paste a piece of your own into the preview.

## 8. Tell the others

- `catalog/README.md`: the type under its depth.
- `catalog/AUTHORING.md`: how to add one in the dashboard, if it isn't
  obvious from the template.
- `catalog/IMPORT.md`: if the content pipeline should deliver it.
- `CHANGELOG.md` of the type.

## Order of release

1. The migration (the catalog knows the type; nothing uses it yet).
2. The backend (it can check and serve it).
3. The app (it says in `X-Pieces` that it draws it).
4. Content of the new type. Apps from before step 3 never get it: the
   server sends a piece only to an app that names its type and version.
