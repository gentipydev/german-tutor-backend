"""The simulation (scripts/brain_probe.py) runs against the live route as it is
now, with a stand-in for GPT-Live and for the text model, in fast motion. It
calls the route itself, so a new argument there broke it for a week without
anyone noticing (the audit of 2026-12-22, item 9)."""

import asyncio
import base64
import json
import sys
from array import array
from functools import partial
from pathlib import Path

import pytest
import websockets

from app.brain.analyzer import ExchangeAnalysis, MistakeOut
from app.brain.llm import Parsed
from app.brain.session import AnalysisTiming, LiveSessionBrain
from tests.conftest import settings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
CHUNK = 4800  # bytes in 0.1 s, as the app sends them


def tone(level: int, chunks: int = 2) -> bytes:
    return array("h", [level] * (CHUNK // 2 * chunks)).tobytes()


class Gpt:
    """GPT-Live's end. Each line of the learner's has a loudness of its own:
    by it the stand-in knows what they said, writes down `heard` of it, as
    speech recognition would, and answers."""

    def __init__(self, heard: dict[int, str]) -> None:
        self.heard = heard

    async def __call__(self, ws) -> None:
        async def out(**event) -> None:
            await ws.send(json.dumps(event))

        async def says(text: str) -> None:
            await out(type="session.output_transcript.delta", delta=text)
            await out(type="session.output_audio.delta",
                      delta=base64.b64encode(tone(9000, 1)).decode())

        start = json.loads(await ws.recv())["session"]
        await out(type="session.started", session={"id": "live_1", "model": start["model"],
                                                   "audio": start["audio"]})
        await says("Hallo Mia, schön dich zu hören!")
        level = 0
        async for raw in ws:
            event = json.loads(raw)
            if event["type"] == "session.close":
                await out(type="session.usage.updated", usage={"seconds": 60})
                await out(type="session.closed", reason="client_request")
                return
            if event["type"] != "session.input_audio.append":
                continue
            loud = array("h", base64.b64decode(event["audio"]))[0]
            if level and not loud:
                await out(type="session.input_transcript.delta", delta=self.heard[level])
                await says("Aha, schön! Und was noch?")
            level = loud


class Reader:
    """The text model: flags what is wrong in the learner's words as the
    transcript has them, and names what they used right."""

    def __init__(self, wrong: dict[str, tuple[str, str]], right: dict[str, str]) -> None:
        self.wrong, self.right = wrong, right

    async def parse(self, schema, *, input: str, **_):
        assert schema is ExchangeAnalysis
        words = input.split("LEARNER: ")[1].split("\n")[0]
        known = input.split("KNOWN: ")[1].split("\n")[0].split(", ")
        return Parsed(ExchangeAnalysis(
            mistakes=[MistakeOut(said=said, correct=correct, pattern_key=key, detail=None,
                                 confidence=0.95, tutor_corrected=False, blocks_meaning=False)
                      for said, (correct, key) in self.wrong.items() if said in words],
            got_right=[key for said, key in self.right.items() if said in words and key in known],
            words=[], level="at", asr_doubt=False), None, 0.01)


@pytest.fixture
def probe(monkeypatch, tmp_path):
    """Runs the script with these flags, and gives back its folder. `heard`: what
    recognition makes of a line, where it isn't what was said."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    for name in ("brain_probe", "brain_accept"):
        sys.modules.pop(name, None)
    import brain_probe

    monkeypatch.setattr(brain_probe, "CHUNK_MS", 1)  # a hundred times as fast
    monkeypatch.setattr(brain_probe, "QUIET_AFTER_S", 0.05)
    monkeypatch.setattr(brain_probe, "NO_SOUND_S", 1.0)
    monkeypatch.setattr(brain_probe, "LiveSessionBrain", partial(
        LiveSessionBrain, analysis=AnalysisTiming(tick=0.005)))

    def run(*flags: str, heard: dict[str, str] | None = None, reader: Reader) -> Path:
        levels: dict[str, int] = {}

        def spoken(name: str, text: str, folder: Path) -> bytes:
            levels[text] = 1000 + 100 * len(levels)
            return tone(levels[text])

        async def main() -> None:
            args = brain_probe.arguments().parse_args([*flags, "--out", str(tmp_path / "out")])
            gpt = Gpt({})
            async with websockets.serve(gpt, "127.0.0.1", 0) as live:
                there = live.sockets[0].getsockname()[1]
                monkeypatch.setattr(brain_probe, "get_settings", lambda: settings(
                    live_endpoint=f"ws://127.0.0.1:{there}"))
                monkeypatch.setattr(brain_probe, "text_model_for", lambda _: reader)
                monkeypatch.setattr(brain_probe, "spoken", spoken)
                script = dict(brain_probe.SCRIPTS[args.script])
                talk = asyncio.create_task(brain_probe.main(args))
                while not levels:
                    await asyncio.sleep(0)
                said = {text: (heard or {}).get(name, text) for name, text in script.items()}
                gpt.heard = {level: said.get(text, text) for text, level in levels.items()}
                async with asyncio.timeout(20):
                    await talk

        asyncio.run(main())
        return tmp_path / "out"

    return run


def test_it_talks_to_the_route_as_it_is(probe):
    out = probe("--lines", "L1,L2,L9", "--brain", "on", reader=Reader(
        {"Gestern ich habe": ("Gestern habe ich", "word_order.verb_second")}, {}))
    run = json.loads((out / "run_1" / "run.json").read_text())
    assert run["route_error"] is None and run["closed"]["reason"] == "client_request"
    assert run["greeted"] and run["billed_seconds"] == 60
    assert [x["name"] for x in run["lines"]] == ["L1", "L2", "L9"]
    assert all(x["end"] for x in run["lines"])
    found = {a["learner"]: [m[0] for m in a["mistakes"]] for a in run["analysed"]}
    assert found["Hallo Nico! Gestern ich habe ins Kino gegangen."] == ["word_order.verb_second"]
    assert found["Ich wohne seit zwei Jahren in Berlin."] == []
    assert "L2 says" in (out / "run_1" / "timeline.txt").read_text()


def test_what_it_writes_can_be_scored(probe, capsys):
    import brain_accept

    brain_accept.main(probe("--lines", "L1,L2,L9", "--brain", "on", reader=Reader({}, {})))
    assert "1 runs in" in capsys.readouterr().out


def test_planted_slips_found_missed_and_wrongly_praised(probe, capsys):
    import brain_slips

    acc, dat, verb = brain_slips.ACC, brain_slips.DAT, brain_slips.VERB
    out = probe(
        "--script", "slips", "--brain", "on",
        # The recognizer puts one ending right, and hears another word.
        heard={"S1": "Hallo! Ich habe einen Bruder und er wohnen in Köln.",
               "S7": "Ich komme aus der Türkei und mein Mann kam aus Berlin."},
        reader=Reader(
            {"er wohnen": ("er wohnt", verb), "mit der Bus": ("mit dem Bus", dat),
             "einen Kaffee": ("ein Kaffee", acc)},  # that one was right
            {"einen Bruder": acc, "meiner Freundin": dat, "Schwester arbeitet": verb}))
    brain_slips.main(out)
    [result] = json.loads((out / "slips.json").read_text())
    slips = {(s["line"], s["key"]): s for s in result["slips"]}
    assert len(slips) == 12

    put_right = slips["S1", acc]
    assert (put_right["heard"], put_right["found"], put_right["praised"]) == (
        "put right", False, True)
    found = slips["S1", verb]
    assert (found["heard"], found["found"], found["praised"]) == ("said", True, False)
    assert slips["S3", dat]["found"]
    missed = slips["S4", acc]
    assert (missed["heard"], missed["found"], missed["unsure"]) == ("said", False, False)
    assert slips["S7", verb]["heard"] == "else" and slips["S7", dat]["heard"] == "put right"

    clean = {(c["line"], c["key"]): (c["praised"], c["flagged"]) for c in result["clean"]}
    assert clean["S2", verb] == clean["S8", dat] == (True, False)
    assert clean["S5", acc] == (False, True)

    [row] = [x.split() for x in capsys.readouterr().out.splitlines()
             if x.startswith(f"{acc} ")]
    #      planted, as said, put right, found, unsure, missed, praised, uses, seen, called so
    assert row[1:] == ["2", "1", "1", "0", "0", "2", "1", "1", "0", "1"]


def test_the_analyzer_alone_reads_a_run_again(probe):
    import brain_probe

    out = probe("--script", "slips", "--brain", "on", reader=Reader({}, {}))
    better = Reader({"er wohnen": ("er wohnt", "conjugation.ending")}, {})
    brain_probe.text_model_for = lambda _: better  # (the fixture's copy of the script)
    asyncio.run(brain_probe.main(brain_probe.arguments().parse_args(
        ["--again", str(out), "--out", str(out.parent / "again")])))
    was, now = (json.loads((x / "run_1" / "run.json").read_text())
                for x in (out, out.parent / "again"))
    assert [a["learner"] for a in now["analysed"]] == [a["learner"] for a in was["analysed"]]
    assert [m[0] for a in was["analysed"] for m in a["mistakes"]] == []
    assert [m[0] for a in now["analysed"] for m in a["mistakes"]] == ["conjugation.ending"]


def test_the_answer_key_is_about_what_is_said(probe):
    import brain_slips

    from app.brain.catalog import CATALOG, KEYS

    for line in brain_slips.SLIPS:
        for slip in line.slips:
            assert brain_slips.within(slip.said, line.text), slip
            assert not brain_slips.within(slip.right, line.text), slip
            assert slip.key in KEYS and CATALOG[slip.key].min_level in ("A1", "A2")
            assert slip.key not in line.right
        assert set(line.right) <= set(brain_slips.KEYS)
