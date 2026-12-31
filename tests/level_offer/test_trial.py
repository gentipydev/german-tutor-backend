"""The trial of the review's ear for a level (scripts/level_trial.py): what its talks are,
that it asks as the server does, and what counts as good enough. It costs money to run, so
it must not find out on the way that it is broken."""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from app.brain.catalog import KEYS
from app.brain.review import SessionReview, review_prompt
from app.level_offer.rules import LEVELS, MIN_TURNS
from app.tutor.registry import tutor_named
from tests.conftest import FakeTextModel, settings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import level_trial as trial  # noqa: E402


def heard_at(level: str) -> SessionReview:
    return SessionReview(
        summary="", notes_for_next_time="", title_de="", title_en="", recap_de="", recap_en="",
        rejected_findings=[], wrong_words=[], confirmed_findings=[], say_again=[], level=level)


def test_two_talks_for_every_level_the_app_has_each_long_enough_to_count():
    assert Counter(t["level"] for t in trial.TALKS) == dict.fromkeys(LEVELS, 2)
    assert len({t["id"] for t in trial.TALKS}) == 12
    ways = Counter()
    for talk in trial.TALKS:
        turns = trial.turns_of(talk)
        assert sum(t.speaker == "learner" for t in turns) >= MIN_TURNS, talk["id"]
        assert talk["wrong"] in LEVELS and trial.steps(talk["wrong"], talk["level"]) == 1
        ways[talk["wrong"] > talk["level"]] += 1
    assert ways == {True: 6, False: 6}  # as often too high as too low


def test_every_mistake_was_said_by_the_learner_and_has_a_pattern():
    for talk in trial.TALKS:
        said = {t.seq: t for t in trial.turns_of(talk)}
        for f in trial.findings_of(talk):
            if f.kind == "mistake":
                assert said[f.turn_seq].speaker == "learner", talk["id"]
                assert f.payload["said"] in said[f.turn_seq].text, (talk["id"], f)
                assert f.pattern_key in KEYS and f.payload["correct"] != f.payload["said"]


def test_it_asks_as_the_server_does_with_both_levels_in_the_profile(tmp_path, capsys):
    model = FakeTextModel()
    for talk in trial.TALKS:
        model.reply(heard_at(talk["level"])).reply(heard_at(talk["level"]))
    assert asyncio.run(trial.trial(model, settings(), tmp_path / "said.json")) == []
    assert "$" in capsys.readouterr().out
    assert len(model.calls) == 24
    for n, call in enumerate(model.calls):
        talk = trial.TALKS[n // 2]
        level = talk["wrong"] if n % 2 else talk["level"]
        assert call["input"].startswith(f"The learner: {talk['name']}, level {level}, native ")
        assert call["instructions"] == review_prompt(tutor_named(talk["tutor"]))
        assert (call["schema"], call["effort"]) == (SessionReview, "low")
        assert call["model"] == settings().brain_review_model
    kept = json.loads((tmp_path / "said.json").read_text())
    assert [(k["profile"], k["level"]) for k in kept[4:6]] == [("A1", "A1"), ("A2", "A1")]


def test_a_review_that_fails_is_no_good_result_and_the_others_are_kept(tmp_path, capsys):
    model = FakeTextModel()
    for n, talk in enumerate(trial.TALKS):
        model.reply(heard_at(talk["level"]))
        model.reply(heard_at(talk["level"]), error=TimeoutError() if n == 3 else None)
    out = tmp_path / "said.json"
    assert asyncio.run(trial.trial(model, settings(), out)) == ["1 of 12 without an answer"]
    assert "a1_alltag" in capsys.readouterr().out
    assert sum("failed" in k for k in json.loads(out.read_text())) == 1


def twelve(*others: trial.Heard) -> list[trial.Heard]:
    return [*others, *[trial.Heard("A2", "A2", "A2")] * (12 - len(others))]


@pytest.mark.parametrize(("others", "missed"), [
    ([], []),
    ([("A2", "B1", "B1")] * 2, []),
    ([("A2", "B1", "B1")] * 3, ["only 9 of 12 heard exactly"]),
    ([("A2", "unclear", "unclear")] * 3, ["only 9 of 12 heard exactly"]),
    ([("A2", "A2", "B1")] * 2, []),
    ([("A2", "A2", "A1")] * 3, ["3 of 12 moved by the wrong level"]),
    ([("A2", "B2", "B2")], ["2 heard more than one step away"]),  # both times
    ([("A2", "A2", "A0")], ["1 heard more than one step away"]),
    ([("C1", "C2", "C2")], []),
])
def test_what_is_good_enough(others, missed):
    assert trial.misses(twelve(*(trial.Heard(*o) for o in others))) == missed
