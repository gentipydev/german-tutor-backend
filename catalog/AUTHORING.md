# Adding content in the Supabase dashboard

Content lives in Supabase. You can add an exercise, change one, or put
together a whole topic in the dashboard, without touching the repos and
without a release. Nothing you save reaches a learner before it was checked.

You work in two tables (Table Editor):

- **`pieces`**: one row per exercise, scene or animation.
- **`topic_pieces`**: which pieces a topic shows, in which order.

A grammar card has two of its own, built the same way: **`grammar_cards`**
and **`grammar_card_pieces`** (below).

More are useful to look at: `pieces_problems`, `topics_problems` and
`grammar_cards_problems` (what isn't live, and why, in a sentence) and
`pieces_live` (what is).

## Add a piece

1. **Take the template** of its type. Either open
   `catalog/types/<type>/v1/template.json`, or run

   ```
   uv run python scripts/pieces.py template gap
   ```

   The types: `gap`, `build`, `article`, `match`, `choice` (free: usable
   anywhere), `words`, `dialogue`, `listen`, `hear_pick`, `hear_build`,
   `hear_word` (bound: they belong to one topic), `grammar` (a unit's
   grammar card), `grammar.example` (a card's example sentence).
   `catalog/types/<type>/v1/examples/valid/` has real ones for A0, A1 and
   A2.

2. **Insert a row** in `pieces`. Fill only:

   | column | |
   |---|---|
   | `type` | e.g. `gap` |
   | `data` | the template, edited (the JSON editor) |
   | `level` | `A0` … `C2` (optional, but the checks use it) |
   | `topic_id` | only for a bound type: the topic it belongs to |

   Leave everything else as it is: `id` (one is made up, like
   `m.gap.3f9a1c2e07`; or type your own, lower case, e.g. `markt.gap.1`),
   `v` (1), `status` (`draft`), `owner` (`manual`: yours, no seed ever
   touches it).

3. **Save.** It is saved even with mistakes, so nothing you typed is lost.
   Look at its `check_report`: `ok` true or false, and under `errors` what
   is wrong, in words.

4. **Wait a minute** (or run `scripts/pieces.py check --id <id> --db hosted`).
   The database only checks the shape; the backend then checks the rules
   (exactly one gap, a tile for every slot, the article fits the noun …)
   and writes the full report. `pieces_problems` says "Waiting for its
   check" until then.

5. **Preview it** in the app's gallery (`flutter run -t
   lib/main_pieces_gallery.dart`): paste the piece's id or its JSON, and
   see it as a learner would, with its report.

6. **Publish**: set `status` to `published`. If the data has an error, the
   save is refused and the message says what is wrong. Otherwise the piece
   is live: at once if it was already checked, else within a minute or two.
   (Publish rows one at a time, or with `scripts/pieces.py publish`: an
   SQL update of several rows is refused whole if one of them has an error.)

7. **See it live**: it is in `pieces_live`. To show it to learners, put it
   into a topic (below).

## If the dashboard shows an error

- **"This piece can't be published: its data doesn't match the type gap@1."**
  followed by lines like `"options" … has less than 3 items` or
  `Additional properties are not allowed ('opions' was unexpected)`.
  The data's shape is wrong: a field is missing, misspelt, too long, or a
  list is too short. Compare with the template. Save it as a draft
  (`status` = `draft`) if you want to keep it meanwhile.
- **"… its last check found errors."** with a rule's sentence, e.g. "The
  sentence has exactly one gap (___)." The shape is right, a rule isn't
  met. Fix the data, wait for the check, publish again.
- **"There is no piece type crossword@1."** `type` and `v` must be a row
  of `piece_types`.
- **"… a words belongs to one topic. Set topic_id."** A bound type needs
  its topic before it is published.
- **"The piece … belongs to the topic cafe … It can't be put into hallo."**
  A bound piece only goes into its own topic.
- **"A piece keeps its id" / "never changes its type".** Make a new piece
  and retire the old one.

The same reasons are always in `pieces_problems.why`.

## Put pieces into a topic

`topic_pieces` has one row per piece of a topic:

| column | |
|---|---|
| `topic_id` | the topic |
| `position` | its place, from 0. A place is taken once. |
| `piece_id` | the piece |
| `optional` | `true`: the topic is still shown to an app that can't draw this piece. Use it for `listen`, the listening exercises and `grammar`. |

A topic's order is fixed by its format: for A0 to A2 `words`, then
optionally `listen`, then `dialogue`, then the exercises, then optionally
`grammar`. After any change the backend checks the whole topic again (a
minute); until then it is off the air, and `topics_problems` says why if
the check fails ("A hear_pick names a line of the topic's dialogue …").

To add an exercise to an existing topic: insert the piece (above). The
topic's grammar card comes last, so first move its row one number on (if it
is at 12, set its `position` to 13), then insert a `topic_pieces` row for
your piece at the number it had (12). A topic without a grammar card simply
takes the next number. To move a piece, change positions; since a place is
taken once, move the row to a free number first (e.g. 99), then the others,
then it.

Adding to (or reordering) one of **the repo's** topics marks that topic
`hand_edited`: from then on the repo's seed leaves the topic's own fields
and order alone (it still updates the topic's own pieces) and tells you when
it wanted to change them. To give the topic back to the repo:
`scripts/pieces.py conflicts --db hosted --take-repo topic:<id>` (your piece
stays in `pieces`, outside the topic).

The level's numbers are only a warning: a ninth exercise in an A1 topic is
allowed, and the topic's `check_report` says "exercises: 8, the level asks
for 7".

## A new topic

Insert a row in `topics`: `id` (lower case, never changes), `position`
(**from 1000**: the repo's topics use the numbers from 0), `level`,
`title_de`, `title_en`, `blurb_de`, `blurb_en`, `drawing`, `minutes`. It
starts as a draft of yours. Add its pieces (`words` and `dialogue` with
`topic_id` = its id), its `topic_pieces` rows, then set its `status` to
`published`. `catalog/topic/v1/` has the fields and four whole examples.

A new topic has no recordings: leave out `listen` and the listening
exercises, and give its words and lines no `id` until they are recorded
(`scripts/record_units.py`).

## A grammar card

A grammar card is built as a topic is: a row of its own, and pieces in
order. It shows in the app under Grammatik (the menu), in a unit that names
its pattern, in Heute and in the review.

A card may begin with **one scene**, then always has **exactly two examples,
then three or four exercises**. What a round asks beyond those isn't part of
the card ("More to practise", below).

A card needs a pattern of the brain's catalog that counts from A0, A1 or A2
(`app/brain/catalog.py`), and there is one card per pattern. **Today every
such pattern already has its card**: so in the dashboard you change cards
(a rule's wording, an example, an exercise); a card for a new pattern needs
the pattern first, which is a change in the backend.

1. **The card's row**, in `grammar_cards`:

   | column | |
   |---|---|
   | `pattern_key` | the pattern it explains, from the brain's catalog (`case.accusative`). One card per pattern; only patterns that count from A0, A1 or A2 can have one. It never changes. |
   | `position` | its place in the list, **from 1000** (the repo's cards use the numbers from 0) |
   | `rule_de` | the rule in one or two German sentences |
   | `rule_en` | the same in English |

   Its German name and its level are the pattern's own (the brain's
   catalog): there is no column for them.

2. **Its two examples**: two rows in `pieces` with `type` =
   `grammar.example` (template: `scripts/pieces.py template grammar.example`).
   Each is a sentence with the motion that shows the rule:

   | `motion` | `focus` | |
   |---|---|---|
   | `move` | one word, and `from` | the word travels into its place from above the word at `from` (the first word is 0): word order |
   | `light` | words, or parts in [brackets] | they light up; `"komm[st]"` lights the ending alone |
   | `article` | `"Tisch=der"`, `"Lampe=die"` | each noun takes its article's colour |

   Every word in `focus` must stand in the sentence exactly as written
   there (without the comma or full stop after it).

3. **Its exercises**: three or four rows in `pieces` of type `gap`,
   `build` or `choice`, from their templates. Set `pattern_key` on them to
   the card's, so they can be found by it.

4. **Put them in order**, in `grammar_card_pieces`: one row per piece with
   `pattern_key`, `position` (from 0), `piece_id` and `role`: `scene` for a
   scene (first), `example` for the two examples, `exercise` for the rest.

5. **Publish** the pieces, then the card (`status` = `published`). The
   backend checks the whole card (a minute); `grammar_cards_problems` says
   why if it isn't live: "A card has exactly two examples.", "A piece of it
   isn't live: …".

**Changing an example or an exercise of an existing card**: edit the
piece's `data` in `pieces` (its id is in `grammar_card_pieces`; the repo's
are named `grammar.<pattern>.<type>.<n>`). The card is checked again and is
back within a minute. To swap an exercise for another, insert the new piece,
then change `piece_id` in the card's row of `grammar_card_pieces`.

A card's pieces are free pieces: a `words` or a `dialogue` can't be put
into a card.

### The scene

A `grammar.scene` is the rule as a sentence to play with: the same sentence in
two to six states (`frames`), one per chip. A word with the same `id` in two
states is the same word: it travels to its new place, and letters that change
roll over by themselves. `catalog/types/grammar.scene/v1/examples/valid/` has
one of every kind of motion.

- `pin`: the word that never moves (the verb, as the others trade places).
- `join`: a word written together with the next (`"an"` + `"rufen"`), so that
  the prefix can travel by itself.
- `show`: what the rule does in that state, and why (IMPORT.md has the signs).

### More to practise

A round asks six exercises, and each time others. They come from every live
piece that has the card's `pattern_key`, a `level` (A0, A1 or A2) and the tag
`practice`. To add one of your own: a row in `pieces` of type `gap`, `build`,
`choice`, `article`, `grammar.sort`, `grammar.endings`, `grammar.change` or
`grammar.place`, with these three filled in; publish it, and it is under its
rule in a minute or two. To take one away (yours or one of the content pipeline's), set its
`status` to `retired`.

A `grammar.place` (Wohin oder wo?) is only for the prepositions with two cases
(`case.two_way_preposition`). Start from its template and keep to the app's
drawings: IMPORT.md lists the things, the places and the parts each place has.
Its two sentences differ in the article alone.

## What an edit does to learners

- **A gap's sentence or right answer, a build's sentence or tiles**: learners'
  review cards for it are keyed by that text. Changing it starts its review
  schedule again for everyone who had it. Fixing a typo is worth it; restyling
  isn't.
- **A dialogue line's or a word's text**: its recording no longer says what
  the screen shows, until it is recorded again.
- **Any edit of a published piece** takes it off the air until its check
  passed again, and with it every topic that needs it: a minute or two.
  Running `scripts/pieces.py check --db hosted` right after makes that
  seconds.
- A learner who is in the middle of the topic keeps what their phone has
  until it asks for content again.

## What never to edit

- **`piece_types`**: the catalog. It is written only by migrations from the
  repo's `catalog/`.
- **Ids**: a topic's `id`; the `id` of a word or a line inside `data`
  (recordings and review cards are named after them); a grammar card's
  `pattern_key` (learners' "geübt" marks are named after it).
  The database refuses to change a piece's or a topic's id.
- **`checksum`, `checked_checksum`, `checked_at`, `check_report`, `rev`,
  `hand_edited`**: the database and the backend keep them.

## The repo's own pieces

The 28 topics and the 26 grammar cards that came with the app are the
repo's (`owner` = `repo`): their source is `content/topics/` and
`content/grammar/` in the backend repo. You can still edit
one in the dashboard, e.g. to fix a typo at once. The row is then marked
`hand_edited`, and the repo's next seed leaves it alone and tells you:

```
uv run python scripts/pieces.py conflicts --db hosted
uv run python scripts/pieces.py conflicts --db hosted --keep-mine <id>   # your version goes into content/
uv run python scripts/pieces.py conflicts --db hosted --take-repo <id>   # the repo's version comes back
uv run python scripts/pieces.py conflicts --db hosted --take-repo topic:<id>   # a topic's fields and order
uv run python scripts/pieces.py conflicts --db hosted --take-repo card:<pattern>
```

## Backing up

```
uv run python scripts/pieces.py export --db hosted
```

writes every piece, topic and grammar card, yours too, into
`content/snapshot/`. Commit
it: the content is then backed up, and its changes can be read in git.
