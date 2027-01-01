"""scripts/record_units.py (the course, phase 2, 2026-12-17) records the
units' words and dialogue lines from content/topics/ in a tutor's
voice, with record_greetings.py's recorder, clean pass, spend log and
budget. No recording here: a synthetic take stands in, the session is a
fake, and the app's build is only asked for, not run."""

import asyncio
import importlib.util
import json
import math
import re
import sys
import wave
from array import array
from pathlib import Path

import pytest

from app.grammar import drafts

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def ru(monkeypatch):
    """A fresh copy of the script and of the recorder under it (use_tutor()
    and the build list change their globals)."""
    monkeypatch.delitem(sys.modules, "record_greetings", raising=False)
    spec = importlib.util.spec_from_file_location(
        "record_units_under_test", SCRIPTS / "record_units.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop("record_greetings", None)


def _take(path: Path, rate: int, seconds: float = 1.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    quiet = [0] * (rate // 5)
    n = int(rate * seconds)
    tone = [round(6000 * math.sin(2 * math.pi * 190 * i / rate)
                  * min(1, i / 240, (n - i) / 240)) for i in range(n)]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array("h", quiet + tone + quiet).tobytes())


# ---- What is recorded --------------------------------------------------------------


def test_every_word_then_every_line_of_the_units_from_the_content(ru):
    items = ru.items()
    words = [i for i in items if i.kind == "word"]
    lines = [i for i in items if i.kind != "word"]
    assert (len(words), len(lines)) == (184, 208)
    assert items == words + lines, "the words first, then the lines"
    assert len({i.key for i in items}) == 392
    assert [i.level for i in lines] == sorted(
        (i.level for i in lines), key=ru.LEVELS.index)
    for item in items:
        assert re.fullmatch(r"[a-z_]+/[wl]_[a-z0-9_]+", item.key), item.key
        assert item.level in ru.LEVELS


def test_a_noun_is_said_with_its_article_and_a_line_as_its_right_reply(ru):
    by_key = {i.key: i for i in ru.items()}
    assert by_key["baecker/w_brezel"].say == "die Brezel"
    assert by_key["baecker/w_bezahlen"].say == "bezahlen"
    baecker = json.loads((ru.CONTENT / "baecker.json").read_text())
    dialogue = next(p["data"] for p in baecker["pieces"] if p["type"] == "dialogue")
    l2 = next(line for line in dialogue["lines"] if line["id"] == "l2")
    assert by_key["baecker/l_l2"].text == l2["choices"][0]["de"]
    assert by_key["baecker/l_l2"].kind == "learner"
    assert by_key["baecker/l_l1"].kind == "partner"


def test_numbers_are_said_as_words_and_only_there(ru):
    items = ru.items()
    for item in items:
        if any(c.isdigit() for c in item.text):
            assert item.key in ru.SAY, item.key
            assert not any(c.isdigit() for c in item.say), item.key
        else:
            assert item.say == item.text, item.key
    assert set(ru.SAY) <= {i.key for i in items}


def test_each_kind_of_line_has_its_delivery_with_the_units_roles(ru):
    for item in ru.items():
        d = ru.delivery(item)
        assert ru.rg._CLEAR_START in d
        if item.kind == "word":
            assert "dictionary reading" in d
            assert ("with its article" in d) == (item.text.split()[0] in (
                "der", "die", "das") and " " in item.text)
        else:
            partner, learner = ru.SCENES[item.topic]
            if item.kind == "partner":
                assert d.startswith(f"in the role of {partner}, speaking to {learner}")
            else:
                assert d.startswith(f"as the reply of {learner}")
            assert ru.PACE[item.level] in d
    # A little slower for A0; calm for the others.
    assert "slower" in ru.PACE["A0"] and "slower" not in ru.PACE["A1"]
    assert set(ru.PACE) == set(ru.WORD_PACE) == set(ru.LEVELS)
    # Every unit has its roles; one that waits for approval may have them, too.
    live = {i.topic for i in ru.items()}
    assert live <= set(ru.SCENES)
    assert set(ru.SCENES) - live <= {unit.id for unit in drafts.units()}


def test_the_session_asks_for_exactly_the_line_in_the_tutors_voice(ru):
    ru.use_tutor("emma")
    item = next(i for i in ru.items() if i.key == "baecker/l_l5")
    start = ru.session_start(item, "gpt-live-1.1", "marin")
    text = start["session"]["input"][0]["content"][0]["text"]
    assert text == "Say exactly: «Alles klar. Das macht dann sechs Euro zwanzig.»"
    instructions = start["session"]["instructions"]
    assert instructions.startswith(ru.rg.TUTORS["emma"].anchor)
    assert "Say nothing before or after it" in " ".join(instructions.split())
    assert start["session"]["audio"]["output"]["voice"] == "marin"


def test_nico_needs_no_change_his_own_takes_and_masters(ru):
    ru.use_tutor("nico")
    assert ru.rg.TAKES.parts[-2:] == ("units", "nico")
    assert ru.masters() == ru.rg.MASTERS / "units" / "nico"
    assert ru.rg.INSTRUCTIONS.startswith(ru.rg.TUTORS["nico"].anchor)


def test_takes_and_masters_have_their_places_never_the_apps_assets(ru):
    ru.use_tutor("emma")
    assert ru.rg.TAKES.parts[-3:] == ("takes", "units", "emma")
    assert ru.masters().parts[-3:] == ("audio_masters", "units", "emma")
    assert "assets" not in ru.masters().parts


# ---- Word times --------------------------------------------------------------------


def _spoken(*words):
    return [{"word": w, "start": 100 * i, "end": 100 * i + 80}
            for i, w in enumerate(words)]


def test_each_shown_word_gets_the_start_of_the_word_heard(ru):
    spoken = _spoken("guten", "morgen", "was", "darf", "es", "sein")
    assert ru.shown_starts("Guten Morgen! Was darf es sein?", spoken) == [
        0, 100, 200, 300, 400, 500]


def test_a_number_lights_with_the_first_word_said_for_it(ru):
    spoken = _spoken("alles", "klar", "das", "macht", "dann", "sechs", "euro",
                     "zwanzig")
    starts = ru.shown_starts("Alles klar. Das macht dann 6,20 Euro.", spoken)
    assert starts == [0, 100, 200, 300, 400, 500, 600]
    # The content keeps a number and its unit together with a no-break
    # space: still two words, as the app splits them.
    assert ru.shown_starts(
        "Alles klar. Das macht dann 6,20\u00a0Euro.", spoken) == starts
    spoken = _spoken("der", "zug", "um", "fünfzehn", "uhr", "zwölf", "fährt",
                     "direkt")
    assert ru.shown_starts("Der Zug um 15:12 Uhr fährt direkt.", spoken) == [
        0, 100, 200, 300, 400, 600, 700]


def test_words_that_dont_match_give_no_times_rather_than_wrong_ones(ru):
    assert ru.shown_starts("Hallo Lena", _spoken("tschüss", "tom")) is None
    assert ru.shown_starts("Hallo", []) is None


def test_a_time_in_the_take_is_moved_onto_the_clips_clock(ru):
    rate = ru.rg.RATE
    # The clip kept the take's first second, then from 1.5 s on (a long
    # pause cut by 0.5 s).
    kept = [(0, 0, rate), (rate, rate * 3 // 2, rate)]
    assert ru.to_clip(500, kept) == 500
    assert ru.to_clip(1600, kept) == 1100
    assert ru.to_clip(1200, kept) == 1000, "in the cut: where the clip goes on"


# ---- Building ----------------------------------------------------------------------


def test_built_a_line_writes_its_master_and_its_word_starts_then_the_clips(
        ru, tmp_path, monkeypatch):
    ru.use_tutor("emma")
    rg = ru.rg
    rg.TAKES = tmp_path / "takes"
    rg.MASTERS = tmp_path / "audio_masters"
    item = next(i for i in ru.items() if i.key == "hallo/l_l4")
    _take(ru.take(item), rg.RATE)
    ru.meta_of(item).write_text(json.dumps({
        "line": item.text, "say": item.say, "phase": 0,
        "aligned": {"say": item.say, "words": _spoken("tschüss", "lena")},
    }))
    word = next(i for i in ru.items() if i.key == "hallo/w_name")
    _take(ru.take(word), rg.RATE, 0.6)
    ru.meta_of(word).write_text(json.dumps({"phase": 0}))
    runs = []
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **kw: runs.append(a))
    monkeypatch.setattr(sys, "argv", [
        "record_units.py", "--tutor", "emma", "--build-only", "hallo/l_l4",
        "hallo/w_name"])
    # (--tutor resets the folders: point them here again.)
    real = ru.use_tutor

    def use_here(tutor):
        real(tutor)
        rg.TAKES = tmp_path / "takes"

    monkeypatch.setattr(ru, "use_tutor", use_here)

    ru.main()

    line = rg.MASTERS / "units" / "emma" / "hallo" / "l_l4.wav"
    assert line.exists()
    assert (line.parent / "w_name.wav").exists()
    sidecar = json.loads(line.with_suffix(".words.json").read_text())
    assert sidecar["text"] == "Tschüss, Lena!"
    assert len(sidecar["starts"]) == 2
    assert not (line.parent / "w_name.words.json").exists(), "a word has none"
    assert not (tmp_path / "assets").exists()
    ((command,),) = runs
    assert command[1] == str(rg.BUILD_CLIPS)
    assert sorted(command[2:]) == sorted([str(line), str(line.parent / "w_name.wav")])


def test_recording_stops_at_the_budget(ru, tmp_path, monkeypatch):
    ru.use_tutor("emma")
    rg = ru.rg
    rg.TAKES = tmp_path / "takes"
    log = tmp_path / "spend.csv"
    monkeypatch.setenv("API_SPEND_LOG", str(log))
    monkeypatch.setenv("API_BUDGET_USD", "0.012")
    said = []

    async def record(url, key, start):
        said.append(start["session"]["input"][0]["content"][0]["text"])
        tone = [round(6000 * math.sin(2 * math.pi * 190 * i / rg.RATE))
                for i in range(rg.RATE)]
        rg.USAGE.update(session_s=6.0, billed_s=7.5)
        return array("h", [0] * 4800 + tone + [0] * 4800).tobytes(), [], [], {}

    class Settings:
        live_endpoint = "wss://example.invalid"
        live_model = "gpt-live-1.1"
        live_voice = "cedar"

        class openai_api_key:  # noqa: N801
            @staticmethod
            def get_secret_value() -> str:
                return "not-a-key"

    monkeypatch.setattr(rg, "record", record)
    monkeypatch.setattr(rg, "get_settings", lambda: Settings())
    chosen = [i for i in ru.items() if i.topic == "hallo"][:3]

    asyncio.run(ru.record_all(chosen, candidate=False))

    # 7.5 billed seconds at 0.05 USD a minute: two fit under 0.012.
    assert len(said) == 2
    assert said[0] == f"Say exactly: «{chosen[0].say}»"
    assert ru.take(chosen[0]).exists() and ru.take(chosen[1]).exists()
    assert not ru.take(chosen[2]).exists()
    meta = json.loads(ru.meta_of(chosen[0]).read_text())
    assert (meta["line"], meta["say"]) == (chosen[0].text, chosen[0].say)
