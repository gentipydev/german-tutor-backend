"""The name of the recording that says a sentence of an appointment. The text comes from
here and the sound is in the app, so the name is made of the sentence itself: whoever
changes the text gets no sound for it, never the wrong one.

`scripts/record_appointments.py` records them. Which ones there are, only the app knows
(its `assets/audio/appointments/index.json`)."""

import hashlib
import re

_WORDS = 4
_PLAIN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def clip_name(sentence: str) -> str | None:
    """"seit_wann_wohnen_sie_0c1d2e3f". None: it has a gap for the learner's own, and
    nobody can say that one."""
    if "…" in sentence:
        return None
    words = re.findall(r"[a-z0-9]+", sentence.lower().translate(_PLAIN))[:_WORDS]
    return "_".join([*words, hashlib.sha256(sentence.encode()).hexdigest()[:8]])
