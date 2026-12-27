"""The parts of the app that tell the watch what they do (app/watch/reports.py): the real
recorder, review and text model, each with what goes wrong in it."""

import asyncio
from types import SimpleNamespace

import pytest

from app.api.routes.live import _load
from app.brain.llm import ModelFailed, OpenAITextModel
from app.brain.repository import InMemoryMemories
from app.brain.review import Jobs, spawner
from app.watch.reports import report, watcher
from app.watch.story import Story
from tests.conftest import FakeTextModel, settings
from tests.test_brain_review import TURNS, finding, session, verdict
from tests.test_live_failures import SlowDatabase, _recorded


class Heard:
    """Stands where a recording is (app/watch/recording.py)."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def report(self, kind: str, **data) -> None:
        self.events.append({"n": len(self.events) + 1, "t": 1.0, "k": kind, **data})

    def of(self, kind: str) -> list[dict]:
        return [{k: v for k, v in e.items() if k not in ("n", "t", "k")}
                for e in self.events if e["k"] == kind]


@pytest.fixture
def heard():
    h = Heard()
    before = watcher.set(h)
    yield h
    watcher.reset(before)


# ---- Telling it --------------------------------------------------------------------------

def test_nothing_is_worked_out_while_nobody_watches():
    report("found", lambda: pytest.fail("asked"), seq=1)


def test_what_goes_wrong_in_a_report_stays_there(heard):
    report("found", lambda: {"about": {}["no such rule"]}, seq=1)
    assert heard.of("found") == []
    assert heard.of("watch") == [{"state": "missed", "what": "found",
                                  "error": "KeyError('no such rule')"}]


# ---- What is saved -------------------------------------------------------------------------

def test_the_recorder_says_what_it_saved(heard, monkeypatch):
    _recorded(SlowDatabase(seconds=0.1), monkeypatch)
    assert heard.of("saved") == [{"what": "turns", "ok": True, "count": 1}]


@pytest.mark.parametrize("database", [SlowDatabase(seconds=0.1, fails=True),
                                      SlowDatabase(seconds=5)])
def test_a_call_whose_row_never_came_is_not_saved_and_says_so(heard, monkeypatch, database):
    _recorded(database, monkeypatch)
    (saved,) = heard.of("saved")
    assert saved["what"] == "this call" and saved["ok"] is False


def test_records_that_could_not_be_read_are_told(heard):
    async def fails():
        raise ConnectionError("gone")

    async def works():
        return "history"

    assert asyncio.run(_load("memory", fails(), "nothing")) == "nothing"
    assert asyncio.run(_load("history", works(), "nothing")) == "history"
    bad, good = heard.of("load")
    assert (bad["what"], bad["ok"], bad["error"]) == ("memory", False, "ConnectionError('gone')")
    assert (good["what"], good["ok"]) == ("history", True)


# ---- The text models --------------------------------------------------------------------------

def test_a_model_says_how_long_it_took_and_what_it_cost(heard):
    async def parse(**_):
        return SimpleNamespace(output_parsed="fine", usage=SimpleNamespace(
            input_tokens=1000, output_tokens=100, input_tokens_details=None,
            output_tokens_details=None), model="gpt-6-luna")

    async def refuses(**_):
        return SimpleNamespace(output_parsed=None, usage=None, model="gpt-6-luna")

    model = OpenAITextModel("no key")
    ask = {"model": "gpt-6-luna", "instructions": "", "input": "", "effort": "low", "timeout": 1.0}
    model._client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    asyncio.run(model.parse(SimpleNamespace, **ask))
    model._client = SimpleNamespace(responses=SimpleNamespace(parse=refuses))
    with pytest.raises(ModelFailed):
        asyncio.run(model.parse(SimpleNamespace, **ask))
    good, bad = heard.of("model")
    assert good["ok"] is True and good["usd"] == pytest.approx(0.00015) and good["s"] >= 0
    assert bad["ok"] is False and "no parsed output" in bad["error"]


# ---- The look back --------------------------------------------------------------------------------

def _look_back(answer) -> str:
    """Started as the live route starts it."""
    repo, jobs = InMemoryMemories(), Jobs()
    sid = session(repo, turns=TURNS[:4])
    repo.findings[sid] = [
        finding(1, 1, "exchange", seqs=[1]), finding(3, 3, "exchange", seqs=[3]),
        finding(2, 1, "mistake", "gender.noun", 0.9, said="der Pizza", correct="die Pizza"),
        finding(4, 3, "mistake", "plural.noun", 0.9, said="zwei Buch", correct="zwei Bücher"),
    ]

    async def main() -> None:
        spawner(repo, answer, settings(brain_enabled=True), jobs=jobs)(sid)
        await jobs.drain(2)

    asyncio.run(main())
    return repo.reviews[sid]["status"]


def test_the_look_back_says_what_it_keeps(heard):
    answer = FakeTextModel().reply(verdict(
        rejected=[2, 99], say_again=[(4, "Ich habe zwei Bücher gekauft.")], level="B2"))
    assert _look_back(answer) == "done"
    assert [r["state"] for r in heard.of("review")] == ["started", "done"]
    (kept,) = heard.of("kept")
    assert kept["found"] == 2 and kept["taken_back"] == ["der Pizza → die Pizza"]
    assert kept["say_again"] == ["Ich habe zwei Bücher gekauft."]
    assert kept["level"] == "B2" and "new job" in kept["notes"] and "Pizza" in kept["recap"]
    # And the page shows it: the level it heard isn't the one that is set.
    story = Story()
    for e in [{"n": 0, "t": 0.0, "k": "call", "tutor": "Emma", "level": "A2"}, *heard.events]:
        story.add(e)
    shown = story.item("did:kept")
    assert shown["title"] == "What Emma keeps of this call"
    assert "To say again: Ich habe zwei Bücher gekauft." in shown["text"]
    assert "No mistake after all: der Pizza → die Pizza" in shown["text"]


def test_a_look_back_that_failed_is_told(heard):
    assert _look_back(FakeTextModel().reply(error=RuntimeError("away"))) == "failed"
    assert [r["state"] for r in heard.of("review")] == ["started", "failed"]
    assert heard.of("kept") == []
