"""The places a learner has an appointment at, each as a rehearsal: who the
tutor plays, the situation, three sentences for the day, and the few facts
about such an appointment that are checked. Each fact has its source and the
day it was read; nothing else is ever said as a fact.

Only language, never advice: a question about rights goes back to the office or
an advice centre (app/appointments/script.py says so to the tutor).

`tests/appointments/test_situations.py` holds every situation to the check its
personal version must pass (app/appointments/check.py)."""

from dataclasses import dataclass
from datetime import date

from app.topics.schemas import BothForms, Example, Mission, Phrase, Role

READ = date(2026, 12, 24)


@dataclass(frozen=True)
class Checked:
    """One fact, as the learner may read it."""

    de: str
    en: str
    source: str  # who says so
    url: str
    read: date = READ


@dataclass(frozen=True)
class Situation:
    """`id` is stored and stays."""

    id: str
    name_de: str  # in the list: "Bürgeramt"
    name_en: str
    # What the tutor knows of it afterwards ("Was Nico weiß"): the kind of place,
    # never the reason.
    fact_de: str
    mission: Mission
    facts: tuple[Checked, ...]
    # What people go there for: the app offers them, so nobody has to type.
    matters: tuple[tuple[str, str], ...]
    # The reason for an appointment here can be one of the things we never keep:
    # the learner's own wording stays out of the database.
    sensitive: bool = False
    # How the tutor plays it, if there is something to say about that.
    play: str = ""


def _mission(role: tuple[str, str, str], situation: tuple[str, str],
             opening: tuple[str, str], *phrases: tuple[str, str]) -> Mission:
    return Mission(role=Role(m=role[0], f=role[1], en=role[2]),
                   situation=Example(de=situation[0], en=situation[1]),
                   opening=BothForms(m=opening[0], f=opening[1]),
                   phrases=[Phrase(de=de, en=en) for de, en in phrases])


_CLERK = ("Sachbearbeiter", "Sachbearbeiterin")

SITUATIONS: tuple[Situation, ...] = (
    Situation(
        id="buergeramt", name_de="Bürgeramt", name_en="Citizens' office",
        fact_de="Termin beim Bürgeramt",
        mission=_mission(
            (*_CLERK, "clerk at the citizens' office"),
            ("Du hast einen Termin im Bürgeramt und sagst, was du brauchst.",
             "You have an appointment at the citizens' office and say what you need."),
            ("Wir üben deinen Termin: Du bist im Bürgeramt, ich bin der Sachbearbeiter.",
             "Wir üben deinen Termin: Du bist im Bürgeramt, ich bin die Sachbearbeiterin."),
            ("Guten Tag, ich habe einen Termin.", "Hello, I have an appointment."),
            ("Welche Unterlagen brauchen Sie von mir?", "Which papers do you need from me?"),
            ("Können Sie das bitte langsamer sagen?", "Could you say that more slowly, please?")),
        facts=(
            Checked("Wer umzieht, meldet die neue Wohnung innerhalb von zwei Wochen nach dem "
                    "Einzug an.",
                    "If you move, you register the new home within two weeks of moving in.",
                    "Bundesmeldegesetz, § 17",
                    "https://www.gesetze-im-internet.de/bmg/__17.html"),
            Checked("Zur Anmeldung gehören der Personalausweis oder der Reisepass und die "
                    "Wohnungsgeberbestätigung vom Vermieter.",
                    "To register you need your ID card or passport and the landlord's written "
                    "confirmation that you moved in.",
                    "BayernPortal",
                    "https://www.bayernportal.de/dokumente/leistung/8444082781"),
        ),
        matters=(("Ich möchte meine neue Wohnung anmelden.", "Register my new home"),
                 ("Ich brauche einen neuen Reisepass.", "Get a new passport"),
                 ("Ich brauche ein Führungszeugnis.", "Get a certificate of good conduct"))),
    Situation(
        id="jobcenter", name_de="Jobcenter", name_en="Job centre",
        fact_de="Termin beim Jobcenter", sensitive=True,
        mission=_mission(
            (*_CLERK, "adviser at the job centre"),
            ("Du hast einen Termin im Jobcenter und sprichst über deine Arbeit und deine Pläne.",
             "You have an appointment at the job centre and talk about work and your plans."),
            ("Wir üben deinen Termin: Du bist im Jobcenter, ich bin der Sachbearbeiter.",
             "Wir üben deinen Termin: Du bist im Jobcenter, ich bin die Sachbearbeiterin."),
            ("Guten Tag, ich habe eine Einladung bekommen.", "Hello, I've received an invitation."),
            ("Ich suche Arbeit als …", "I'm looking for work as …"),
            ("Können Sie mir das bitte aufschreiben?", "Could you write that down for me, please?")),
        facts=(
            Checked("Bring deinen Personalausweis oder deinen Reisepass mit.",
                    "Bring your ID card or your passport.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/grundsicherung/termin-jobcenter"),
            Checked("Wenn du nicht kommen kannst, sag rechtzeitig Bescheid, nenn den Grund und "
                    "schick einen Nachweis.",
                    "If you can't come, tell them in good time, give the reason and send proof.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/grundsicherung/termin-jobcenter"),
            Checked("Du kannst eine Person mitnehmen, der du vertraust.",
                    "You can bring someone you trust.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/grundsicherung/termin-jobcenter"),
        ),
        matters=(("Ich möchte über einen Deutschkurs sprechen.", "Talk about a German course"),
                 ("Ich suche eine Arbeit.", "Look for work"),
                 ("Es fehlen noch Unterlagen.", "Papers are still missing"))),
    Situation(
        id="auslaenderbehoerde", name_de="Ausländerbehörde", name_en="Foreigners' office",
        fact_de="Termin bei der Ausländerbehörde", sensitive=True,
        mission=_mission(
            (*_CLERK, "clerk at the foreigners' office"),
            ("Du hast einen Termin in der Ausländerbehörde und gibst deine Unterlagen ab.",
             "You have an appointment at the foreigners' office and hand in your papers."),
            ("Wir üben deinen Termin: Du bist in der Ausländerbehörde, ich bin der "
             "Sachbearbeiter.",
             "Wir üben deinen Termin: Du bist in der Ausländerbehörde, ich bin die "
             "Sachbearbeiterin."),
            ("Guten Tag, hier sind meine Unterlagen.", "Hello, here are my papers."),
            ("Fehlt noch etwas?", "Is anything missing?"),
            ("Wann bekomme ich Bescheid?", "When will I hear from you?")),
        facts=(
            Checked("Beantrage die Verlängerung, bevor dein Aufenthaltstitel abläuft.",
                    "Apply for the extension before your residence permit runs out.",
                    "Aufenthaltsgesetz, § 81",
                    "https://www.gesetze-im-internet.de/aufenthg_2004/__81.html"),
            Checked("Bring alle Unterlagen mit, die in deinem Schreiben stehen.",
                    "Bring all the papers your letter lists.",
                    "Migrationsamt Bremen",
                    "https://www.service.bremen.de/dienstleistungen/"
                    "aufenthaltserlaubnis-verlaengern-9926"),
        ),
        matters=(("Ich möchte meinen Aufenthaltstitel verlängern.",
                  "Extend my residence permit"),
                 ("Ich möchte Unterlagen abgeben.", "Hand in papers"),
                 ("Ich habe eine neue Adresse.", "Tell them my new address"))),
    Situation(
        id="arzt", name_de="Arztpraxis", name_en="Doctor's",
        fact_de="Termin beim Arzt", sensitive=True,
        mission=_mission(
            ("Arzt", "Ärztin", "doctor"),
            ("Du hast einen Termin in der Arztpraxis und sagst, was dir fehlt.",
             "You have an appointment at the doctor's and say what's wrong."),
            ("Wir üben deinen Termin: Du bist in der Praxis, ich bin der Arzt.",
             "Wir üben deinen Termin: Du bist in der Praxis, ich bin die Ärztin."),
            ("Seit … geht es mir nicht gut.", "I haven't felt well since …"),
            ("Wie oft muss ich das nehmen?", "How often do I have to take this?"),
            ("Das habe ich nicht verstanden.", "I didn't understand that.")),
        facts=(
            Checked("Nimm deine Versichertenkarte mit und alles, was andere Ärzte schon "
                    "geschrieben haben.",
                    "Bring your health insurance card and anything other doctors have written.",
                    "gesund.bund.de", "https://gesund.bund.de/arztbesuch-vorbereiten"),
            Checked("Schreib vorher auf: Was tut weh, seit wann, und welche Medikamente nimmst "
                    "du?",
                    "Write down beforehand: what hurts, since when, and which medicines you take.",
                    "gesund.bund.de", "https://gesund.bund.de/arztbesuch-vorbereiten"),
            Checked("Frag ruhig nach, wenn du etwas nicht verstehst.",
                    "Do ask if there is something you don't understand.",
                    "gesund.bund.de", "https://gesund.bund.de/arztbesuch-vorbereiten"),
        ),
        matters=(("Ich habe Schmerzen.", "I'm in pain"),
                 ("Ich komme zur Kontrolle.", "I'm coming for a check-up"),
                 ("Ich brauche ein Rezept.", "I need a prescription")),
        play="Ask what is wrong and since when, and listen. Name no illness and no medicine, "
             "and give no medical advice: say that you will have a look."),
    Situation(
        id="kita", name_de="Kita", name_en="Daycare",
        fact_de="Termin in der Kita",
        mission=_mission(
            ("Kita-Leiter", "Kita-Leiterin", "head of the daycare centre"),
            ("Du sprichst mit der Kita über einen Platz für dein Kind.",
             "You talk to the daycare centre about a place for your child."),
            ("Wir üben deinen Termin: Du bist in der Kita, ich bin der Leiter.",
             "Wir üben deinen Termin: Du bist in der Kita, ich bin die Leiterin."),
            ("Ich möchte mein Kind anmelden.", "I'd like to register my child."),
            ("Wie läuft die Eingewöhnung?", "How does the settling-in period work?"),
            ("Was muss mein Kind mitbringen?", "What does my child need to bring?")),
        facts=(
            Checked("Vor dem ersten Tag braucht die Kita einen Nachweis über den Masernschutz, "
                    "wenn dein Kind schon ein Jahr alt ist.",
                    "Before the first day the daycare needs proof of measles protection if your "
                    "child is already one year old.",
                    "Infektionsschutzgesetz, § 20",
                    "https://www.gesetze-im-internet.de/ifsg/__20.html"),
            Checked("Welche Unterlagen sie sonst noch braucht, sagt dir die Leitung im "
                    "Aufnahmegespräch.",
                    "The head of the daycare tells you at the admission talk which other papers "
                    "are needed.",
                    "Stadt Karlsruhe",
                    "https://web1.karlsruhe.de/service/Buergerdienste/leistung.php?id=6003669"),
        ),
        matters=(("Ich möchte mein Kind anmelden.", "Register my child"),
                 ("Wir sprechen über die Eingewöhnung.", "Talk about settling in"),
                 ("Ich möchte wissen, wie es meinem Kind geht.", "Hear how my child is doing"))),
    Situation(
        id="vermieter", name_de="Vermieter", name_en="Landlord",
        fact_de="Termin mit dem Vermieter",
        mission=_mission(
            ("Vermieter", "Vermieterin", "landlord"),
            ("In deiner Wohnung ist etwas kaputt, und du sprichst mit dem Vermieter.",
             "Something in your flat is broken, and you talk to the landlord."),
            ("Wir üben deinen Termin: Du triffst mich in deiner Wohnung, ich bin der Vermieter.",
             "Wir üben deinen Termin: Du triffst mich in deiner Wohnung, ich bin die "
             "Vermieterin."),
            ("In meiner Wohnung ist etwas kaputt.", "Something in my flat is broken."),
            ("Wann kann jemand kommen?", "When can someone come?"),
            ("Ich schreibe Ihnen auch eine E-Mail.", "I'll write you an e-mail as well.")),
        facts=(
            Checked("Wenn in der Wohnung etwas kaputtgeht, sag es dem Vermieter sofort.",
                    "If something in the flat breaks, tell the landlord at once.",
                    "Bürgerliches Gesetzbuch, § 536c",
                    "https://www.gesetze-im-internet.de/bgb/__536c.html"),
            Checked("Schreib es auch auf, zum Beispiel in einer E-Mail: Dann kannst du es später "
                    "zeigen.",
                    "Put it in writing too, for example in an e-mail: then you can show it later.",
                    "Berliner Mieterverein",
                    "https://www.berliner-mieterverein.de/recht/infoblaetter/"
                    "info-12-wohnungsmaengel-was-der-mieter-dagegen-tun-kann-und-wann-die-miete-"
                    "gemindert-werden-darf.htm"),
        ),
        matters=(("Die Heizung ist kaputt.", "The heating is broken"),
                 ("Ich sehe mir eine Wohnung an.", "View a flat"),
                 ("Wir machen die Übergabe der Wohnung.", "Hand over the flat"))),
    Situation(
        id="bank", name_de="Bank", name_en="Bank",
        fact_de="Termin bei der Bank",
        mission=_mission(
            ("Bankberater", "Bankberaterin", "bank adviser"),
            ("Du hast einen Termin in der Bank und möchtest ein Konto eröffnen.",
             "You have an appointment at the bank and want to open an account."),
            ("Wir üben deinen Termin: Du bist in der Bank, ich bin der Berater.",
             "Wir üben deinen Termin: Du bist in der Bank, ich bin die Beraterin."),
            ("Ich möchte ein Konto eröffnen.", "I'd like to open an account."),
            ("Was kostet das Konto im Monat?", "What does the account cost per month?"),
            ("Wann kommt die Karte?", "When will the card arrive?")),
        facts=(
            Checked("Für ein neues Konto zeigst du deinen Reisepass oder deinen Personalausweis.",
                    "For a new account you show your passport or your ID card.",
                    "Verbraucherzentrale",
                    "https://www.verbraucherzentrale.de/wissen/geld-versicherungen/"
                    "sparen-und-anlegen/fragen-und-antworten-zum-basiskonto-16610"),
            Checked("Es gibt ein Basiskonto für alle, die sich legal in der EU aufhalten. Auf den "
                    "Antrag antwortet die Bank spätestens nach zehn Geschäftstagen.",
                    "There is a basic account for everyone who is legally in the EU. The bank "
                    "answers the application within ten business days.",
                    "Zahlungskontengesetz, § 31",
                    "https://www.gesetze-im-internet.de/zkg/__31.html"),
        ),
        matters=(("Ich möchte ein Konto eröffnen.", "Open an account"),
                 ("Ich habe meine Karte verloren.", "I've lost my card"),
                 ("Ich habe eine Frage zu meinem Konto.", "Ask something about my account"))),
    Situation(
        id="vorstellungsgespraech", name_de="Vorstellungsgespräch", name_en="Job interview",
        fact_de="Vorstellungsgespräch",
        mission=_mission(
            ("Personalleiter", "Personalleiterin", "head of human resources"),
            ("Du hast ein Vorstellungsgespräch und erzählst, was du kannst.",
             "You have a job interview and say what you can do."),
            ("Wir üben dein Vorstellungsgespräch: Ich bin der Personalleiter.",
             "Wir üben dein Vorstellungsgespräch: Ich bin die Personalleiterin."),
            ("Vielen Dank für die Einladung.", "Thank you for inviting me."),
            ("Ich habe schon als … gearbeitet.", "I've already worked as …"),
            ("Wann bekomme ich eine Antwort?", "When will I get an answer?")),
        facts=(
            Checked("Üb vorher, deinen Lebenslauf frei zu erzählen.",
                    "Practise telling your CV in your own words beforehand.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/bildung/bewerbung/bewerbungsgespraech"),
            Checked("Schreib eigene Fragen auf und nimm sie mit.",
                    "Write down questions of your own and take them with you.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/bildung/bewerbung/bewerbungsgespraech"),
            Checked("Frag am Ende, wann du eine Antwort bekommst.",
                    "At the end, ask when you will get an answer.",
                    "Bundesagentur für Arbeit",
                    "https://www.arbeitsagentur.de/bildung/bewerbung/bewerbungsgespraech"),
        ),
        matters=(("Ich bewerbe mich in einem Restaurant.", "A job in a restaurant"),
                 ("Ich bewerbe mich in der Pflege.", "A job in care"),
                 ("Ich bewerbe mich im Büro.", "An office job")),
        play="Ask what they did before, why they want this job and what they are good at. Never "
             "ask about religion, family plans or health."),
)

BY_ID: dict[str, Situation] = {s.id: s for s in SITUATIONS}
