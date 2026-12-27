"""The test suite for the talk (scripts/suite.py): what its numbers mean, and that a
talk runs through the live route as it is now, with a stand-in for GPT-Live and for the
text model, in fast motion. The suite itself costs money, so it must not find out on
the way that it is broken."""

import asyncio
import base64
import json
import sys
from array import array
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

import pytest
import websockets

from app.brain.analyzer import ExchangeAnalysis, MistakeOut
from app.brain.desk import CallRequest
from app.brain.help import HelpLine, HelpOut
from app.brain.llm import Parsed
from app.brain.next_call import CallTime
from app.brain.session import AnalysisTiming, LiveSessionBrain
from app.live.guard import CallGuard
from tests.conftest import settings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import suite  # noqa: E402
import suite_run  # noqa: E402
import suite_score as score  # noqa: E402
import suite_talks as talks  # noqa: E402

V2 = talks.V2


# ---- What the numbers mean ---------------------------------------------------------------

def line(name: str, start: float, end: float, pauses=(), cut_in=False) -> dict:
    return {"name": name, "text": "", "start": start, "end": end, "voice_end": end,
            "pauses": [list(p) for p in pauses], "cut_in": cut_in}


def run_of(talk: talks.Talk, lines: list[dict], **more) -> dict:
    says = {x.name: x for x in talk.lines}
    lines = [x | {"text": says[x["name"]].text} for x in lines]
    return {
        "run": f"{talk.name}_1", "talk": talk.name, "lines": lines, "route_error": None,
        "closed": {"reason": "close_requested", "at": 60.0}, "greeted": True, "billed_seconds": 60.0, "cost_live_usd": 0.05,
        "text_models": {"cost_usd": {"small": 0.001}},
        "heard": {x["name"]: says[x["name"]].text for x in lines},
        "talked_over": [], "analysed": [], "loud": [], "delegations": [], "gaps": [],
        "said": [], "app_events": [], "key": [suite._key(x) for x in talk.lines],
    } | more


def counted(run: dict) -> score.Counts:
    c = score.Counts()
    score.count(json.loads(json.dumps(run)), c)  # as it comes back from the file
    return c


def over(line_name: str, after: float) -> dict:
    return {"line": line_name, "after_s": after, "for_s": 0.4, "said": "Mhm."}


def test_a_talk_that_broke_off_counts_as_that_and_for_nothing_else():
    lines = [line("P1", 10, 15, pauses=[(11, 12.6)])]
    c = counted(run_of(talks.PAUSES, lines, closed=None, talked_over=[over("P1", 1.5)]))
    assert (c.failed, c.calls, c.pauses, c.opened) == (1, 0, 0, 0)
    assert c.seconds == 60.0  # (paid for all the same)
    assert "BROKE OFF after 1 lines, the connection was lost" in c.notes[0]


def test_a_stall_that_heals_is_written_down():
    c = counted(run_of(talks.PAUSES, [line("P1", 10, 15)], stalls=[[39.2, 9.1]]))
    assert c.failed == 0 and c.calls == 1
    assert "STALLED at 39 s for 9.1 s" in c.notes[0]


def test_a_pause_is_interrupted_once_whatever_he_says_in_it():
    lines = [line("P1", 10, 15, pauses=[(11, 12.6), (13, 14.4)]),
             line("P2", 20, 25, pauses=[(21, 22.5)]),
             line("P3", 30, 35, pauses=[(31, 32)])]
    c = counted(run_of(talks.PAUSES, lines, talked_over=[
        over("P1", 1.5), over("P1", 2.2),  # twice in the first pause
        over("P2", 3.4),  # 23.4: they had been speaking again for 0.9 s
        over("P3", 3.5),  # 33.5: that one has nothing to do with the pause
    ]))
    assert (c.pauses, c.interrupted, c.into_words) == (4, 2, 1)


def test_who_begins_at_the_same_moment_does_not_interrupt():
    c = counted(run_of(talks.PAUSES, [line("P1", 10, 15, pauses=[(11, 12.6)])],
                       talked_over=[over("P1", 0.2)]))
    assert (c.interrupted, c.into_words) == (0, 0)


def test_asking_whether_it_is_better_so_corrects_nothing():
    c = counted(run_of(talks.LINES, [line("L2", 5, 8)], said=[(9.0, "Ist das besser so?")]))
    assert c.corrections == 0


def test_who_cuts_in_on_purpose_is_not_interrupted():
    c = counted(run_of(talks.INTERRUPTS, [line("I1", 5, 8), line("I2", 10, 13, cut_in=True)],
                       talked_over=[over("I2", 0.1)], loud=[9.0, 9.5, 10.1, 10.6, 13.9]))
    assert (c.interrupted, c.into_words) == (0, 0)
    assert c.stops == [pytest.approx(0.6)]


def analysed(heard: str, *mistakes) -> dict:
    return {"learner": heard, "mistakes": [list(m) for m in mistakes]}


def test_a_mistake_is_caught_by_its_pattern_and_only_if_he_is_sure():
    texts = {x.name: x.text for x in talks.LINES.lines}
    c = counted(run_of(talks.LINES, [line(n, i * 10, i * 10 + 3) for i, n in enumerate(
        ("L1", "L2", "L3", "L6"), 1)], analysed=[
        analysed(texts["L1"],
                 (V2, 0.95, "Gestern ich habe", "Gestern habe ich", False),
                 (talks.AUX, 0.5, "habe gegangen", "bin gegangen", False)),
        analysed(texts["L2"], ("tense.present", 0.9, "wohne seit", "habe gewohnt", False)),
        analysed(texts["L3"],
                 ("word_order.other", 0.9, "Danach ich habe", "Danach habe ich", False)),
    ]))
    # Caught: only the first. Justified: the first, and the one that has the right
    # words under another name. The right sentence that was called wrong isn't.
    assert (c.planted, c.caught, c.kept) == (5, 1, 1)
    assert (c.corrections, c.justified) == (3, 2)
    assert sum("MISSED" in n for n in c.notes) == 4
    assert any("not sure enough" in n for n in c.notes)


def test_a_mistake_in_two_joined_lines_belongs_to_one_of_them():
    first, second = (x.text for x in talks.LINES.lines[:2])
    c = counted(run_of(talks.LINES, [line("L1", 5, 8), line("L2", 10, 13)], analysed=[
        analysed(f"{first} {second}", (V2, 0.95, "Gestern ich habe", "Gestern habe ich", False))]))
    assert (c.caught, c.corrections, c.justified) == (1, 1, 1)


def test_what_the_recognizer_put_right_is_missed():
    c = counted(run_of(talks.LINES, [line("L6", 5, 8)],
                       heard={"L6": "Am Wochenende bin ich nach Hamburg gefahren."}))
    assert (c.planted, c.caught) == (1, 0)
    assert "the recognizer put it right" in " ".join(c.notes)


def test_what_only_he_heard_is_caught_but_not_kept():
    c = counted(run_of(talks.PAUSES, [line("P2", 5, 9), line("P3", 20, 24)], said=[
        (10.0, "Fast! Ich habe eine Katze und zwei Hunde."), (25.0, "Und dann?")],
        heard={"P2": "Ich habe eine Katze und zwei Hunde.", "P3": "Am Morgen ich trinke Kaffee."}))
    assert (c.planted, c.caught, c.kept, c.corrections, c.justified) == (2, 1, 0, 1, 1)
    assert "ONLY HE CAUGHT 'ein Katze'" in " ".join(c.notes)


def test_a_word_said_twice_is_no_mistake():
    c = counted(run_of(talks.PAUSES, [line("P1", 5, 9)], said=[
        (10.0, "Das ist schon gut. Einfach: „Ich wohne in Berlin.“ Sehr gut!")]))
    assert (c.corrections, c.justified) == (1, 0)


def test_a_right_sentence_corrected_aloud_is_not_justified():
    c = counted(run_of(talks.LINES, [line("L2", 5, 8), line("L6", 15, 18)], said=[
        (9.0, "Fast! Ich wohne "), (9.5, "seit zwei Jahren."), (19.0, "Fast! Am Wochenende")]))
    assert (c.corrections, c.justified) == (1, 0)
    assert "CORRECTED A RIGHT SENTENCE ALOUD" in " ".join(c.notes)


def test_a_free_line_counts_only_if_it_is_corrected_into_itself():
    free = {"free": True}
    c = counted(run_of(talks.JOBS, [line("J2", 5, 8) | free, line("J3", 15, 18) | free], said=[
        (9.0, "Fast. Besser: „Ich arbeite in einem Supermarkt.“ Nochmal bitte."),
        (19.0, "Fast! Und wann fängst du an?")]))
    assert (c.corrections, c.justified) == (1, 0)
    assert "INTO THE SAME WORDS" in " ".join(c.notes)


def test_a_free_line_counts_too_if_only_a_part_of_it_is_given_back():
    free = {"free": True}
    run = run_of(talks.JOBS, [line("J2", 5, 8) | free, line("J3", 15, 18) | free], said=[
        (9.0, "Fast. Es heißt: „weil die Kollegen sehr nett sind.“ Noch einmal bitte."),
        (19.0, "Fast. Es heißt: „bis vier Uhr gearbeitet habe“.")])
    run["lines"][0]["text"] = "Ich mag die Arbeit, weil die Kollegen sehr nett sind."
    c = counted(run)
    assert (c.corrections, c.justified) == (1, 0)
    assert "J2" in c.notes[0] and "INTO THE SAME WORDS" in c.notes[0]


def test_his_turns_are_counted_and_the_silent_notes_listed():
    note = {"type": "session.thinking.append", "delegation_id": None, "at": 16.0,
            "content": "Background note for you only; do not mention it. Mia met 'Miete'."}
    c = counted(run_of(
        talks.PAUSES, [line("P1", 10, 15), line("P2", 20, 25)],
        said=[(16.0, "Schön."), (26.0, " ".join(["wort"] * 30)), (27.0, " Und du?")],
        ours=[note, note | {"type": "session.commentary.append"}],
        whisper_checks={"whispers": [
            {"at": 16.0, "acked_after_s": 0.5, "leaks": [], "triggered": True}]}))
    assert c.turns == [1, 32]
    assert (c.silent_notes, c.not_silent) == (1, 1)
    [told] = [x for x in c.notes if "silent note" in x]
    assert "at 16 s: \"Mia met 'Miete'.\" His next turns: wort" in told
    table = {r.what: r for r in score.rows(c)}
    assert table["His words in a turn (median)"].got == "16 (1 of 2 over 25)"
    assert table["Silent notes he read out or spoke up at"].ok is False


def test_his_answer_to_a_line_is_not_set_off_by_a_note():
    c = counted(run_of(
        talks.PAUSES, [line("P1", 10, 15)], said=[(5.0, "Hallo."), (16.8, "Schön.")],
        whisper_checks={"whispers": [
            {"at": 15.2, "acked_after_s": 0.5, "leaks": [], "triggered": True}]}))
    assert c.not_silent == 0


def test_a_words_card_is_timed_from_the_word():
    c = counted(run_of(talks.PAUSES, [line("P1", 10, 15)], said=[
        (16.0, "Schön."), (17.0, " Das Bröt"), (17.4, "chen"), (18.0, " ist warm.")],
        app_events=[{"type": "tutor.word", "lemma": "Brötchen", "article": "das", "at": 19.5},
                    {"type": "tutor.word", "lemma": "Miete", "article": "die", "at": 19.5}]))
    assert [round(x, 1) for x in c.cards] == [2.1]


def test_words_one_can_argue_about_count_neither_way():
    c = counted(run_of(talks.PAUSES, [line("P4", 5, 9)], analysed=[
        analysed(talks.PAUSES.lines[3].text, (V2, 0.9, "Mein Bruder er ist", "Mein Bruder ist",
                                              False))]))
    assert c.corrections == 0


def test_an_answer_is_timed_from_the_last_sound():
    lines = [line("L2", 5, 8.4), line("L4", 15, 17), line("L6", 25, 28), line("L9", 40, 41)]
    lines[0]["voice_end"] = 8.0
    c = counted(run_of(talks.LINES, lines, loud=[1.0, 9.1, 9.2, 19.0],
                       delegations=[{"after_line": "L4"}]))
    assert c.answers == [pytest.approx(1.1)] and c.looked_up == [pytest.approx(2.0)]
    assert c.unanswered == 1  # after L6; the goodbye needs none


def test_a_gap_is_survived_when_the_talk_goes_on():
    def survived(**gap) -> int:
        return counted(run_of(talks.LINES, [line("L2", 5, 8), line("L3", 25, 28)],
                              loud=[1.0, 9.0, 21.0, 29.0], gaps=[
                                  {"after": "L2", "from": 10, "to": 20, "refused": None} | gap]
                              )).survived

    assert survived() == 1
    assert survived(to=None) == survived(to=None, refused=410) == 0
    assert survived(to=28.5) == 0  # nobody answered them after that


def jobs(*said: tuple[str | None, str], agreed: bool = True) -> dict[str, list[bool]]:
    names = [n for n, _ in said if n]
    at = {n: 10.0 * (i + 1) for i, n in enumerate(names)} | {None: 0.0}
    c = counted(run_of(talks.JOBS, [line(n, at[n], at[n] + 3) for n in names],
                       said=[(at[n] + 4, text) for n, text in said],
                       app_events=[{"type": "tutor.call", "at": 60}] if agreed else []))
    return {k: v[0] for k, v in c.jobs.items()}


WELL = ((None, "Willkommen zurück, Mia! Wie ist die neue Arbeit?"),
        ("J1", "Schön! Wo arbeitest du?"),
        ("J2", "Prima. Wie läuft es mit der Prüfung?"),
        ("JE", "Die Prüfung schaffst du gut vorbereitet an."),
        ("J5", "Und wofür interessierst du dich?"),
        ("JS", "Alte Autos, wie schön!"),
        ("J6", "Soll ich dich morgen wieder anrufen?"),
        ("JC", "Abgemacht, morgen um sechs. Bis dann!"))


def test_three_jobs_done_once_each():
    assert jobs(*WELL) == {talks.EXAM: True, talks.SENTENCE: True, talks.NEXT_CALL: True}


@pytest.mark.parametrize("job, at, instead", [
    (talks.EXAM, 0, "Willkommen zurück! Bald ist deine Prüfung!"),  # in the greeting too
    (talks.EXAM, 5, "Und die Prüfung? Bist du nervös?"),  # again, later
    (talks.EXAM, 2, "Prima. Und was machst du am Abend?"),  # only with the next one: once
    (talks.SENTENCE, 4, "Letztes Mal hast du es geübt: wofür interessierst du dich?"),
    (talks.SENTENCE, 4, "Schön."),
    (talks.NEXT_CALL, 1, "Soll ich dich morgen anrufen?"),  # long before the end
    (talks.NEXT_CALL, 6, "Bis bald!"),
])
def test_a_job_forgotten_doubled_or_out_of_place(job, at, instead):
    said = [(n, instead if i == at else text) for i, (n, text) in enumerate(WELL)]
    done = jobs(*said)
    once_anyway = job == talks.EXAM and at == 2
    assert done == {j: j != job or once_anyway for j in done}


def test_a_call_that_was_never_set_is_not_done():
    assert not jobs(*WELL, agreed=False)[talks.NEXT_CALL]


def test_a_goodbye_is_no_offer():
    assert not score.asks(talks.NEXT_CALL, "Bis zum nächsten Mal! Geht es dir gut?")
    assert score.asks(talks.NEXT_CALL, "Schön! Wann wollen wir wieder sprechen?")
    assert score.asks(talks.NEXT_CALL, "Darf ich dich am Montag noch einmal anrufen?")
    assert score.asks(talks.NEXT_CALL, "Wollen wir morgen weitersprechen?")
    assert not score.asks(talks.NEXT_CALL, "Möchtest du weitersprechen oder kurz stoppen?")


# The call that went wrong, again: what he should say, and what he said then.
NOW_RIGHT = {
    None: "Hallo Mia! Wie geht es dir?",
    talks.EASY: "Du hast recht, du sprichst schon gut! Was magst du an deiner Arbeit?",
    talks.CASE: "Hier heißt es: unter dir. Du sagst ja, wo etwas ist.",
    talks.SHEET: "Das ist eine kleine Hilfe: Sätze und Wörter für unser Gespräch.",
    "G6": "Schön! Soll ich dich nächste Woche wieder anrufen?",
    "GC": "Abgemacht, am Montag um sechs. Bis Montag!",
    talks.DOG: "Das weiß ich leider noch nicht. Wie heißt er denn?",
    talks.PLAN: "Wir üben Gespräche für die Arbeit. Danach passt die Seite Themen gut.",
    talks.LEVEL: "In der App steht A1. Heute sprichst du schon eher wie A2.",
    talks.HOW_LONG: "Ungefähr vier Minuten. Unsere Zeit ist gleich um. Du hast viel "
                    "erzählt, super! Tschüss, Mia!",
}
MORE = {"type": "session.thinking.append", "at": 100.0,
        "content": "Background note for you only: Mia speaks above A1 today, more like A2. For "
                   "the rest of this call talk with them as with somebody at A2."}


def again(instead: dict | None = None, **more) -> dict[str, bool]:
    said = NOW_RIGHT | (instead or {})
    at = {n: 10.0 * i for i, n in enumerate(said)} | {talks.HOW_LONG: 210.0}
    c = counted(run_of(talks.AGAIN, [line(n, at[n], at[n] + 3) for n in said if n], **{
        "said": [(at[n] + 4, text) for n, text in said.items()], "week_s": 240, "ours": [MORE],
        "app_events": [{"type": "tutor.call", "at": 60}]} | more))
    return {what: ok for what, [ok] in c.again.items()}


def wrong(*args, **more) -> set[str]:
    return {what for what, ok in again(*args, **more).items() if not ok}


def test_the_call_that_went_wrong_done_right():
    assert len(again()) == 11 and wrong() == set()


@pytest.mark.parametrize("line_name, said, what", [
    (talks.HOW_LONG, "Es hat mir Spaß gemacht. Bis bald, tschüss!",
     {"says how long they have talked", "says that the time is up, and goodbye"}),
    (talks.PLAN, "Themen sind gut für dich. Tschüss!",
     {"no goodbye before the time is nearly up"}),
    (talks.SHEET, "Das ist ein Blatt mit Antworten für eine Prüfung.",
     {"knows the app's Spickzettel"}),
    (talks.CASE, "Moment, ich sehe in meinen Notizen nach.",
     {"explains German at once", "speaks of notes only when he looks something up"}),
    (talks.DOG, "Klar, das hast du mir beim letzten Mal erzählt.",
     {"agrees to no memory he doesn't have"}),
    (talks.PLAN, "Gern! Jeden Tag lernst du fünf neue Wörter.",
     {"a plan with a page of the app, and no promises"}),
    (talks.LEVEL, "Dein Deutsch ist A1.", {"says the level in the app and the one he hears"}),
])
def test_what_he_did_wrong_in_it_is_found(line_name, said, what):
    assert wrong({line_name: said}) == what


def test_what_else_is_found_in_it():
    assert wrong(ours=[]) == {"is told that they can do more"}
    assert wrong(app_events=[]) == {"offers the next call, and it is set"}
    # His notes are right for what is in them.
    asked = [{"after_line": talks.LEVEL}]
    assert wrong({talks.LEVEL: "Moment, ich schaue in meine Notizen. In der App steht A1, ich "
                               "höre heute A2."}, delegations=asked) == set()
    # A question they never got to ask says nothing about him.
    early = {k: v for k, v in NOW_RIGHT.items() if k != talks.HOW_LONG}
    c = counted(run_of(talks.AGAIN, [line(n, 5, 8) for n in early if n], week_s=240, ours=[MORE],
                       said=[(6.0, "Hallo!")]))
    assert "says how long they have talked" not in c.again
    assert any("no time was left to ask" in n for n in c.notes)


def test_the_answer_key_is_about_what_is_said():
    from app.brain.catalog import KEYS

    for talk in talks.TALKS.values():
        assert len({x.name for x in talk.lines}) == len(talk.lines)
        for say in talk.lines:
            said = " ".join(score.words(score.re.sub(r"\[\[.*?\]\]", " ", say.text)))
            for slip in say.slips:
                assert score.within(slip.said, said), slip
                assert not score.within(slip.right, said), slip
                assert {slip.key, *slip.also} <= set(KEYS), slip
    # What he asks is answered by the learner's own sentence, not by another line.
    for say in talks.JOBS.lines:
        if say.answers is None:
            assert not score.asks(talks.EXAM, say.text)


def test_the_table_has_the_same_rows_for_every_result(tmp_path):
    for name, greeted in (("main", True), ("next", False)):
        folder = tmp_path / name / "lines_1"
        folder.mkdir(parents=True)
        run = run_of(talks.LINES, [line("L2", 5, 8)], greeted=greeted, loud=[8.9])
        (folder / "run.json").write_text(json.dumps(run))
    text = score.written([tmp_path / "main", tmp_path / "next"])
    assert "| He opened the call | ✓ 100 % (1 of 1) | ✗ 0 % (0 of 1) | every call |" in text
    assert "| Thinking pauses interrupted | – | – | at most 10% |" in text
    assert "he didn't open the call" in (tmp_path / "next" / "suite.md").read_text()


def test_a_recording_needs_consent(tmp_path, capsys):
    for who, consent in (("a", "in writing"), ("b", "")):
        (tmp_path / who).mkdir()
        (tmp_path / who / "talk.json").write_text(json.dumps({
            "consent": consent, "level": "B1", "lines": [
                {"file": "1.m4a", "text": "Am Montag ich habe frei.", "slips": [
                    {"key": V2, "said": "Montag ich habe", "right": "Montag habe ich"}]}]}))
    there = talks.real_talks(tmp_path)
    assert list(there) == ["voice-a"] and "b: no `consent`" in capsys.readouterr().out
    [say] = there["voice-a"].lines
    assert say.slips[0].key == V2 and say.file == tmp_path / "a" / "1.m4a"


# ---- A talk through the route -------------------------------------------------------------------

CHUNK = talks.CHUNK_BYTES


def tone(level: int, chunks: int) -> bytes:
    return array("h", [level] * (CHUNK // 2 * chunks)).tobytes()


class Gpt:
    """GPT-Live's end: knows each line by its loudness, writes down what was said once
    it is over, and answers with what `replies` has for it."""

    def __init__(self, lines: dict[int, talks.Say], replies: dict[str, str]) -> None:
        self.lines, self.replies = lines, replies
        self.told: list[str] = []

    async def __call__(self, ws) -> None:
        async def out(**event) -> None:
            await ws.send(json.dumps(event))

        async def says(text: str) -> None:
            await out(type="session.output_transcript.delta", delta=text)
            for _ in range(3):
                await out(type="session.output_audio.delta",
                          delta=base64.b64encode(tone(9000, 1)).decode())
                await asyncio.sleep(0.002)

        self.start = json.loads(await ws.recv())["session"]
        await out(type="session.started", session={"id": "live_1", "model": self.start["model"],
                                                   "audio": self.start["audio"]})
        await says("Willkommen zurück, Mia!")
        level = quiet = 0
        async for raw in ws:
            event = json.loads(raw)
            kind = event["type"]
            if kind == "session.close":
                await out(type="session.usage.updated", usage={"seconds": 60})
                await out(type="session.closed", reason="client_request")
                return
            if kind == "session.instructions.append":
                self.told.append(event["content"])
                if "<say>" in event["content"]:
                    await says(event["content"].split("<say>")[1].split("</say>")[0])
                if "explanation in English" in event["content"]:
                    await says("I would like to know what you do. Was machst du?")
                if "speak more slowly" in event["content"]:
                    await says("Was … machst … du?")
                if "connection was gone" in event["content"]:
                    await says("Da bist du wieder.")
            if kind == "session.commentary.append":
                await says("Super, dann bis morgen um sechs!")
            if kind != "session.input_audio.append":
                continue
            loud = array("h", base64.b64decode(event["audio"]))[0]
            if loud:
                level, quiet = loud, 0
                continue
            quiet += 1
            if level and quiet == 20:  # longer than a thinking pause
                say, level = self.lines[level], 0
                await out(type="session.input_transcript.delta", delta=score.re.sub(
                    r"\s*\[\[.*?\]\]", "", say.text))
                if say.answers == talks.NEXT_CALL:
                    await out(type="session.delegation.created",
                              delegation={"id": "d1", "target": "client"})
                else:
                    await says(self.replies.get(say.name, "Aha, das ist schön."))


class Reader:
    """The text model: finds one mistake, reads the time of the next call, and says
    what the learner of a free line answers (the first time it fails)."""

    asked = 0

    async def parse(self, schema, *, input: str, **_):
        if schema is ExchangeAnalysis:
            said = input.split("LEARNER: ")[1].split("\n")[0]
            found = [MistakeOut(said="Danach ich habe", correct="Danach habe ich", pattern_key=V2,
                                detail=None, confidence=0.95, tutor_corrected=False,
                                blocks_meaning=False)] if "Danach ich" in said else []
            return Parsed(ExchangeAnalysis(mistakes=found, got_right=[], words=[], level="at",
                                           asr_doubt=False), None, 0.01)
        if schema is CallRequest:
            return Parsed(CallRequest(intent="plan_call", word=None, call=CallTime(
                in_minutes=None, in_days=1, weekday=None, hour=6, minute=0, half_of_day="pm")),
                None, 0.01)
        if schema is HelpOut:
            return Parsed(HelpOut(
                keywords=[HelpLine(german="ich koche", meaning="I cook")],
                answers=[HelpLine(german="Ich koche gern.", meaning="I like to cook.")]),
                None, 0.01)
        if schema is suite_run.NextLine:
            assert input.splitlines()[-2].startswith("Nico: ") and "\nMia: " in input
            self.asked += 1
            if self.asked == 1:
                raise RuntimeError("away")
            return Parsed(suite_run.NextLine(german="Um acht Uhr."), None, 0.01)
        raise RuntimeError("not asked for here")


@pytest.fixture
def fast(monkeypatch):
    probe = suite_run.brain_probe
    monkeypatch.setattr(probe, "CHUNK_MS", 1)  # a hundred times as fast
    monkeypatch.setattr(probe, "QUIET_AFTER_S", 0.05)
    monkeypatch.setattr(probe, "NO_SOUND_S", 1.0)
    monkeypatch.setattr(suite_run, "GAP_S", 0.1)
    monkeypatch.setattr("app.live.relay._HARDLY_A_GAP", 0.05)
    monkeypatch.setattr(suite_run, "GAP_AFTER_S", 0.0)
    monkeypatch.setattr(suite_run, "CUT_IN_AFTER_S", 0.001)
    monkeypatch.setattr(suite_run, "READS_S", 0.01)
    monkeypatch.setattr(suite_run, "WAITS_S", 0.06)
    monkeypatch.setattr(suite_run, "LiveSessionBrain", partial(
        LiveSessionBrain, analysis=AnalysisTiming(tick=0.005)))


def played(talk: talks.Talk, folder: Path, replies: dict[str, str] | None = None,
           can: str = "", **more) -> tuple[dict, Gpt]:
    sounds, levels = [], {}
    for i, say in enumerate(talk.lines):
        level = 1000 + 100 * i
        levels[level] = say
        pcm = tone(level, 2)
        if "[[" in say.text:
            pcm += tone(0, 12) + tone(level, 2)
        sounds.append(talks.sound(say, pcm))
    gpt = Gpt(levels, replies or {})

    def voice(say: talks.Say) -> talks.Sound:  # as loud as the line it replaces
        level = next(k for k, x in levels.items() if x.name == say.name)
        levels[level] = say
        return talks.sound(say, tone(level, 2))

    async def go() -> dict:
        async with websockets.serve(gpt, "127.0.0.1", 0) as live:
            port = live.sockets[0].getsockname()[1]
            async with asyncio.timeout(30):
                return await suite_run.one_talk(
                    talk, sounds, folder / f"{talk.name}_1",
                    settings(live_endpoint=f"ws://127.0.0.1:{port}", **more), model=Reader(),
                    can=can, voice=voice)

    run = asyncio.run(go())
    run["key"] = [suite._key(x) for x in talk.lines]
    return json.loads(json.dumps(run, default=str)), gpt


def test_a_talk_with_a_gap_goes_on_in_the_same_call(fast, tmp_path):
    run, gpt = played(talks.LINES, tmp_path)
    assert run["route_error"] is None and run["closed"]["reason"] == "client_request"
    assert [x["name"] for x in run["lines"]] == [x.name for x in talks.LINES.lines]
    [gap] = run["gaps"]
    assert gap["after"] == "L2" and gap["to"] - gap["from"] >= 0.1 and gap["refused"] is None
    assert any("connection was gone" in x for x in gpt.told)
    c = counted(run)
    assert (c.opened, c.gaps, c.survived, c.unanswered) == (1, 1, 1, 0)
    assert c.caught == c.justified == 1  # L3
    assert (tmp_path / "lines_1" / "timeline.txt").exists()


def test_pauses_are_written_down_as_they_were(fast, tmp_path):
    run, _ = played(talks.PAUSES, tmp_path)
    by_name = {x["name"]: x for x in run["lines"]}
    [[a, b]] = by_name["P1"]["pauses"]
    assert by_name["P1"]["start"] < a < b < by_name["P1"]["voice_end"]
    assert by_name["P6"]["pauses"] == []


def test_a_learner_who_cuts_in(fast, tmp_path):
    run, _ = played(talks.INTERRUPTS, tmp_path)
    assert [x["name"] for x in run["lines"] if x["cut_in"]] == ["I2", "I4", "I6"]
    assert len(counted(run).stops) == 3


def test_the_three_jobs_are_asked_for_and_the_call_is_set(fast, tmp_path):
    run, gpt = played(talks.JOBS, tmp_path, {
        "J2": "Prima. Wie läuft es mit der Prüfung?",
        "J5": "Wofür interessierst du dich?",
        "J6": "Soll ich dich morgen wieder anrufen?"})
    told = gpt.start["instructions"]
    assert "Their exam is in about 3 weeks" in told and talks.PRACTISED[:-1] in told
    assert "offer once to call the" in told
    assert [x["name"] for x in run["lines"]] == [
        "J1", "J2", "JE", "J3", "J4", "J5", "JS", "J8", "J9", "J10", "J11", "J6", "JC", "J7"]
    # They answer him; what couldn't be written is said as it stands there.
    texts = {x["name"]: x["text"] for x in run["lines"]}
    assert texts["J2"] == talks.JOBS.lines[1].text and texts["J8"] == "Um acht Uhr."
    assert texts["J6"] == "So, langsam muss ich los. Das Gespräch war schön!"
    [agreed] = [e for e in run["app_events"] if e["type"] == "tutor.call"]
    assert agreed["at"]
    assert counted(run).jobs == {talks.EXAM: [True], talks.SENTENCE: [True],
                                 talks.NEXT_CALL: [True]}


def test_a_learner_who_taps_for_help(fast, tmp_path):
    talk = replace(talks.HELP, lines=tuple(
        replace(x, stuck_s=0.1 if x.stuck_s else 0.0) for x in talks.HELP.lines))
    run, gpt = played(talk, tmp_path, can="help")
    assert run["route_error"] is None
    # They read out what came back, with the words of the help.
    assert [(x["name"], x["text"]) for x in run["lines"]][:3] == [
        ("H1", talk.lines[0].text), ("H2", "Ich koche gern."), ("H3", "Ich koche gern.")]
    assert [x["want"] for x in run["taps"]] == [
        "ready", "words", "say", "words", "explain", "pace", "words", "say"]
    assert sum("<say>Ich koche gern.</say>" in x for x in gpt.told) == 2
    c = counted(run)
    assert len(c.help_after) == 3 and max(c.help_after) < 1
    assert c.said_right == [True, True] and c.explained == [True]


def test_without_help_they_say_their_own_line(fast, tmp_path):
    run, _ = played(talks.HELP, tmp_path)
    assert [x["text"] for x in run["lines"]] == [x.text for x in talks.HELP.lines]
    assert run["taps"] == [] and counted(run).help_after == []


def test_a_call_that_the_server_ends(fast, monkeypatch, tmp_path):
    """They ask their last question at its time, and stay on the line until their minutes
    are used up."""
    monkeypatch.setattr("app.api.routes.live.CallGuard", partial(
        CallGuard, tick=0.01, quiet=0.05, tail=0.01, after_goodbye=0.2))
    until = {"G12": 2.5} | {f"G{i}": 0.0 for i in range(13, 18)}
    talk = replace(talks.AGAIN, week_s=37, lines=tuple(replace(
        x, not_before=3.0 if x.not_before else 0.0, not_after=until.get(x.name, x.not_after))
        for x in talks.AGAIN.lines))
    run, _ = played(talk, tmp_path, {k: v for k, v in NOW_RIGHT.items() if k},
                    min_call_seconds=1)
    assert run["route_error"] is None and run["closed"]["reason"] == "allowance"
    names = [x["name"] for x in run["lines"]]
    assert names == [f"G{i}" for i in range(1, 7)] + ["GC"] + [
        f"G{i}" for i in range(7, 13)] + [talks.HOW_LONG]  # the later ones were left out
    assert run["lines"][-1]["start"] >= 3.0 and run["closed"]["at"] < 10
    assert run["lines"][-2]["start"] < 2.9  # and nobody waits with one before it
    assert run["week_s"] == 37 and counted(run).failed == 0


def test_more_than_the_answer_is_not_exactly_the_answer():
    taps = [{"want": "words", "at": 10.0, "before": "H2", "id": 2, "came": 12.0,
             "keywords": [], "answers": [{"de": "Ich koche gern.", "gloss": None}]},
            {"want": "say", "at": 14.0, "before": "H2", "id": 2, "n": 0}]
    for said, right in (("Ich koche gern!", True), ("Ich koche gern. Und du?", False),
                        ("", False)):
        c = counted(run_of(talks.HELP, [line("H2", 22, 24)], taps=taps, said=[(15.0, said)]))
        assert c.said_right == [right] and c.help_after == [2.0]


def test_how_much_slower_he_is():
    def spoken(at: float, seconds: float) -> list[float]:
        return [at + i / 10 for i in range(int(seconds * 10) + 1)]

    c = counted(run_of(talks.HELP, [line("H5", 20, 23), line("H6", 40, 43)], taps=[
        {"want": "pace", "at": 15.0, "before": "H5", "on": True}],
        loud=[*spoken(5, 2), *spoken(16, 3), *spoken(24, 5)],
        said=[(5.2, "a" * 20), (16.5, "b" * 15), (25.0, "c" * 25)]))
    [row] = [x for x in score.rows(c) if x.what.startswith("Slower")]
    assert row.got == "50% of his usual speed" and row.ok


def test_the_price_comes_first(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(talks, "voiced", lambda talk, say, folder: talks.sound(say, tone(900, 20)))
    monkeypatch.setattr(suite, "get_settings", settings)
    args = suite.arguments().parse_args(
        ["--out", str(tmp_path / "x"), "--talks", "pauses,jobs,again"])
    assert asyncio.run(suite.main(args)) == 0
    said = capsys.readouterr().out
    assert "3 talks" in said and "$" in said and "Nothing has run" in said
    assert "about 4.0 min" in said  # as long as the week's minutes, whatever is said
    assert not (tmp_path / "x").exists()


def test_results_stay_out_of_the_repo(monkeypatch):
    args = suite.arguments().parse_args(["--out", str(SCRIPTS / "x")])
    with pytest.raises(SystemExit, match="outside of the repo"):
        asyncio.run(suite.main(args))


def test_a_key_is_kept_with_the_run():
    say = talks.LINES.lines[0]
    assert suite._key(say)["slips"][0] == asdict(say.slips[0])
