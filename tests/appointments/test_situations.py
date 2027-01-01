"""The eight places and the four letters with their thirty-six reasons, as we wrote them: each passes
the check its personal version has to pass, and each fact and each paper says where it comes from."""

import re
from datetime import UTC, date, datetime
from urllib.parse import urlparse

import pytest

from app.appointments.check import LONGEST, problems
from app.appointments.situations import (
    ASK_FIRST,
    BY_ID,
    GENERAL,
    LETTERS,
    NOT_UNDERSTOOD,
    NOT_UNDERSTOOD_PHONE,
    PEOPLE,
    PHONE_HELLO,
    REASONS,
    SHOW,
    SITUATIONS,
    SURPRISES,
    every,
    like,
    named,
    offered,
    played,
)
from app.facts.models import new_fact
from app.learners.schemas import CefrLevel
from app.live.mission import fold, uses
from app.notebook.marks import words as marked

# Who may tell us a fact.
OFFICIAL = {
    "www.gesetze-im-internet.de", "www.arbeitsagentur.de", "gesund.bund.de",
    "www.bayernportal.de", "www.service.bremen.de", "web1.karlsruhe.de",
    "www.verbraucherzentrale.de", "www.berliner-mieterverein.de", "www.115.de", "www.bamf.de",
    "bmgev.de", "stadt.muenchen.de", "www.anerkennung-in-deutschland.de", "www.bafin.de",
    "www.berlin.de", "www.bmas.de", "www.bmbfsfj.bund.de", "www.bonn.de",
    "www.bundesgesundheitsministerium.de", "www.bundesjustizamt.de", "www.bva.bund.de",
    "www.polizei-beratung.de", "www.regierung.mittelfranken.bayern.de", "www.sperr-notruf.de",
    "www.stadt-koeln.de", "www.test.de",
}
PLACES = (*SITUATIONS, *LETTERS)
OFFERED = tuple(s for p in PLACES for s in REASONS[p.id])
ALL = tuple(s for p in PLACES for s in every(p.id))
_DU = re.compile(r"\b(?:du|dich|dir|dein\w*)\b", re.IGNORECASE)


def _name(s):
    return f"{s.id}.{s.reason}"


def test_the_eight_places():
    assert [s.id for s in SITUATIONS] == ["buergeramt", "jobcenter", "auslaenderbehoerde", "arzt", "kita",
                           "vermieter", "bank", "vorstellungsgespraech"]
    assert {s.id for s in SITUATIONS if s.sensitive} == {"jobcenter", "auslaenderbehoerde",
                                                         "arzt"}
    assert not any(s.letter for s in SITUATIONS)


def test_the_four_letters():
    assert [s.id for s in LETTERS] == ["brief_termin", "brief_unterlagen", "brief_zahlung",
                                       "brief_bescheid"]
    # What a letter says is never kept, and what is kept is the same for each.
    assert all(s.letter and s.sensitive for s in LETTERS)
    assert {s.fact_de for s in LETTERS} == {"Anruf wegen eines Briefs"}
    assert like(LETTERS[0]) == [s.id for s in LETTERS]
    assert like(BY_ID["bank"]) == [s.id for s in SITUATIONS]
    assert len(BY_ID) == len(PLACES)


def test_thirty_six_reasons_and_a_general_version_for_each_place():
    assert len(OFFERED) == 36 and all(len(REASONS[p.id]) == 3 for p in PLACES)
    for p in PLACES:
        assert p.reason == GENERAL and every(p.id)[-1] is p
        for s in REASONS[p.id]:
            assert (s.id, s.name_de, s.fact_de, s.sensitive, s.letter) == (
                p.id, p.name_de, p.fact_de, p.sensitive, p.letter)
            assert named(p.id, s.reason) is s
        # What the app offers to tap.
        assert p.matters == tuple(s.matters[0] for s in REASONS[p.id])
    assert named("bank", "kredit") is None and named("bank", None) is None


def test_a_reason_is_found_by_its_words_and_by_its_opening():
    """An app sends back the words that were tapped, and a stored rehearsal has only its opening."""
    for s in OFFERED:
        assert all(offered(s.id, de) is s for de, _ in s.matters)
        assert offered(s.id, f"  {s.matters[0][0]} ") is s
        assert played(s.id, s.mission) is s
    # As they were called before 30 December.
    for where, before, reason in (
            ("arzt", "Ich komme zur Kontrolle.", "kontrolle"),
            ("vorstellungsgespraech", "Ich bewerbe mich im Büro.", "buero"),
            ("brief_termin", "Ich komme und möchte das sagen.", "ich_komme")):
        assert offered(where, before).reason == reason
    # The office gives a passport only to Germans: not offered any more.
    assert offered("buergeramt", "Ich brauche einen neuen Reisepass.") is None
    assert offered("arzt", "Ich brauche ein Rezept für meine Tabletten.") is None


def test_no_two_versions_of_a_place_have_the_same_opening():
    for p in PLACES:
        openings = [f for s in every(p.id) for f in (s.mission.opening.m, s.mission.opening.f)]
        assert len(set(openings)) == len(openings) == 8


def test_an_appointment_from_before_there_were_reasons_gets_the_general_version():
    general = BY_ID["arzt"]
    old = general.mission.model_copy(update={"opening": general.mission.opening.model_copy(
        update={"m": "Wir üben deinen Termin: Du bist in der Praxis, ich bin der Arzt.",
                "f": "Wir üben deinen Termin: Du bist in der Praxis, ich bin die Ärztin."})})
    assert played("arzt", old) is general is played("arzt", None)


def test_a_letter_names_no_amount_no_day_and_no_office():
    """Which one sent it, only the learner knows."""
    for s in (s for s in ALL if s.letter):
        text = " ".join((s.mission.situation.de, *(p.de for p in s.mission.phrases),
                         *(de for de, _ in s.matters), *(f.de for f in s.facts)))
        assert not any(w in text for w in ("Jobcenter", "Familienkasse", "Finanzamt", "Euro"))
        assert "beim Amt" in s.mission.opening.m and "beim Amt" in s.mission.opening.f


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_each_passes_the_check_at_every_level(s):
    for level in CefrLevel:
        assert problems(s.mission, s, "", level) == []


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_nothing_said_with_sie_has_a_du_left(s):
    """The polite form isn't made out of the other one: it is written."""
    sie = (s.opening_sie.m, s.opening_sie.f)
    for text in (*sie, s.first_words.de, *(q.de for q in s.questions),
                 *(w for ways in s.ways for w in ways)):
        assert not _DU.search(text), text
    for du, polite in zip((s.mission.opening.m, s.mission.opening.f), sie, strict=True):
        assert re.search(r"\b(?:Sie|Ihre?[nm]?)\b", polite) and _DU.search(du)
        # The same role in both.
        assert du.rsplit(" ", 1)[-1] == polite.rsplit(" ", 1)[-1]


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_every_fact_and_every_paper_has_its_source_and_its_day(s):
    assert 2 <= len(s.facts) <= 3 and len(s.papers) <= 6
    for f in (*s.facts, *s.papers, *(n.what for n in s.numbers), ASK_FIRST):
        url = urlparse(f.url)
        assert url.scheme == "https" and url.netloc in OFFICIAL, f.url
        assert date(2026, 12, 1) <= f.read
        assert f.source and f.de and f.en
    for f in s.facts:
        assert f.de.endswith((".", "?")) and f.en.endswith((".", "?"))
        assert len(f.de) <= 170


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_five_questions_each_with_two_answers(s):
    assert len({q.de for q in s.questions}) == len(s.questions) == 5
    # (His first words can be a question of theirs, too, with its answers.)
    for q in (*s.questions, *([s.first_words] if s.first_words.short else [])):
        assert len(q.de.split()) <= 12 and "?" in q.de and q.en
        assert q.short.de and q.full.de and len(q.short.de) <= len(q.full.de)
    assert s.first_words.de.endswith(("!", "?", "."))


def test_at_most_a_hundred_and_twenty_questions():
    assert len({q.de for s in ALL for q in s.questions}) <= 120


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_what_is_kept_names_the_kind_of_place_and_no_more(s):
    now = datetime.now(UTC)
    fact = new_fact("appointment", s.fact_de, now, happens_at=now, ours=True)
    assert fact.text_de == s.fact_de
    assert len(s.fact_de.split()) <= 4


@pytest.mark.parametrize("s", ALL, ids=_name)
def test_a_phrase_counts_when_it_is_said(s):
    for p in s.mission.phrases:
        said = [fold(w) for w, _, _ in marked(p.de.replace("…", "gestern"))]
        assert uses(p.de, said)


@pytest.mark.parametrize("s", PLACES, ids=_name)
def test_there_are_three_matters_to_choose_from(s):
    assert len(s.matters) == 3
    for de, en in s.matters:
        assert de.endswith(".") and len(de.split()) <= 10 and en


def test_the_longest_sentence_fits_a_beginner():
    longest = max(len(p.de.split()) for s in ALL for p in s.mission.phrases)
    assert longest <= LONGEST[CefrLevel.A0]


def test_nobody_has_to_give_their_real_name():
    assert len({(p.first, p.family) for p in PEOPLE}) == len(PEOPLE) == 6
    for p in PEOPLE:
        assert re.fullmatch(r"\d\d-\d{3}", p.file) and "Musterstadt" in p.address
        assert re.fullmatch(r"\d{1,2}\. \w+ \d{4}", p.born)


def test_each_reason_has_a_surprise_and_none_names_a_paper():
    for s in ALL:
        assert sum(x.is_for(s) for x in SURPRISES) >= 2, _name(s)
    for x in SURPRISES:
        for de in (x.de.m, x.de.f, x.phone.m, x.phone.f):
            assert not re.search(r"ausweis|bescheinigung|unterlagen|frist|gebühr", de, re.IGNORECASE)
            assert not _DU.search(de)
        assert set(x.fits) <= set(BY_ID)
        for reason in x.not_for:
            assert named(*reason.split(".")) is not None


def test_the_numbers_stand_where_they_are_needed():
    """112 and 116 117 at the doctor's, 116 116 for a lost card, and nowhere else."""
    found = {_name(s): [n.number for n in s.numbers] for s in ALL if s.numbers}
    doctor = {f"arzt.{s.reason}" for s in every("arzt")}
    assert found == {**dict.fromkeys(doctor, ["112", "116117"]), "bank.karte_verloren": ["116 116"]}
    for n in (n for s in ALL for n in s.numbers):
        assert n.number.replace(" ", "").isdigit() and n.what.de.endswith(".")


def test_what_to_bring_is_to_be_asked_first_where_it_is_not_the_same_everywhere():
    for s in ALL:
        # Nobody goes anywhere with a letter, and where nothing is listed there is nothing to ask,
        # but at the bank, which wants something else for each question.
        assert not (s.letter and s.ask_first), _name(s)
        assert s.papers or not s.ask_first or s.id == "bank", _name(s)
    assert sum(s.ask_first for s in ALL) == 26


def test_what_a_place_is_called_elsewhere():
    assert BY_ID["buergeramt"].other_names == ("Bürgerbüro", "Einwohnermeldeamt")
    for s in ALL:
        assert s.other_names == BY_ID[s.id].other_names and s.name_de not in s.other_names


def test_the_words_for_the_day_itself():
    assert SHOW.de == "Ich lerne Deutsch. Bitte sprechen Sie langsam."
    assert len(NOT_UNDERSTOOD) == len(NOT_UNDERSTOOD_PHONE) == 4 and PHONE_HELLO.de.endswith("…")
    for x in (SHOW, PHONE_HELLO, *NOT_UNDERSTOOD, *NOT_UNDERSTOOD_PHONE):
        assert x.en and not _DU.search(x.de)
    # Nobody can write something down for them on the phone.
    assert "aufschreiben" in NOT_UNDERSTOOD[2].de and "schriftlich" in NOT_UNDERSTOOD_PHONE[2].de
