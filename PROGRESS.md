# Grammar loop: progress

The job: turn grammar cards, course units, review and mistake memory into one
learning loop (learn a rule, practise it, recall it days later, use it in
speech, bring it back when it slips). Five phases, on the branch
`feature/grammar-loop` in all three repos. Nothing is pushed, merged, deployed
or run against the hosted database.

After a restart: read this file, `DECISIONS_LOG.md` and `git log` in each repo,
then go on at **Next step**.

## Where things stand

**Current state:** Phase 2 done. Phase 3: the path (`content/path.json`, `scripts/grammar_path.py show`), served in `grammar.path`, and its checks (`lint`, also in GitHub Actions) are in the backend.
**Next step:** 3.2 and 3.4 in the app: `GrammarPath.steps`; a unit's Grammatik shows the path's rule; Heute's next rule and the Grammatik list follow the path; a weak rule that another needs comes first. Then the same check in the content repo's pipeline.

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
- [ ] 3.2 Level mismatches fixed (A1 modal and separable verbs in A2 units, and others found)
- [x] 3.3 Content checks: material above a unit's level, cards without a place, rules with too few exercises
- [ ] 3.4 The app follows the path

### Phase 4: better practice
- [ ] 4.1 Rules in the FSRS review, a different sentence each time
- [ ] 4.2 Choose, build, type, say aloud (no speech recognition)
- [ ] 4.3 Why a wrong option is wrong: gender, case, person, word order
- [ ] 4.4 "Own mistake" cards asked in different ways

### Phase 5: content and level check
- [ ] 5.1 Draft cards: subject pronouns, clock times and dates, es gibt, the position of nicht, deshalb/trotzdem, "ich hätte gern"
- [ ] 5.2 The pronoun and question-word cards completed (drafts)
- [ ] 5.3 The level check covers each core rule, with a minimum per area
- [ ] 5.4 Every new exercise checked twice; the unsure ones listed

### Finish
- [ ] Every test and lint again; the whole diff of each branch reviewed
- [ ] FINAL_REPORT.md
