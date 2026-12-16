"""scripts/record_greetings.py writes each clip's WAV master to the app's
audio_masters/ and has the app's tools/audio/build_clips.py make the clips it
plays (AAC + loudness frames in assets/audio/) from them; it never writes a
WAV into the app's assets/ (2026-12-16). No recording here: a synthetic take
stands in, and the build is only asked for, not run."""

import asyncio
import importlib.util
import math
import sys
import wave
from array import array
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "record_greetings.py"


@pytest.fixture
def rg():
    """A fresh copy of the script: use_tutor() and the build list change its
    globals."""
    spec = importlib.util.spec_from_file_location("record_greetings_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _take(path: Path, rate: int) -> None:
    """A second of a voice-like tone between quiet edges."""
    quiet = [0] * (rate // 5)
    tone = [round(6000 * math.sin(2 * math.pi * 180 * i / rate)
                  * min(1, i / 240, (rate - i) / 240)) for i in range(rate)]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array("h", quiet + tone + quiet).tobytes())


def _clip_dirs(rg) -> list[Path]:
    return [
        rg.CLIPS, rg.ONBOARDING_CLIPS, rg.MIC_CLIPS, rg.PLACEMENT_CLIPS,
        rg.WARMUP_CLIPS,
    ]


def test_every_clip_is_written_as_a_master_not_into_the_apps_assets(rg):
    assert rg.MASTERS == rg.APP / "audio_masters"
    assert rg.BUILD_CLIPS == rg.APP / "tools" / "audio" / "build_clips.py"
    for folder in _clip_dirs(rg):
        assert rg.MASTERS in folder.parents
        assert "assets" not in folder.parts
    rg.use_tutor("emma")
    for folder in _clip_dirs(rg):
        assert rg.MASTERS / "emma" in folder.parents
        assert "assets" not in folder.parts


def test_a_master_outside_audio_masters_is_refused(rg, tmp_path):
    rg.MASTERS = tmp_path / "audio_masters"
    with pytest.raises(ValueError):
        rg.write_master(tmp_path / "assets" / "audio" / "mic" / "ask.wav", b"\0\0")
    assert rg.WRITTEN == []


def test_a_rebuilt_line_writes_its_master_then_builds_its_clip(rg, tmp_path, monkeypatch):
    rg.TAKES = tmp_path / "takes"
    rg.TAKES.mkdir()
    rg.MASTERS = tmp_path / "audio_masters"
    rg.MIC_CLIPS = rg.MASTERS / "mic"
    _take(rg.TAKES / "mic_ask.wav", rg.RATE)
    runs = []
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **kw: runs.append((a, kw)))
    monkeypatch.setattr(sys, "argv", ["record_greetings.py", "--build-only", "mic_ask"])

    asyncio.run(rg.main())

    master = rg.MIC_CLIPS / "ask.wav"
    with wave.open(str(master)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, rg.RATE)
        assert w.getnframes() > rg.RATE // 2
    # Only the line that has a take, and nothing in the app's assets.
    assert sorted(p.name for p in rg.MASTERS.rglob("*.wav")) == ["ask.wav"]
    assert not (tmp_path / "assets").exists()
    # Then the app's build makes its clip, from that master, in the app.
    assert len(runs) == 1
    (command,), options = runs[0]
    assert command == [sys.executable, str(rg.BUILD_CLIPS), str(master)]
    assert options == {"cwd": rg.APP, "check": True}
    assert rg.WRITTEN == []


def test_nothing_is_built_when_nothing_was_written(rg, monkeypatch):
    runs = []
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **kw: runs.append(a))
    rg.build_clips()
    assert runs == []


# The warm-up before a call (2026-12-16).


def test_the_warm_up_lines_are_lines_with_their_own_folder(rg):
    assert set(rg.WARMUP) == {"warmup_opening", "warmup_go_a", "warmup_go_b"}
    for name, words in rg.WARMUP.items():
        assert rg.LINES[name] == words
        assert name in rg.DELIVERY
    assert rg.WARMUP["warmup_opening"] == (
        "Bevor wir anfangen: ein paar Dinge für heute."
    )
    assert rg.WARMUP_CLIPS == rg.MASTERS / "warmup"
    rg.use_tutor("emma")
    assert rg.WARMUP_CLIPS == rg.MASTERS / "emma" / "warmup"
    # Emma's anchor and voice, the same words.
    assert rg.TUTOR.voice == "marin"
    assert rg.LINES["warmup_go_a"] == "Bereit? Dann los!"


def _warm_up_takes(rg, tmp_path, monkeypatch):
    rg.TAKES = tmp_path / "takes"
    rg.TAKES.mkdir()
    # (A --candidate run writes here: never into the repo's own folder.)
    rg.CANDIDATES = rg.TAKES / "candidates"
    rg.MASTERS = tmp_path / "audio_masters"
    rg.WARMUP_CLIPS = rg.MASTERS / "warmup"
    rg.ONBOARDING_CLIPS = rg.MASTERS / "onboarding"
    rg.CLIPS = rg.MASTERS / "greetings"
    for name in rg.WARMUP:
        _take(rg.TAKES / f"{name}.wav", rg.RATE)
    runs = []
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **kw: runs.append(a))
    return runs


def test_built_alone_the_warm_up_writes_only_its_own_clips(rg, tmp_path, monkeypatch):
    runs = _warm_up_takes(rg, tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["record_greetings.py", "--build-only", "warmup_go_a"])

    asyncio.run(rg.main())

    written = sorted(p.relative_to(rg.MASTERS).as_posix() for p in rg.MASTERS.rglob("*.wav"))
    assert written == ["warmup/go_a.wav", "warmup/go_b.wav", "warmup/opening.wav"]
    ((command,),) = runs
    assert command[2:] == [str(rg.WARMUP_CLIPS / f) for f in ("go_a.wav", "go_b.wav", "opening.wav")]


class _Settings:
    live_endpoint = "wss://example.invalid"
    live_model = "gpt-live-1.1"
    live_voice = "cedar"

    class openai_api_key:  # noqa: N801
        @staticmethod
        def get_secret_value() -> str:
            return "not-a-key"


def _fake_record(rg, said: list[str], billed: float | None = 7.5):
    async def record(url, key, start):
        said.append(start["session"]["input"][0]["content"][0]["text"])
        tone = [round(6000 * math.sin(2 * math.pi * 180 * i / rg.RATE)) for i in range(rg.RATE)]
        quiet = [0] * (rg.RATE // 5)
        rg.USAGE.update(session_s=6.0, billed_s=billed)
        return array("h", quiet + tone + quiet).tobytes(), [], [], {}
    return record


def test_recording_a_warm_up_line_leaves_the_greetings_alone(rg, tmp_path, monkeypatch):
    runs = _warm_up_takes(rg, tmp_path, monkeypatch)
    said = []
    monkeypatch.setattr(rg, "record", _fake_record(rg, said))
    monkeypatch.setattr(rg, "get_settings", lambda: _Settings())
    spliced = []
    monkeypatch.setattr(rg, "splice", lambda *a, **kw: spliced.append(a))
    monkeypatch.setattr(rg, "onboarding", lambda: spliced.append("onboarding"))
    monkeypatch.setattr(sys, "argv", ["record_greetings.py", "warmup_opening"])

    asyncio.run(rg.main())

    assert said == ["Say exactly: «Bevor wir anfangen: ein paar Dinge für heute.»"]
    assert spliced == []
    assert (rg.WARMUP_CLIPS / "opening.wav").exists()
    assert len(runs) == 1


def test_the_spend_is_logged_and_recording_stops_at_the_budget(rg, tmp_path, monkeypatch):
    _warm_up_takes(rg, tmp_path, monkeypatch)
    log = tmp_path / "api_spend.csv"
    monkeypatch.setenv("API_SPEND_LOG", str(log))
    monkeypatch.setenv("API_BUDGET_USD", "0.012")
    said = []
    monkeypatch.setattr(rg, "record", _fake_record(rg, said, billed=7.5))
    monkeypatch.setattr(rg, "get_settings", lambda: _Settings())
    monkeypatch.setattr(sys, "argv", [
        "record_greetings.py", "--candidate",
        "warmup_opening", "warmup_go_a", "warmup_go_b",
    ])

    asyncio.run(rg.main())

    # 7.5 billed seconds at 0.05 USD a minute: 0.00625 each, so two fit
    # under 0.012 and the third doesn't start.
    assert len(said) == 2
    import csv
    rows = list(csv.DictReader(log.open()))
    assert [r["what"] for r in rows] == ["warmup_opening", "warmup_go_a"]
    assert [r["tutor"] for r in rows] == ["nico", "nico"]
    assert float(rows[0]["cost_usd"]) == pytest.approx(0.00625)
    assert float(rows[1]["total_usd"]) == pytest.approx(0.0125)
    assert rg.spent() == pytest.approx(0.0125)
    assert rg.over_budget()
    # The candidates went where the test pointed, two of them.
    assert len(list(rg.CANDIDATES.glob("*.words.json"))) == 2


def test_a_session_that_says_nothing_of_its_usage_is_counted_by_its_length(rg, tmp_path, monkeypatch):
    log = tmp_path / "spend.csv"
    monkeypatch.setenv("API_SPEND_LOG", str(log))
    cost = rg.log_spend("warmup_go_b", 10.0, None)
    assert cost == pytest.approx(10.0 * rg.CLOCK / 60 * rg.USD_PER_MIN)
    assert rg.spent() == pytest.approx(cost, abs=1e-5)  # logged to 5 places


def test_without_a_log_or_a_budget_nothing_is_logged_or_stopped(rg, monkeypatch):
    monkeypatch.delenv("API_SPEND_LOG", raising=False)
    monkeypatch.delenv("API_BUDGET_USD", raising=False)
    assert rg.spent() == 0
    assert not rg.over_budget()
    assert rg.log_spend("x", 6.0, 6.0) == pytest.approx(0.005)
