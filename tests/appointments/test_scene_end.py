"""A rehearsal comes to its end by itself (app/live/guard.py), on a clock that jumps. A
goodbye in the scene ended nothing: both had said it after 43 seconds, and the call went on
to 118, an eighth of a free week (tried on 30 December)."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest

from app.appointments.kept import all_said
from app.appointments.script import NORMAL, REAL, SETTLE, SLOWLY, easier, step_out, surprising
from app.appointments.situations import SURPRISES, named
from app.learners.schemas import CefrLevel, Learner
from app.live.call import Scene
from app.live.guard import ASK_IDLE, MAKE_EASIER, CallGuard, close_now, wind_down
from app.sessions.allowance import CallPlan
from app.tutor.registry import NICO
from tests.test_calls import _on_its_own_clock, _spoken

CARD = named("bank", "karte_verloren")
OUT = step_out(CARD, Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A1))
PLAN = CallPlan(mode="mission", limit_seconds=240, ends_by="limit", closing=20, idle_help=14,
                idle_ask=30, idle_end=75)
# The three sentences, in the learner's own words.
THEIRS = ((4, 6, "learner", "Guten Tag, meine Karte ist weg."),
          (8, 10, "tutor", "Oh je. Wann haben Sie sie zuletzt gehabt?"),
          (14, 17, "learner", "Gestern. Bitte sperren Sie die Karte."),
          (19, 21, "tutor", "Ja, das mache ich. Wie ist Ihr Name?"),
          (26, 29, "learner", "Zöllner. Und wann kommt die neue Karte?"))
HE_CLOSES = (31, 36, "tutor", "In ein paar Tagen. Auf Wiedersehen, Frau Zöllner!")
# Once he was told to step out of the scene, and so many seconds later.
PRAISE = "Du hast sofort gesagt, was los ist. Viel Glück bei der Bank! Tschüss, Mia!"


def _ends(monkeypatch, *turns, after=((1, 5, "tutor", PRAISE),), plan=PLAN, easier=None,
          surprise=None):
    """(when, what he was told), when the call ended, why, and the scene."""
    scene = Scene(all_said(CARD.mission), SETTLE, OUT, easier, surprise)
    talk = _spoken(*turns)

    def says(t, told):
        yield from talk(t, told)
        out = next((at for at, text in told if text == OUT), None)
        if out is not None:
            yield from _spoken(*(
                (out + a, out + b, who, text) for a, b, who, text in after))(t, told)

    reason, ended_at, told = _on_its_own_clock(monkeypatch, says, plan, scene)
    return told, ended_at, reason, scene


def _at(told, what) -> float:
    return next(at for at, text in told if text == what)


def test_it_ends_by_itself_once_both_have_said_goodbye(monkeypatch):
    told, ended_at, reason, scene = _ends(
        monkeypatch, *THEIRS, HE_CLOSES, (38, 39, "learner", "Danke, auf Wiedersehen!"))
    assert [text for _, text in told] == [SETTLE, OUT]
    assert _at(told, SETTLE) == pytest.approx(29, abs=0.75)  # their third sentence
    assert _at(told, OUT) == pytest.approx(39 + 2.5, abs=0.75)
    assert reason == "idle" and scene.over
    assert ended_at == pytest.approx(_at(told, OUT) + 5 + 4, abs=1) and ended_at - 39 < 30


def test_he_answers_their_goodbye_as_the_person_he_plays(monkeypatch):
    """The scene isn't broken off: his words come first, and nobody interrupts them."""
    told, ended_at, *_ = _ends(
        monkeypatch, *THEIRS, (31, 33, "tutor", "In ein paar Tagen, mit der Post."),
        (36, 38, "learner", "Danke schön. Tschüss!"),
        (39, 41, "tutor", "Gern. Auf Wiedersehen, Frau Zöllner!"))
    assert _at(told, OUT) == pytest.approx(41 + 3, abs=0.75) and ended_at - 38 < 30


def test_what_they_ask_with_their_goodbye_is_answered():
    """"Was muss ich dafür bezahlen? Danke, auf Wiedersehen." had only his goodbye."""
    assert SETTLE.endswith(
        "only say goodbye back; what they asked with it you answer first.")


@pytest.mark.parametrize("turns, waits", [
    # Nothing of his comes.
    ([(33, 35, "learner", "Danke. Auf Wiedersehen!")], 35 + 2.5),
    # Nothing of theirs comes.
    ([HE_CLOSES], 36 + 5),
    # He still asks something, and nothing of theirs comes.
    ([(33, 35, "learner", "Danke. Auf Wiedersehen!"),
      (36, 39, "tutor", "Moment, haben Sie noch eine andere Frage?")], 39 + 8),
    # "Schönen Tag noch!" is one at a counter.
    ([(31, 34, "tutor", "In ein paar Tagen. Schönen Tag noch!"),
      (36, 37, "learner", "Danke, Ihnen auch.")], 37 + 5),
    ([(31, 34, "tutor", "In ein paar Tagen. Schönen Tag noch!"),
      (36, 37, "learner", "Ihnen auch einen schönen Tag!")], 37 + 2.5),
])
def test_when_only_one_of_them_says_it(monkeypatch, turns, waits):
    told, ended_at, reason, scene = _ends(monkeypatch, *THEIRS, *turns)
    assert _at(told, OUT) == pytest.approx(waits, abs=0.75)
    assert reason == "idle" and scene.over and ended_at - turns[0][1] < 30


def test_they_may_go_before_all_is_said(monkeypatch):
    told, ended_at, *_ = _ends(
        monkeypatch, *THEIRS[:2], (14, 16, "learner", "Ich muss weg. Tschüss!"),
        (17, 18, "tutor", "Auf Wiedersehen!"))
    assert [text for _, text in told] == [OUT] and ended_at - 16 < 30


def test_a_day_they_agree_on_is_no_goodbye_yet(monkeypatch):
    """Once all is said it can be one."""
    until = (14, 15, "learner", "Bis Montag!"), (17, 19, "tutor", "Gut. Und wie heißen Sie?")
    told, *_ = _ends(monkeypatch, *THEIRS[:2], *until, (24, 25, "learner", "Zöllner."))
    assert OUT not in [text for at, text in told if at < 60]
    told, *_ = _ends(monkeypatch, *THEIRS, (31, 34, "tutor", "Am Montag ist sie da."),
                     (36, 37, "learner", "Gut, bis Montag!"))
    assert _at(told, OUT) == pytest.approx(37 + 2.5, abs=0.75)


def test_whoever_goes_on_after_a_goodbye_is_still_in_the_scene(monkeypatch):
    told, *_ = _ends(
        monkeypatch, *THEIRS, HE_CLOSES,
        (38, 43, "learner", "Ach, eine Frage noch: Kann ich heute Geld abheben?"),
        (45, 48, "tutor", "Ja, hier am Schalter. Haben Sie einen Ausweis?"),
        (52, 53, "learner", "Ja, hier."), (55, 57, "tutor", "Gut. Auf Wiedersehen!"),
        (59, 60, "learner", "Tschüss!"))
    assert _at(told, OUT) == pytest.approx(59 + 2.5, abs=0.75)


# ---- After he has stepped out of it -------------------------------------------------

DONE = (*THEIRS, HE_CLOSES, (38, 39, "learner", "Danke, auf Wiedersehen!"))


def test_a_question_keeps_it_open(monkeypatch):
    told, ended_at, reason, _ = _ends(monkeypatch, *DONE, after=(
        (1, 5, "tutor", PRAISE), (7, 10, "learner", "Danke! Was heißt eigentlich sperren?"),
        (12, 18, "tutor", "Das heißt: Niemand kann damit zahlen. Tschüss, Mia!")))
    assert ended_at == pytest.approx(_at(told, OUT) + 18 + 4, abs=1) and reason == "idle"
    # He has answered it and says no goodbye: a few seconds more.
    told, ended_at, *_ = _ends(monkeypatch, *DONE, after=(
        (1, 5, "tutor", PRAISE), (7, 10, "learner", "Danke! Was heißt eigentlich sperren?"),
        (12, 18, "tutor", "Das heißt: Niemand kann damit zahlen.")))
    assert ended_at == pytest.approx(_at(told, OUT) + 18 + 10, abs=1)


def test_their_goodbye_to_him_begins_no_new_time(monkeypatch):
    told, ended_at, *_ = _ends(monkeypatch, *DONE, after=(
        (1, 5, "tutor", PRAISE), (6, 7, "learner", "Tschüss, Nico!")))
    assert ended_at == pytest.approx(_at(told, OUT) + 7 + 4, abs=1)


def test_what_was_said_in_the_scene_is_no_goodbye_to_them(monkeypatch):
    """Without one of his own he gets a little longer, but not until the time is up."""
    told, ended_at, reason, _ = _ends(monkeypatch, *DONE, after=(
        (1, 4, "tutor", "Du hast sofort gesagt, was los ist."),))
    assert ended_at == pytest.approx(_at(told, OUT) + 4 + 10, abs=1) and reason == "idle"


def test_a_sound_without_words_doesnt_hold_it(monkeypatch):
    noise = tuple((40 + n * 0.25, 40.1 + n * 0.25, "sound", "!") for n in range(200))
    told, ended_at, *_ = _ends(monkeypatch, *DONE, *noise)
    assert ended_at - 39 < 30


def test_their_words_on_the_way_do(monkeypatch):
    told, *_ = _ends(monkeypatch, *THEIRS, HE_CLOSES, (39, 39.1, "sound", "!"),
                     (40, 40.1, "sound", "!"), (41, 41.1, "sound", "!"),
                     (42, 46, "learner", "Moment, ich habe noch eine Frage zum Konto."),
                     (48, 50, "tutor", "Ja, bitte. Was möchten Sie wissen?"))
    assert OUT not in [text for at, text in told if at < 58]


# ---- The time and the silences -------------------------------------------------------

def test_the_time_that_is_up_ends_it_as_before(monkeypatch):
    """Nobody says goodbye: his two notes come, and the call ends at its limit."""
    told, ended_at, reason, scene = _ends(monkeypatch, *THEIRS, *(
        (t, t + 2, who, text) for n in range(12) for t, who, text in (
            (31 + n * 18, "tutor", "Und wie heißen Sie?"),
            (40 + n * 18, "learner", "Ich heiße Kim."))))
    assert [text for _, text in told] == [SETTLE, wind_down(PLAN, 205), close_now(PLAN)]
    assert reason == "limit" and not scene.over


def test_a_scene_that_closes_near_the_end_isnt_disturbed(monkeypatch):
    """The note that the time is nearly up came just as they were saying goodbye."""
    late = tuple((a + 170, b + 170, who, text) for a, b, who, text in DONE)
    told, ended_at, reason, _ = _ends(monkeypatch, *late)
    assert [text for at, text in told if at > 200] == [OUT] and reason == "idle"
    # But what the learner does is never longer than the call.
    very_late = tuple((a + 192, b + 192, who, text) for a, b, who, text in DONE)
    told, ended_at, *_ = _ends(monkeypatch, *very_late)
    assert ended_at <= 240 + 6


def test_who_is_quiet_in_the_scene_is_helped_and_asked_as_before(monkeypatch):
    told, ended_at, reason, scene = _ends(monkeypatch, *THEIRS[:2])
    assert [text for _, text in told] == [MAKE_EASIER, ASK_IDLE]
    assert reason == "idle" and not scene.over


@pytest.mark.parametrize("round", [SLOWLY, NORMAL, REAL])
def test_only_the_first_round_helps_with_a_choice_of_answers(monkeypatch, round):
    told, *_ = _ends(monkeypatch, *THEIRS[:2], easier=easier(round))
    assert told[0][1] == easier(round)
    assert ("with two answers to choose from" in easier(round)) == (round == SLOWLY)
    assert ("Offer no answers" in easier(round)) == (round != SLOWLY)
    # "Bitte buchstabieren Sie: L-ü-t-t-k-e oder L-u-t-t-k-e?" is no question any more, nor
    # "Sie können Müller oder Schmidt sagen."
    assert "only a name you never offer or spell" in easier(SLOWLY)


def test_no_note_cancels_what_he_looks_up(monkeypatch):
    told, *_ = _ends(monkeypatch, *THEIRS, (27, 27.25, "delegation", "?"),
                     (33, 33.25, "answer", "!"))
    assert _at(told, SETTLE) == pytest.approx(33, abs=0.5)  # (at most six seconds)


# Emma's first word came before the last one of theirs (call c, 2026-12-31): the transcript has
# the sentence in two pieces.
CUT = ((26, 29, "learner", "Zöllner. Und wann kommt die"), (29, 29.25, "tutor", "Die"),
       (29.25, 29.5, "learner", "neue Karte"),
       (29.5, 35, "tutor", "Karte kommt mit der Post. Auf Wiedersehen, Frau Zöllner!"))


def test_a_sentence_that_the_transcript_cut_in_two_counts(monkeypatch):
    told, _, reason, scene = _ends(
        monkeypatch, *THEIRS[:4], *CUT, (38, 39, "learner", "Danke, tschüss!"))
    assert [text for _, text in told] == [SETTLE, OUT] and scene.over and reason == "idle"


def test_what_the_guard_hands_on_is_whole_in_a_scene_alone():
    """The course's Sprechzeit counts its turns as it always did."""
    def heard(scene):
        guard = CallGuard(PLAN, scene=scene)
        for who, words in (("learner", "Wie hoch sind die"), ("tutor", " Die"),
                           ("learner", " Nebenkosten"), ("tutor", " Nebenkosten stehen hier."),
                           ("learner", "Ab wann ist die Wohnung frei")):
            kind = {"learner": "input", "tutor": "output"}[who]
            guard.observe(json.dumps({"type": f"session.{kind}_transcript.delta", "delta": words}))
        return guard.learner_turns()

    assert heard(Scene(all_said(CARD.mission), SETTLE, OUT)) == [
        "Wie hoch sind die Nebenkosten", "Ab wann ist die Wohnung frei"]
    assert heard(None) == ["Wie hoch sind die", "Nebenkosten", "Ab wann ist die Wohnung frei"]


def test_the_course_has_no_such_end(monkeypatch):
    """A unit's Sprechzeit stays as it is: its goodbye belongs to the role."""
    talk = _spoken(*DONE)
    reason, ended_at, told = _on_its_own_clock(monkeypatch, talk, replace(PLAN, idle_help=None))
    assert reason == "idle" and ended_at > 39 + 60 and [text for _, text in told] == [ASK_IDLE]


# ---- What comes in between, in the third round ---------------------------------------

PHONE = next(x for x in SURPRISES if x.is_for(CARD) and "Telefon" in x.de.m)
RINGS = surprising(PHONE, CARD, NICO)
HE_SAYS_IT, THEY_WAIT = ((31, 34, "tutor", PHONE.de.m), (36, 38, "learner", "Ja, natürlich."))


def test_the_surprise_comes_with_their_fourth_turn(monkeypatch):
    """Left to him it was part of a question of his, or came three times."""
    talk = (*THEIRS[:3], (19, 21, "tutor", "Ja, das mache ich. Wie ist Ihr Name?"),
            (24, 26, "learner", "Zöllner."), (27, 28, "tutor", "Wo wohnen Sie?"),
            (31, 33, "learner", "In Köln."), (34, 37, "tutor", PHONE.de.m),
            (39, 40, "learner", "Kein Problem."), (42, 44, "tutor", "So, jetzt. Noch etwas?"),
            (47, 50, "learner", "Ja. Wann kommt die neue Karte?"),
            (52, 55, "tutor", "In ein paar Tagen. Auf Wiedersehen!"),
            (57, 58, "learner", "Auf Wiedersehen!"))
    told, ended_at, reason, _ = _ends(monkeypatch, *talk, surprise=RINGS)
    assert [text for _, text in told] == [RINGS, SETTLE, OUT]
    assert _at(told, RINGS) == pytest.approx(31, abs=0.5)
    assert _at(told, SETTLE) == pytest.approx(49, abs=1.25)  # their third sentence
    assert reason == "idle" and ended_at - 58 < 30


def test_or_once_all_is_said_and_then_he_may_end_it(monkeypatch):
    """One thing for each of his turns: the note about the end waits for their next words."""
    told, *_ = _ends(monkeypatch, *THEIRS, HE_SAYS_IT, THEY_WAIT,
                     (40, 44, "tutor", "In ein paar Tagen. Auf Wiedersehen!"),
                     (46, 47, "learner", "Danke, tschüss!"), surprise=RINGS)
    assert [text for _, text in told] == [RINGS, SETTLE, OUT]
    assert _at(told, RINGS) == pytest.approx(29, abs=0.75)
    assert _at(told, SETTLE) == pytest.approx(36, abs=0.75)


def test_no_surprise_for_somebody_who_goes(monkeypatch):
    told, ended_at, *_ = _ends(
        monkeypatch, *THEIRS[:2], (14, 16, "learner", "Ich muss weg. Tschüss!"),
        (17, 18, "tutor", "Auf Wiedersehen!"), surprise=RINGS)
    assert [text for _, text in told] == [OUT] and ended_at - 16 < 30
