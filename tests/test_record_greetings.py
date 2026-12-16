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
    return [rg.CLIPS, rg.ONBOARDING_CLIPS, rg.MIC_CLIPS, rg.PLACEMENT_CLIPS]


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
