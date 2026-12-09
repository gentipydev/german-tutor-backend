"""The mistakes the brain knows about. The analyzer may only pick these keys;
the descriptions are our own words, the only text about a mistake that ever
goes into Nico's prompt, a whisper or a delegation answer."""

import re
from dataclasses import dataclass

from app.learners.schemas import CefrLevel

# Must match the check on pattern_key in
# supabase/migrations/20261209120000_nicos_brain.sql.
KEY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

OTHER = "other.misc"


@dataclass(frozen=True)
class MistakePattern:
    key: str
    description: str
    # The level from which it is worth pointing out. None: never whispered or
    # listed (OTHER), only kept.
    min_level: CefrLevel | None

    @property
    def category(self) -> str:
        return self.key.split(".", 1)[0]


A1, A2, B1 = CefrLevel.A1, CefrLevel.A2, CefrLevel.B1

_PATTERNS = [
    MistakePattern("word_order.verb_second", "the verb comes second in a main clause: "
                   "'Gestern bin ich…', not 'Gestern ich bin…'", A1),
    MistakePattern("word_order.verb_final", "after weil, dass, wenn or ob the verb goes "
                   "to the end", A2),
    MistakePattern("word_order.second_verb_end", "the infinitive or participle goes to "
                   "the end: 'Ich kann heute nicht kommen'", A1),
    MistakePattern("word_order.question", "yes/no questions start with the verb; "
                   "W-questions put it second", A1),
    MistakePattern("separable.prefix", "a separable prefix goes to the end: "
                   "'Ich rufe dich an'", A1),
    MistakePattern("tense.perfekt_auxiliary", "Perfekt with 'sein' for movement or "
                   "change ('ich bin gegangen'), 'haben' otherwise", A1),
    MistakePattern("tense.participle", "the form of the participle: 'gegessen', "
                   "'gemacht', 'angerufen'", A1),
    MistakePattern("tense.choice", "a tense that doesn't fit the time", A2),
    MistakePattern("conjugation.ending", "the verb ending matches the subject: "
                   "'du gehst', 'er geht'", A1),
    MistakePattern("conjugation.stem_change", "verbs that change their stem: "
                   "'du fährst', 'er liest', 'sie isst'", A1),
    MistakePattern("conjugation.modal", "modal verbs: 'ich kann', 'er muss' (no -t), "
                   "with an infinitive", A1),
    MistakePattern("gender.noun", "the gender of a noun (der, die, das)", A1),
    MistakePattern("article.missing_or_extra", "an article missing, or used where "
                   "German has none", A1),
    MistakePattern("case.accusative", "the accusative for a direct object: "
                   "'Ich habe einen Bruder'", A1),
    MistakePattern("case.dative_preposition", "the dative after mit, bei, von, zu, "
                   "aus, nach and seit", A1),
    MistakePattern("case.accusative_preposition", "the accusative after für, durch, "
                   "ohne, gegen and um", A2),
    MistakePattern("case.two_way_preposition", "'in die Stadt' (where to) against "
                   "'in der Stadt' (where)", A2),
    MistakePattern("case.dative_verb", "the dative after helfen, danken, gefallen and "
                   "gehören", A2),
    MistakePattern("case.pronoun", "the case of a pronoun: mich/mir, dich/dir, ihn/ihm",
                   A2),
    MistakePattern("adjective.ending", "adjective endings: 'ein guter Freund', "
                   "'mit dem neuen Auto'", A2),
    MistakePattern("plural.noun", "the plural form of a noun", A1),
    MistakePattern("preposition.choice", "which preposition: 'nach Hause', "
                   "'am Montag', 'warten auf'", A1),
    MistakePattern("negation.nicht_kein", "'kein' before nouns without a definite "
                   "article, otherwise 'nicht'", A1),
    MistakePattern("reflexive.pronoun", "the reflexive pronoun: 'ich freue mich'", A2),
    MistakePattern("word_choice.false_friend", "a word that looks like one in their "
                   "language but means something else (bekommen is not become)", A1),
    MistakePattern("word_choice.other", "a wrong or non-German word where a common "
                   "German one exists", A1),
    MistakePattern("relative.pronoun", "relative pronouns: 'der Mann, den ich kenne'",
                   B1),
    MistakePattern("mood.konjunktiv", "würde, hätte, wäre or könnte for wishes and "
                   "polite requests", B1),
    MistakePattern(OTHER, "another mistake", None),
]

CATALOG: dict[str, MistakePattern] = {p.key: p for p in _PATTERNS}
KEYS: tuple[str, ...] = tuple(CATALOG)

_LEVELS = list(CefrLevel)


def worth_pointing_out(key: str, level: CefrLevel) -> bool:
    """Whether a pattern belongs in what Nico hears for a learner at `level`."""
    p = CATALOG.get(key)
    if p is None or p.min_level is None:
        return False
    return _LEVELS.index(level) >= _LEVELS.index(p.min_level)


def describe(key: str) -> str:
    p = CATALOG.get(key)
    return p.description if p else CATALOG[OTHER].description
