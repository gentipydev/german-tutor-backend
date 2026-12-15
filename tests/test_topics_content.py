"""The topics' content, held to the rules the app and a careful teacher
expect, and the migration that seeds it."""

import re
from pathlib import Path

import pytest

from app.topics.content import topics
from app.topics.schemas import (
    SLOT,
    ArticleStep,
    BuildStep,
    DialogueStep,
    GapStep,
    MatchStep,
    TopicContent,
    WordsStep,
)
from app.topics.seed import BEGIN, END, seed_sql

MIGRATION = Path(__file__).parents[1] / "supabase/migrations/20261215120000_topics.sql"
TOPICS = topics()


def steps_of(topic: TopicContent, kind):
    return [s for s in topic.steps if isinstance(s, kind)]


def german_texts(topic: TopicContent) -> list[str]:
    out = [topic.title_de, topic.blurb_de]
    for s in topic.steps:
        match s:
            case WordsStep():
                out += [w.de for w in s.words]
            case DialogueStep():
                for line in s.lines:
                    out += [line.de] if line.de else [c.de for c in line.choices or []]
            case GapStep() | BuildStep():
                out.append(s.sentence)
            case MatchStep():
                out += [p.de for p in s.pairs]
    return out


def test_four_topics_at_a1_and_a2():
    assert [(t.id, t.level.value, t.drawing) for t in TOPICS] == [
        ("baecker", "A1", "bakery"), ("arzt", "A2", "doctor"),
        ("wochenende", "A1", "weekend"), ("bahnhof", "A2", "station")]
    assert [t.title_de for t in TOPICS] == [
        "Beim Bäcker", "Beim Arzt", "Dein Wochenende", "Am Bahnhof"]
    assert all(3 <= t.minutes <= 5 for t in TOPICS)


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_a_topic_is_words_dialogue_and_a_mix_of_exercises(topic):
    assert 8 <= len(topic.steps) <= 10
    kinds = [s.kind for s in topic.steps]
    assert kinds[:2] == ["words", "dialogue"]
    assert sorted(kinds[2:]) == sorted(["gap", "gap", "article", "article", "build",
                                         "build", "match"])
    # Never the same kind twice in a row.
    assert all(a != b for a, b in zip(kinds, kinds[1:], strict=False))
    assert topic.questions == 14


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_its_words(topic):
    (words,) = steps_of(topic, WordsStep)
    assert 6 <= len(words.words) <= 8
    nouns = [w for w in words.words if w.pos == "noun"]
    assert len(nouns) >= 5
    for w in words.words:
        if w.pos == "noun":
            assert w.de[0].isupper() and w.article in ("der", "die", "das"), w
        elif w.pos == "verb":
            assert w.de.islower() and w.en.startswith("to "), w
    assert len({w.de for w in words.words}) == len(words.words)


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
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
            assert pair.en == word.en


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_its_dialogue(topic):
    (dialogue,) = steps_of(topic, DialogueStep)
    assert 3 <= dialogue.choice_points <= 4
    assert dialogue.lines[0].who == "partner"
    # A reply is picked only after the partner has spoken.
    for before, line in zip(dialogue.lines, dialogue.lines[1:], strict=False):
        if line.choices:
            assert before.who == "partner"
    for line in dialogue.lines:
        texts = [line.de] if line.de else [c.de for c in line.choices or []]
        for text in texts:
            assert text[0].isupper() and text[-1] in ".?!", text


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
    for step in steps_of(topic, GapStep):
        assert step.options[0] not in step.options[1:]


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t.id)
def test_numbers_stay_with_their_units(topic):
    for text in german_texts(topic):
        assert not re.search(r"\d (Euro|Uhr|Minuten)\b|Gleis \d", text), text
        assert "  " not in text and '"' not in text and text == text.strip(), text


def test_the_migration_seeds_exactly_content_json():
    text = MIGRATION.read_text(encoding="utf-8")
    assert seed_sql(TOPICS) in text
    assert text.count(BEGIN) == 1 and text.count(END) == 1


def test_the_migration_keeps_the_tables_to_the_backend():
    text = MIGRATION.read_text(encoding="utf-8")
    for table in ("topics", "topic_steps", "learner_topic_progress"):
        assert f"alter table public.{table} enable row level security;" in text
    assert re.search(r"revoke all on table public\.topics, public\.topic_steps, "
                     r"public\.learner_topic_progress\s+from anon, authenticated;", text)
    assert "grant " not in text.lower()
    assert "create policy" not in text.lower()


def test_the_seed_quotes_what_needs_quoting():
    topic = TOPICS[1].model_copy(update={"title_en": "At the doctor's"})
    sql = seed_sql([topic])
    assert "'At the doctor''s'" in sql
    assert "I''ve had a cough" in sql
