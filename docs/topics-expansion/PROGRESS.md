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

## Now (stopped 2026-12-28, usage limit; go on here)

S is `~/tools/more_topics_session`. Committed: phase 0, the level check, B1. Nothing else is in the repos yet.

- **Texts:** all 28 topics are written (`S/content/*.py`) and reviewed. Open: the level reviewer of the last B2
  version was stopped before it answered; one last proof-read of the lines changed since version 4.
- **Drawings:** all 28 topics and 84 words are drawn (`S/drawings`). After the fifth round with strangers (9 of 10
  right) four were drawn anew: `is_there`, `order_food`, `perfektionismus`, `kulturfoerderung`. Open: dark mode and
  one stranger for these four.
- **Look in the real app:** prepared, never run (the first build was stopped). `zsh S/look/copy.sh`, `zsh S/look/db.sh
  reset`, `zsh S/look/sim.sh up`, then `python3 S/look/play.py 4 reisen [--dark]`; `sim.sh down` deletes the simulator.
- **Next, one commit per level in each repo:**
  1. B2: `zsh S/content/level.sh b1c2 "b1_online b1_more b2" "B1=4 B2=4"`, then the steps below.
  2. C1 and C2 the same way (add `c1`, `c2`). The last of these commits goes into `S/content/base_a0a2`.
  3. A0, A1, A2 (`level.sh a0a2`): also `S/content/path_a0a2.py`, `S/content/phase3_words.py`, the word drawings
     (`S/drawings/to_app.py words`), `affinities`, the roles for recording (`S/content/roles.md`, with the editor).
  4. The final check, REVIEW.md, REPORT.md, `catalog/AUTHORING.md`, `DECISIONS_LOG.md`, the integration tests' counts.
- Run the whole app suite again on a calm machine: `come_back_test.dart` failed only under load.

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
