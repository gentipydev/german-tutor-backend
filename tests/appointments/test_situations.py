"""The eight places and the four letters as we wrote them: each passes the check its personal version
has to pass, and each fact says where it comes from."""

from datetime import date
from urllib.parse import urlparse

import pytest

from app.appointments.check import LONGEST, problems
from app.appointments.situations import BY_ID, LETTERS, SITUATIONS, like
from app.facts.models import new_fact
from app.learners.schemas import CefrLevel
from app.live.mission import uses
from app.notebook.marks import words as marked

# Who may tell us a fact.
OFFICIAL = {
    "www.gesetze-im-internet.de", "www.arbeitsagentur.de", "gesund.bund.de",
    "www.bayernportal.de", "www.service.bremen.de", "web1.karlsruhe.de",
    "www.verbraucherzentrale.de", "www.berliner-mieterverein.de", "www.115.de", "www.bamf.de",
}
ALL = (*SITUATIONS, *LETTERS)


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
    assert len(BY_ID) == len(ALL)


def test_a_letter_names_no_amount_no_day_and_no_office():
    """Which one sent it, only the learner knows."""
    for s in LETTERS:
        text = " ".join((s.mission.situation.de, *(p.de for p in s.mission.phrases),
                         *(de for de, _ in s.matters), *(f.de for f in s.facts)))
        assert not any(w in text for w in ("Jobcenter", "Familienkasse", "Finanzamt", "Euro"))
        assert "beim Amt" in s.mission.opening.m and "beim Amt" in s.mission.opening.f


@pytest.mark.parametrize("s", ALL, ids=lambda s: s.id)
def test_each_passes_the_check_at_every_level(s):
    for level in CefrLevel:
        assert problems(s.mission, s, "", level) == []


@pytest.mark.parametrize("s", ALL, ids=lambda s: s.id)
def test_every_fact_has_its_source_and_its_day(s):
    assert 2 <= len(s.facts) <= 3
    for f in s.facts:
        url = urlparse(f.url)
        assert url.scheme == "https" and url.netloc in OFFICIAL, f.url
        assert date(2026, 12, 1) <= f.read
        assert f.source and f.de.endswith((".", "?")) and f.en.endswith((".", "?"))
        assert len(f.de) <= 170


@pytest.mark.parametrize("s", ALL, ids=lambda s: s.id)
def test_what_is_kept_names_the_kind_of_place_and_no_more(s):
    from datetime import UTC, datetime
    now = datetime.now(UTC)
    fact = new_fact("appointment", s.fact_de, now, happens_at=now, ours=True)
    assert fact.text_de == s.fact_de
    assert len(s.fact_de.split()) <= 4


@pytest.mark.parametrize("s", ALL, ids=lambda s: s.id)
def test_a_phrase_counts_when_it_is_said(s):
    from app.live.mission import fold
    for p in s.mission.phrases:
        said = [fold(w) for w, _, _ in marked(p.de.replace("…", "gestern"))]
        assert uses(p.de, said)


@pytest.mark.parametrize("s", ALL, ids=lambda s: s.id)
def test_there_are_three_matters_to_choose_from(s):
    assert len(s.matters) == 3
    for de, en in s.matters:
        assert de.endswith(".") and len(de.split()) <= 10 and en


def test_the_longest_sentence_fits_a_beginner():
    longest = max(len(p.de.split()) for s in ALL for p in s.mission.phrases)
    assert longest <= LONGEST[CefrLevel.A0]
