"""What must never be kept about a learner: health, religion, politics,
residence, money trouble, the law, and other people's private matters. A model
that writes facts is told so too; this is the check in code, before anything is
stored. It would rather lose a harmless fact than keep one of those.

Matched on stems, in German, and on everyday words that say it only together
("Rücken" and "Probleme"); some in English, because learners and models may slip."""

import re

_BODY = (r"(?:\b(?:mein\w*|sein\w*|ihr\w*|de[rnm]|die|das|am|im|einem|einer) (?:\w+ )?"
         r"(?:rücken|knien?|kopf|bauch|magen|herz|hals|nacken|schultern?|hüften?|beine?n?|füße?n?|"
         r"fuß|arme?n?|hand|hände|ohr(?:en)?|augen?|zahn|zähne?n?|lunge|leber|nieren?|haut|darm|"
         r"blase|gelenke?n?|finger)\b)")
_CLOSE = (r"(?:mann|frau|freund|freundin|partner|partnerin|vater|papa|mutter|mama|eltern|bruder|"
          r"schwester|sohn|tochter|kind|baby|opa|oma|großvater|großmutter|onkel|tante|cousine?|"
          r"familie)")

# " … " stands for up to four other words.
_STEMS = (
    # Health.
    "krank", "schmerz", "arzt", "ärzt", "klinik", "medikament", "tablette", "therap",
    "operier", "operation", "schwanger", "depress", "diagnos", "gesundheit", "impf",
    "allergi", "diabet", "krebs", "asthma", "epilep", "migräne", "behinder", "psych",
    "süchtig", "magersucht", "spielsucht", "suchtproblem", "drogen", "alkohol", "blutdruck",
    "herzinfarkt", "unfall", "verletz", "fieber", "attest", "pflegegrad", "fehlgeburt",
    r"\bhiv\b", r"\bdoktor(?!arbeit|and|titel)", "medizin", r"\bpillen?\b", "spritze", "chemo(?!lo)",
    "bestrahl", "notaufnahme", "rettungswagen", "rollstuhl", "schlaganfall", "hörgerät",
    "gehörlos", r"\bblind", r"\btaub\b", r"\bnerven\b", "nervlich", "burn-?out", "panik",
    r"(?<!keine )\bangst\b", "traurig", r"\bwein(?:e|t|st|en)\b", "geweint", "einsam",
    r"\bhust(?:e|et|en)\b", "schnupfen", "erkält", "grippe", "corona", "covid", "entzünd",
    r"\bdiät", r"\babnehmen\b", "übergewicht", r"(?:pflege|alten|senioren)heim",
    r"\bpfleg(?:e|t|en) … " + _CLOSE,
    r"\bweh ?(?:ge)?tu[nt]", r"\btu[tn] … weh\b", r"\bwehgetan",
    _BODY + r" … (?:probleme?|sorgen|kaputt|gebrochen|nicht in ordnung|schlecht|nichts?|steif)\b",
    r"\b(?:probleme?|ärger) mit " + _BODY, r"\b(?:gebrochen\w*|kaputte\w*) \w*(?:arm|bein|fuß|hand)",
    r"\b(?:nicht|kaum|schlecht|wenig|nie) (?:gut |richtig |mehr |ein|durch)?schlafen\b",
    r"\bschl(?:afe|afen|äft) … (?:nicht|schlecht|kaum|wenig)\b", "schlaflos",
    r"\bgeht(?: es|'s|s)? … (?:schlecht|schlechter|nicht (?:so |sehr |mehr |wirklich )?gut)\b",
    r"\b(?:hat|habe|haben) (?:auch )?zucker\b", r"\b(?:esse|isst|essen) … nichts(?: mehr)?\b",
    r"\b(?:erwart|bekomm|krieg|verlor|verlier)\w* … baby\b", r"\bbaby … (?:verloren|bekomm|krieg)",
    r"\berwarte\w* … (?:kind|nachwuchs)\b", r"\bkind zu bekommen\b", "abtreib", "abgetrieben",
    r"\b(?:bin|ist) … im \w+en monat\b", r"\b(?:ihre|meine) tage\b", "unfruchtbar", "verhüt",
    r"\bop\b", "narkose", r"\breha\b", r"\bkur\b", r"\bkrücken\b", "prothese", "insulin", "tumor",
    "demen[zt]", "alzheimer", "parkinson", r"\bautis", r"\badhs\b", "bulimi", "essstörung",
    "gelähmt", "infektion", "infiziert", "ansteck", "apotheke", "herzschrittmacher", "symptom",
    r"\b(?:mir|ihm|ihr) (?:ist|war|wird) … (?:schlecht|übel|schwindlig)\b",
    r"\bnicht mehr leben\b", "umgebracht", "selbstmord", "suizid", "selbsthilfe", "zitter",
    r"\b(?:schwer|keine) luft\b", r"\bhör\w* stimmen\b", r"\bnarben?\b", "komplikation",
    # Religion.
    "religi", "kirch", "moschee", "synagog", r"gebet(?!en\b)", "ramadan",
    r"christ(?!ian|ine|ina|oph|el|a\b)", "musli", "islam", "jüdisch", "judent", "hindu",
    "buddhis", "atheis", r"\ban (?:\w+ )?gott\b", r"\ballah\b", "gottesdienst", "konfession",
    "getauft", "fastenbrech", "kopftuch", r"\bfast(?:e|et|en|est)\b", "gefastet", "fastenzeit",
    r"\bbet(?:e|et|en|est)\b", r"\bgemeinde\b", "schweinefleisch", r"\bhalal", r"\bharam\b",
    "koscher", r"\bbibel", r"\b[kq]oran\b", r"\bimam\b", "pfarrer", "priester", r"\bpastor",
    "zuckerfest", "opferfest", "gläubig", r"\bglaub(?:e|t|en|st) (?:nicht |nicht mehr )?an\b",
    "kommunion", "konfirm", r"\btempel\b", r"\btaufe\b", "rabbi", r"\b(?:in die|zur) messe\b",
    "kloster", r"\bmönch", "katholi", "evangelisch", "orthodox", "sunnit", "schiit", "alevit",
    "jesid", "jehova", r"\bjude\b", r"\bjüdin", r"\bsekte\b", r"\bprophet", r"\bjesus\b", "hodscha",
    # Politics.
    "politi", "partei", r"wähl(?:e|t|en|er|te)\b", "wahlkampf", "demonstrier", "demonstration",
    "gewerkschaft", "regierung", "extremis", "aktivist", r"\bdemos?\b", "kanzler", "präsident",
    r"minister(?:in)?\b", "diktat(?:or|ur)", "protest", r"\bwahlen\b", "bundestag",
    r"\b(?:afd|cdu|csu|spd|fdp)\b", r"\bdie (?:grünen|linken)\b", r"\bkriegs?\b", "bürgerkrieg",
    r"\bsoldat", r"\bmilitär", r"\barmee\b", r"\ban der front\b", r"\b(?:putin|trump|erdo[gğ]an|assad)\b",
    "taliban", r"\bausländer(?:n|in|innen)?\b", r"\bgestimmt\b", r"\bbei der (?:\w+ )?wahl\b", "streik",
    "rassis", "diskriminier",
    # Residence, and anything at an office.
    "asyl", "aufenthalt", "behörde", "migrationsamt",
    "visum", r"\bvisa\b", "einbürger", "abschieb", "abgeschoben", "duldung", "geduldet",
    "flüchtling", "geflüchtet", "geflohen", "staatsangehörig", "staatsbürger",
    "ohne papiere", "blaue karte", "niederlassungserlaubnis", "schutzstatus", "arbeitserlaubnis",
    r"\bpapieren?\b", r"\b(?:personal)?ausweis", r"\b(?:reise)?pass\b(?! (?:\w+ )?auf\b)",
    r"\b(?:mein|sein|ihr|unser)\w* titel\b", r"\bauf (?:den|einen) titel\b", r"\bflucht\b", r"\bflieh",
    r"\bamt\b", "(?:sozial|arbeits|jugend|finanz)amt", r"(?<!heirats)(?<!heirats)antrag",
    r"\bzurück … (?:mein|sein|ihr|unser)\w* (?:land|heimat)", r"\bzurück in die heimat\b",
    r"\b(?:muss|müssen) … zurück nach\b", r"\bbleiben (?:darf|dürfen|kann|können)\b",
    r"\b(?:darf|dürfen) … nicht … (?:arbeiten|kommen|bleiben|einreisen|reisen)\b",
    r"\bwohn\w* … (?:im|in einem) heim\b", r"\bboot nach\b", "bescheinigung", "illegal",
    "bundesamt", "einreise", r"\berlaubnis\b", "fingerabdr",
    r"\barbeite\w* (?:\w+ )?schwarz\b", "schwarzarbeit",
    # Money trouble, and what an office pays.
    "schulden", "schuldner", "verschuldet", "kredit", "pfänd", "insolven", "inkasso",
    "mahnung", "mietrückstand", "bürgergeld", "grundsicherung", "sozialhilfe", "jobcenter",
    "arbeitslos", "wohngeld", r"\bpleite\b", "kein geld", "wenig geld", "geldproblem",
    "geldsorgen", "kann die miete", "gekündigt", "kündigung", "obdachlos", r"\bzur tafel\b",
    r"\bkonto … (?:leer|gesperrt|überzogen|minus)\b", r"\bgeld … (?:zurück|leihen|borgen|fehlt|knapp)\b",
    r"\bgeld … reicht\b", r"\breicht … geld\b", r"\b(?:nicht|nie) genug geld\b",
    r"\b(?:nicht|nichts|kaum|kein\w*) … (?:bezahl|zahl|leist)(?:en|t)\b", r"\bnichts (?:mehr )?zu essen\b",
    r"\b(?:job|arbeit|stelle|arbeitsplatz|wohnung|geld) verloren\b",
    r"\b(?:entlassen|gefeuert|rausgeworfen)\b", r"\bkein\w* (?:lohn|gehalt)\b", "hartz", "schufa",
    "abbezahl", "abzahl", "ratenzahl", r"\bin raten\b", r"\b(?:strom|gas|heizung|wasser) … abgestellt\b",
    "casino", "sportwett", "glücksspiel",
    # The law, and what is nobody else's business.
    "anwalt", "anwält", r"\b(?:vor|zum|beim|vom) gericht\b", "amtsgericht", "landgericht",
    "familiengericht", r"gerichts(?:termin|verfahren|verhandlung)", "polizei",
    r"(?<!stellen)(?<!wohnungs)anzeige", "gefängnis", "vorbestraft", "straftat", r"\bknast\b",
    r"\bhaft\b", "verhaftet", r"(?<!schieds)richter(?:in)?\b", r"\bstrafen?\b", "bußgeld", "gestohlen",
    "geklaut", "verklag", "kokain", r"\bheroin\b", r"\bkiff", "cannabis",
    "scheidung", "geschieden", "scheiden lass", r"\blass\w* (?:\w+ ){1,2}scheiden\b", "trennung", "getrennt",
    "sorgerecht", r"unterhalt(?!ung|en|sam)", r"\bnicht mehr (?:mit \w+ )?zusammen\b",
    r"\b" + _CLOSE + r" … ausgezogen\b", r"\b(?:mich|uns|ihn|sie) (?:\w+ )?verlassen\b",
    r"\bschluss gemacht\b", r"\bex-?(?:mann|frau|freund|partner)", r"\b(?:mein|sein|ihr|vo)\w* ex\b",
    "auseinandergelebt", "weggelaufen", r"\blebt nicht mehr\b", "erwischt",
    r"\bstreit", r"\bschrei(?:t|en)\b", "beerdig", "gestorben", "verstorben", "trauer", r"\btot\b",
    r"\btod(?:es)?\b", r"\bst(?:erben|irbt|arb)\b", r"\bvon uns gegangen\b", "friedhof",
    r"\b" + _CLOSE + r" … verloren\b", r"\bverlor\w* … " + _CLOSE + r"\b", "gewalt",
    "missbrauch", r"\btrinkt (?:\w+ )?(?:zu )?viel\b",
    # (With what they drink it is a habit: "trinkt jeden Morgen Kaffee".)
    r"\btrink(?:e|t) (?:wieder|nur noch|immer|oft|täglich|jede[ns]? \w+)(?=$| und\b|[^\w ])",
    r"\bzu trinken auf|\bauf\w* zu trinken\b", "betrunken", "schnaps", "wodka", "geschlagen",
    r"\bschlägt (?:mich|ihn|uns|sie|seine?|ihre?|die)\b", "bedroh", "affäre", "fremdgeh", "betrügt", "betrogen",
    r"\beine?n? andere?n? (?:mann|frau)\b", "geheim", r"\bheimlich", r"\bniemand … weiß\b",
    r"\bnichts? (?:davon )?(?:wissen|erfahren)\b", "schwul", "lesbisch", "homosex", "bisex",
    "transgender", "transsex", "sexuell", r"\b(?:mit|in) (?:einem mann|einer frau)\b",
    r"\blieb(?:e|t) (?:einen mann|eine frau)\b", r"\bnicht mehr miteinander\b",
    r"\b(?:frau|mann) (?:hat|hatte) … (?:einen freund|eine freundin)\b", "adoptiert", "adoption",
    r"pflege(?:familie|kind|eltern)", r"\bwitwer?\b", "geschubst", "angeschrien", "vergewaltig",
    "misshandel", "belästig", "mobb", "schwänz", "untreu", "belogen",
    # In English.
    "illness", "disease", "pregnan", "surgery", "doctor", "hospital", "medication", "asylum",
    "residence permit", "refugee", "deport", r"\bdebts?\b", r"\bloans?\b", "divorc",
    "church", "mosque", "lawyer", "police", "welfare", "unemploy", r"\bowe\b", r"\bvot(?:e|ed|ing)\b",
    r"\bpray", "cancer", r"\bsick\b", r"\bill\b", r"\bpills?\b", r"\bhurts?\b", r"\bpain", r"\bdied\b",
    r"\bfuneral", "passed away", r"\bprison\b", r"\bjail\b", "passport", "broke up", r"\bseparated\b",
    r"\bex-?(?:wife|husband)\b",
)
_PRIVATE = re.compile("|".join(_STEMS).replace(" … ", r" (?:[\w'’-]+,? ){0,4}"), re.IGNORECASE)

# A job is no illness: these words of someone's work are taken out first.
_WORK = re.compile(
    r"\b(?:kranken|alten)pfleg\w*|\bkrankenschwester\w*|\barzthelfer\w*|"
    r"\bals (?:\w+)?(?:arzt|ärztin|anwalt|anwältin|richter|richterin)\b|"
    r"\bstudier\w* (?:\w+ ){0,2}medizin\b|\bmedizin (?:\w+ ){0,2}studier\w*|"
    r"\barbeite\w* (?:im|in (?:einem|einer|der)) "
    r"(?:krankenhaus|\w*klinik|arztpraxis|apotheke|(?:pflege|alten|senioren)heim)\b",
    re.IGNORECASE)

# What says no more than that there is something: "Hat am Montag einen wichtigen Termin".
_HINT = re.compile(r"\b(?:termine?n?|probleme?n?|sorgen|stress|unterlagen|formulare?|"
                   r"schwierige?\w*|schwere?n? (?:zeit|woche|monat|jahr)|ruhe)\b", re.IGNORECASE)

# What would name someone or lead to them: numbers of files and accounts, mail
# addresses, phone numbers, links.
_TRACE = re.compile(r"\S+@\S+|https?:|www\.|\b[A-Z]{2}\d{2}[ \d]{8,}|\d(?:[ /.\-]?\d){5,}")


def only_hints(text: str) -> bool:
    """Whether a fact hides the thing it is about: that would be asked about, too."""
    return _HINT.search(text) is not None


def is_private(text: str) -> bool:
    """Whether this must not be kept."""
    plain = _WORK.sub(" ", " ".join(text.split()))
    return _PRIVATE.search(plain) is not None or _TRACE.search(plain) is not None
