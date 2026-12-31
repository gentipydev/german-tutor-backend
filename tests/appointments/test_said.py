"""Whether what a learner said counts as one of the rehearsal's three sentences: also in
their own words, and never when it says something else.

`said_another_way.json` holds the ready sentences to that: for each of them other natural
ways, and close ones that say something else. Most are from three who hadn't seen the rules
in reasons.json, one after the other. Counted before anybody had read them, two right ways
and a wrong one for a sentence of each reason: 62, 66 and 68 of 72 right ones counted, and 3,
7 and none of 36 wrong ones. What each of them showed was repaired before the next."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.appointments import situations
from app.appointments.heard import clauses, is_asked, is_heard, is_known
from app.appointments.kept import result_kept
from app.appointments.said import is_said, says
from app.appointments.situations import BY_ID, PEOPLE, every, named
from app.live.mission import result_of

THE_CHILD = [p.de for s in every("kita") for p in s.mission.phrases if "mein Kind" in p.de]
ANOTHER_WAY: dict[str, dict[str, list[str]]] = json.loads(
    Path(__file__).with_name("said_another_way.json").read_text(encoding="utf-8"))
ALL = [s for i in BY_ID for s in every(i)]

# Two natural ways to say each of the letters' twelve sentences.
THEIR_WAY = {
    "Ich habe einen Brief von Ihnen bekommen.": (
        "Ich habe von Ihnen einen Brief bekommen.",
        "Guten Tag, ich hab gestern Ihren Brief gekriegt."),
    "Ich kann an dem Tag nicht kommen.": (
        "Ich kann am Montag nicht kommen.",
        "An diesem Tag kann ich leider nicht."),
    "Haben Sie einen anderen Termin für mich?": (
        "Kann ich einen anderen Termin haben?",
        "Ich brauche bitte einen neuen Termin."),
    "Ich rufe wegen Ihres Briefs an.": (
        "Ich rufe an wegen Ihrem Brief vom zehnten Januar.",
        "Ich rufe an, weil ich einen Brief von Ihnen habe."),
    "Welche Unterlagen fehlen noch?": (
        "Welche Papiere fehlen denn?",
        "Was fehlt noch?"),
    "Bis wann brauchen Sie die Unterlagen?": (
        "Bis wann muss ich die Unterlagen schicken?",
        "Wie lange habe ich Zeit für die Unterlagen?"),
    "Ich habe eine Frage zu Ihrem Brief.": (
        "Hallo, ich hätte eine Frage zum Brief.",
        "Ich habe Ihren Brief bekommen und habe eine Frage."),
    "Wofür ist die Zahlung?": (
        "Wofür muss ich das bezahlen?",
        "Warum muss ich so viel zahlen?"),
    "Kann ich auch in Raten zahlen?": (
        "Kann ich das in Raten bezahlen?",
        "Ist eine Ratenzahlung möglich?"),
    "Ich habe einen Bescheid von Ihnen bekommen.": (
        "Ich habe Ihren Bescheid bekommen, aber ich verstehe ihn nicht.",
        "Ich habe letzte Woche einen Bescheid erhalten."),
    "Können Sie mir das bitte erklären?": (
        "Könnten Sie mir den Bescheid erklären?",
        "Erklären Sie mir das bitte."),
    "Wer kann mir dabei helfen?": (
        "Wer hilft mir dabei?",
        "Wer kann mir mit dem Brief helfen?"),
}
# What is close to a sentence and says something else.
SOMETHING_ELSE = [
    ("Ich kann an dem Tag nicht kommen.", "Ja, ich kann an dem Tag kommen."),
    ("Ich kann an dem Tag nicht kommen.", "Am Montag kann ich, das ist gut."),
    ("Haben Sie einen anderen Termin für mich?", "Ich habe den Termin vergessen."),
    ("Ich habe einen Brief von Ihnen bekommen.", "Ich habe keinen Brief bekommen."),
    ("Ich habe einen Brief von Ihnen bekommen.", "Ich habe Ihnen einen Brief geschickt."),
    ("Welche Unterlagen fehlen noch?", "Ich habe alle Unterlagen."),
    ("Bis wann brauchen Sie die Unterlagen?", "Ich schicke die Unterlagen morgen."),
    ("Bis wann brauchen Sie die Unterlagen?", "Welche Unterlagen brauchen Sie?"),
    ("Ich habe eine Frage zu Ihrem Brief.", "Nein, ich habe keine Frage."),
    ("Wofür ist die Zahlung?", "Ich habe das schon bezahlt."),
    ("Kann ich auch in Raten zahlen?", "Wann muss ich zahlen?"),
    ("Können Sie mir das bitte erklären?", "Ich kann Ihnen das erklären."),
    ("Wer kann mir dabei helfen?", "Mein Freund kann mir helfen."),
    ("Wer kann mir dabei helfen?", "Ja, danke, auf Wiederhören."),
]
# The other places, and sentences as a model writes them for a learner's own appointment:
# not every way counts here, but most of them do.
ELSEWHERE = {
    "Guten Tag, ich habe einen Termin.": ("Hallo, ich habe um zehn Uhr einen Termin.",),
    "Welche Unterlagen brauchen Sie von mir?": (
        "Welche Papiere brauchen Sie?", "Was brauchen Sie von mir?"),
    "Können Sie das bitte langsamer sagen?": (
        "Können Sie bitte langsamer sprechen?", "Bitte sprechen Sie langsam."),
    "Guten Tag, ich habe eine Einladung bekommen.": (
        "Ich habe von Ihnen eine Einladung gekriegt.",),
    "Ich suche Arbeit als …": (
        "Ich suche eine Arbeit als Verkäuferin.", "Ich möchte als Koch arbeiten."),
    "Können Sie mir das bitte aufschreiben?": (
        "Schreiben Sie mir das bitte auf?", "Kann ich das aufgeschrieben haben?"),
    "Fehlt noch etwas?": ("Fehlen noch Papiere?", "Fehlt etwas?"),
    "Wann bekomme ich Bescheid?": ("Wann bekomme ich eine Nachricht von Ihnen?",),
    "Seit … geht es mir nicht gut.": ("Mir geht es seit Montag nicht gut.",),
    "Wie oft muss ich das nehmen?": (
        "Wie oft am Tag nehme ich die Tabletten?", "Wie viele Tabletten muss ich nehmen?"),
    "Das habe ich nicht verstanden.": ("Entschuldigung, ich verstehe das nicht.",),
    "Ich möchte mein Kind anmelden.": (
        "Ich will meine Tochter anmelden.", "Kann ich mein Kind hier anmelden?"),
    "Wie läuft die Eingewöhnung?": ("Wie ist das mit der Eingewöhnung?",),
    "Was muss mein Kind mitbringen?": ("Was soll mein Sohn mitbringen?",),
    "Wann kann jemand kommen?": ("Wann kommt der Handwerker?",),
    "Ich möchte ein Konto eröffnen.": (
        "Ich will bei Ihnen ein Konto aufmachen.", "Kann ich hier ein Konto eröffnen?"),
    "Was kostet das Konto im Monat?": ("Wie viel kostet das Konto?",),
    "Vielen Dank für die Einladung.": ("Danke, dass Sie mich eingeladen haben.",),
    "Ich habe schon als … gearbeitet.": ("Ich habe drei Jahre als Koch gearbeitet.",),
    "Die Heizung funktioniert seit gestern nicht.": (
        "Seit gestern funktioniert meine Heizung nicht mehr.", "Die Heizung ist kaputt."),
}
SOMETHING_ELSE += [
    ("Guten Tag, ich habe einen Termin.", "Haben Sie einen Termin?"),
    ("Welche Unterlagen brauchen Sie von mir?", "Ich habe keine Unterlagen."),
    ("Guten Tag, hier sind meine Unterlagen.", "Welche Unterlagen meinen Sie?"),
    ("Können Sie mir das bitte aufschreiben?", "Ich schreibe das auf."),
    ("Fehlt noch etwas?", "Ja, da fehlt etwas."),
    ("Seit … geht es mir nicht gut.", "Mir geht es gut, danke."),
    ("Das habe ich nicht verstanden.", "Ja, das habe ich verstanden."),
    ("Ich möchte mein Kind anmelden.", "Mein Kind ist zwei Jahre alt."),
    ("Wann kann jemand kommen?", "Ich kann am Montag nicht kommen."),
    ("Ich möchte ein Konto eröffnen.", "Ich habe schon ein Konto."),
    ("Ich suche Arbeit als …", "Ich habe keine Arbeit."),
]


def _filled_in(sentence: str) -> str:
    """The sentence with something said where it has "…"."""
    for gap, said in (("um … Uhr", "um neun Uhr"), ("Am …", "Am Montag"), ("am …", "am Montag"),
                      ("bis …", "bis Montag"), ("eit …", "eit Montag"), ("in …", "in Köln"),
                      ("für …", "für meine Bank"), ("um …", "um meine Steuer"),
                      ("über …", "über meine Steuer")):
        sentence = sentence.replace(gap, said)
    return sentence.replace("…", "Koch")


def test_every_ready_sentence_has_rules_of_its_own():
    ready = {p.de for s in ALL for p in s.mission.phrases}
    assert ready == set(ANOTHER_WAY) and all(map(is_known, ready))


@pytest.mark.parametrize("sentence", ANOTHER_WAY)
def test_a_ready_sentence_counts_in_other_words_and_nothing_else_does(sentence):
    said = ANOTHER_WAY[sentence]
    assert [x for x in said["right"] if not is_said(sentence, [x])] == []
    assert [x for x in said["wrong"] if is_said(sentence, [x])] == []


@pytest.mark.parametrize("situation", ALL, ids=lambda s: f"{s.id} {s.reason}")
def test_the_ways_we_wrote_count_for_their_own_sentence_alone(situation):
    phrases = [p.de for p in situation.mission.phrases]
    for sentence, ways in zip(phrases, situation.ways, strict=True):
        for way in map(_filled_in, (sentence, *ways)):
            assert [p for p in phrases if is_said(p, [way])] == [sentence], way


@pytest.mark.parametrize("said, asks", [
    ("Was brauchen Sie", True),
    ("Und wann ist das fertig", True),
    ("Kann ich sie gleich mitnehmen", True),
    ("Haben Sie noch einen Platz", True),
    ("Das ist gut, oder?", True),
    ("Melden Sie sich bald bei mir", True),
    ("Ich weiß nicht, was Sie brauchen.", False),
    ("Hier sind die Papiere, damit Sie alles haben.", False),
    ("Ich bin umgezogen.", False),
    ("Wenn Sie wollen.", False),
])
def test_a_question_is_known_without_its_question_mark(said, asks):
    """(The transcript of a call often has none.)"""
    assert any(map(is_asked, clauses(said))) is asks


def test_who_denies_it_does_not_say_it():
    known = "Ich habe meine Karte verloren."
    assert is_heard(known, ["Hallo! Ich habe gestern im Bus meine Karte verloren."])
    assert not is_heard(known, ["Ich habe meine Karte nicht verloren."])
    # What is denied is in the same part of the sentence.
    assert is_heard("Ich möchte gern in Raten zahlen.", [
        "Nein, das geht nicht. Ich möchte gern in Raten zahlen."])
    assert not is_heard("Ich kann nicht alles auf einmal zahlen.", [
        "Kein Problem, ich kann alles auf einmal zahlen."])


def test_a_word_that_is_not_known_can_change_it_all():
    known = "Wann bekomme ich die Karte?"
    assert is_heard(known, ["Und wann bekomme ich dann meine neue Karte?"])
    assert not is_heard(known, ["Wann bekomme ich die PIN für die Karte?"])


@pytest.mark.parametrize("sentence", [p.de for s in ALL if s.letter for p in s.mission.phrases
                                      if "…" not in p.de])
def test_on_the_phone_the_file_number_may_stand_in_any_sentence(sentence):
    said, end = sentence[:-1], sentence[-1]
    assert is_said(sentence, [f"{said} mit dem Aktenzeichen 27-418{end}"])
    assert is_said(sentence, [f"Mein Aktenzeichen ist 27-418. {sentence}"])
    assert not is_said(sentence, ["Mein Aktenzeichen ist 27-418."])


def test_what_they_fill_in_may_be_any_word():
    known = "Das Medikament heißt …"
    assert is_heard(known, ["Es heißt Xarelto."])
    assert not is_heard(known, ["Ich nehme das seit drei Jahren."])  # (nothing filled in)
    assert is_heard("Ich suche Arbeit als …", ["Ich möchte gern als Imker arbeiten."])


@pytest.mark.parametrize("sentence", THE_CHILD)
def test_the_child_may_go_by_its_name(sentence):
    """The screen says "Kind: Jona"; the transcript may write "Noah" for our Noa."""
    for name in (*(p.child for p in PEOPLE), "Noah"):
        assert is_said(sentence, [sentence.replace("mein Kind", name)]), name
    assert not is_said("Hat mein Kind schon Freunde?", ["Wie lange schläft Jona?"])


@pytest.mark.parametrize("sentence, said", [
    (s, said) for s, ways in THEIR_WAY.items() for said in ways])
def test_a_sentence_of_the_letters_counts_in_their_own_words(sentence, said):
    assert is_said(sentence, ["Guten Tag, hier ist Mia.", said])


@pytest.mark.parametrize("sentence", [
    "Ist das möglich?",
    "Geht das?",
    "Wir wohnen zu dritt. Können Sie mir sagen, wie das berücksichtigt wird?",
    "Wir wohnen zu dritt und möchten wissen, wie der Rundfunkbeitrag für uns gilt.",
])
def test_whatever_is_written_for_them_can_be_counted(sentence):
    """As a real model wrote them (30 December): said word for word they counted for nothing."""
    assert says(sentence, ["Guten Tag, hier ist Mia. Ich rufe wegen Ihres Briefs an.", sentence])
    assert not says(sentence, ["Guten Tag, wie geht es Ihnen?", "Ja, das geht.", "Danke!"])


@pytest.mark.parametrize("said", ["Geht das?", "Wäre das denn möglich?", "Ist das auch möglich?"])
def test_small_words_say_it_when_nothing_else_is_there(said):
    assert says("Ist das möglich?", [said])


def test_elsewhere_most_ways_count():
    ways = [(s, said) for s, all_of_them in ELSEWHERE.items() for said in all_of_them]
    counted = [says(s, [said]) for s, said in ways]
    assert sum(counted) >= 0.75 * len(ways)


@pytest.mark.parametrize("sentence, said", SOMETHING_ELSE)
def test_what_says_something_else_does_not_count(sentence, said):
    assert not says(sentence, [said])


def test_each_sentence_counts_as_it_is_and_alone():
    """Word for word it is the sentence, and no other one of the three."""
    for situation in ALL:
        for n, phrase in enumerate(situation.mission.phrases):
            kept = result_kept(uuid4(), situation, situation.mission, [_filled_in(phrase.de)], 70,
                               round=1, over=False)
            assert kept["used"] == [n], (situation.id, phrase.de)


def test_our_own_answer_to_a_surprise_is_none_of_the_sentences():
    """"Kein Problem. Ich warte gern." once was "Mir geht es gut." """
    texts = json.loads((Path(situations.__file__).parent / "reasons.json").read_text("utf-8"))
    answers = [_filled_in(s[key]["de"]) for s in texts["surprises"]
               for key in ("say", "say_phone") if key in s]
    assert len(answers) == 9
    for situation in ALL:
        for phrase in situation.mission.phrases:
            for answer in answers:
                assert not is_said(phrase.de, [answer]), (situation.id, phrase.de, answer)


def test_what_was_said_apart_is_no_sentence():
    assert not says("Kann ich auch in Raten zahlen?", ["Wie viele Raten?", "Ich will zahlen."])
    assert not says("Ich rufe wegen Ihres Briefs an.", [
        "Ich habe Ihren Brief gelesen. Der Termin passt mir. Ich rufe morgen wieder an."])


def test_only_a_rehearsal_counts_so_kindly():
    """The course's phrase is what is learned there: it counts nearly word for word."""
    turns = ["Ich rufe wegen dem Termin am Montag an.", "Ich brauche einen neuen Termin.",
             "Am Montag muss ich leider arbeiten."]
    letter = named("brief_termin", "nicht_kommen")
    assert result_kept(uuid4(), letter, letter.mission, turns, 70, round=1,
                       over=False)["used"] == [0, 1, 2]
    assert result_of(letter.mission, turns, 70)["used"] == []
