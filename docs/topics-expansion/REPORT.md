# More topics: report

28 new topics, four for every level, so 56 in all. They are on the branch `feature/more-topics` in both
repos. Nothing was pushed, merged, recorded or released, and no paid call was made.

## The new topics

| Level | Title | English | Id | Difficulty |
|---|---|---|---|---|
| A0 | Im Deutschkurs | In the German class | `deutschkurs` | 3.00 |
| A0 | Wie spät ist es? | What time is it? | `uhrzeit` | 3.25 |
| A0 | Das Wetter heute | Today's weather | `wetter` | 3.29 |
| A0 | Adresse und Telefonnummer | Address and phone number | `adresse` | 3.50 |
| A1 | Im Restaurant | At the restaurant | `restaurant` | 4.26 |
| A1 | Nach dem Weg fragen | Asking the way | `weg` | 4.67 |
| A1 | Im Hotel | At the hotel | `hotel` | 4.83 |
| A1 | Mein Tag | My day | `mein_tag` | 4.85 |
| A2 | Kleidung kaufen | Buying clothes | `kleidung` | 6.30 |
| A2 | Etwas ist kaputt | Something is broken | `reparatur` | 6.58 |
| A2 | Wie war dein Urlaub? | How was your holiday? | `urlaub` | 7.13 |
| A2 | Eine Einladung | An invitation | `einladung` | 7.30 |
| B1 | Allein reisen oder in der Gruppe? | Travelling alone or in a group? | `reisen` | 10.77 |
| B1 | Auto, Bus oder Bahn? | Car, bus or train? | `auto_bahn` | 11.23 |
| B1 | Online einkaufen | Shopping online | `online_einkaufen` | 11.26 |
| B1 | Haustiere in der Stadt | Pets in the city | `haustiere` | 11.34 |
| B2 | Bargeld oder Karte? | Cash or card? | `bargeld` | 13.54 |
| B2 | Ausbildung oder Studium? | Apprenticeship or degree? | `ausbildung_studium` | 13.72 |
| B2 | Weniger Fleisch essen? | Should we eat less meat? | `ernaehrung` | 14.31 |
| B2 | Handys in der Schule | Phones at school | `handy_schule` | 14.51 |
| C1 | Wohnen im Alter | Living arrangements in later life | `wohnen_im_alter` | 16.54 |
| C1 | Geld für Kultur? | Public money for the arts? | `kulturfoerderung` | 18.22 |
| C1 | Immer erreichbar | Always available | `erreichbarkeit` | 18.39 |
| C1 | Beliebte Reiseziele | Popular destinations | `tourismus` | 18.70 |
| C2 | Perfektionismus | Perfectionism | `perfektionismus` | 21.93 |
| C2 | Übersetzen | Translating | `uebersetzen` | 22.01 |
| C2 | Erfolg: Verdienst oder Glück? | Success: merit or luck? | `erfolg` | 23.07 |
| C2 | Nostalgie | Nostalgia | `nostalgie` | 23.37 |

Difficulty is mean words per sentence × (1 + share of words with ten letters or more). Every level is sorted by it;
units 1–4 keep their numbers.

## Tests

| | Before | After |
|---|---|---|
| Backend, `pytest` | 3,166 passed, 2 skipped | 3,497 passed, 2 skipped, 0 failed |
| App, `flutter test` | 7,707 passed, 3 skipped | 8,014 passed, 3 skipped, 0 failed |
| `flutter analyze` | no issues | no issues |
| Both linters, `seed --check`, `app-data --check` | right | right |
| Integration tests | not run | 162 passed, 7 failed on a plain Postgres; the same 7 fail there on `main` |

All 28 new topics were played from their card to Fertig in the real app on an iPhone simulator, light and dark, and
every page was looked at; with the last texts one per level again. The units have no recordings, so they were played
without. A learner who had finished units 1–4 still finds the level check open.

Tried on copies, for the release:
- **The migrations on a database in use:** every row of the learners and every old piece stays as it was; only the
  places of the 28 old topics in the list move.
- **The new server before the migrations:** it answers as today. Only the course's path is the new one, and today's app
  takes it without harm.
- **Merging:** no conflict with `feature/grammar-exercise-polish` or the Settings and notebook branch (as of 29 December).

**Not verified**
- No person has read the new German. All reviewers were AI agents, and so were the strangers who named the drawings.
- The migrations on Supabase itself. There `pg_jsonschema` checks every piece once more while they run; here only the
  linter did, against the same schemas. The 7 tests above need Supabase too, and `test_pieces_move.py` was not run.
- A real phone, and Android.
- A live call about a new topic, because a call costs money.

## Decisions

The reasons are in `DECISIONS.md`. The ones you may want to change:
- The level check belongs to units 1–4. Units 5–8 stand under „Mehr Themen“, after the check's card. Heute suggests
  them last, and they never say „Als Nächstes“.
- A core rule taught in units 5–8 (only „Verben mit Präposition“, in `einladung`) is asked in the check once that unit
  is finished.
- Three units have another partner than your list: `wetter` a taxi driver (`hallo` already has the neighbour), `adresse` a
  pizza order on the phone („Ihre Adresse“ is above A0), `urlaub` a colleague (three units already have a friend).
- `haustiere` asks about pets in the city, though its text is about a dog.
- `reparatur` has a dripping radiator; `adresse` has a mobile phone instead of the house number (too tall for the page).
- In each new debate only one of a side's three arguments can be the conclusion, because the app marks any other as wrong.
- The texts and exercises of the 28 old topics are untouched, byte for byte; only their positions moved.

**German sentences to check first** (the reasons and a few more are in `REVIEW.md`)
- mein_tag: „Oh! Um sechs gehe ich erst ins Bett.“
- restaurant: „Alles gut? Möchten Sie noch einen Kaffee?“
- wohnen_im_alter, a wrong option: „Habt ihr euch etwa immer noch nicht überlegt, wie ihr später wohnen möchtet?“
- erfolg: „So talentiert man auch sein mag, ohne Übung bleibt man Durchschnitt.“
- reparatur: „Guten Tag, hier ist Kranz vom Hausmeisterdienst. Sie haben uns angerufen?“ (changed last, read by no one else)

## Your decision: nobody can open a C2 topic

A learner's level ends at C1, and since 17 December the Themen page shows that level alone. So the four old C2 topics
have not been reachable, and the four new ones aren't either. The simplest way would be to show C2 to C1 learners under
„Mehr Themen“. I left it as it is, because it changes the page and wasn't part of the job.

## How to release

1. Merge `feature/more-topics` into `main` in both repos. Pushing the backend's `main` deploys it; without the
   migrations it serves the same 28 topics as before.
2. Release the app. It holds the drawings and the new level check. An older app shows the new topics without a drawing
   and closes the level check until all eight units are done.
3. When the app is out, push the two migrations: `20261228120000_content_topics_b1_to_c2.sql`, then
   `20261228130000_content_units_a0_to_a2.sql`.

## Once the grammar branch is merged too

The exercise pages on `main` still use the phone's voice, so its machinery is still there; words, "Noch einmal sagen"
and appointments no longer use it. `feature/grammar-exercise-polish` ends the last use. I merged both branches in a
throwaway copy: no conflict, the analyzer is clean, 3,590 tests pass, and no page calls the voice any more. Then delete:
- in `lib/course/unit_sound.dart` `say`, `canSay`, `prepare` and the voice in `AppUnitSound`; in `lib/main.dart`
  `sound.prepare()`
- `flutter_tts` in `pubspec.yaml`, `pubspec.lock` and `ios/Podfile.lock`; `TTS_SERVICE` in `AndroidManifest.xml`
- in the tests `canSay` wherever `git grep -w canSay test` finds it, the voice's tests in `unit_sound_test.dart`, and the
  exception for `ExercisePage` in `unit_without_recordings_test.dart`

## If you record the new units one day

```
uv run python scripts/record_units.py --tutor emma deutschkurs uhrzeit wetter adresse restaurant weg hotel mein_tag \
  kleidung reparatur urlaub einladung --plan
```

`--plan` only shows the lines and the cost; without it they are recorded (196 clips, paid). Then take the units off
`notRecorded` in `test/course/fake_sound.dart` and add to `pubspec.yaml`, under `flutter: assets:`:

```
    - assets/audio/units/emma/deutschkurs/
    - assets/audio/units/emma/uhrzeit/
    - assets/audio/units/emma/wetter/
    - assets/audio/units/emma/adresse/
    - assets/audio/units/emma/restaurant/
    - assets/audio/units/emma/weg/
    - assets/audio/units/emma/hotel/
    - assets/audio/units/emma/mein_tag/
    - assets/audio/units/emma/kleidung/
    - assets/audio/units/emma/reparatur/
    - assets/audio/units/emma/urlaub/
    - assets/audio/units/emma/einladung/
```
