# Final report: the grammar loop

All five phases are done, on the branch `feature/grammar-loop` in all three
repos. Nothing is pushed, merged, deployed or run against the hosted database.
Learners see none of it until you release it (section 6).

Before you release, please look at section 3 (eight points), and run the two
migrations **before** the backend goes live.

## 1. What changed

**Phase 1: the logic**

- **Heute** gives grammar one turn on every day of practice: once two minutes of
  something else are done, or first of all after a day without it. Before, units
  and the level check always came first and grammar was never the suggestion.
- **Correct use** is checked for every active and improving pattern of an A0 to
  A2 learner. The tutor's own list in the prompt stays as short as it was.
- **"Geschafft"** now takes six correct uses on three different days, at least a
  week from the first to the last. A mastered pattern is looked at again after
  four weeks, then less and less often. The notebook says what is missing. What
  was "Geschafft" before stays so until it goes wrong.
- **GitHub Actions** for both public repos: backend tests, catalog lint, database
  tests, and the app's analyzer and tests.

**Phase 2: practice is connected to memory**

- 57 of the units' 60 grammar exercises name the rule they test. The other three
  ask for a word.
- Every right or wrong answer counts for its rule: on the grammar card, in a
  unit, in the review, in the level check. It is one small card per rule, kept
  apart from what the learner says in conversations.
- "Geschafft" takes both: speaking, and enough practice.
- Rules that go badly in practice come back in Heute. This is the only sign for
  beginners at A0 and for the rules the tutor doesn't listen for.

**Phase 3: the grammar path**

- All 36 rules of A0 to A2 stand in one order, each with the rules it needs first
  and its place: nine are a unit's Grammatik, 27 are steps after a unit. The
  Grammatik list follows it and marks the next rule ("Als Nächstes").
- Three A2 units taught an A1 rule. Those rules now come in A1, and the units
  teach an A2 rule their own dialogue uses.
- `scripts/grammar_path.py lint` finds exercises and texts above a unit's level,
  cards without a place, and rules with too few exercises. It runs in the tests.

**Phase 4: better practice**

- Rules come back in the review on the same schedule as words, with another
  sentence each time. A mistake in a conversation makes the rule due at once.
- Each rule moves from choosing to building, writing and saying aloud, one step a
  day at most, and one step back when it isn't known. Nothing is recorded, and
  there is no speech recognition.
- A wrong answer is told why: gender, case, person, tense or word order, for
  example "„Haus“ ist ein das-Wort." Where the app isn't certain it says nothing.
- What a learner writes is called wrong only where that is certain. "Ich fahre im
  Sommer nach Paris." gets a friendly hint, not a mark, where the exercise has "Im
  Sommer fahre ich nach Paris." in mind.
- The learner's own mistakes are asked in up to four ways instead of the same
  two-way choice.

**Phase 5: content and level check**

- Drafts of six new cards and fuller versions of two, with 117 exercises. Nobody
  can see them (section 4).
- The Stufen-Check asks every core rule of the level once, and eight exercises of
  words and listening. To pass: 70 % right as before, and at least half in each
  area. Missed rules are named and open their card.

**What stays as it was:** B1 to C2, what older apps receive (held byte for byte
by a test), the GPT-Live model, session and audio, the tutor's prompt, and every
existing id.

**A second pair of eyes.** Two independent reviews read both branches without
knowing my reasons. They found 22 things, among them that a right sentence in
another order was judged wrong, and that older apps would have seen patterns
mastered faster than today. All are fixed, each with a test (list in
`PROGRESS.md`).

## 2. Tests

| | Before | Now |
|---|---|---|
| Backend, unit | 1,466 passed | 1,667 passed |
| Backend, real database | 77 passed, 1 skipped | 87 passed, 1 skipped |
| Catalog lint | right, hash 79375087ed758554 | the same |
| App, analyzer | no issues | no issues |
| App, tests | 5,620 passed, 3 skipped | 5,822 passed, 3 skipped |
| App on Linux (container) | – | 5,789 passed, 20 skipped |
| Backend, unit, on Linux (container) | – | 1,663 passed, 4 skipped |
| Content repo, tests and ruff | all passed | all passed |

I also ran the branch's server over HTTP on a throwaway database, as today's app
and as the new one; today's server (main) on the migrated database; and both
servers in turn on one database. All of it answers as it should.

**Not tested**

- The GitHub workflows on GitHub: nothing is pushed. Their steps ran here one by
  one, the tests also in Linux containers. Only the job with the real database has
  never run on Linux.
- The app on a real phone, and a real conversation with the tutor. No paid API was
  called. The writing exercise ran once in an iPhone simulator.
- The migrations on the hosted database. They ran on a local one with every
  earlier migration.

## 3. Please check first

The reasons, and how to undo each, are in `DECISIONS_LOG.md`.

1. **How much "Geschafft" takes** (D4, D7, D18, D28): the numbers above, and in
   practice eight right answers on three days, at most one wrong among the last
   five, and the rule written at least once.
2. **The order of the path** (D21): `uv run python scripts/grammar_path.py show`.
3. **Three units have another Grammatik in the new app** (D22): "Beim Arzt" mich
   oder mir?, "Am Bahnhof" the verb at the end, "Ein Termin am Telefon" verbs
   with the dative.
4. **The four ways and their pace** (D27), and how strict writing is (D30).
5. **The wording of the reasons** (D32) and of the new screens (section 4).
6. **Which rules are core** (D38): 5 at A0, 14 at A1, 10 at A2.
7. **The Stufen-Check is longer** (D39): 13, 22 and 18 exercises instead of 12.
8. **A test of the backend could reach the hosted database** (D11). Since
   2026-12-18, each test run on this Mac began to open a connection to it and was
   cut off a few milliseconds later, also in my first runs. As far as I can see it
   never got to read or write anything. No test can do that any more.

**Skipped or left out**

- Nothing was blocked.
- No workflow for the content repo: it is private, where minutes are limited.
- The texts of the units are unchanged. Five of their phrases use a rule above
  the unit's level ("Ich hätte gern …"); they are learnt as a whole (D24).

**Two mistakes in commit messages** (I didn't rewrite history): d0f7d9d in the app
says 32 of 36 rules have at least four sentences to build; it is 33. 35c3287 in the
backend names the migration `…180000`; it is `20261221170000_rule_evidence`.

## 4. German waiting for your approval

### The drafts

Read them with `uv run python scripts/drafts.py show KEY`; without a key it lists
them. `content/drafts/README.md` says how to approve one. I tried those steps on a
copy with all eight, and every test passed at the end.

| Key | Card | Level | Exercises |
|---|---|---|---|
| `pronoun.subject` | ich, er, wir … | A0 | 15 |
| `phrase.polite_request` | Höflich bitten: ich hätte gern | A1 | 15 |
| `phrase.es_gibt` | es gibt | A1 | 14 |
| `time.clock_date` | Uhrzeit und Datum | A1 | 15 |
| `negation.nicht_position` | Wo steht „nicht“? | A1 | 14 |
| `connector.adverb` | deshalb und trotzdem | A2 | 14 |
| `question.word` | wer, was, wo, wann? (fuller) | A0, A1 | 16 |
| `case.pronoun` | mich oder mir? (fuller) | A2 | 14 |

Every exercise was read twice, by me and by a second reader who didn't know my
reasons. The second reading found four mistakes; they are corrected. One sentence
came later and was read by me alone: "Könnten wir bitte zahlen?"

The backend repo is public, so anyone can read the drafts on GitHub once you push.
Learners still can't see them in the app.

**The ones I am unsure about**

- `connector.adverb`: "Ich habe Hunger, ___ esse ich etwas." and "Es regnet stark,
  ___ gehen wir ohne Schirm spazieren." Here "deshalb" and "trotzdem" differ only
  in meaning, so the English line decides.
- `phrase.polite_request`: the three "Was ist höflich?" ask for tone, not grammar.
  "Ich will zahlen." is correct German, only not polite.
- `time.clock_date`: "Viertel nach acht". In the south and east of Germany many say
  "viertel neun".
- `negation.nicht_position`: "Wir fahren nach Berlin nicht." is possible with a
  strong stress. The exercise counts it as wrong.
- `phrase.polite_request`: "Könnte ich bitte die Karte haben?" means the menu; you
  may prefer "Speisekarte".

### New wording in the app

- Grammatik and notebook: "Als Nächstes" · "noch an 2 Tagen richtig benutzen" ·
  "noch an einem Tag richtig benutzen" · "noch ein paarmal richtig benutzen" ·
  "beim Sprechen klappt es, jetzt noch die Regel üben"
- Writing: "Das fehlende Wort schreiben" · "Den Satz zu Ende schreiben" · "Den Satz
  richtig schreiben" · "Prüfen" · "Gesucht ist ein Wort mit „e“ am Anfang." · "Hier
  beginnt der Satz so: „Im …“" · "Schau noch einmal hin." · "Gesucht war" ·
  "Manchmal geht auch eine andere Reihenfolge. Hier üben wir diese."
- Saying: "Den ganzen Satz laut sagen" · "Laut sagen: …" · "Den Satz laut und
  richtig sagen" · "Zeigen" · "Noch nicht", "Fast", "Richtig"
- After a round: "Nächstes Mal: Sätze bauen." · "… selbst schreiben." · "… laut
  sagen."
- Stufen-Check: "13 kurze Übungen zu den wichtigsten Regeln, zu Wörtern und zum
  Hören, etwa 3 Minuten. Danach kannst du auf die nächste Stufe."
- The reasons: all in `lib/grammar/why_wrong.dart` of the app.

## 5. Try it by hand

### On the phone alone, with today's server

Reasons, the four ways, rules in the review and own sentences need no new server.

```
cd german-tutor-mobile
git checkout feature/grammar-loop
flutter run
```

1. Open **Grammatik**, a card, and **Üben**. Tap a wrong answer: the reason stands
   under the sentence.
2. Finish a round with at most one mistake: "Nächstes Mal: Sätze bauen." The next
   round has sentences to build.
3. Set the phone's date one day ahead and play a round, then once more: it moves on
   to writing, and another day later to saying aloud.
4. With the date a few days ahead, open the review from **Heute**: the rule is
   there, its name above the exercise.
5. Do two minutes of a unit, then look at **Heute**: once nothing is due, it offers
   a grammar card.

Use a test account, because the practice is saved, and set the date back.

### Everything, before the release

After step 2 of section 6 (the migrations), start the branch's server on your Mac
with your usual `.env`. Not earlier: it needs the new columns.

```
cd german-tutor-backend
git checkout feature/grammar-loop
uv run fastapi dev main.py
```

Set `BACKEND_URL=ws://localhost:8000` in the app's `.env`, then `flutter run`.

1. **Grammatik** follows the path, and one card says "Als Nächstes".
2. In the unit "Beim Arzt" (A2) the Grammatik is "mich oder mir?".
3. The **notebook** says what a pattern still needs to be "Geschafft".
4. Finish every unit of a level, then open the **Stufen-Check** in Heute. Miss a
   rule on purpose: its card is named at the end.

## 6. Merging, migrating, releasing

The order matters: Render deploys every push to `main`, and the new server needs
the new columns. Today's server works on the migrated database, and beside the new
one (I tried both), so there is no hurry between steps 2 and 3.

1. Push the branch in the backend and the app and open a pull request in each. That
   deploys nothing, and it runs the new workflows for the first time.

   ```
   git push -u origin feature/grammar-loop
   ```

2. In the backend, still on the branch, run the migrations on the hosted database.
   There should be exactly two: `20261221170000_rule_evidence` and
   `20261221172132_content_unit_patterns`.

   ```
   supabase migration list
   supabase db push
   ```

3. Merge the backend's pull request. Render deploys it. To see that it is live, open
   `/v1/content/path` on your Render address in a browser: the new server answers
   401 (sign-in needed), the old one 404. Then check that the app you have now still
   opens.
4. Merge the content repo's branch. It only makes a delivery count its exercises at
   the level of the path.
5. Merge the app's pull request, then build and release the app as usual.
6. Later, when you like: approve drafts, together or one by one.

**The way back:** the app can go back on its own. For the backend, put `main` back
and push; the new columns do no harm. How to remove them is written at the top of
each migration.

## COST

Everything stays on the free plans. No new service, job, poll or AI call; the
connection pool is unchanged.

| Per active learner | This work adds | Already there |
|---|---|---|
| Database | about 50 KB a month at first, 40 KB later | about 1.2 MB a month |
| Supabase egress | up to 1 MB a month | several MB a month (estimated) |
| Render egress | about 0.2 MB a month, and 1 KB once for the path | a few MB a month (estimated) |
| AI | up to 2 US cents a month | the same calls as before |

These are upper ends: a learner who talks for ten minutes every single day. I
measured the sizes on a local database with 1,000 made-up learners.

- **Database.** One card per rule, written over each time: 36 rules take 16 KB,
  and up to 33 KB after much rewriting, once and not per month. The new columns
  take under 1.5 KB. The rest is the names of rules used right, about 1.4 KB per
  conversation, in a row that was written anyway.
- **AI.** The same calls, as often as before, with the same models. The analyzer
  reads up to 130 tokens more per exchange. Practice, schedule, reasons and level
  check run on the phone.
- **The first limit is Supabase's 500 MB**, and the conversations fill it, not this
  work: one ten-minute conversation takes about 41 KB (what was said, and the
  analysis). The free plan holds about 380 months of daily use, for example 32
  daily learners for a year; with this work it is about 370. Nothing deletes old
  conversations today. Deleting those older than some months would solve it, but
  that is your decision.
- **GitHub Actions** are free for public repos on standard runners. A run takes
  minutes, with caches and no secrets.
- Supabase pauses a free project after about a week without use, and Render's free
  service needs about a minute to wake. Both are as before.
