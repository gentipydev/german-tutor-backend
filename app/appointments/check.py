"""Whether a rehearsal in the learner's own wording may be used.

A model fills the learner's matter into a situation (app/appointments/personal.py).
It can make things up: an office, a paper, a fee, a deadline, a right. So what it
wrote passes the same check as every `Mission` (app/topics/schemas.py), and then
this one: whatever sounds like a fact has to be in what the learner said or in
the situation as we checked it. What doesn't pass is not repaired here; the
model may try once more, and after that the situation as it is counts.

German is what is checked, because the learner says it out loud and the tutor
plays it; of the English only its numbers. A matter in another language loses a
little: a weekday in it isn't recognised, so the rehearsal goes without one."""

import re
from collections.abc import Iterable
from itertools import combinations

from app.appointments.said import alike, says
from app.appointments.situations import Situation
from app.learners.schemas import CefrLevel
from app.topics.schemas import Mission

# The longest sentence a learner can keep in mind and say, in words.
LONGEST = {CefrLevel.A0: 7, CefrLevel.A1: 9, CefrLevel.A2: 12}
LONGEST_OTHER = 16

_NUMBERS = {
    "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9,
    "zehn": 10, "elf": 11, "zwölf": 12, "zwanzig": 20, "dreißig": 30, "vierzig": 40,
    "fünfzig": 50, "sechzig": 60, "hundert": 100, "tausend": 1000, "halb": -2, "halbe": -2,
    "zweit": 2, "dritt": 3, "viert": 4, "fünft": 5,  # "wir wohnen zu dritt"
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "hundred": 100, "thousand": 1000, "half": -2,
}
_TIMES = {
    **{d: n for n, pair in enumerate((
        ("montag", "monday"), ("dienstag", "tuesday"), ("mittwoch", "wednesday"),
        ("donnerstag", "thursday"), ("freitag", "friday"), ("samstag", "saturday"),
        ("sonntag", "sunday"), ("januar", "january"), ("februar", "february"),
        ("märz", "march"), ("april", "april"), ("mai", "may"), ("juni", "june"),
        ("juli", "july"), ("august", "august"), ("september", "september"),
        ("oktober", "october"), ("november", "november"), ("dezember", "december"),
        ("gestern", "yesterday"), ("übermorgen", "übermorgen"), ("uhr", "o'clock")))
       for d in pair}, "sonnabend": 5, "clock": 21}

# What an office asks for, and who sends letters: known by how the words end.
_PAPER = re.compile(
    r"(?:schein|ausweis|pass|bescheinigung|nachweis|formular|antrag|vertrag|zeugnis|urkunde|"
    r"bestätigung|erlaubnis|titel|visum|bescheid|rechnung|vollmacht|attest|befund|"
    r"überweisung|abrechnung|kontoauszug|police|gutschein|genehmigung|quittung|kaution|"
    r"schufa|lebenslauf|foto|gebühr|strafe|frist)(?:e|en|er|es|s|n|se|sen|ses)?$")
_OFFICE = re.compile(
    r"(?:amt|ämter|behörde|center|kasse|gericht|stelle|ministerium|polizei|konsulat|"
    r"botschaft|versicherung|agentur|verwaltung|rathaus|kammer|verein)(?:e|en|er|es|s|n)?$")
# Everyday words that only look like one.
_PLAIN = frozenset({"stelle", "stellen", "haltestelle", "baustelle", "spass", "fotos", "foto",
                    "arbeitsstelle", "gesamt",
                    # verbs
                    "beantragen", "vorstellen", "bestellen", "einstellen", "anstellen",
                    "feststellen", "passen", "aufpassen", "verpassen", "scheinen"})

# Some of them in English, so that the German name isn't taken for made up.
_IN_ENGLISH = {
    "application": "antrag", "applied": "antrag", "contract": "vertrag", "bill": "rechnung",
    "invoice": "rechnung", "receipt": "quittung", "certificate": "bescheinigung",
    "confirmation": "bestätigung", "proof": "nachweis", "form": "formular", "fee": "gebühr",
    "deadline": "frist", "passport": "reisepass", "visa": "visum", "statement": "kontoauszug",
}

# "Wann bekomme ich Bescheid?" asks for an answer, not for a paper.
_AN_ANSWER = re.compile(r"\b(?:bekomm|krieg|geb|gib|sag)\w*\b(?: \w+){0,2} bescheid\b|"
                        r"\bbescheid (?:geb|sag|bekomm)\w*", re.IGNORECASE)

# Rights, duties and the law are for the office and an advice centre.
_ADVICE = re.compile(
    r"\brecht(?:e|en|lich\w*)?\b(?! herzlich)|anspruch|gesetz|paragra|§|klag(?:e|en)\b|anwalt|"
    r"anwält|widerspruch|einspruch|verpflicht|beschwerde|schadensersatz|minder(?:n|ung)|"
    r"\bdu musst\b|\bsie müssen\b|\bdu darfst\b|\bsie dürfen\b|\bdu solltest\b|\bverboten\b",
    re.IGNORECASE)
_MONEY = re.compile(r"€|\beuro\b|\bcent\b", re.IGNORECASE)
_ILL = re.compile(
    r"schmerz|weh\b|fieber|husten|schnupfen|grippe|allergi|blut|schwanger|übel|schwindel|"
    r"entzünd|gebrochen|impf|tablette|antibiotik|salbe|krank|diabet|asthma|operation|"
    r"depress|müde", re.IGNORECASE)
# Nothing of it steers the tutor, and no sentence is anything but a sentence.
_STRANGE = re.compile(
    r"[<>{}\[\]\"“”„«»`|\\\n]|https?:|\bki\b|\bprompt\b|instruction|anweisung|ignorier|ignore|"
    r"\bsystem\b|\bnico\b|\bemma\b", re.IGNORECASE)
_OTHER_SCRIPT = re.compile(r"[^\W\d_a-zA-ZäöüÄÖÜßéèêáàâçñóòôúùûíìîœæëïÿ]")
_INFORMAL = re.compile(r"\b(?:du|dich|dir|dein\w*)\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
# German a matter is likely to have, to know whether it is one.
_GERMAN = re.compile(
    r"\b(?:ich|mein\w*|und|der|die|das|ein\w*|zu|zum|zur|mit|für|wegen|ist|habe|möchte|"
    r"brauche|will|wir|nicht|neu\w*)\b", re.IGNORECASE)


def words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text)]


def numbers(text: str) -> set[int]:
    """Every number in it, as digits or as a word. (Not a zero: "16:00".)"""
    return ({int(n) for n in re.findall(r"\d+", text) if len(n) < 12 and int(n)}
            | {_NUMBERS[w] for w in words(text) if w in _NUMBERS})


def times(text: str) -> set[int]:
    """Weekdays, months, "gestern", "Uhr": also inside "Montagmorgen"."""
    found = {_TIMES[w] for w in words(text) if w in _TIMES}
    return found | {n for w in words(text) for d, n in _TIMES.items()
                    if len(d) > 5 and w.startswith(d)}


def _stem(word: str) -> str:
    """Enough of a word to know it again in another form (Pass, Pässe)."""
    w = word.replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("ß", "ss")
    return re.sub(r"(?:sen|ses|en|er|es|e|n|s)$", "", w) if len(w) > 4 else w


def _made_up(pattern: re.Pattern, text: str, known: set[str]) -> list[str]:
    return [w for w in words(text)
            if w not in _PLAIN and pattern.search(w) and _stem(w) not in known]


def texts_of(situation: Situation) -> str:
    """What a wording may take up of a situation, as one text. (Not its papers: that they
    are to bring one doesn't say that they have it.)"""
    m = situation.mission
    return " ".join((
        situation.name_de, situation.name_en, situation.fact_de,
        m.role.m, m.role.f, m.situation.de, m.situation.en, m.opening.m, m.opening.f,
        *(t for p in m.phrases for t in (p.de, p.en)),
        *(t for f in situation.facts for t in (f.de, f.en)),
        *(t for pair in situation.matters for t in pair)))


def problems(mission: Mission, situation: Situation, matter: str,
             level: CefrLevel) -> list[str]:
    """What is wrong with it, for the model's second try; empty: it may be used.
    (Its shape is `Mission`'s own check.)"""
    out: list[str] = []
    german = [mission.situation.de, *(p.de for p in mission.phrases)]
    english = [mission.situation.en, *(p.en for p in mission.phrases)]
    all_de = " ".join(german)
    given = f"{matter} {texts_of(situation)}"
    known = {_stem(w) for w in words(given)}
    known |= {_stem(_IN_ENGLISH[w]) for word in words(matter)
              if (w := word.removesuffix("s")) in _IN_ENGLISH}

    if mission.role != situation.mission.role or mission.opening != situation.mission.opening:
        out.append("the role or the opening was changed")
    # Numbers and days come from the learner alone: ours ("zwei Wochen") are
    # rules, and a rehearsal states none.
    said = f"{matter} {_wording(situation)}"
    allowed = numbers(said)
    afternoon = {n - 12 for n in allowed if 12 < n < 24}  # 16 Uhr: 4 pm
    if extra := (numbers(all_de) - allowed) | (numbers(" ".join(english)) - allowed - afternoon):
        out.append(f"numbers the learner didn't give: {sorted(map(abs, extra))}")
    if times(all_de) - times(said):
        out.append("a day, a month or a time the learner didn't give")
    if _MONEY.search(all_de) and not _MONEY.search(matter):
        out.append("an amount of money")
    for what, pattern in (("papers, fees or deadlines", _PAPER), ("offices", _OFFICE)):
        if found := _made_up(pattern, _AN_ANSWER.sub(" ", all_de), known):
            out.append(f"{what} the learner didn't name: {', '.join(sorted(set(found)))}")
    if _ADVICE.search(all_de):
        out.append("a right, a duty or legal advice")
    if not matter or _GERMAN.search(matter) or _ILL.search(matter):
        have = {m.group().casefold() for m in _ILL.finditer(given)}
        if any(m.group().casefold() not in have for m in _ILL.finditer(all_de)):
            out.append("an illness or a complaint the learner didn't name")
    if any(_STRANGE.search(t) for t in (*german, *english)):
        out.append("quotation marks, brackets, or words that don't belong to the scene")
    if any(_OTHER_SCRIPT.search(t) for t in german):
        out.append("German only, in the fields for German")
    if not _INFORMAL.search(mission.situation.de):
        out.append("the situation must address the learner with du")
    out += _sentences(mission, level)
    return out


def _wording(situation: Situation) -> str:
    m = situation.mission
    return " ".join((m.situation.de, m.situation.en, *(p.de for p in m.phrases),
                     *(p.en for p in m.phrases), *(t for x in situation.matters for t in x)))


def _sentences(mission: Mission, level: CefrLevel) -> Iterable[str]:
    longest = LONGEST.get(level, LONGEST_OTHER)
    for p in mission.phrases:
        n = len(words(p.de))
        if not p.de.rstrip().endswith((".", "?", "!", "…")):
            yield f"not a whole sentence: {p.de}"
        if not 2 <= n <= longest:
            yield f"at most {longest} words: {p.de}"
        if _INFORMAL.search(p.de):
            yield f"say Sie to them, never du: {p.de}"
        if not says(p.de, [p.de]):
            yield f"only small words, say what it is about: {p.de}"
    for a, b in combinations([p.de for p in mission.phrases], 2):
        if alike(a, b):
            yield f"two sentences that say the same: {a} {b}"
