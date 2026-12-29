# Decisions made while working alone

Each: what was decided, why, and how to undo it. Newest last. The ones to look
at first are marked **CHECK**.

## Set-up

**D1. Integration tests run against a throwaway database.**
A second local Supabase database with its own project id (`grammar-loop-test`)
on the same port, made from this repo's migrations. The local database that was
already on this machine is not started, reset or changed.
Undo: `supabase stop --project-id grammar-loop-test --no-backup`.

**D2. How the backend tells the new app from older ones.**
Older app versions must receive exactly what they receive today. The app already
says what it can draw with every request (`X-Pieces`). The new app adds one
entry, `grammar_path@1`. Everything new (the path, the new meaning of
"mastered", how far a rule is) goes only to an app that sends it; a backend that
doesn't know the entry passes over it.
Undo: remove the entry in the app (`Pieces.reads`): it is then served as an
older app.

**D3. New rules apply to A0, A1 and A2 only.**
Behaviour for B1 to C2 must not change, so the stricter "mastered", the longer
list the analyzer checks and the grammar turn in Heute are tied to the learner's
level. A learner at B1 or above keeps the rules of before.
Undo: `GRAMMAR_LEVELS` in `app/brain/mastery.py`.

## Phase 1

**D4. CHECK. What "mastered" takes at A0 to A2.**
Since the last slip: six correct uses on three different days, at least a week
from the first to the last. Before: three conversations, one use each, possibly
in one evening. The numbers are my judgement; they can be reached in about a
week of ordinary use.
Undo or tune: `OVER_DAYS` in `app/brain/mastery.py`.

**D5. A mastered pattern is looked at again after 28 days, then after twice as
long each time it holds, at most 180 days.** Until it is due nothing asks for
it. When it is due the analyzer checks for a correct use again; it stays
"mastered" meanwhile, because losing the mark for not having talked about
something would feel unfair. A slip makes it active at once, as before.
Undo: `again` in `OVER_DAYS`.

**D6. Patterns that were already mastered keep their mark.** They were mastered
by the old count; the migration doesn't take that away. They are due for a look
four weeks after their last change.

**D7. Two counts side by side (changed after the review of the branch).** The
old columns (`status`, `clean_sessions`, `correct_uses`) are written exactly as
before, and only from what the analyzer was always asked. Older apps, learners
above A2 and the tutor's own list go by them. The new evidence has columns of its
own. At first both shared `status`, and an older app would have seen patterns
mastered faster, because many more are checked now. A test runs a copy of today's
counting beside the new code on random conversations: the old columns stay equal.
It also makes a release safe: today's server and the new one can write to one
database, and going back loses nothing. A slip that today's server counts ends the
new evidence, too (`clean_after`).

**D8. The day a conversation counts for is the day it was held,** not the day
the review ran (the server may sleep in between).

**D9. Correct uses of the additional patterns are kept in the exchange's own
row, not one row each.** Checking every pattern gives several correct uses per
exchange. As rows of their own they would make `session_findings` the fastest
growing table (about 270 bytes each with its indexes, against about 25 as a
name in a row that is there anyway).

**D10. The analyzer runs exactly as often as before, with the same model.** Its
input grows by the names of the learner's other patterns: at most about 130
tokens, 0.0013 cents per exchange.

**D11. CHECK. A backend test could reach the hosted database. Closed.**
`test_the_server_sweeps_at_startup_and_drains_on_stop` starts the whole server,
and since 2026-12-18 that also started the pieces' check with the settings of
the developer's real `.env`. On this machine it began to open a connection to
the hosted database and was cancelled a few milliseconds later, each time the
tests ran, also in my first runs here. What it would have done is what the
deployed backend does every minute (read a stamp; check pieces that are new).
Now every service a test builds points nowhere (`tests/conftest.py`), and a test
holds that.
Undo: nothing to undo.

**D12. Heute: grammar has one turn on every day of practice.** (Only a finished
round ends it. The card keeps when that was, since the review writes marks into
the same card.)
It comes once two minutes of something else were done that day, or first of all
when a day of practice went by without it; a finished round ends it for the day.
Cards that are due still come first. Which rule: one that came up in a
conversation in the last two weeks, else the next one to learn. The count comes
from what the phone keeps anyway (days of practice, rounds).
Undo: `RulesToday.grammarsTurn` in the app's `lib/course/today.dart`.

**D13. GitHub Actions: free standard Linux runners, actions pinned by commit,
dependencies cached, no secret.** Backend: tests, catalog lint, and the database
tests on a local Supabase made in the job. The content repo is private, where
minutes are limited, and wasn't asked for: no workflow there.

**D14. The app's tests on Linux compare pictures and sound curves nearly.**
They are made on a Mac. I ran the whole suite in a Linux container: 5,626 tests
passed but for the pictures (letters get other edges) and the sound curves (last
digits). There, pictures are now compared by the mean colour of 24-pixel tiles
(worst of 386: 29 of 255; limit 40) and numbers to a millionth. On the Mac both
stay exact. A test holds that a moved word or another colour is still caught.
Not tested: the workflow files themselves on GitHub (nothing is pushed); they
pass `actionlint`, and their steps were run one by one.
Undo: `test/elsewhere.dart`.

## Phase 2

**D15. Which rule a unit exercise tests** was decided by what makes its wrong
answers wrong. 57 of 60 have one; `wohnung.gap.3`, `telefon.gap.2` and
`bahnhof.build.2` ask for a word or a phrase and are tagged `vocabulary`.
Listening exercises and matches have none. Worth a look: "Ich gehe am Sonntag
ins Kino" counts for "Die passende Präposition" (A1, a fixed phrase), not for
"Wohin oder wo?" (A2).

**D16. Naming the rule doesn't change what is served.** `pattern_key` is a
column beside the piece's data: no new `rev`, no download. The new app learns
which exercise belongs to which rule from a small set of its own.

**D17. Practice per rule is one card of the course's state, `rule:<pattern>`.**
Right, wrong, on how many days, the last ten answers: about 80 bytes, in the
table the review's cards are in, sent with them in one request. No table and no
migration of its own, and never a row for an answer. Like every card, the latest
edit wins: a learner who practises the same rule offline on two phones keeps the
later one's count.
Undo: the app stops writing the cards; `delete from learner_course_cards where
key like 'rule:%'`.

**D18. CHECK. Enough practice: 8 right answers on 3 different days, and at most
one wrong among the last five.** With speaking (D4) that is what "Geschafft"
takes at A0 to A2. A mastered rule that then goes wrong in practice is "Wird
besser" again until it holds.
Tune: `app/grammar/practice.py`.

**D19. Which answers count for a rule:** its card's exercises, a unit's gaps,
builds and articles, and in the review a unit's exercise and the learner's own
sentences. Not the review's der/die/das for single words: those are about the
word, and come so often that "der, die oder das?" would be mastered by itself.

**D20. Heute suggests a rule that goes badly in practice for every rule, not only
at A0 and for the ones the tutor doesn't listen for.** After what came up in a
conversation, before a new rule. "Badly": the last answer was wrong, or two of
the last five.

## Phase 3

**D21. CHECK. The path itself (`content/path.json`).** 36 rules in order: nine
are a unit's Grammatik, the others are steps after a unit. Print it with
`uv run python scripts/grammar_path.py show`. My choices, to look at: "sein und
haben" first; der/die/das after "Im Café"; the plural after "Zahlen"; the modal
verbs, the second verb at the end, the dative and the imperative after "Im
Supermarkt"; separable verbs after "Dein Wochenende"; the past after "Meine
Familie".

**D22. CHECK. Level mismatches.** Three A2 units had an A1 rule as their
Grammatik. On the path those rules are learnt in A1, and the units get an A2 rule
their own dialogue uses: "Beim Arzt" mich oder mir? ("mir tut der Kopf weh"),
"Am Bahnhof" the verb at the end ("ob der Zug pünktlich ist"), "Ein Termin am
Telefon" verbs with the dative ("passt mir gut"). The units' content isn't
edited: apps from before keep showing the card they show today, only the new app
follows the path. No pattern's own level (`min_level`) changed, so the tutor's
prompt and the analyzer are untouched.
Undo: change `unit` in `content/path.json`.

**D23. The checks are a tool of their own, not rules of the piece catalog.** A
new rule in `catalog/` changes the catalog's hash, which today's app receives at
every start, and needs a migration. `scripts/grammar_path.py lint` runs in the
tests and in GitHub Actions instead.

**D24. Phrases above a unit's level.** The check found five: "Einen Kaffee,
bitte.", "Was möchten Sie?" (A0), "Ich hätte gern …", "Einen schönen Tag noch!",
"Schönes Foto!" (A1). All are learnt or heard as a whole, so they are listed with
why in `content/path.json` rather than rewritten; the lines are recorded.

## Phase 4

**D25. A rule's next time in the review is kept in its one card.** The schedule
(the same FSRS as every review card's) stands beside the practice in
`rule:<pattern>`: about 220 bytes for a rule, written over each time, never more
rows. A rule comes into the review with the first finished round of its card, not
from answers in a unit alone: nobody has explained it to the learner by then.
Rules practised before this join two a day.
Undo: `CourseDesk._rules` in the app returns nothing.

**D26. What brings a rule back sooner:** a mistake in a conversation makes it due
at once; a wrong answer in a unit, or in a round left half way, by tomorrow.

**D27. CHECK. Four ways to ask a rule, one step a day.** Picked, built, written,
said aloud. A step up when a review or a round went well (at most one of six
missed), one back when it wasn't known. After one week of regular practice a rule
is said aloud; from then on the review has it written every second time, because
only what is written can be wrong without the learner noticing.
Tune: `RulePractice.recalled` and `RuleAsk._rounds` in the app.

**D28. "Enough practice" (D18) now also takes having written the rule.** Else
"Geschafft" could be reached by picking alone. In `app/grammar/practice.py`,
`WRITTEN`.

**D29. Nothing new is written for the harder ways.** The phone makes them out of
the 967 exercises: a gap becomes something to write or a sentence to build with
the wrong form among the tiles. Only where one order of the words is possible: I
read every sentence made so and closed the cases where two were ("Gib mir das
Buch", "Gib das Buch mir"). New exercises get it by themselves.

**D30. How strict writing is (changed after the review of the branch).** Capital
letters and full stops don't count; "ae" stands for "ä", but "a" doesn't (Bucher,
Bücher is what the rule is about). Wrong is only what is certain: one of the
exercise's own wrong answers, or a form or an order a reason can be given for.
Everything else gets a second try, with a hint that doesn't say it was wrong:
"Ich fahre im Sommer nach Paris." is as right as "Im Sommer fahre ich nach
Paris.", and "Wieso" as "Warum". If the second try isn't known either, the page
shows the sentence that was meant and leaves theirs without a mark. That counts
as "nearly"; right after another order counts as known.

**D31. Saying aloud: the learner judges themselves,** as on the recall cards. No
speech recognition, no recording, the microphone isn't touched.

**D32. CHECK. The reasons for wrong answers are made by plain code** (tables of
articles, pronouns, verb endings, prepositions, 250 noun genders), not written
one by one. I read all 1,398 of the delivery. Where the code isn't certain it
says nothing and only the rule shows, as before. 75 have none: words, prefixes,
and "auf Italien".
Worth a look: the wording "„Haus“ ist ein das-Wort." for a noun's gender.

**D33. In the units, too, the reasons show at A0 to A2 only** (changed after the
review of the branch): for learners who get the course. A learner at B1 who goes
back to a topic, or one without a level, sees what they always saw.

**D34. The learner's own sentences** are asked in up to four ways in turn: which
one is right, built, written, said. It stays the same card with the same schedule.
Above A2 it is the two-way choice it was.

## Phase 5

**D35. New German content is outside everything that serves it.** Cards and
exercises are in `content/drafts/`, which no route, seed or delivery reads, and
the six new patterns carry `draft=True`, which keeps them out of `CATALOG`: no
prompt, notebook or card knows of them. `tests/test_drafts.py` looks for the
drafts' sentences in everything that is served or seeded and finds none.
`scripts/drafts.py approve KEY` moves one to the live files; it changes files
only.

**D36. CHECK. The drafts themselves.** Six new cards (ich, er, wir; ich hätte
gern; es gibt; Uhrzeit und Datum; wo steht nicht; deshalb und trotzdem) and
fuller versions of two (wer, was, wo; mich oder mir), 117 exercises. Written by
me, not from a source: licence `own-work`. Read twice: once by me, once by a
second reader who only got the text. What is unsure is listed in FINAL_REPORT.md.

**D37. "nicht" and "gern" are never tiles.** Both have more than one place in a
sentence ("nicht heute", "heute nicht"), so the phone makes no sentence to build
out of a gap that asks for them. The drafted card asks for the place of nicht
only where one is right.

**D38. CHECK. The core rules of a level** are marked in `content/path.json`
(`core`): 5 at A0, 14 at A1, 10 at A2. Not core: the two about words, articles
missing or too many, the imperative, "und, aber, oder, denn", which past tense,
and "dieser, jeder". My choice, one word each to change.

**D39. CHECK. The Stufen-Check** asks every core rule once and eight exercises of
words and listening (three at least of each): 13 exercises at A0, 22 at A1, 18 at
A2, three to five minutes, instead of twelve. To pass, 70 % is right as before,
and at least half in each area, so good grammar can't make up for understanding
nothing. What was missed counts for its rule and is named at the end. Learners
who passed keep it. Without the path on the phone it is the check it was.
Undo: `CourseDesk._coreRules` in the app returns nothing.

**D40. The second reading of the drafts.** The second reader found four things
wrong and all four are changed: "Was kommt auf Position 2?" had two right answers
(a sentence with deshalb has two verbs there), "Der Kaffee ist gut. ___ ist heiß."
could also be the weather, "Wie viel Kinder" is everyday German beside "Wie viele
Kinder", and "Freunden sagt man du, sonst Sie" left out family and children. I
took its 22 weaker remarks as well. While reading the changed ones once more I
found one of my own: "Ich hätte gern einen Tisch" can also begin with "Gern", so
another sentence is built there ("Könnten wir bitte zahlen?", read by me alone).

**D41. Quotation marks.** The drafted rules put a German word that is talked about
in quotation marks („nicht“ steht am Ende); the live cards mostly don't (kein
verneint ein Nomen). Without them "Es gibt sagt, was da ist" reads like a
mistake. The live cards are as they were.

## After the reviews of the branches

**D42. Two independent readers went through both branches** (the code only, not my
reasons) and found 22 things, each shown by a small test. All are fixed; the list
is in PROGRESS.md. The largest: a right sentence in another order was judged wrong
when written (app), and older apps would have seen patterns mastered faster (D7).

**D43. A conversation counts by when it was held.** If a review comes late, a clean
conversation from before a slip says nothing, and a slip from before later clean
ones leaves them.

## More topics (2026-12-28)

28 new topics, eight per level in all. The reasons in full are in
`docs/topics-expansion/DECISIONS.md`.

**D44. CHECK. A level's check belongs to its first four units.** Units 5 to 8 are
extra: the check opens after the four, comes before the rest in Heute and on the
Themen page, and asks from a further unit once that one is finished. Waiting for
every unit would have closed it again for everyone who had finished four.
Undo: `LevelCheck.coreUnits` in the app.

**D45. Eight grammar cards belong to a unit now** (`content/path.json`). They were
steps between units and are the Grammatik of units 5 to 8 of A1 and A2, at the end
of their level. One of them is a core rule (`preposition.verb`): the A2 check asks
it once `einladung` is finished, not always as D38 had it.

**D46. The new units have no recordings.** Their listening steps are written, and an
app without the clips leaves them out. The phone's own voice no longer steps in for
a missing clip; only the exercise pages still use it, until
`feature/grammar-exercise-polish` is merged.

**D47. The 28 topics of before are unchanged,** byte for byte, in `content/` and in what
every route answers; only their positions moved. That was compared before the frozen
answers were written again with `FREEZE=1`.
