"""After a role play of B1 the card shows which of its three things the learner got across.
Whoever speaks at that level rarely says a sentence as it stands in the unit: each is tried
out here with natural ways to say it, and with sentences that are about the same thing and
don't say it. A new unit after A2 brings its own."""

import pytest

from app.core.course import BEGINNERS
from app.grammar.drafts import units
from app.live.unit_result import got_across
from app.live.unit_ways import WAYS
from app.topics.content import topics as authored

TRIED = {
    "Ich habe noch eine Frage zu …": {
        "right": [
            "Ich habe noch eine Frage zu den Nebenkosten.",
            "Ich hätte noch eine Frage zur Kaution.",
            "Das klingt gut, aber ich hätte da noch ein paar Fragen.",
            "Dann habe ich noch eine Frage: Was ist bei den Nebenkosten dabei?",
            "Ich habe da noch zwei Fragen zum Vertrag.",
            "Darf ich Sie noch etwas zu den Nebenkosten fragen?",
            "Kann ich noch etwas fragen? Es geht um die Kündigung.",
            "Kann ich kurz etwas fragen?",
            "Eine Frage noch zur Kaution.",
            "Ich wollte noch etwas zur Kaution fragen.",
            "Ich wüsste gern noch, was in den Nebenkosten ist.",
            "Ich möchte noch wissen, wie das mit der Kündigung ist.",
        ],
        "wrong": [
            "Ich habe keine Fragen mehr.",
            "Nein, ich habe keine Frage.",
            "Haben Sie noch Fragen?",
            "Haben Sie vielleicht noch eine Frage an mich?",
            "Das Fenster ist kaputt.",
            "Ich möchte unterschreiben.",
            "Da muss ich noch meine Frau fragen.",
            "Das ist kein Problem.",
        ],
    },
    "Vorher wäre es mir lieber, weil …": {
        "right": [
            "Vorher wäre es mir lieber, weil ich tagsüber arbeite.",
            "Mir wäre es lieber, wenn das vorher gemacht wird.",
            "Es wäre mir lieber, wenn Sie das vor dem Einzug reparieren.",
            "Ich hätte es lieber vorher, weil ich nachher keine Zeit habe.",
            "Mir wäre vorher lieber, denn tagsüber ist niemand da.",
            "Lieber vorher, weil ich den ganzen Tag arbeite.",
            "Vor dem Einzug wäre es besser für mich, weil ich tagsüber nicht da bin.",
            "Könnten Sie es bitte vorher reparieren? Ich bin tagsüber bei der Arbeit.",
            "Können Sie das Fenster vielleicht vor Samstag reparieren?",
            "Ich möchte aber, dass das Fenster vorher repariert wird.",
            "Das Fenster muss repariert sein, bevor ich einziehe.",
            "Geht das nicht vorher?",
            "Kann der Handwerker nicht früher kommen? Ich arbeite tagsüber.",
            "Nachher ist schlecht für mich, weil ich tagsüber arbeite.",
            "Nach dem Einzug ist schwierig, da bin ich nie zu Hause.",
        ],
        "wrong": [
            "Nachher ist es mir lieber.",
            "Vorher oder nachher, das ist mir egal.",
            "Ja, nach dem Einzug ist in Ordnung.",
            "Lieber nachher, vorher habe ich keine Zeit.",
            "Ich trinke lieber Tee.",
            "Vorher war das Fenster nicht kaputt.",
            "War das Fenster vorher auch schon kaputt?",
            "Ich möchte lieber eine andere Wohnung.",
            "Kann ich vorher noch die Küche sehen?",
            "Muss ich die Kaution vorher bezahlen?",
            "Können Sie das Fenster reparieren?",
            "Ich arbeite tagsüber.",
        ],
    },
    "Könnten Sie das in den Vertrag schreiben?": {
        "right": [
            "Könnten Sie das in den Vertrag schreiben?",
            "Können Sie das bitte in den Mietvertrag schreiben?",
            "Schreiben Sie das bitte in den Vertrag.",
            "Ich möchte, dass das im Vertrag steht.",
            "Kann das im Vertrag stehen?",
            "Das muss aber im Vertrag stehen.",
            "Kann das in den Vertrag geschrieben werden?",
            "Können wir das schriftlich festhalten?",
            "Könnten wir das schriftlich machen?",
            "Geht das nicht auch schriftlich?",
            "Ich hätte das gern schriftlich.",
            "Könnten Sie mir das schriftlich geben?",
            "Mir wäre es lieber, wenn wir das schriftlich haben.",
            "Können wir das in den Mietvertrag aufnehmen?",
            "Könnten Sie das noch dazuschreiben?",
            "Schreiben Sie es bitte noch dazu?",
            "Bitte notieren Sie das im Vertrag.",
            "Können Sie das bitte aufschreiben?",
        ],
        "wrong": [
            "Wo steht das im Vertrag?",
            "Was steht im Vertrag?",
            "Das steht schon im Vertrag.",
            "Ich unterschreibe den Vertrag.",
            "Wann kann ich den Vertrag unterschreiben?",
            "Ich habe den Vertrag gelesen.",
            "Das müssen Sie nicht in den Vertrag schreiben.",
            "Können Sie mir eine E-Mail schreiben?",
            "Ich schreibe es mir auf.",
            "Das brauche ich nicht schriftlich.",
        ],
    },
}


def _after_a2() -> list[str]:
    """The sentences of every unit after A2: of those that are live, and of those that wait."""
    found = [*authored(), *(u.content() for u in units())]
    return [p.de for t in found if t.course and t.course.mission and t.level not in BEGINNERS
            for p in t.course.mission.phrases]


@pytest.mark.parametrize("sentence", TRIED)
def test_what_says_the_same_counts_and_what_does_not_does_not(sentence):
    tried = TRIED[sentence]
    assert [x for x in tried["right"] if not got_across(sentence, [x])] == []
    assert [x for x in tried["wrong"] if got_across(sentence, [x])] == []


@pytest.mark.parametrize("sentence", TRIED)
def test_it_counts_in_the_middle_of_a_long_turn(sentence):
    before, after = "Ja, das verstehe ich.", "Das ist sehr nett von Ihnen."
    for said in TRIED[sentence]["right"]:
        assert got_across(sentence, ["Guten Tag.", f"{before} {said} {after}"]), said


def test_one_sentence_does_not_count_for_another():
    """(What says two things in one go is said in two sentences here.)"""
    for sentence, tried in TRIED.items():
        for other in TRIED.keys() - {sentence}:
            assert [x for x in tried["right"] if got_across(other, [x])] == [], (sentence, other)


def test_every_sentence_after_a2_is_tried_out():
    assert set(_after_a2()) <= set(TRIED)
    for sentence, tried in TRIED.items():
        assert min(len(tried["right"]), len(tried["wrong"])) >= 8, sentence


def test_no_way_is_left_from_a_sentence_that_was_changed():
    assert set(WAYS) <= set(_after_a2())
