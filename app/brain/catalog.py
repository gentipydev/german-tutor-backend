"""The mistakes the brain knows about. The analyzer may only pick these keys;
the descriptions are our own words, the only text about a mistake that ever
goes into Nico's prompt, a whisper or a delegation answer.

`label_de` and `description_de` are for the learner's notebook only
(app/notebook): German, never addressing the learner with du or Sie (example
sentences may), German quotation marks. They never reach a prompt.

A pattern can also be there for its grammar card alone (`heard=False`,
2026-12-21): a topic of the course that is explained and practised under
Grammatik, but that the analyzer isn't told about, so what the tutor hears in
a call is classified exactly as before."""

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
    # listed (OTHER), only kept, and shown where it was said.
    min_level: CefrLevel | None
    # The notebook's German name and explanation (OTHER has neutral ones).
    label_de: str = ""
    description_de: str = ""
    # Whether the analyzer may pick it (KEYS). False: only a grammar card.
    heard: bool = True
    # Its card isn't approved yet (content/drafts): nothing outside the drafts'
    # own checks knows of it (DRAFTS, not CATALOG).
    draft: bool = False

    @property
    def category(self) -> str:
        return self.key.split(".", 1)[0]


A0, A1, A2, B1 = CefrLevel.A0, CefrLevel.A1, CefrLevel.A2, CefrLevel.B1

_PATTERNS = [
    MistakePattern("word_order.verb_second", "the verb comes second in a main clause: "
                   "'Gestern bin ich…', not 'Gestern ich bin…'", A1,
                   label_de="Verb an Position 2",
                   description_de="Im Hauptsatz steht das Verb an zweiter Stelle: „Gestern "
                   "bin ich …“, nicht „Gestern ich bin …“."),
    MistakePattern("word_order.verb_final", "after weil, dass, wenn or ob the verb goes "
                   "to the end", A2,
                   label_de="Verb am Ende (weil, dass …)",
                   description_de="Nach weil, dass, wenn und ob steht das Verb am Ende: "
                   "„…, weil ich müde bin.“"),
    MistakePattern("word_order.second_verb_end", "the infinitive or participle goes to "
                   "the end: 'Ich kann heute nicht kommen'", A1,
                   label_de="Zweites Verb ans Ende",
                   description_de="Infinitiv und Partizip stehen am Satzende: „Ich kann "
                   "heute nicht kommen.“"),
    MistakePattern("word_order.question", "yes/no questions start with the verb; "
                   "W-questions put it second", A1,
                   label_de="Wortstellung in Fragen",
                   description_de="Ja/Nein-Fragen beginnen mit dem Verb: „Kommst du?“ "
                   "W-Fragen haben das Verb an Position 2: „Wann kommst du?“"),
    MistakePattern("separable.prefix", "a separable prefix goes to the end: "
                   "'Ich rufe dich an'", A1,
                   label_de="Trennbare Verben",
                   description_de="Die Vorsilbe steht am Ende: „Ich rufe dich an.“"),
    MistakePattern("tense.perfekt_auxiliary", "Perfekt with 'sein' for movement or "
                   "change ('ich bin gegangen'), 'haben' otherwise", A1,
                   label_de="Perfekt: sein oder haben?",
                   description_de="Bewegung und Veränderung mit „sein“: „Ich bin "
                   "gegangen.“ Sonst mit „haben“."),
    MistakePattern("tense.participle", "the form of the participle: 'gegessen', "
                   "'gemacht', 'angerufen'", A1,
                   label_de="Partizip II",
                   description_de="Die Form des Partizips: „gegessen“, „gemacht“, "
                   "„angerufen“."),
    MistakePattern("tense.choice", "a tense that doesn't fit the time", A2,
                   label_de="Die passende Zeitform",
                   description_de="Die Zeitform passt zur Zeit: Was vorbei ist, steht "
                   "meist im Perfekt."),
    MistakePattern("conjugation.ending", "the verb ending matches the subject: "
                   "'du gehst', 'er geht'", A1,
                   label_de="Verbendungen",
                   description_de="Die Endung passt zum Subjekt: „du gehst“, „er geht“, "
                   "„wir gehen“."),
    MistakePattern("conjugation.stem_change", "verbs that change their stem: "
                   "'du fährst', 'er liest', 'sie isst'", A1,
                   label_de="Verben mit Vokalwechsel",
                   description_de="Manche Verben ändern den Vokal: „du fährst“, „er "
                   "liest“, „sie isst“."),
    MistakePattern("conjugation.modal", "modal verbs: 'ich kann', 'er muss' (no -t), "
                   "with an infinitive", A1,
                   label_de="Modalverben",
                   description_de="„ich kann“, „er muss“ (ohne -t), dazu ein Infinitiv am "
                   "Ende."),
    MistakePattern("gender.noun", "the gender of a noun (der, die, das)", A1,
                   label_de="der, die oder das?",
                   description_de="Jedes Nomen hat sein Genus: der Tisch, die Lampe, das "
                   "Buch."),
    MistakePattern("article.missing_or_extra", "an article missing, or used where "
                   "German has none", A1,
                   label_de="Mit oder ohne Artikel?",
                   description_de="Ein Artikel fehlt, oder er steht dort, wo Deutsch "
                   "keinen braucht."),
    MistakePattern("case.accusative", "the accusative for a direct object: "
                   "'Ich habe einen Bruder'", A1,
                   label_de="Akkusativ",
                   description_de="Das direkte Objekt steht im Akkusativ: „Ich habe einen "
                   "Bruder.“"),
    MistakePattern("case.dative_preposition", "the dative after mit, bei, von, zu, "
                   "aus, nach and seit", A1,
                   label_de="Dativ nach mit, bei, von …",
                   description_de="Nach mit, bei, von, zu, aus, nach und seit kommt der "
                   "Dativ: „mit meiner Freundin“."),
    MistakePattern("case.accusative_preposition", "the accusative after für, durch, "
                   "ohne, gegen and um", A2,
                   label_de="Akkusativ nach für, ohne …",
                   description_de="Nach für, durch, ohne, gegen und um kommt der "
                   "Akkusativ: „für meinen Bruder“."),
    MistakePattern("case.two_way_preposition", "'in die Stadt' (where to) against "
                   "'in der Stadt' (where)", A2,
                   label_de="Wohin oder wo?",
                   description_de="„in die Stadt“ (wohin?), aber „in der Stadt“ (wo?)."),
    MistakePattern("case.dative_verb", "the dative after helfen, danken, gefallen and "
                   "gehören", A2,
                   label_de="Verben mit Dativ",
                   description_de="helfen, danken, gefallen und gehören brauchen den "
                   "Dativ: „Ich helfe dir.“"),
    MistakePattern("case.pronoun", "the case of a pronoun: mich/mir, dich/dir, ihn/ihm",
                   A2,
                   label_de="mich oder mir?",
                   description_de="Das Pronomen im richtigen Fall: mich/mir, dich/dir, "
                   "ihn/ihm."),
    MistakePattern("adjective.ending", "adjective endings: 'ein guter Freund', "
                   "'mit dem neuen Auto'", A2,
                   label_de="Adjektivendungen",
                   description_de="„ein guter Freund“, „mit dem neuen Auto“."),
    MistakePattern("plural.noun", "the plural form of a noun", A1,
                   label_de="Pluralformen",
                   description_de="Die Pluralform des Nomens: die Kinder, die Bücher, die "
                   "Autos."),
    MistakePattern("preposition.choice", "which preposition: 'nach Hause', "
                   "'am Montag', 'warten auf'", A1,
                   label_de="Die passende Präposition",
                   description_de="„nach Hause“, „am Montag“, „warten auf“."),
    MistakePattern("negation.nicht_kein", "'kein' before nouns without a definite "
                   "article, otherwise 'nicht'", A1,
                   label_de="nicht oder kein?",
                   description_de="„kein“ vor Nomen ohne bestimmten Artikel, sonst "
                   "„nicht“: „Ich habe kein Auto.“"),
    MistakePattern("reflexive.pronoun", "the reflexive pronoun: 'ich freue mich'", A2,
                   label_de="Reflexive Verben",
                   description_de="Das Reflexivpronomen gehört dazu: „Ich freue mich.“"),
    MistakePattern("word_choice.false_friend", "a word that looks like one in their "
                   "language but means something else (bekommen is not become)", A1,
                   label_de="Falsche Freunde",
                   description_de="Das Wort sieht bekannt aus, bedeutet aber etwas "
                   "anderes: „bekommen“ heißt nicht „become“."),
    MistakePattern("word_choice.other", "a wrong or non-German word where a common "
                   "German one exists", A1,
                   label_de="Das passende Wort",
                   description_de="Hier passt ein anderes, übliches deutsches Wort besser."),
    MistakePattern("relative.pronoun", "relative pronouns: 'der Mann, den ich kenne'",
                   B1,
                   label_de="Relativpronomen",
                   description_de="Das Pronomen passt zu Genus und Fall: „der Mann, den "
                   "ich kenne“."),
    MistakePattern("mood.konjunktiv", "würde, hätte, wäre or könnte for wishes and "
                   "polite requests", B1,
                   label_de="Konjunktiv II",
                   description_de="würde, hätte, wäre und könnte für Wünsche und höfliche "
                   "Bitten."),
    MistakePattern(OTHER, "another mistake", None,
                   label_de="Kleine Korrektur",
                   description_de="So sagt man es auf Deutsch."),
    # ---- For their grammar cards alone (heard=False) ----
    MistakePattern("conjugation.sein_haben", "the forms of sein and haben: 'ich bin', "
                   "'du hast'", A0, heard=False,
                   label_de="sein und haben",
                   description_de="Zwei Verben mit eigenen Formen: „ich bin“, „du bist“, "
                   "„er ist“; „ich habe“, „du hast“, „er hat“."),
    MistakePattern("question.word", "the question words: wer, was, wo, wohin, woher, "
                   "wann, wie, warum", A0, heard=False,
                   label_de="wer, was, wo, wann?",
                   description_de="Das Fragewort fragt nach einem Teil des Satzes: „Wo“ "
                   "nach dem Ort, „Wann“ nach der Zeit, „Wer“ nach der Person."),
    MistakePattern("conjugation.imperative", "the imperative: 'Komm!', 'Kommt!', "
                   "'Kommen Sie!'", A1, heard=False,
                   label_de="Imperativ",
                   description_de="Bitten und Aufforderungen: „Komm!“, „Kommt!“, "
                   "„Kommen Sie!“."),
    MistakePattern("article.possessive", "the possessive articles: mein, dein, sein, ihr, "
                   "unser, euer", A1, heard=False,
                   label_de="mein, dein, sein, ihr",
                   description_de="Wem etwas gehört, zeigt der Stamm; die Endung passt "
                   "zum Nomen: „mein Bruder“, „meine Schwester“."),
    MistakePattern("connector.main", "und, aber, oder and denn join two main clauses: the "
                   "verb stays second", A1, heard=False,
                   label_de="und, aber, oder, denn",
                   description_de="Vier Wörter verbinden zwei Hauptsätze. Das Verb bleibt "
                   "auf Position 2: „…, denn ich bin müde.“"),
    MistakePattern("tense.war_hatte", "the past of sein and haben: 'ich war', 'ich hatte'",
                   A1, heard=False,
                   label_de="war und hatte",
                   description_de="Bei sein und haben nimmt man meist das Präteritum: "
                   "„Ich war müde.“ „Ich hatte keine Zeit.“"),
    MistakePattern("comparison.form", "comparison: 'größer als', 'am größten'", A2,
                   heard=False,
                   label_de="größer, am größten",
                   description_de="Der Komparativ hat -er, oft mit Umlaut: „größer als“. "
                   "Der Superlativ hat am und -sten: „am größten“."),
    MistakePattern("tense.modal_past", "the past of modal verbs: 'konnte', 'musste', "
                   "'wollte'", A2, heard=False,
                   label_de="konnte, musste, wollte",
                   description_de="Modalverben stehen in der Vergangenheit im "
                   "Präteritum, ohne Umlaut: „Ich konnte nicht kommen.“"),
    MistakePattern("preposition.verb", "verbs with a fixed preposition: 'warten auf', "
                   "'denken an'", A2, heard=False,
                   label_de="warten auf, denken an",
                   description_de="Manche Verben haben eine feste Präposition: „Ich warte "
                   "auf den Bus.“ „Ich denke an dich.“"),
    MistakePattern("article.dieser", "dieser, jeder and welcher take the endings of der, "
                   "die, das", A2, heard=False,
                   label_de="dieser, jeder, welcher",
                   description_de="Die drei haben die Endungen von der, die, das: „dieser "
                   "Tisch“, „diese Lampe“, „dieses Buch“."),
    # ---- Drafts: their cards wait for approval (scripts/drafts.py) ----
    MistakePattern("pronoun.subject", "the subject pronouns: ich, du, er, sie, es, wir, "
                   "ihr, Sie", A0, heard=False,
                   label_de="ich, er, wir …",
                   description_de="Wörter für Personen und Dinge: „Das ist Tom. Er kommt "
                   "aus Berlin.“ „Der Tisch ist neu. Er ist schön.“"),
    MistakePattern("phrase.polite_request", "polite requests: 'ich hätte gern', 'ich "
                   "möchte', 'könnten Sie'", A1, heard=False,
                   label_de="Höflich bitten: ich hätte gern",
                   description_de="So klingt eine Bitte höflich: „Ich hätte gern einen "
                   "Tee.“ „Könnten Sie mir helfen?“"),
    MistakePattern("phrase.es_gibt", "'es gibt' and the accusative: 'es gibt einen "
                   "Park'", A1, heard=False,
                   label_de="es gibt",
                   description_de="„Es gibt“ sagt, was da ist, und bleibt immer gleich. "
                   "Danach steht der Akkusativ: „Hier gibt es einen Park.“"),
    MistakePattern("time.clock_date", "clock times and dates: 'um halb acht', 'am "
                   "dritten Mai'", A1, heard=False,
                   label_de="Uhrzeit und Datum",
                   description_de="Die Uhrzeit steht mit um: „um halb acht“. Das Datum "
                   "steht mit am: „am dritten Mai“."),
    MistakePattern("negation.nicht_position", "where 'nicht' stands: at the end, but "
                   "before adjectives, prepositions and the second verb", A1, heard=False,
                   label_de="Wo steht „nicht“?",
                   description_de="Meist am Ende: „Ich arbeite heute nicht.“ Aber vor "
                   "Adjektiven, vor dem zweiten Verb und meist vor Präpositionen: „Das ist "
                   "nicht gut.“"),
    MistakePattern("connector.adverb", "deshalb and trotzdem: the verb comes right after "
                   "them", A2, heard=False,
                   label_de="deshalb und trotzdem",
                   description_de="Beide stehen oft auf Position 1, das Verb kommt gleich "
                   "danach: „Es regnet, deshalb bleibe ich hier.“"),
    MistakePattern("passive.werden", "the passive: werden and the participle at the end: "
                   "'Das Auto wird repariert'", B1, heard=False, draft=True,
                   label_de="Passiv mit werden",
                   description_de="Im Passiv ist wichtig, was passiert, und nicht, wer es "
                   "macht: „Das Auto wird repariert.“"),
    MistakePattern("passive.modal", "the passive with a modal verb: 'Die Miete muss "
                   "bezahlt werden'", B1, heard=False, draft=True,
                   label_de="Passiv mit müssen, können …",
                   description_de="Mit einem Modalverb stehen am Ende das Partizip und "
                   "danach „werden“: „Die Miete muss bezahlt werden.“"),
    MistakePattern("case.genitive_preposition", "the genitive after wegen and trotz: 'wegen "
                   "des Regens'", B1, heard=False, draft=True,
                   label_de="Genitiv nach wegen und trotz",
                   description_de="Nach wegen und trotz steht der Genitiv: „wegen des "
                   "Regens“, „trotz der Kälte“."),
]

CATALOG: dict[str, MistakePattern] = {p.key: p for p in _PATTERNS if not p.draft}
# Patterns whose cards are drafts: for the checks on them, and nothing else.
DRAFTS: dict[str, MistakePattern] = {p.key: p for p in _PATTERNS if p.draft}
# What the analyzer may pick.
KEYS: tuple[str, ...] = tuple(p.key for p in CATALOG.values() if p.heard)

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
