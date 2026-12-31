"""How the two of them part: what is a goodbye, and whether both have said theirs.

"Tschüss" is also a word they learn, so it counts only as the end of what somebody says:
nothing that is asked or said about the word itself, and no real sentence after it."""

import re

GOODBYE = re.compile(
    r"\btschü|\btschau\b|\bciao\b|\bauf wieder(?:sehen|hören)\b|"
    r"\bmach(?:en sie)?(?:['’]?s| es) gut\b|"
    r"\bbis (?:bald|dann|zum nächsten mal)(?:,? \w+)?\s*[.!,]|"
    r"\bbis (?:morgen|nächste woche|\w+tag|mittwoch)\b[^.!?]{0,20}!|\b(?:good)?bye\b",
    re.IGNORECASE)

# The ones that can't be the day they are just agreeing on ("Gut, bis morgen!").
_FIRM = re.compile(
    r"\btschü\w*|\btschau\b|\bciao\b|\bauf wieder(?:sehen|hören)\b|"
    r"\bmach(?:en sie)?(?:['’]?s| es) gut\b|\b(?:good)?bye\b|\bsee you\b", re.IGNORECASE)
# In a scene that is played, at a counter or on the phone, this is one, too.
_OR_A_GOOD_DAY = re.compile(
    _FIRM.pattern + r"|\bschöne[ns]? (?:tag|abend|nachmittag|feierabend|wochenende|woche)\b",
    re.IGNORECASE)
_UNTIL = re.compile(
    r"(?:(?:okay|ok|ja|gut|super|danke|genau|alles klar|also|dann)[,.!]?\s+)*"
    r"bis (?:bald|dann|später|morgen|nächste woche|zum nächsten mal|\w+tag|mittwoch)\b"
    r"(?:,?\s+\w+){0,4}\s*[.!]?$", re.IGNORECASE)
_ABOUT_THE_WORD = re.compile(
    r"\b(?:sagt?|sagst|sagen|gesagt|heißt|bedeutet|wort|means?|say|said)\b|"
    r"\bauf (?:deutsch|englisch)\b|[„“”\"«»]", re.IGNORECASE)
_STAYS = re.compile(
    r"\b(?:nicht|nein|warte|moment|stopp?|halt|aber|noch (?:eine?n?|etwas|was|mal))\b",
    re.IGNORECASE)
_MOST_AFTER_IT = 8  # words: "… Schönen Abend noch, Mia!"
_A_PAUSE = 1.5  # what comes after it is something new


def parts(text: str, firm: re.Pattern[str] = _FIRM) -> bool:
    """Whether somebody who says this is leaving."""
    sentences = re.split(r"(?<=[.!?…])\s+", text.strip())
    for i in reversed(range(len(sentences))):
        if (after := _after_a_goodbye(sentences[i], firm)) is not None:
            after = " ".join([after, *sentences[i + 1:]])
            return ("?" not in after and len(after.split()) <= _MOST_AFTER_IT
                    and not _STAYS.search(after))
    return False


def _after_a_goodbye(sentence: str, firm: re.Pattern[str]) -> str | None:
    if "?" in sentence or _ABOUT_THE_WORD.search(sentence) or _STAYS.search(sentence):
        return None
    if found := list(firm.finditer(sentence)):
        return sentence[found[-1].end():]
    return "" if _UNTIL.match(sentence) else None


class Parting:
    """Follows a call's words. Somebody has said goodbye as long as it is the last real
    thing they said: a word more ("Danke", a name) changes nothing, a sentence or a
    question does. In a `scene` that is played "Schönen Tag noch!" is one, too."""

    def __init__(self, scene: bool = False) -> None:
        self._firm = _OR_A_GOOD_DAY if scene else _FIRM
        self.since: float | None = None  # both have, since then
        self.firm = False  # and the learner not only "Bis morgen"
        self.asked = False  # the learner has said something more, and nobody goodbye since
        self.open_at = 0.0  # when the learner's last word came that can still become anything
        self._bye = {"learner": False, "tutor": False}
        self._who, self._line, self._at = "", "", 0.0
        self._last = False  # the line that made it both is still being said

    def said_by(self, who: str) -> bool:
        return self._bye[who]

    def add(self, who: str, words: str, now: float) -> None:
        if who != self._who or now - self._at > _A_PAUSE:
            self._who, self._line, self._last = who, "", False
        self._line, self._at = self._line + words, now
        if parts(self._line, self._firm):
            self._bye[who] = True
            self.firm = (self.firm
                         or who == "learner" and self._firm.search(self._line) is not None)
            self.asked = False
        elif "?" in self._line or len(self._line.split()) > 2 or _STAYS.search(self._line):
            self._bye[who] = False
            self.firm = self.firm and who != "learner"
            self.asked = self.asked or who == "learner"
        elif who == "learner":
            self.open_at = now
        if not all(self._bye.values()):
            self.since = None
        elif self.since is None or self._last:
            self.since, self._last = now, True
