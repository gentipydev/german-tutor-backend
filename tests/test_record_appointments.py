"""scripts/record_appointments.py records what the pages of "Termin üben" say. Nothing is
recorded here: a stand-in reads the sentences, and the app's build is only asked for."""

import asyncio
import importlib.util
import json
import math
import sys
from array import array
from pathlib import Path

import pytest

from app.appointments.situations import BY_ID, REASONS, every
from app.tutor.registry import EMMA, NICO
from tests.conftest import settings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def ra(monkeypatch, tmp_path):
    """A fresh copy of the script and of the recorder under it, with folders of its own."""
    monkeypatch.delitem(sys.modules, "record_greetings", raising=False)
    spec = importlib.util.spec_from_file_location(
        "record_appointments_under_test", SCRIPTS / "record_appointments.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    module.TAKES = tmp_path / "takes"
    module.rg.MASTERS = tmp_path / "audio_masters"
    monkeypatch.setenv("API_SPEND_LOG", str(tmp_path / "spend.csv"))
    monkeypatch.setenv("API_BUDGET_USD", "1.00")
    yield module
    sys.modules.pop("record_greetings", None)


def tone(rate: int, seconds: float = 1.0) -> bytes:
    n, quiet = int(rate * seconds), [0] * (rate // 5)
    said = [round(6000 * math.sin(2 * math.pi * 190 * i / rate)
                  * min(1, i / 240, (n - i) / 240)) for i in range(n)]
    return array("h", quiet + said + quiet).tobytes()


class FakeVoice:
    """Reads everything, 30 seconds a session. `wrong`: the sentences the recogniser hears
    otherwise, each so many times; `mute`: those that never come."""

    def __init__(self, ra, wrong=None, mute=(), breaks=False) -> None:
        self.ra, self.wrong, self.mute, self.breaks = ra, dict(wrong or {}), mute, breaks
        self.asked: list[tuple[str, str, list[str]]] = []
        self.now: list[str] = []

    async def read(self, tutor, voice, sentences):
        self.asked.append((tutor.id, voice, sentences))
        self.now = [s for s in sentences if s not in self.mute]
        for i, s in enumerate(sentences):
            if s not in self.mute:
                yield i, tone(self.ra.rg.RATE)
            if self.breaks:
                raise ConnectionError("gone")
        self.ra.rg.log_spend("appointments", 29.0, 30.0)

    async def heard(self, pcm):
        said = self.now.pop(0)
        if self.wrong.get(said):
            self.wrong[said] -= 1
            return "etwas anderes"
        return said


# ---- What is recorded -------------------------------------------------------------------

def test_questions_come_first_then_the_three_sentences_then_the_card(ra):
    found = ra.lines()
    assert len({x.name for x in found}) == len({x.text for x in found}) == len(found)
    questions = {q.de for p in BY_ID for s in every(p) for q in s.questions}
    sentences = {x.de for p in BY_ID for s in REASONS[p] for x in s.mission.phrases}
    texts = [x.text for x in found]
    n = len(questions)
    assert set(texts[:n]) == questions
    rest = [t for t in texts[n:] if t in sentences]
    assert texts[n:n + len(rest)] == rest
    # Every sentence of an offered reason but those with a gap for the learner's own.
    assert set(rest) == {t for t in sentences if "…" not in t}
    assert texts[n + len(rest):] == [
        "Ich lerne Deutsch. Bitte sprechen Sie langsam.", "Können Sie das bitte wiederholen?",
        "Können Sie bitte langsamer sprechen?", "Können Sie mir das bitte aufschreiben?",
        "Können Sie das bitte einfacher sagen?"]


def test_half_of_the_places_are_emmas_and_half_are_nicos(ra):
    by_text, heard = {x.text: x.tutor for x in ra.lines()}, set()
    for i, p in enumerate(BY_ID):
        # (A question of several places has the voice of the first.)
        own = {q.de for s in every(p) for q in s.questions} - heard
        assert {by_text[t] for t in own} == {(EMMA, NICO)[i % 2]}, p
        heard |= own
    assert 90 < sum(x.tutor is EMMA for x in ra.lines()) < 126


def test_a_session_has_one_voice_and_no_more_than_fits(ra):
    todo = ra.lines()
    batches = list(ra.sessions(todo))
    assert sorted((x for b in batches for x in b), key=todo.index) == todo
    assert all(len({x.tutor.id for x in b}) == 1 and len(b) <= ra.IN_A_SESSION
               for b in batches)
    assert ra.expected(todo) < 1.0


def test_every_take_has_the_name_of_what_it_says(ra):
    """(The app finds a sentence only by that name: app/appointments/sound.py.)"""
    takes = SCRIPTS / "takes" / ra.FOLDER
    for tutor in (EMMA, NICO):
        found = sorted((takes / tutor.id).glob("*.wav"))
        assert len(found) > 90, "half of them each"
        for take in found:
            said = json.loads(take.with_suffix(".words.json").read_text())["line"]
            assert ra.clip_name(said) == take.stem, take


# ---- Recording --------------------------------------------------------------------------

def test_what_is_heard_right_is_kept_under_its_name(ra):
    todo = [ra.lines()[0], next(x for x in ra.lines() if x.tutor is NICO)]
    voice = FakeVoice(ra)
    assert asyncio.run(ra.record(todo, voice, "cedar")) == []
    assert [(t, v) for t, v, _ in voice.asked] == [("emma", "marin"), ("nico", "cedar")]
    for x in todo:
        assert x.take.parts[-2:] == (x.tutor.id, f"{x.name}.wav")
        meta = json.loads(x.take.with_suffix(".words.json").read_text())
        assert meta["line"] == x.text and 0 <= meta["phase"] < ra.rg.GRID
    assert not {x.name for x in ra.missing()} & {x.name for x in todo}
    # Both the voice and the recogniser are in the spend log.
    assert ra.rg.spent() == pytest.approx(2 * (30 / 60 * 0.05) + 2 * (1.2 / 60 * 0.0045), abs=1e-4)


def test_what_is_wrong_is_read_once_more_and_then_left_without_a_sound(ra):
    once, twice, other = ra.lines()[:3]
    voice = FakeVoice(ra, wrong={once.text: 1, twice.text: 2})
    assert asyncio.run(ra.record([once, twice, other], voice, "cedar")) == [twice]
    assert [s for _, _, s in voice.asked] == [[once.text, twice.text, other.text],
                                              [once.text, twice.text]]
    assert once.take.exists() and other.take.exists() and not twice.take.exists()
    assert ra.wrong_twice() == {twice.name: {"line": twice.text, "heard": "etwas anderes"}}
    assert twice not in ra.missing(), "it isn't paid for a third time"


@pytest.mark.parametrize("how", [{"mute": 1}, {"breaks": True}])
def test_what_never_came_is_missing_and_not_wrong(ra, how):
    a, b = ra.lines()[:2]
    if "mute" in how:
        how = {"mute": (b.text,)}
    assert asyncio.run(ra.record([a, b], FakeVoice(ra, **how), "cedar"))[-1:] == (
        [b] if "mute" in how else [])
    if "breaks" in how:
        # What came before it broke off is kept, and the second try brings the other.
        assert a.take.exists() and b.take.exists()
    else:
        assert b in ra.missing()
    assert ra.wrong_twice() == {}


def test_no_session_begins_that_could_go_over_the_budget(ra, monkeypatch):
    monkeypatch.setenv("API_BUDGET_USD", "0.10")
    voice = FakeVoice(ra)
    with pytest.raises(ra.OverBudget):
        asyncio.run(ra.record(ra.lines(), voice, "cedar"))
    assert len(voice.asked) == 3 and ra.rg.spent() + ra.most(ra.lines()[:8]) > 0.10


@pytest.mark.parametrize("unset", ["API_BUDGET_USD", "API_SPEND_LOG"])
def test_nothing_is_recorded_without_a_budget_and_a_log(ra, monkeypatch, unset):
    monkeypatch.delenv(unset)
    monkeypatch.setattr(sys, "argv", ["record_appointments.py"])
    monkeypatch.setattr(ra, "OpenAIVoice", lambda *a, **k: pytest.fail("a voice was asked for"))
    with pytest.raises(SystemExit, match="costs money"):
        ra.main()


def test_the_trial_is_ten_of_them_five_in_each_voice(ra, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["record_appointments.py", "--trial", "--plan"])
    ra.main()
    out = capsys.readouterr().out
    assert out.count("Emma ") == out.count("Nico ") == 5 and "in 2 sessions" in out
    assert not ra.TAKES.exists()


# ---- Building ---------------------------------------------------------------------------

def test_built_each_take_is_a_master_and_what_nobody_says_any_more_goes(ra, monkeypatch):
    ran = []
    monkeypatch.setattr(ra.rg.subprocess, "run", lambda *a, **k: ran.append(a[0]))
    monkeypatch.setattr(ra.rg, "get_settings", lambda: settings())
    monkeypatch.setattr(ra, "OpenAIVoice", lambda *a, **k: FakeVoice(ra))
    monkeypatch.setattr(sys, "argv", ["record_appointments.py", "--trial"])
    old = ra.rg.MASTERS / "appointments" / "was_wollten_sie_damals_00000000.wav"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"")
    ra.main()
    masters = sorted(p.stem for p in old.parent.iterdir())
    assert len(masters) == 10 and old.stem not in masters
    assert set(masters) < {x.name for x in ra.lines()}
    (command,) = ran
    assert command[1].endswith("tools/audio/build_clips.py") and len(command) == 12


# ---- What is in the repo ------------------------------------------------------------------

def test_every_take_in_the_repo_says_a_sentence_of_today():
    """Trap 17: whoever changes a text leaves no old sound behind under the new one's name."""
    spec = importlib.util.spec_from_file_location("names", SCRIPTS / "record_appointments.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        today = {x.name: x.text for x in module.lines()}
        for meta in module.TAKES.rglob("*.words.json"):
            name = meta.name.removesuffix(".words.json")
            assert today.get(name) == json.loads(meta.read_text())["line"], meta
    finally:
        sys.modules.pop(spec.name, None)
        sys.modules.pop("record_greetings", None)
