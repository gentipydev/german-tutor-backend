"""Whether what a learner said counts as one of the rehearsal's three sentences: also in
their own words, and never when it says something else."""

from uuid import uuid4

import pytest

from app.appointments.kept import result_kept
from app.appointments.said import says
from app.appointments.situations import BY_ID, LETTERS, SITUATIONS
from app.live.mission import result_of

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


@pytest.mark.parametrize("sentence, said", [
    (s, said) for s, ways in THEIR_WAY.items() for said in ways])
def test_a_sentence_of_the_letters_counts_in_their_own_words(sentence, said):
    assert says(sentence, ["Guten Tag, hier ist Mia.", said])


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
    for situation in (*SITUATIONS, *LETTERS):
        sentences = [p.de for p in situation.mission.phrases]
        for n, sentence in enumerate(sentences):
            said = sentence.replace("…", "Montag" if "Seit" in sentence else "Koch")
            kept = result_kept(uuid4(), situation, situation.mission, [said], 70)
            assert kept["used"] == [n], (situation.id, sentence)


def test_what_was_said_apart_is_no_sentence():
    assert not says("Kann ich auch in Raten zahlen?", ["Wie viele Raten?", "Ich will zahlen."])
    assert not says("Ich rufe wegen Ihres Briefs an.", [
        "Ich habe Ihren Brief gelesen. Der Termin passt mir. Ich rufe morgen wieder an."])


def test_only_a_rehearsal_counts_so_kindly():
    """The course's phrase is what is learned there: it counts nearly word for word."""
    turns = ["Ich rufe an, weil ich einen Brief von Ihnen habe.", "Ich brauche einen neuen Termin.",
             "Am Montag kann ich nicht kommen."]
    letter = BY_ID["brief_termin"]
    assert result_kept(uuid4(), letter, letter.mission, turns, 70)["used"] == [1, 2]
    assert result_of(letter.mission, turns, 70)["used"] == []
