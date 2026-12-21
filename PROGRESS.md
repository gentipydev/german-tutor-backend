# Grammar loop: progress

The job: turn grammar cards, course units, review and mistake memory into one
learning loop (learn a rule, practise it, recall it days later, use it in
speech, bring it back when it slips). Five phases, on the branch
`feature/grammar-loop` in all three repos. Nothing is pushed, merged, deployed
or run against the hosted database.

After a restart: read this file, `DECISIONS_LOG.md` and `git log` in each repo,
then go on at **Next step**.

## Where things stand

**Current state:** everything is done and committed. `FINAL_REPORT.md` has the
results, what to check first, and the order for releasing.
**Next step:** the owner's: read the report, then section 6 of it.

## Baseline (2026-12-21, before any change)

| Suite | Result |
|---|---|
| Backend unit tests | 1465 passed (1466 in one run; the 77 others need the local database) |
| Backend integration tests (local throwaway database) | 77 passed, 1 skipped |
| Catalog lint | right: 20 type versions, 2 compositions, 269 examples, hash 79375087ed758554 |
| App `flutter analyze` | no issues |
| App `flutter test` | 5620 passed, 3 skipped |
| Content repo `pytest` and `ruff` | all passed |

How they are run:

- backend: `uv run pytest`, `uv run python scripts/pieces_catalog.py lint`
- integration tests need a local Supabase database on port 54322
  (`supabase db start`); a separate one with its own project id is used here, so
  the machine's own local database is left alone
- app: `flutter analyze`, `flutter test`
- content repo: `uv run pytest`, `uv run ruff check .`

## Tasks

### Phase 1: fix the logic
- [x] 1.1 Heute gives grammar a regular turn (app)
- [x] 1.2 The analyzer checks every active and improving pattern; the prompt's list stays short (backend)
- [x] 1.3 "Mastered" needs more evidence over several days; mastered rules are looked at again (backend, app)
- [x] 1.4 GitHub Actions: backend tests, catalog lint, Flutter tests

### Phase 2: connect practice to memory
- [x] 2.1 Every unit exercise that tests grammar has a `pattern_key`
- [x] 2.2 Practice results per rule, apart from speaking evidence
- [x] 2.3 Mastery needs both
- [x] 2.4 Practice results suggest rules at A0 and for the patterns with `heard=False`

### Phase 3: build the grammar path
- [x] 3.1 The ordered A0 to A2 path with prerequisites; every card linked to a unit or a step
- [x] 3.2 Level mismatches fixed (A1 modal and separable verbs in A2 units, and others found)
- [x] 3.3 Content checks: material above a unit's level, cards without a place, rules with too few exercises
- [x] 3.4 The app follows the path

### Phase 4: better practice
- [x] 4.1 Rules in the FSRS review, a different sentence each time
- [x] 4.2 Choose, build, type, say aloud (no speech recognition)
- [x] 4.3 Why a wrong option is wrong: gender, case, person, word order
- [x] 4.4 "Own mistake" cards asked in different ways

### Phase 5: content and level check
- [x] 5.1 Draft cards: subject pronouns, clock times and dates, es gibt, the position of nicht, deshalb/trotzdem, "ich hätte gern"
- [x] 5.2 The pronoun and question-word cards completed (drafts)
- [x] 5.3 The level check covers each core rule, with a minimum per area
- [x] 5.4 Every new exercise checked twice; the unsure ones listed

### Finish
- [x] The findings of two independent reviews of the branches (22), each with a test

  Backend
  - [x] B1 patterns mastered by the old count lose "Geschafft" in the new app
  - [x] B2 older apps at A0 to A2 see patterns mastered faster (the wider check raises `clean_sessions`)
  - [x] B3 evidence survives a slip that main's code folds
  - [x] B4 talks reviewed out of order are counted wrongly
  - [x] B5 a learner at B1 or above gets another Grammatik in an A2 unit: they get none at all,
    a test holds it
  - [x] B6 a malformed `rule:` card counts as enough practice
  - [x] B7 old mastered patterns are looked at every 28 days for ever
  - [x] B8 the notebook doesn't say that the week is missing; the week is exact to the second

  App
  - [x] A1 a right sentence in another order, or a synonym, is judged wrong when written
  - [x] A2 one rule in the review uses up grammar's turn in Heute
  - [x] A3 "nicht" as the extra tile gives a second right sentence
  - [x] A4 the hint for the second try is behind the keyboard on small phones
  - [x] A5 the level check is strict without core rules
  - [x] A6 a reason with an empty quote
  - [x] A7 any other plural that is typed "gibt es nicht"
  - [x] A8 wrong hint for the learner's own gender mistakes
  - [x] A9 -kuchen, and infinitives made from a wrong form
  - [x] A10 untrue reasons: "im Kino", "hat gern"
  - [x] A11 a learner without a level (and B1+) sees the new reasons in a unit
  - [x] A12 the article's colour is lost after "Weiß nicht"
  - [x] A13 "two a day" has no daily limit
  - [x] A14 drafts: "Kann ich …", "ich schwimme trotzdem", "der einte Juni"
- [x] Every test and lint again; the whole diff of each branch reviewed
- [x] FINAL_REPORT.md
