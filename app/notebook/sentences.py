"""Where a German sentence begins and ends, and whether it was asked, by rules alone.

What a learner says is written down without its last sign, and often two sentences stand
there with nothing between them. German helps: inside a sentence only nouns and names have a
capital letter, so an "Und" or a "Kannst" with one begins the next. When a rule can't tell, it
says no, and the text stays as it was."""

import re

from app.notebook.marks import words
from app.tutor.registry import TUTORS

FEW = 3  # words: a beginning, no sentence
ENDS = re.compile(r"[.!?…][“”\"»)]*$")
WORD = re.compile(r"[^\W\d_]+")
_NAMES = "|".join(t.name for t in TUTORS.values())

# ---- Where one begins --------------------------------------------------------------------------

# (Not "Sie", "Ihr" and "Morgen": those have their capital anywhere.)
_BEGINNERS = frozenset(
    "ich du er es wir man der die das den dem ein eine einen mein meine dein deine kein keine "
    "und aber oder weil wenn dann also doch nicht was wer wen wem wie wo wann warum wieso wohin "
    "woher womit wofür worüber welche welcher welches welchen kannst kann können bist bin ist "
    "sind hast habe haben hat war möchtest möchte magst mag willst will weißt weiß gibt geht "
    "heute gestern jetzt hier da dort noch auch in im am an auf mit für von zu zum nach bei "
    "entschuldigung vielleicht genau richtig sehr ah ach oh na sorry".split())
# These are also words one talks about ("Man kann auch Hallo sagen").
_ALONE = frozenset(
    "ja nein okay ok danke bitte hallo tschüss tschüs gut super schön perfekt klar moment "
    "stopp stop warte".split())
_CALLS = re.compile(rf"(?:{_NAMES}),")  # "Emma, kannst du …"


def begins(text: str) -> bool:
    """Whether this can only be the beginning of a sentence."""
    m = WORD.match(text)
    if m is None or not m.group()[0].isupper():
        return False
    word, after = m.group().lower(), text[m.end():m.end() + 1]
    return (word in _BEGINNERS or (word in _ALONE and after != "" and after in ",.!?…")
            or _CALLS.match(text) is not None)


# ---- Where one can't end -------------------------------------------------------------------------

# (Not "auf", "an", "mit", "aus": "Ich stehe um sieben auf.")
_LEADS_ON = frozenset(
    "für in im am beim vom von zum zur ohne gegen seit wegen zwischen neben der die den dem des "
    "eine einen einem einer meinen meinem meiner deinen deinem deiner seine seinen seinem "
    "unsere unseren keinen keinem und aber weil dass wenn ob denn sondern sehr".split())
# Words that can end one but mostly don't: for somebody who is still speaking.
_MAY_LEAD_ON = frozenset(
    "auf an mit aus nach vor zu ein ab bei über unter um durch hinter bis als wie oder dann also "
    "noch so ganz mehr viel viele ich du er wir ihr man mein dein sein ihre kein dieser diese "
    "diesen diesem jeder jede jeden ist sind war habe hat werde wird würde möchte will kann muss "
    "soll darf äh ähm hm".split())
BARE = re.compile(  # "Das ist", "Ich möchte", "Wo ist"
    r"(?:und |aber |ja, )?(?:(?:ich|du|er|sie|es|wir|das|man) (?:ist|sind|bin|bist|hat|habe|hast|"
    r"haben|möchte|kann|muss|will|gibt|mag|war|heißt|heiße)|"
    r"(?:wer|was|wie|wo|wann|warum|woher|wohin) (?:ist|sind|bin|bist|war|hat|habe|hast|haben|"
    r"kann|kannst))", re.IGNORECASE)


# "Am Wochenende", "Mein Bruder": what comes after it belongs to it.
PHRASE = re.compile(
    r"(?:und |aber )?(?:am|im|um|in|an|auf|nach|vor|seit|bei|mit|mein|meine|der|die|heute|gestern|"
    r"morgen|jeden|jede|manchmal|zuerst|danach|dann)(?: \w+){0,2}", re.IGNORECASE)


def is_open(text: str) -> bool:
    """Whether its last sentence can't be over there."""
    last = last_sentence(text)
    if ENDS.search(last):
        return False
    if last.endswith((",", ":", ";", "–", "—", "-")):
        return True
    found = WORD.findall(last)
    return bool(found) and (found[-1].lower() in _LEADS_ON or BARE.fullmatch(last) is not None)


def may_go_on(text: str) -> bool:
    """Whether somebody who is quiet after these words may only be looking for the next one.
    (Of 237 whole answers in recorded calls 12 % look like that, of all the places where one
    could break off half; `is_open` alone sees 4 % and 24 %.)"""
    found = WORD.findall(last_sentence(text))
    return not found or is_open(text) or (
        ENDS.search(text.rstrip()) is None and found[-1].lower() in _MAY_LEAD_ON)


def ended(text: str) -> str:
    """With the sign its last sentence lacks: "?", ".", or "…" where it broke off."""
    text = text.rstrip()
    if ENDS.search(text):
        return text
    if is_open(text):
        return text.rstrip(" ,:;–—-") + " …"
    return text + ("?" if is_question(last_sentence(text)) else ".")


# ---- Whether it was asked ----------------------------------------------------------------------------

_LEAD_IN = re.compile(
    r"^(?:(?:ja|nein|okay|ok|gut|also(?=,)|und|aber|na|ach|ah|oh|danke|bitte|entschuldigung|"
    r"sorry|moment|hallo|hey|hi|genau|richtig|interessant|stopp|stop|halt|warte(?: kurz| mal)?|"
    rf"egal|alles klar|sag mal|super|schön|toll|perfekt|{_NAMES.lower()})\b[,:]?\s*)+")
_ASKING = re.compile(
    r"(?:wer|wen|wem|wessen|was|wie(?! gesagt| immer)|wo|wann|warum|wieso|weshalb|wohin|woher|"
    r"womit|wofür|worüber|woran|worauf|wozu|wovon|welche[rsnm]?|"
    r"how|what|where|when|why|who|which|can you|could you|do you|does|is it|is that|are you)\b")
_WHAT_I_LIKE = re.compile(r"\w+ (?:ich|er|sie|es|wir|man|du) .*, (?:ist|sind|war|das|finde)\b")
_VERBS = (
    "ist|sind|bin|bist|seid|war|warst|waren|hat|hast|habe|haben|habt|hatte|kann|können|könnt|"
    "könnte|könnten|darf|dürfen|muss|müssen|soll|sollen|sollte|will|wollen|möchte|möchten|mag|"
    "mögen|wird|werden|würde|gibt|geht|gehen|macht|machen|kommt|kommen|heißt|stimmt|spricht|"
    "sprechen|weiß|wissen|wohnt|arbeitet|findet|braucht|brauchen|passt|kostet|dauert|bedeutet")
_YOU_FIRST = re.compile(r"\w+[sß]t du\b|(?:können|könnten|haben|sind|wissen|möchten) sie\b")
_VERB_FIRST = re.compile(
    rf"(?:{_VERBS}) (?:du|ihr|sie|ich|er|es|wir|man|das|der|die|dein\w*|mein\w*|ein\w*|kein\w*|"
    rf"hier|{_NAMES.lower()})\b")
_I_DONT_KNOW = re.compile(r"\w+ ich(?: (?:nicht|auch|schon|gern|noch|gar|leider|das))*")
_TAG = re.compile(r"(?:,| )\s*(?:oder|oder nicht|nicht wahr)$")
_IF = re.compile(r"\b(?:wenn|weil|dass|ob|als|da|obwohl|falls|bevor|nachdem|während)\b")


def is_question(sentence: str) -> bool:
    """Of a sentence without its sign. ("Weiß ich nicht" wasn't one.)"""
    text = " ".join(sentence.lower().split()).rstrip(" .,!?…“”\"").rsplit(": ", 1)[-1]
    if _TAG.search(text):
        return True
    text = _LEAD_IN.sub("", text)
    if _ASKING.match(text):
        return _WHAT_I_LIKE.match(text) is None
    if _YOU_FIRST.match(text):
        return True
    if _VERB_FIRST.match(text):
        return _I_DONT_KNOW.fullmatch(text) is None
    return _IF.search(text) is None and any(
        _YOU_FIRST.match(part) for part in text.split(", ")[1:])


# ---- One after the other --------------------------------------------------------------------------------

_END = re.compile(r"[.!?…]+[“”\"»)]*(?=\s|$)")
_SHORT_FORM = re.compile(r"(?:^|[\s(„])(?:z|b|d|h|u|a|ca|bzw|usw|etc|nr|dr|hr|fr|st|min|std)\.$",
                         re.IGNORECASE)
_NUMBER = re.compile(r"(?:^|\s)\d{1,2}\.$")  # "am 24. Dezember"


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in _END.finditer(text):
        head, rest = text[start:m.end()], text[m.end():].strip()
        if rest and (_SHORT_FORM.search(head) or (_NUMBER.search(head) and not begins(rest))):
            continue
        out.append(head.strip())
        start = m.end()
    if rest := text[start:].strip():
        out.append(rest)
    return out


def last_sentence(text: str) -> str:
    found = sentences(text)
    return found[-1] if found else ""


def is_false_start(sentence: str) -> bool:
    """"Was für …", before the sentence that was meant."""
    return (sentence.endswith("…") and len(words(sentence)) <= FEW
            and is_open(sentence.rstrip(" …")))


def capital(text: str) -> str:
    for i, c in enumerate(text):
        if c.isalpha():
            return text[:i] + c.upper() + text[i + 1:]
        if c.isdigit():
            break
    return text
