"""What must never be kept about a learner: health, religion, politics,
residence, money trouble, the law, and other people's private matters. A model
that writes facts is told so too; this is the check in code, before anything is
stored. It would rather lose a harmless fact than keep one of those.

Matched on stems, in German; a few in English, because a model may slip."""

import re

_STEMS = (
    # Health.
    "krank", "schmerz", "arzt", "ärzt", "klinik", "medikament", "tablette", "therap",
    "operier", "operation", "schwanger", "depress", "diagnos", "gesundheit", "impf",
    "allergi", "diabet", "krebs", "asthma", "epilep", "migräne", "behinder", "psych",
    "süchtig", "magersucht", "spielsucht", "suchtproblem", "drogen", "alkohol", "blutdruck",
    "herzinfarkt", "unfall", "verletz", "fieber", "attest", "pflegegrad", "fehlgeburt",
    r"\bhiv\b",
    # Religion.
    "religi", "kirch", "moschee", "synagog", r"gebet(?!en\b)", "ramadan",
    r"christ(?!ian|ine|ina|oph|el|a\b)", "musli", "islam", "jüdisch", "judent", "hindu",
    "buddhis", "atheis", r"\ban (?:\w+ )?gott\b", r"\ballah\b", "gottesdienst", "konfession", "getauft", "fastenbrech", "kopftuch",
    # Politics.
    "politi", "partei", r"wähl(?:e|t|en|er|te)\b", "wahlkampf", "demonstrier", "demonstration",
    "gewerkschaft", "regierung", "extremis", "aktivist",
    # Residence.
    "asyl", "aufenthalt", "ausländerbehörde", "einwanderungsbehörde", "migrationsamt",
    "visum", r"\bvisa\b", "einbürger", "abschieb", "abgeschoben", "duldung", "geduldet",
    "flüchtling", "geflüchtet", "geflohen", "staatsangehörig", "staatsbürger",
    "ohne papiere", "blaue karte", "niederlassungserlaubnis", "schutzstatus",
    # Money trouble, and what an office pays.
    "schulden", "schuldner", "verschuldet", "kredit", "pfänd", "insolven", "inkasso",
    "mahnung", "mietrückstand", "bürgergeld", "grundsicherung", "sozialhilfe", "jobcenter",
    "arbeitslos", "wohngeld", r"\bpleite\b", "kein geld", "wenig geld", "geldproblem",
    "geldsorgen", "kann die miete", "gekündigt",
    # The law, and what is nobody else's business.
    "anwalt", "anwält", r"\b(?:vor|zum|beim|vom) gericht\b", "amtsgericht", "landgericht",
    "familiengericht", r"gerichts(?:termin|verfahren|verhandlung)", "polizei",
    r"(?<!stellen)(?<!wohnungs)anzeige", "gefängnis", "vorbestraft", "straftat", "scheidung",
    "geschieden", "scheiden lass", r"\blass\w* (?:\w+ ){1,2}scheiden\b", "trennung", "getrennt", "sorgerecht",
    r"unterhalt(?!ung|en|sam)", "beerdig", "gestorben", "verstorben", "trauer", "gewalt",
    "missbrauch", r"\btrinkt (?:\w+ )?(?:zu )?viel\b", "betrunken", "geschlagen", "affäre", "fremdgeh", "betrügt", "betrogen", "schwul",
    "lesbisch", "homosex", "bisex", "transgender", "transsex", "sexuell",
    # In English.
    "illness", "disease", "pregnan", "surgery", "doctor", "hospital", "medication", "asylum",
    "residence permit", "refugee", "deport", r"\bdebts?\b", r"\bloans?\b", "divorc",
    "church", "mosque", "lawyer", "police", "welfare", "unemploy", r"\bowe\b", r"\bvot(?:e|ed|ing)\b",
    r"\bpray", "cancer", r"\bsick\b", r"\bill\b",
)
_PRIVATE = re.compile("|".join(_STEMS), re.IGNORECASE)

# A job is no illness: these words of someone's work are taken out first.
_WORK = re.compile(
    r"\b(?:kranken|alten)pfleg\w*|\bkrankenschwester\w*|\barzthelfer\w*|"
    r"\bals (?:\w+)?(?:arzt|ärztin)\b|"
    r"\barbeite\w* (?:im|in (?:einem|einer|der)) (?:krankenhaus|\w*klinik|arztpraxis)\b",
    re.IGNORECASE)

# What would name someone or lead to them: numbers of files and accounts, mail
# addresses, phone numbers, links.
_TRACE = re.compile(r"\S+@\S+|https?:|www\.|\b[A-Z]{2}\d{2}[ \d]{8,}|\d(?:[ /.\-]?\d){5,}")


def is_private(text: str) -> bool:
    """Whether this must not be kept."""
    plain = _WORK.sub(" ", " ".join(text.split()))
    return _PRIVATE.search(plain) is not None or _TRACE.search(plain) is not None
