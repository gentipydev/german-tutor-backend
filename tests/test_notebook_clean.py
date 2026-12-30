"""The written conversation by rules (app/notebook/clean.py, sentences.py): one test for each
thing that has to go, and for what must stay. All sentences are made up."""

import pytest

from app.notebook.clean import Line, clean, neighbours, still_there
from app.notebook.marks import words
from app.notebook.sentences import begins, ended, is_question, may_go_on, sentences
from app.sessions.transcript import Turn

T, L = "tutor", "learner"


def talk(*said: tuple) -> list[Turn]:
    """(who, text), each a second after the one before; or (who, text, seconds after it)."""
    turns, now = [], 0.0
    for seq, (who, text, *after) in enumerate(said):
        start = now + (after[0] if after else 1.0)
        now = start + 0.3 * len(text.split())
        turns.append(Turn(seq, who, text, int(start * 1000), int(now * 1000)))
    return turns


def read(*said: tuple, marked: tuple[str, ...] = ()) -> list[str]:
    return [f"{'E' if x.speaker == T else 'L'}: {x.text}" for x in clean(talk(*said), marked)]


# ---- What has to go -------------------------------------------------------------------------

def test_a_sentence_cut_up_by_the_other_voice_is_whole_again():
    assert read((T, "Und wie findest du die Arbeit?"), (L, "Die Arbeit ist gut für"),
                (T, "Ja,", 0), (L, "meine Familie", 0), (T, "das verstehe ich.", 0)) == [
        "E: Und wie findest du die Arbeit?",
        "L: Die Arbeit ist gut für meine Familie.",
        "E: Ja, das verstehe ich."]


def test_a_noun_after_the_other_voice_belongs_to_the_sentence():
    # In German a capital letter says nothing here.
    assert read((L, "Ich wohne in"), (T, "Aha", 0.2), (L, "Hamburg", 0.2), (T, ".", 0)) == [
        "L: Ich wohne in Hamburg.", "E: Aha."]


def test_a_word_cut_in_two_is_one_word():
    assert read((L, "Ich kaufe im Super"), (T, "Ja,", 0), (L, "markt ein", 0),
                (T, "genau.", 0)) == ["L: Ich kaufe im Supermarkt ein.", "E: Ja, genau."]
    # Known from the talk itself, or no word at all by itself.
    assert read((T, "Das ist die Wasserflasche."), (L, "Die Wasser"), (T, "Mhm.", 0),
                (L, "flasche", 0))[1] == "L: Die Wasserflasche."
    assert read((L, "Tsch"), (T, "Tschüss!", 0), (L, "üss", 0)) == ["L: Tschüss.", "E: Tschüss!"]


def test_a_sign_alone_goes_to_its_sentence():
    assert read((T, "Ich habe Notizen"), (L, "Was", 0.5), (T, ":", 0), (L, "steht da", 0.2),
                (T, "deine neuen Wörter.", 0.4)) == [
        "E: Ich habe Notizen: deine neuen Wörter.", "L: Was steht da?"]
    assert read((T, "Wo wohnst du?"), (L, "."), (T, "Bist du müde?", 9)) == [
        "E: Wo wohnst du? Bist du müde?"]


def test_two_lines_of_the_same_speaker_are_one():
    assert read((L, "Ich mag Tee"), (T, "."), (L, "Kaffee mag ich auch", 9)) == [
        "L: Ich mag Tee. Kaffee mag ich auch."]
    lines = [Line((1,), T, "Hallo!"), Line((2, 4), T, "Wie geht es?"), Line((3,), L, "Gut.")]
    assert neighbours(lines) == [Line((1, 2, 4), T, "Hallo! Wie geht es?"), Line((3,), L, "Gut.")]


def test_what_was_begun_twice_stands_there_once():
    assert read((L, "Wie sagt, Wie sage ich das")) == ["L: Wie sage ich das?"]
    assert read((L, "Was für"), (T, "Ja?"), (L, "Du hast viele Bücher", 6)) == [
        "L: Was für …", "E: Ja?", "L: Du hast viele Bücher."]  # (the tutor has answered it)
    assert read((L, "Was für"), (T, "."), (L, "Du hast viele Bücher", 6)) == [
        "L: Du hast viele Bücher."]
    assert read((L, "Wo ist Ich suche den Bahnhof")) == ["L: Ich suche den Bahnhof."]
    assert read((L, "Was Ich verstehe nicht")) == ["L: Was? Ich verstehe nicht."]
    assert read((L, "Ich möchte ich möchte einen Tee")) == ["L: Ich möchte einen Tee."]
    assert read((L, "Ich kann... also ich will einen Tee")) == ["L: Also ich will einen Tee."]


def test_a_sentence_of_the_tutors_that_stops_goes():
    assert read((T, "Sehr gut. Möchtest du jetzt eine kleine"), (L, "Eine Frage bitte")) == [
        "E: Sehr gut.", "L: Eine Frage bitte."]
    assert read((T, "Das ist richtig. Sollen wir als Nächstes …"), (L, "Ja"))[0] == (
        "E: Das ist richtig.")
    # It was all he said, and they react to it: so it can be read that he was interrupted.
    assert read((T, "Am Abend kann man in der Stadt schön"), (L, "Stopp, zu schnell")) == [
        "E: Am Abend kann man in der Stadt schön …", "L: Stopp, zu schnell."]
    assert read((T, "Magst du"), (L, "Ich gehe jetzt")) == ["L: Ich gehe jetzt."]


def test_a_sentence_the_tutor_broke_off_to_say_another_one_goes():
    # He was talked over and began anew: no question mark makes a sentence of the first one.
    assert read((T, "Kein Problem. Trinkst du lieber Kaffee oder"), (L, "Moment", 0.2),
                (T, "Ja, gern. Was möchtest du sagen?", 0)) == [
        "E: Kein Problem. Ja, gern. Was möchtest du sagen?", "L: Moment."]
    assert read((T, "Magst du"), (L, "Moment", 0.2), (T, "Ja, bitte?", 0)) == [
        "E: Ja, bitte?", "L: Moment."]
    # What he only paused in is one sentence, and "Genau" was all of it.
    assert read((T, "Trinkst du lieber Kaffee oder"), (L, "Moment", 0.2), (T, "Tee?", 0))[0] == (
        "E: Trinkst du lieber Kaffee oder Tee?")
    assert read((T, "Genau"), (L, "Ja", 0.2), (T, "Und was trinkst du?", 0))[0] == (
        "E: Genau. Und was trinkst du?")


def test_a_sentence_the_learner_talked_over_goes():
    assert read((T, "Im Sommer fahren viele ans Meer. Am Abend ..."),
                (L, "Ja, ja. Wir fahren nach Italien", 1)) == [
        "E: Im Sommer fahren viele ans Meer.", "L: Ja, ja. Wir fahren nach Italien."]
    # It was for them to go on with: they do, or need their time.
    for said, after in (("Gestern war ich im Kino", 1), ("Ich weiß es nicht", 6)):
        assert read((T, "Sag den Satz noch einmal. Gestern ..."), (L, said, after))[0] == (
            "E: Sag den Satz noch einmal. Gestern …")
    assert read((T, "Sag es so: Am Abend ..."), (L, "Das kann ich nicht", 1))[0] == (
        "E: Sag es so: Am Abend …")


def test_what_only_looks_cut_stays():
    assert read((T, "Danke dir,"), (L, "Bitte"))[0] == "E: Danke dir."
    assert read((T, "Bei Bewegung fragt man: „wohin“"), (L, "Aha"))[0] == (
        "E: Bei Bewegung fragt man: „wohin“.")
    assert read((T, "Sag mal: Gestern …"), (L, "Gestern war ich zu Hause"))[0] == (
        "E: Sag mal: Gestern …")


def test_fillers_and_stutter_go():
    assert read((L, "Ähm, ich habe, äh, zwei Kinder. Hm, ja, ähm, ich glaube")) == [
        "L: Ich habe zwei Kinder. Ja, ich glaube."]
    assert read((L, "Ich komme aus... aus Polen")) == ["L: Ich komme aus Polen."]
    assert read((L, "Ich habe... einen Hund... und eine Katze")) == [
        "L: Ich habe einen Hund und eine Katze."]
    assert read((T, "B-Bogdan lernt Deutsch.")) == ["E: Bogdan lernt Deutsch."]
    assert read((T, "Und du?"), (L, "Ähm"), (T, "Kein Problem.")) == ["E: Und du? Kein Problem."]
    assert read((T, "Kaffee?"), (L, "Mhm")) == ["E: Kaffee?", "L: Mhm."]  # that is a yes


def test_that_the_tutor_listened_is_no_line():
    assert read((L, "Ich war in Bonn."), (T, "Mhm."), (L, "Und dann in Kiel.")) == [
        "L: Ich war in Bonn. Und dann in Kiel."]
    assert read((L, "Ist das richtig"), (T, "Mhm."), (L, "Gut")) == [
        "L: Ist das richtig?", "E: Mhm.", "L: Gut."]


def test_a_voice_nobody_could_make_out_is_no_line():
    assert read((T, "Und du?"), (L, "..."), (T, "Sag es bitte noch einmal.")) == [
        "E: Und du? Sag es bitte noch einmal."]
    assert read((T, "Was magst du?"), (L, "... Musik"))[1] == "L: Musik."
    assert read((L, "Kannst du [laughter ]mir helfen")) == ["L: Kannst du mir helfen?"]
    assert read((T, "Und du?"), (L, "[cough]"), (T, "Bist du krank?")) == [
        "E: Und du? Bist du krank?"]


def test_a_slow_sentence_is_one():
    assert read((L, "Am Wochenende... Ich bin... zu Hause geblieben")) == [
        "L: Am Wochenende ich bin zu Hause geblieben."]
    assert read((L, "Das weiß ich nicht... Vielleicht morgen")) == [
        "L: Das weiß ich nicht. Vielleicht morgen."]


@pytest.mark.parametrize("looking", [
    "Moment, ich schaue kurz in meine Notizen.", "Ich schau kurz nach.", "Einen Moment.",
    "Gute Frage, ich schaue kurz.", "Ich prüfe kurz.", "Let me check my notes.",
    "Mhm, ich schaue kurz in meine Notizen, okay?", "Ja, einen Moment bitte."])
def test_looking_something_up_goes(looking):
    assert read((L, "Was haben wir gelernt"), (T, f"{looking} Du hast Farben gelernt.")) == [
        "L: Was haben wir gelernt?", "E: Du hast Farben gelernt."]


def test_unless_they_ask_about_it():
    assert read((T, "Ich schaue kurz in meine Notizen. Es sind drei."), (L, "Welche Notizen")) == [
        "E: Ich schaue kurz in meine Notizen. Es sind drei.", "L: Welche Notizen?"]


def test_technical_talk_goes():
    assert read((T, "Was kochst du gern? Bogdan, bist du noch da? Möchtest du Hilfe?"),
                (L, "Ja, ich bin noch da. Ich koche gern Suppe")) == [
        "E: Was kochst du gern?", "L: Ich koche gern Suppe."]
    assert read((T, "Was kochst du gern? Bist du noch da, Mia? Brauchst du Hilfe?"),
                (L, "Ja, ich bin noch da. Suppe")) == ["E: Was kochst du gern?", "L: Suppe."]
    for help_ in ("und möchtest du Hilfe?", "oder brauchst du etwas Hilfe?",
                  "und soll ich dir helfen?"):
        assert read((T, f"Was kochst du gern? Bist du noch da, {help_}"),
                    (L, "Ja, ich bin noch da. Das ist schwer")) == [
            "E: Was kochst du gern?", "L: Das ist schwer."]
    assert read((L, "Ich mag Fisch Emma, kannst du mich hören"),
                (T, "Ja, ich höre dich. Welchen Fisch magst du?")) == [
        "L: Ich mag Fisch.", "E: Welchen Fisch magst du?"]
    assert read((T, "Ah, du bist wieder da! Kannst du deinen letzten Satz noch einmal sagen?"),
                (L, "Das Internet war kurz weg. Ich wohne in Bonn")) == ["L: Ich wohne in Bonn."]


def test_a_microphone_that_was_off_goes_with_what_is_said_to_it():
    assert read((L, "Entschuldigung, mein Mikrofon war aus"),
                (T, "Macht nichts, alles gut. Sag einfach, was du sagen wolltest."),
                (L, "Ich mag Musik")) == ["L: Ich mag Musik."]
    # The answer is about something else: both stay.
    assert read((L, "Mein Handy ist kaputt"), (T, "Oh, brauchst du ein neues?")) == [
        "L: Mein Handy ist kaputt.", "E: Oh, brauchst du ein neues?"]


def test_words_said_while_looking_for_the_next_ones_go():
    assert read((T, "Du brauchst drei Dinge: zum Beispiel, ja, nur: Milch, Eier und Mehl.")) == [
        "E: Du brauchst drei Dinge, zum Beispiel: Milch, Eier und Mehl."]
    assert read((T, "Sag es so: Ja, gern.")) == ["E: Sag es so: Ja, gern."]


def test_talk_that_only_sounds_technical_stays():
    assert read((L, "Mein Internet war gestern weg. Das war schön"),
                (T, "Fast! Kannst du den Satz noch einmal sagen?")) == [
        "L: Mein Internet war gestern weg. Das war schön.",
        "E: Fast! Kannst du den Satz noch einmal sagen?"]
    assert read((L, "Kannst du mich hören"), (T, "Was möchtest du sagen?"))[0] == (
        "L: Kannst du mich hören?")  # nobody has answered it: it was a real problem


def test_what_was_said_again_after_the_line_was_gone_stands_there_once():
    assert read((T, "Trinkst du lieber Tee oder Kaffee? Da bin ich wieder! "
                    "Trinkst du lieber Tee oder Kaffee?")) == [
        "E: Trinkst du lieber Tee oder Kaffee?"]
    assert read((T, "Schön. Und was machst du am Abend? Du bist wieder da. Das konntest du nicht "
                    "hören: Schön. Und was machst du am Abend?")) == [
        "E: Schön. Und was machst du am Abend?"]
    assert read((T, "Möchtest du singen oder lieber tanzen? Du bist zurück. "
                    "Möchtest du singen oder lieber tanzen?")) == [
        "E: Möchtest du singen oder lieber tanzen?"]
    assert read((T, "Im Süden regnet es oft – im Mai. Du bist wieder da. "
                    "Im Süden regnet es oft, im Mai: Magst du Regen?")) == [
        "E: Im Süden regnet es oft, im Mai: Magst du Regen?"]
    # To say it once more is an exercise, too.
    assert read((T, "Fast! Ich gehe nach Hause. Nochmal bitte: Ich gehe nach Hause.")) == [
        "E: Fast! Ich gehe nach Hause. Nochmal bitte: Ich gehe nach Hause."]


def test_a_question_asked_once_more_in_simpler_words_stands_there_once():
    # In a silence the tutor is told to make it easier.
    assert read((T, "Und ist der Garten hinter dem Haus groß oder klein?"),
                (T, "Ist der Garten groß oder klein?", 14), (L, "Er ist klein")) == [
        "E: Und ist der Garten hinter dem Haus groß oder klein?", "L: Er ist klein."]
    assert read((T, "Ist der Schnee-Mann für dich lustig oder nicht lustig? "
                    "Ist das lustig oder nicht lustig für dich?")) == [
        "E: Ist der Schnee-Mann für dich lustig oder nicht lustig?"]
    for said in ("Trinkst du gern Tee am Abend? Und trinkst du am Abend gern Milch?",
                 "Gehst du gern ins Kino? Oder gehst du lieber spazieren?",
                 "Kochst du oft? Was kochst du?"):
        assert read((T, said)) == [f"E: {said}"]


def test_goodbyes_once_each_at_the_end():
    assert read((L, "Tschüss, Emma. Bis morgen. Ach, ich habe noch eine Frage"), (T, "Tschüss!"),
                (L, "Was heißt Brot", 6), (T, "Brot isst man. Bis dann, tschüss!"),
                (L, "Danke, tschüss")) == [
        "L: Ach, ich habe noch eine Frage. Was heißt Brot?",
        "E: Brot isst man. Bis dann, tschüss!", "L: Danke, tschüss."]
    # What stands together in the last line stays together.
    assert read((L, "Tschüss"), (T, "Tschüss, Bogdan! Bis bald."))[1] == (
        "E: Tschüss, Bogdan! Bis bald.")


def test_a_goodbye_they_talk_about_stays():
    assert read((T, "Es war schön. Tschüss!"), (L, "Wieso sagst du jetzt schon Tschüss"),
                (T, "Entschuldige! Tschüss, Bogdan.")) == [
        "E: Es war schön. Tschüss!", "L: Wieso sagst du jetzt schon Tschüss?",
        "E: Entschuldige! Tschüss, Bogdan."]


def test_missing_signs_are_set():
    assert read((L, "Was bedeutet „bald"), (T, "\"Bald\" heißt soon .")) == [
        "L: Was bedeutet „bald“?", "E: „Bald“ heißt soon."]
    assert read((L, "Ich heiße Bogdan"), (T, "Schön , Bogdan !")) == [
        "L: Ich heiße Bogdan.", "E: Schön, Bogdan!"]
    assert read((L, "Ich lerne heute Und morgen nicht Aber warum")) == [
        "L: Ich lerne heute. Und morgen nicht. Aber warum?"]
    assert read((L, "Wenn ich Zeit habe, Dann lese ich")) == [
        "L: Wenn ich Zeit habe, dann lese ich."]
    assert read((L, "Ich arbeite viel"), (T, "Gut,", 0), (L, "aber ich bin müde", 0))[0] == (
        "L: Ich arbeite viel, aber ich bin müde.")


# ---- What must stay ------------------------------------------------------------------------------

def test_whether_somebody_is_still_looking_for_the_next_word():
    """(While they speak: the call's guard asks, app/live/guard.py.)"""
    for text in ("Heute Abend telefoniere ich mit", "Ich lerne nicht viel, weil", "Ich möchte",
                 "Mein Bruder er ist Arzt in", "Ja. Am Abend ich", "Gut, aber,", "Ähm", ""):
        assert may_go_on(text), text
    for text in ("Olena fährt jeden Tag Rad", "Mit meiner Nachbarin", "Nein, danke. Ich nehme Tee",
                 "Ich rufe dich an.", "Gestern", "Weil ich müde war?"):
        assert not may_go_on(text), text


def test_a_mistake_is_never_corrected_and_never_lost():
    said = "ich ich habe gegangen"
    assert read((L, "Gestern ich ich habe gegangen nach Hause"), marked=(said,)) == [
        "L: Gestern ich ich habe gegangen nach Hause."]
    assert read((L, "Gestern ich ich habe gegangen nach Hause")) == [
        "L: Gestern ich habe gegangen nach Hause."]
    # Not even in a sentence that would go.
    assert read((T, "Bist du noch da?"), (L, "Ja, ich bin noch da."),
                marked=("ich bin noch da",)) == ["L: Ja, ich bin noch da."]


def test_a_mistake_stays_in_one_sentence():
    """Made two sentences of, nothing would be wrong with it (2026-12-26)."""
    assert still_there(["Am Montag, ich arbeite"], "Am Montag, ich arbeite.",
                       "Am Montag, ich arbeite.")
    assert not still_there(["Am Montag, ich arbeite"], "Am Montag, ich arbeite.",
                           "Am Montag. Ich arbeite.")
    assert still_there(["Am Montag ich arbeite"], "Am Montag. Ich arbeite.",
                       "Am Montag. Ich arbeite.")  # it stood in two before


def test_no_letter_is_new():
    raw = talk((L, "Ich hab"), (T, "Ja", 0), (L, "e eine Kat", 0), (T, ",", 0), (L, "ze", 0),
               (T, "schön. Und einen", 0), (L, "Nein, keinen Hund"), (T, "Aha."))
    before = "".join(w for t in raw for w, _, _ in words(t.text) if t.speaker == L)
    after = "".join(w for x in clean(raw) for w, _, _ in words(x.text) if x.speaker == L)
    assert after == before


def test_a_line_says_which_stored_lines_it_was_made_of():
    lines = clean(talk((L, "Das ist"), (T, "Ja", 0), (L, "mein Haus", 0), (T, ".", 0),
                       (L, "Und du", 9)))
    assert [(x.seq, x.seqs, x.speaker) for x in lines] == [
        (0, (0, 2), L), (1, (1, 3), T), (4, (4,), L)]


def test_it_works_without_times_and_without_lines():
    turns = [Turn(0, L, "Ich mag"), Turn(1, T, "Ja,"), Turn(2, L, "deine Stadt"),
             Turn(3, T, "schön."), Turn(4, "system", "x"), Turn(5, L, "")]
    assert [x.text for x in clean(turns)] == ["Ich mag deine Stadt.", "Ja, schön."]
    assert clean([]) == []


# ---- German sentences ------------------------------------------------------------------------------

@pytest.mark.parametrize("asked", [
    "Was ist das", "Okay, wie heißt du", "Kannst du mir helfen", "Bin ich gut", "Weißt du das noch",
    "Ich mag Tee, oder", "Warte kurz, was kostet das", "Entschuldigung, eine Frage: Wo ist Berlin",
    "Nicht so, Emma, kannst du das noch einmal sagen", "Welches Buch liest du", "Ist das richtig",
    "Wie sagt man „bread“ auf Deutsch", "How do you say bread"])
def test_what_was_asked(asked):
    assert is_question(asked) and ended(asked).endswith("?")


@pytest.mark.parametrize("told", [
    "Ich heiße Bogdan", "Weiß ich nicht", "Das kann ich auch", "Fangen wir an", "Ja, kenne ich",
    "Dann war ich müde", "Also bin ich nach Hause gegangen",
    "Was ich mag, ist Tee", "Ich weiß, wo du wohnst", "Wenn ich Zeit habe, kannst du kommen",
    "Wie gesagt, gern"])
def test_what_was_not_asked(told):
    assert not is_question(told) and ended(told).endswith(".")


def test_where_a_sentence_ends():
    assert sentences("Am 24. Dezember um z. B. acht. Gut! Und du?") == [
        "Am 24. Dezember um z. B. acht.", "Gut!", "Und du?"]
    assert sentences("Ich bin 31. Und du?") == ["Ich bin 31.", "Und du?"]
    assert ended("Ich fahre mit dem Bus und") == "Ich fahre mit dem Bus und …"
    assert ended("Ich stehe um sieben auf") == "Ich stehe um sieben auf."


def test_what_begins_one():
    assert begins("Und jetzt") and begins("Emma, hör mal") and begins("Danke, gut")
    assert not begins("Hallo sagen") and not begins("Haus") and not begins("und")
    assert not begins("Sie kommen")  # (or it is the polite "Sie")
