"""The recordings of the appointments' sentences are in the app, their texts come from here: a
recording's name is made of its sentence, so the two can't drift apart."""

import re

import pytest

from app.appointments.situations import (
    BY_ID,
    NOT_UNDERSTOOD,
    NOT_UNDERSTOOD_PHONE,
    PHONE_HELLO,
    SHOW,
    every,
)
from app.appointments.sound import clip_name

ALL = tuple(s for p in BY_ID for s in every(p))
SENTENCES = sorted({
    *(q.de for s in ALL for q in s.questions), *(p.de for s in ALL for p in s.mission.phrases),
    *(x.de for x in (SHOW, *NOT_UNDERSTOOD, *NOT_UNDERSTOOD_PHONE))})


def test_a_recording_is_called_after_its_sentence():
    # (Written down: recordings are found by these names, so the way to make one never changes.)
    assert clip_name("Seit wann wohnen Sie dort?") == "seit_wann_wohnen_sie_9b80c4c8"
    assert clip_name("Können Sie das bitte wiederholen?") == "koennen_sie_das_bitte_9ff10460"


@pytest.mark.parametrize("changed", [
    "Seit wann leben Sie dort?",  # another word...
    "Seit wann wohnen Sie dort schon?",  # ...one more, behind the ones in the name...
    "Seit wann wohnen Sie dort",  # ...or only the mark at its end
    "seit wann wohnen Sie dort?",
])
def test_a_changed_sentence_has_another_name_so_never_the_old_sound(changed):
    assert clip_name(changed) != clip_name("Seit wann wohnen Sie dort?")


def test_no_two_sentences_share_a_name():
    names = [n for n in map(clip_name, SENTENCES) if n]
    assert len(names) == len(set(names)) == len([s for s in SENTENCES if "…" not in s])
    # A name is a file's: small letters, digits and _.
    assert all(re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", n) for n in names)


def test_a_sentence_with_a_gap_has_no_recording():
    """Nobody can say "…", and a name or an illness we made up would be wrong in theirs."""
    gaps = [s for s in SENTENCES if "…" in s]
    assert gaps and not any(map(clip_name, gaps))
    assert clip_name(PHONE_HELLO.de) is None
    assert not [q.de for s in ALL for q in s.questions if clip_name(q.de) is None]
