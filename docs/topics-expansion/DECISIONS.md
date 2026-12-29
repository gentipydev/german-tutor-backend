# More topics: decisions

Each with its reason and what was rejected.

1. **Separate worktrees.** Another session works in the app's checkout on
   `feature/grammar-exercise-polish`, with uncommitted changes. Both repos are
   checked out side by side in `~/tools/more_topics_session/worktrees`, each with a
   copy of its `.env`. Rejected: working in the user's folders.
2. **One migration per phase, written again with every level.** The app's fixtures
   come from `content/snapshot`, and the tests want content and snapshot to agree
   at every commit. So each level's commit has the phase's migration as it is by
   then, under one file name; at the end there are exactly two. Rejected: a
   migration per level (six), and fixtures from a snapshot outside the repo (red
   tests at every commit but the last).
3. **The phone's voice: the machinery stays for now.** On `main` the exercise pages
   (`exercise_page.dart`, `said_sentence.dart`, `read_aloud_switch.dart`,
   `rule_scene_view.dart`) still call `UnitSound.say`; the commit that ends it
   (97635ef) is only on `feature/grammar-exercise-polish`. `lib/course/unit_sound.dart`
   is untouched here, so that the two branches merge without a conflict. The report
   says what to delete after both are merged.
4. **"Noch einmal sagen" when no clip can be played.** The desk leaves out what has
   no clip or one the app can't read, so there is no button for an empty round. A
   clip can still fail when the phone's player opens it; then its sentence is left
   out on the page, and if none is left the page goes back to the tutor before
   anything of it shows. Rejected: loading the clips while the card shows. On iOS
   that sets the sound for the whole app while a new call may start.
5. **The A1 pilot is committed with its level.** It goes through every step while
   the debates are being finished, but its files belong to the second migration.
   Rejected: a commit of its own, which would put a unit into the first migration.
6. **"Zunächst einmal" instead of "Zunächst"** starts the second view's statement in
   the new debates of B1 and C1. Before a general statement "Zunächst" alone reads
   as "at first" („Zunächst muss man keinen Parkplatz suchen“). The existing topics
   keep theirs.
7. **`haustiere` keeps its question** (a pet in the city), although its text is about
   a dog; the arguments are about any pet.
8. **Connectors of the new debates.** A list needs a real opener. One side has "Erstens /
   Zweitens / Deshalb" (C1 "Daher"), the other "Zunächst einmal / Außerdem / Darum" (C1 and C2
   "Darüber hinaus", "Überdies" and "Folglich"; B2 "Zum einen / Zum anderen / Daher"); at C2 the
   first is "Vor allem / Zudem / Somit". `kulturfoerderung` has "Vor allem / Zudem / Somit" and
   "Zum einen / Zum anderen / Aus diesen Gründen", because its points don't read as a numbered
   list. The existing topics keep theirs, among them "Erstens … Außerdem" and "In erster
   Linie", which read a little oddly.
9. **The level check moved first.** The app's change (core of four, "Mehr Themen",
   the check before the further units) doesn't depend on the content, so it is a
   commit of its own before the units.
10. **What is extra has no order.** Units 5 to 8 never say "Als Nächstes", and
    their marks are the same as ever. Heute still suggests them one after the other.
    Rejected: "Als Nächstes" on unit 5, which would make them look required.
11. **The check's card says "Bereit?" instead of "Alles fertig?"**, because further
    units may stand open under it.
12. **A core rule taught in a further unit is asked in the check only when that unit
    is finished.** Of the new stations only `preposition.verb` (`einladung`) is a core
    rule. Without this the A2 check would ask for something the four units don't teach.
13. **`reparatur` is about a dripping radiator, not a shower.** With a shower the
    learner's "I can't sleep" and the bucket made no sense.
14. **Two fixed phrases of `restaurant` stand under `phrases` in `path.json`:**
    "Könnten wir …?" / "Ich hätte gern …" (the Konjunktiv is learnt at B1) and "Guten
    Appetit!" (an adjective ending, learnt at A2). They are taught as wholes.
15. **Words changed for their pictures or their use:** in `uhrzeit` the bus instead of
    the minute, in `adresse` the house instead of the e-mail, in `restaurant`
    "bestellen" instead of the window, in `mein_tag` "kochen" instead of the bus, in
    `kleidung` "die Größe" instead of the mirror, in `wetter` sun and warm instead of
    cloud and strong. WLAN, Frühstück, Gemüse and Feierabend have no plural on their card.
16. **Two word drawings show a simple face** ("müde", "sich freuen auf"). The set has
    none otherwise, but a feeling can't be drawn without one: a stranger read the
    version without a face as "to sleep".
17. **`adresse` gives the learner an address to say** ("Gartenstraße fünf"), so that
    nobody is asked for their own in the role play.
18. **No Supabase command in this job.** A guard set up for another session's run also
    covers this shell and refuses every `supabase` command that isn't its own
    throwaway project. That was obeyed. So the integration tests are updated and
    marked as not run, and the migrations were applied, together with all earlier
    ones, on a plain Postgres of the job's own. That server lacks `pg_jsonschema`; a
    stand-in there calls everything valid, so the schemas are checked only by
    `pieces_catalog.py lint` and the seed. Rejected: the user's own local database.
19. **The recording script was edited, never run.** Its table of roles gets the twelve
    new units. The same guard refused a shell command that only named the script, so
    the table is changed in the editor.
20. **A number stays with its unit** through a no-break space, set by the helper that
    writes the files, not by hand.
21. **Words the spelling list lacked** went into `words_more.txt` after each was checked
    (Neuübersetzung, Anmeldepflicht, Zuschuss …). Surnames were not added: "Silva" stays
    a warning, as other surnames of existing topics do.
22. **English says "your", not "one's"**, in expressions and notes: it is what people say,
    and learners read it more easily.
23. **`online_einkaufen` begins with the internet's side,** because its question asks about
    buying online; the reviewer found the other order confusing.
24. **More pieces than one round of the check takes.** The backend checks 500 pieces a
    round, once a minute; the course now has 561. Nothing depends on one round being
    enough (a topic's check reads its pieces itself, and seeded rows bring their report),
    so the number stays, its comment is put right, and the test runs rounds until nothing
    is left, as the backend does. Rejected: raising the number.
25. **The app's tests say how many topics a level has in one place** (`topicsPerLevel` in
    `test/topics/fake_topics.dart`), instead of "four" in every test.
26. **`adresse` has "das Handy" instead of "die Hausnummer".** With four "die" words and
    "null" its words ended 4 px below an ordinary iPhone's page, which
    `word_field_test.dart` doesn't allow. The rule stayed, the word went.
27. **The units nobody has recorded are named in one list** (`notRecorded` in the app's
    `test/course/fake_sound.dart`). The tests ask for a recording of every other unit, as
    before, and for none of these. Recording one means taking it off the list.
28. **The level check's tests draw from the core**, as the app does. `preposition.verb`, a
    core rule, now comes with A2's last unit: the check asks it once that unit is
    finished.
29. **The eight cards are also the last ones in the Grammatik list** of A1 and A2. That
    list follows the path, and on the path they come at the end of their level now.
30. **Whom a new unit suits** (`PersonalOrder.affinities`) is said in the goals and
    interests the app already asks for ("travel", "food_and_cooking" …), two for each
    unit. None was added.
31. **Phases 2 and 3 were rehearsed first,** in a scratch pair of clones with all 56 topics.
    So what the tests don't like about the last level was known before the first one was
    committed.
32. **The integration tests ran on the job's own Postgres** (number 18), from a scratch
    clone whose `conftest.py` pointed there; the repo's still says 54322. What needs
    Supabase itself can't run there: `pg_jsonschema`, `auth.identities`, the list of
    applied migrations. `test_pieces_move.py` was not run and not changed: it resets a
    Supabase database, tells the story of the four migrations of 18 December, and its
    list of later ones was out of date on `main` already.
33. **C2 was looked at as C1.** A learner's level ends at C1, and the Themen page shows only
    that level, so nobody can open a C2 topic in the app. For the look, the job's own
    server told one learner that the C2 topics are C1. The app was not changed: that is
    the owner's decision (REPORT.md).
34. **Three units have another partner than the brief names.** `wetter`: a taxi driver, not a
    neighbour, because `hallo` already is a talk with the neighbour. `adresse`: a pizza order on
    the phone, not a reception desk: „Ihre Adresse“ is above A0, and at a desk learners would give
    their own details; a pizza chef really does ask „Und die Adresse, bitte?“. `urlaub`: a
    colleague, not a friend, because `wochenende`, `familie` and `einladung` already are talks
    between friends.
35. **An explanation deals with every wrong option,** unless the meaning alone makes it plain ("Was
    bedeutet der Satz?"). The last proof-readers asked for it where one was left out. "Only with …"
    is said of an idiom only where no variant exists („mit dem Bad“ and „fünfe gerade sein lassen“
    do).
36. **The debates' arguments were written anew at the end.** The page counts a speech as right only
    if the conclusion stands last. Blind readers could defend another argument in that place in 11
    of the 32 sides, mostly because one reason followed from the other; and in four debates one side
    had much longer arguments. So now the two reasons of a side don't build on each other, the
    conclusion is a piece of advice or a judgement on the whole, and the longer side has at most
    1.20 times the letters of the shorter (in the old debates 1.21).
37. **„Somit“, not „Insofern“, in the new C2 debates.** „Insofern“, as in the old ones, means "in
    that respect"; behind it one can miss that a conclusion is drawn.
38. **A line must fit both voices.** Nico and Emma both play the partner, so nobody says what they are
    in a word that only fits a man: in `reparatur` it is „hier ist Kranz vom Hausmeisterdienst“, not
    „hier ist Kranz, der Hausmeister“. The name above the line stays „Hausmeister“, the word to learn.
