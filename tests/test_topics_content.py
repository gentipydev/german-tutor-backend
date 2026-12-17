"""The topics' content, held to the rules the app and a careful teacher
expect, and the migration that seeds it. How long and how hard each level's
topics are: tests/test_topics_levels.py."""

import re
from itertools import pairwise
from pathlib import Path

import pytest

from app.topics.content import topics
from app.topics.schemas import (
    CLASSIC_KINDS,
    SLOT,
    ArgueStep,
    ArticleStep,
    BuildStep,
    ChoiceStep,
    DialogueStep,
    ExpressionsStep,
    GapStep,
    MatchStep,
    ReadingStep,
    TopicContent,
    WordsStep,
)
from app.topics.seed import BEGIN, END, seed_sql, upsert_sql

MIGRATIONS = Path(__file__).parents[1] / "supabase/migrations"
FIRST = MIGRATIONS / "20261215120000_topics.sql"
ROUND_TWO = MIGRATIONS / "20261216150000_topics_round_two.sql"
COURSE_CONTENT = MIGRATIONS / "20261217110000_course_content.sql"
TOPICS = topics()
TRAININGS = [t for t in TOPICS if t.format == "training"]
PREPARED = [t for t in TOPICS if t.format == "prepare"]
UNITS = r"(Euro|Uhr|Minuten|Prozent|Stunden|Tage|Jahre|Kilometer|Cent)"


def steps_of(topic: TopicContent, kind):
    return [s for s in topic.steps if isinstance(s, kind)]


def german_texts(topic: TopicContent) -> list[str]:
    """Every German text the learner reads."""
    out = [topic.title_de, topic.blurb_de]
    for s in topic.steps:
        match s:
            case WordsStep():
                out += [w.de for w in s.words]
                out += [w.example.de for w in s.words if w.example]
            case DialogueStep():
                for line in s.lines:
                    out += [line.de] if line.de else [c.de for c in line.choices or []]
            case GapStep() | BuildStep():
                out += [s.sentence] + ([s.note] if s.note else [])
            case MatchStep():
                out += [p.de for p in s.pairs]
            case ReadingStep():
                out += [s.title, *s.text.split("\n\n")]
                for q in s.questions:
                    out += [q.question, *q.options]
            case ExpressionsStep():
                out += [e.de for e in s.items] + [e.example for e in s.items]
            case ChoiceStep():
                out += [s.prompt, *s.options] + [x for x in (s.sentence, s.note) if x]
            case ArgueStep():
                out += [s.question, *(p.de for p in s.points), *(p.after for p in s.points)]
                out += [side.view for side in s.sides]
    return out


def test_ids_are_unique_and_the_first_four_are_kept():
    ids = [t.id for t in TOPICS]
    assert len(set(ids)) == len(ids) == 28
    # Learners' results stay with the 2026-12-15 topics.
    by_id = {t.id: t for t in TOPICS}
    assert [(i, by_id[i].level.value, by_id[i].drawing) for i in
            ("baecker", "wochenende", "arzt", "bahnhof")] == [
        ("baecker", "A1", "bakery"), ("wochenende", "A1", "weekend"),
        ("arzt", "A2", "doctor"), ("bahnhof", "A2", "station")]


# ---- Trainings (A0–A2) ---------------------------------------------------------------------

@pytest.mark.parametrize("topic", TRAININGS, ids=lambda t: t.id)
def test_a_training_is_words_dialogue_and_a_mix_of_exercises(topic):
    # As a unit of the course (2026-12-17) it also has its dialogue to listen
    # to, listening exercises and its grammar card (tests/test_course.py); in
    # the kinds every app knows it is what it was.
    kinds = [s.kind for s in topic.steps if s.kind in CLASSIC_KINDS]
    assert kinds[:2] == ["words", "dialogue"]
    # Never the same kind twice in a row (with the course's steps, and
    # without them).
    assert all(a != b for a, b in pairwise(kinds))
    assert all(a != b for a, b in pairwise(s.kind for s in topic.steps))
    exercises = set(kinds[2:])
    assert exercises == ({"article", "match", "gap"} if topic.level.value == "A0"
                         else {"gap", "article", "build", "match"})


@pytest.mark.parametrize("topic", TRAININGS, ids=lambda t: t.id)
def test_its_words(topic):
    (words,) = steps_of(topic, WordsStep)
    (dialogue,) = steps_of(topic, DialogueStep)
    nouns = [w for w in words.words if w.pos == "noun"]
    assert len(nouns) >= 3
    for w in words.words:
        # A drawing for every word (WordDrawings in the app).
        assert w.drawing, w
        if w.pos == "noun":
            assert w.de[0].isupper() and w.article in ("der", "die", "das"), w
        else:
            # A verb or phrase shows the line of the dialogue that uses it.
            assert w.example is not None and dialogue.says(w.example.de), w
            assert w.example.en, w
        if w.pos == "verb":
            assert w.de.islower() and w.en.startswith("to "), w


@pytest.mark.parametrize("topic", TRAININGS, ids=lambda t: t.id)
def test_exercises_use_the_topics_own_words(topic):
    words = {w.de: w for w in topic.words}
    for step in steps_of(topic, ArticleStep):
        assert words[step.noun].article == step.article, step
    for step in steps_of(topic, MatchStep):
        for pair in step.pairs:
            bare = pair.de.split(" ", 1)[-1] if pair.de.split(" ", 1)[0] in (
                "der", "die", "das") else pair.de
            word = words[bare]
            assert pair.de == (f"{word.article} {word.de}" if word.article else word.de)
            assert pair.en.split(",")[0] == word.en.split(",")[0]
            if step.pictures:
                assert pair.drawing == word.drawing, pair
        # A0's match: the meanings are the drawings.
        assert step.pictures == (topic.level.value == "A0")


@pytest.mark.parametrize("topic", TRAININGS, ids=lambda t: t.id)
def test_its_dialogue(topic):
    (dialogue,) = steps_of(topic, DialogueStep)
    assert dialogue.lines[0].who == "partner"
    # A reply is picked only after the partner has spoken.
    for before, line in pairwise(dialogue.lines):
        if line.choices:
            assert before.who == "partner"
    for line in dialogue.lines:
        texts = [line.de] if line.de else [c.de for c in line.choices or []]
        for text in texts:
            assert text[0].isupper() and text[-1] in ".?!", text


# ---- Preparations for a conversation (B1–C2) ------------------------------------------------

@pytest.mark.parametrize("topic", PREPARED, ids=lambda t: t.id)
def test_a_preparation_reads_learns_practises_and_argues(topic):
    kinds = [s.kind for s in topic.steps]
    assert kinds[0] == "reading" and kinds[1] == "expressions" and kinds[-1] == "argue"
    assert set(kinds[2:-1]) <= {"gap", "build", "choice"}
    # Every exercise says what it practises and why.
    for s in topic.steps[2:-1]:
        assert s.skill is not None and s.note, s


@pytest.mark.parametrize("topic", PREPARED, ids=lambda t: t.id)
def test_its_text_and_expressions(topic):
    (reading,) = steps_of(topic, ReadingStep)
    assert 2 <= len(reading.text.split("\n\n")) <= 5
    for q in reading.questions:
        assert q.question.endswith("?"), q
    (expressions,) = steps_of(topic, ExpressionsStep)
    for e in expressions.items:
        # Its example uses it (a stem of one of its words, inflected or not).
        stems = [w.lower()[:5] for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", e.de)]
        assert any(st in e.example.lower() for st in stems), e
        assert len(e.de) <= 45 and e.example[-1] in ".?!", e


@pytest.mark.parametrize("topic", PREPARED, ids=lambda t: t.id)
def test_its_arguments_are_fair(topic):
    (argue,) = steps_of(topic, ArgueStep)
    for side in argue.sides:
        # Connectors that start a sentence with the verb next (no "dass").
        assert not any("dass" in c for c in side.connectors), side
    points = {p.id: p for p in argue.points}
    first, second = argue.sides
    # As long on both sides.
    lengths = [sum(len(points[i].de) for i in side.points) for side in argue.sides]
    assert max(lengths) <= 1.6 * min(lengths), (topic.id, lengths)
    assert first.view != second.view


# ---- Every topic ----------------------------------------------------------------------------

@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_sentences_with_slots(topic):
    for step in steps_of(topic, GapStep) + steps_of(topic, BuildStep):
        s = step.sentence
        assert s[-1] in ".?!", s
        assert s.startswith(SLOT) or s[0].isupper(), s
        # Slots are whole words (punctuation may follow).
        assert not re.search(r"\w___|___\w", s), s
    for step in steps_of(topic, BuildStep):
        # The first word of the sentence is the only one written with a
        # capital where a sentence starts, so a tile's place is never open
        # to doubt: a tile that starts the sentence is capitalised.
        starts = step.sentence.startswith(SLOT)
        assert step.tiles[0][0].isupper() == starts or step.tiles[0] == "Sie", step
        assert all(len(t) <= 18 for t in step.tiles), step
    for step in steps_of(topic, GapStep):
        assert step.options[0] not in step.options[1:]
        # On one line of a small card.
        assert all(len(o) <= 22 for o in step.options), step


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_numbers_stay_with_their_units(topic):
    for text in german_texts(topic):
        assert not re.search(rf"\d {UNITS}\b|Gleis \d", text), text
        assert "  " not in text and '"' not in text and text == text.strip(), text


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_its_letters_are_the_apps_fonts(topic):
    # The reading font has no subscript digits (CO2, not CO₂).
    for text in german_texts(topic):
        assert not re.search("[₀-₉]", text), text


# ---- The migrations ---------------------------------------------------------------------------

def test_the_newest_content_migration_seeds_exactly_content_json():
    # The course's content (2026-12-17), with each unit's `course`.
    text = COURSE_CONTENT.read_text(encoding="utf-8")
    assert upsert_sql(TOPICS, course=True) in text
    assert text.count(BEGIN) == 1 and text.count(END) == 1


def test_round_two_stays_as_it_was_pushed():
    # 2026-12-16's migration is history: 28 topics, none of the course's
    # step kinds or columns.
    text = ROUND_TWO.read_text(encoding="utf-8")
    assert text.count(BEGIN) == 1 and text.count(END) == 1
    assert "('hallo', 0, 'A0'" in text
    for word in ("'listen'", "'hear_pick'", "'grammar'", "minutes, course)"):
        assert word not in text, word


def test_the_first_seed_stays_as_it_was_pushed():
    # 2026-12-15's migration is history: it seeded the first four topics.
    text = FIRST.read_text(encoding="utf-8")
    assert text.count(BEGIN) == 1 and "'baecker', 0, 'A1'" in text


@pytest.mark.parametrize("migration", [ROUND_TWO, COURSE_CONTENT], ids=lambda p: p.name)
def test_a_content_migration_only_adds_and_keeps_the_tables_to_the_backend(migration):
    text = migration.read_text(encoding="utf-8").lower()
    for word in ("drop table", "delete from public.topics", "truncate", "grant ",
                 "create policy", "delete from public.learner_topic_progress"):
        assert word not in text, word


def test_the_seed_quotes_what_needs_quoting():
    topic = TOPICS[0].model_copy(update={"title_en": "At the doctor's"})
    sql = seed_sql([topic])
    assert "'At the doctor''s'" in sql
