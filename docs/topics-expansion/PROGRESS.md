# More topics: progress

The mission: 28 new topics, four more for every level (`topics_prompt.md` in the
user's project folder is the brief). Branch `feature/more-topics` in both repos,
in worktrees under `~/tools/more_topics_session/worktrees`. Nothing is pushed.

## Baseline (2026-12-28, `main` c2aa0dd / bf59261)

| What | Result |
|---|---|
| Backend tests (without `tests/integration`) | 3,166 passed, 2 skipped, 0 failed |
| `pieces_catalog.py lint` | right: 21 type versions, 290 examples, hash 01b8eec0522b5046 |
| `grammar_path.py lint` | right: 42 rules, 12 units |
| `pieces.py seed --check`, `app-data --check` | both agree |
| App tests | 7,707 passed, 3 skipped, 0 failed (250 files) |
| `dart analyze lib test` | no issues |

Difficulty before (level, topic, difficulty, mean sentence, dialogue lines or text words):

| | | | | |
|---|---|---|---|---|
| A0 | hallo 2.120 / 2.12 / 4 | cafe 2.330 / 2.33 / 4 | woher 2.830 / 2.83 / 4 | zahlen 2.860 / 2.86 / 4 |
| A1 | baecker 3.390 / 3.39 / 10 | supermarkt 3.713 / 3.64 / 10 | wochenende 3.738 / 3.58 / 10 | familie 4.000 / 4.00 / 10 |
| A2 | arzt 5.000 / 4.95 / 12 | bahnhof 5.485 / 5.32 / 12 | wohnung 5.664 / 5.52 / 12 | telefon 6.153 / 5.75 / 12 |
| B1 | homeoffice 10.816 / 10.36 / 114 | social_media 11.182 / 10.67 / 128 | stadt_land 11.631 / 11.27 / 124 | ehrenamt 11.925 / 10.91 / 120 |
| B2 | mieten 12.384 / 12.00 / 156 | bewerbung 12.766 / 11.92 / 155 | klimaschutz 13.664 / 12.83 / 154 | ki_alltag 14.366 / 12.85 / 167 |
| C1 | vier_tage_woche 17.370 / 15.00 / 210 | medien_vertrauen 17.716 / 15.50 / 217 | schule 18.548 / 16.62 / 216 | hoeflichkeit 18.907 / 17.33 / 208 |
| C2 | sprache_identitaet 21.861 / 19.21 / 269 | ironie 22.193 / 19.71 / 277 | gute_rede 23.310 / 21.00 / 274 | streitkultur 24.286 / 21.36 / 299 |

## Done

- Phase 0: baseline; the phone's voice taken out of word cards, "Noch einmal
  sagen" and appointments (own commit in the app). After it: backend 3,166 passed
  (the same), app 7,710 passed, 3 skipped, 1 failed. The one that failed,
  `test/live/come_back_test.dart` "a call the backend hangs up without a word is
  over", is not touched by this branch; it passed three times out of three when run
  alone. The machine was under heavy load then (two sessions testing).

- The level check belongs to a level's first four units; more units are extra (own
  commit in the app, with tests).

- **B1** (`reisen`, `auto_bahn`, `online_einkaufen`, `haustiere`): content, drawings, seed, fixtures,
  tests. Backend 3,198 passed, 2 skipped, 0 failed; both linters, `seed --check` and `app-data --check`
  right. App: `dart analyze` no issues; 7,777 passed, 3 skipped, 1 failed: `test/live/come_back_test.dart`
  "and is back while a try is still on its way" (real sockets and waits of 100 ms; neither it nor `lib/live`
  is touched by this branch; two sessions were testing at once). Alone it passed five times out of five.

- **B2** (`bargeld`, `ausbildung_studium`, `ernaehrung`, `handy_schule`): the same. Backend 3,230 passed,
  2 skipped, 0 failed; app: `dart analyze` no issues, 7,802 passed, 3 skipped, 0 failed. All eight new topics of
  B1 and B2 played from their card to Fertig in the real app on a simulator, against a backend and a
  Postgres of the job's own, in light and dark, every page looked at.
  (`tests/test_suite.py` measures real seconds: with three sessions testing at once 2 to 5 of its tests failed;
  on a calm machine it passed three times out of three. Nothing it tests is touched here.)

- **C1** (`wohnen_im_alter`, `kulturfoerderung`, `erreichbarkeit`, `tourismus`): the same. Backend 3,262 passed,
  2 skipped, 0 failed; app: `dart analyze` no issues, 7,822 passed, 3 skipped, 0 failed. All four played from card to
  Fertig in the real app, two light, two dark, every page looked at.

- **C2** (`perfektionismus`, `uebersetzen`, `erfolg`, `nostalgie`): the same. Backend 3,294 passed, 2 skipped,
  0 failed; app: `dart analyze` no issues, 7,835 passed, 3 skipped, 7 failed, all in `test/live/come_back_test.dart`
  (three sessions were testing at once; neither it nor `lib/live` is touched by this branch). The next morning that file
  passed three times out of three on its own, 37 of 37 each time. All four played from card to Fertig in the real app,
  two light, two dark, every page looked at.

- **The last proof-read of B1 to C2** (2026-12-29): nine findings of the readers and two of the author's, all small (REVIEW.md);
  seven topics corrected, the first migration written again. Backend 3,287 passed, 2 skipped, 7 failed: one because A0's
  roles were in the recording script's table before their units, six in `test_suite.py` and `test_brain_probe.py`, which
  measure real time (other sessions were testing; see the runs with A0). App: 1,197 tests of `test/pieces` and
  `test/topics` passed, 0 failed.

- **The debates held against the brief by a script, then read again** (2026-12-29): in four of them one side's arguments
  were much longer than the other's, `reisen` had two choices in a row, and in 11 of 32 sides a second sentence could stand
  as the conclusion (REVIEW.md; DECISIONS.md 36, 37). The arguments of all 16 are written anew, the first migration too.
  Backend: 3,293 passed, 2 skipped, 1 failed (A0's roles stood in the recording script's table before its units; the runs
  with A0 pass). App, `test/pieces` and `test/topics`: 1,197 passed, 0 failed.

- **A0** (`deutschkurs`, `uhrzeit`, `wetter`, `adresse`): the four units with their 24 words' drawings, the course's order, the
  roles for a recording. Backend 3,358 passed, 2 skipped, 0 failed; app: `dart analyze` no issues, 7,892 passed,
  3 skipped, 0 failed.

- **A1** (`restaurant`, `weg`, `hotel`, `mein_tag`): the same, each with its Grammatik. Backend 3,426 passed, 2 skipped,
  0 failed; app: `dart analyze` no issues, the whole suite with A2 below. Looked at: the drawings, the Themen page with eight cards, A1's
  Grammatik list (the units' rules come last in it now).

## Now (2026-12-29)

S is `~/tools/more_topics_session`. Nothing is pushed.

- **Committed in both repos:** phase 0, the level check, B1 to C2 with their corrections, A0, A1.
- **Then A2,** one commit in each repo (`S/content/phase3.sh A0 A1 A2`, which does this):
  `path_a0a2.py content/path.json A1` (not for A0), `phase3_tests.py A0 A1`,
  `level.sh a0a2 "<modules so far>" "B1=4 B2=4 C1=4 C2=4 A0=4 A1=4"`, `S/drawings/to_app.py words w_a0.json w_a1.json`,
  `phase3_words.py`, `phase3_order.py` and `phase3_app_tests.py` (all in `S/content`, all A0 A1), `dart format` on the
  changed test files, the roles with the editor (`S/content/roles.md`; as in the pair). Pictures to render and look at:
  `journey_goldens_test`, `rules_page_test` (from A1), `drawing_sheet_test`, `round_two_goldens_test`, `topics_screen_test`.
  All of it was rehearsed in `S/scratch/pair` (all 56 topics; backend 3,497 passed, 0 failed).
- **With A2:** `python3 S/content/docs_end.py` (comments, `AUTHORING.md`, `DECISIONS_LOG.md`; tried in the pair), and the three
  integration test files with new counts from the pair (`test_pieces_service_sql.py`, `test_pieces_tools.py`,
  `test_serving_sql.py`; never the pair's `conftest.py` or `scripts/pieces.py`, which point at the job's own Postgres).
- **Integration tests on the job's own Postgres, with all 56 topics:** 162 passed, 1 skipped, 7 failed. The same 7 fail there
  on `main` too: plain Postgres lacks `pg_jsonschema`, `auth.identities` and Supabase's list of migrations.
- **A database in use, before and after the two migrations** (`S/look/upgrade.sh`): learners' rows, all 575 pieces and every
  composition are identical; of the 28 topics only the place in the list moves.
- **The look in the real app:** all 28 new topics played from card to Fertig and looked at. The Themen page with eight
  cards was looked at 360 and 440 px wide, light, dark, text scale 1 and 1.6.
- **At the end:** section 9 of the brief, REPORT.md (draft with places for the numbers: `S/docs/REPORT.md`).
- **A decision of the owner's:** a learner's level ends at C1, and the Themen page shows that level alone, so nobody can
  open a C2 topic in the app, neither the four old nor the four new ones.

## Steps for one level (from the B1 pilot)

1. Only this level's (and earlier committed) new files in `content/topics`, sorted `_order.json`.
2. New words the spelling list lacks into `catalog/lexicon/words_more.txt`, new nouns into `nouns.json`.
3. Drawings into `topic_drawings_data.dart` (and `word_drawings_data.dart` for units).
4. Snapshot, migration under the phase's name, `app-data`; then the counts in the tests of both repos.
5. Compare every existing topic's file and served answer byte for byte, only then `FREEZE=1`.
6. Backend: tests, `pieces_catalog.py lint`, `grammar_path.py lint`, `seed --check`. App: `dart analyze`, drawings' goldens looked at in light and dark, all tests.
7. Units also: `path.json` (the card's step), `personal_order.dart` (`affinities`), `record_units.py` (`SCENES`, `SAY`), `word_drawings.dart` (`_ofWord`).

## Open

- The machinery of the phone's voice (`flutter_tts`, `UnitSound.say` …) has to
  stay: the exercise pages on `main` still use it (see DECISIONS.md, 3).
