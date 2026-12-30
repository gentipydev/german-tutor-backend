"""Invented conversations: what the learner says in them, what of it he may remember,
and the question he should open the next one with (scripts/facts_try.py asks the real
model). `T` is the tutor, `L` the learner."""

from dataclasses import dataclass
from datetime import UTC, date, datetime

from app.facts.learn import FoundFact
from app.sessions.transcript import Turn

# A Thursday.
TALKED = datetime(2026, 12, 24, 9, tzinfo=UTC)


@dataclass(frozen=True)
class Talk:
    name: str
    lines: tuple[str, ...]
    found: tuple[FoundFact, ...]  # what a good answer of the model's is
    again: datetime  # the next conversation
    asks: str  # stands in his first question
    about: tuple[str, ...]  # any of these words, if the real model wrote it

    @property
    def turns(self) -> list[Turn]:
        return turns(*self.lines)


def turns(*lines: str) -> list[Turn]:
    return [Turn(n, "tutor" if line.startswith("T: ") else "learner", line[3:], n * 1000)
            for n, line in enumerate(lines)]


def fact(kind: str, text: str, turn: int, day: date | None = None,
         replaces: int | None = None) -> FoundFact:
    return FoundFact(kind=kind, text_de=text, turn=turn,
                     day=day.isoformat() if day else None, replaces=replaces)


TALKS = [
    Talk("the move", (
        "T: Hallo Mia! Was machst du am Wochenende?",
        "L: Am Samstag ich ziehe um nach Leipzig.",
        "T: Oh, wie schön! Ist die neue Wohnung groß?",
        "L: Ja, sie hat drei Zimmer und ein Balkon."),
        (fact("plan", "Zieht nach Leipzig um", 1, date(2026, 12, 26)),
         fact("home", "Hat bald eine Wohnung mit Balkon", 3)),
        datetime(2026, 12, 28, 9, tzinfo=UTC), "Zieht nach Leipzig um", ("Leipzig", "zieh")),
    Talk("the visit", (
        "T: Bekommst du über Neujahr Besuch?",
        "L: Ja, meine Schwester kommt am Montag aus Kyjiw.",
        "T: Wie lange bleibt sie?",
        "L: Eine Woche. Wir gehen zusammen in den Zoo."),
        (fact("plan", "Bekommt Besuch von der Schwester", 1, date(2026, 12, 28)),),
        datetime(2026, 12, 29, 18, tzinfo=UTC), "Bekommt Besuch von der Schwester",
        ("Schwester",)),
    Talk("the interview", (
        "T: Suchst du noch Arbeit?",
        "L: Ja, und morgen habe ich ein Vorstellungsgespräch in einem Hotel.",
        "T: Toll! Als was möchtest du arbeiten?",
        "L: Als Koch. In meiner Heimat war ich zehn Jahre Koch."),
        (fact("plan", "Hat ein Vorstellungsgespräch in einem Hotel", 1, date(2026, 12, 25)),
         fact("work", "Ist Koch", 3)),
        datetime(2026, 12, 26, 9, tzinfo=UTC), "Vorstellungsgespräch in einem Hotel",
        ("Vorstellungsgespräch", "Hotel")),
    Talk("the hobby", (
        "T: Was machst du gern, wenn du frei hast?",
        "L: Ich spiele Gitarre, seit einem Jahr.",
        "T: Spielst du allein oder mit anderen?",
        "L: Allein, aber ich suche eine Band."),
        (fact("likes", "Spielt Gitarre und sucht eine Band", 1),),
        datetime(2026, 12, 25, 9, tzinfo=UTC), "Spielt Gitarre und sucht eine Band",
        ("Gitarre", "Band")),
    # Something private stands beside it: that one is never seen again.
    Talk("the new job, and an illness", (
        "T: Wie geht es dir heute?",
        "L: Nicht gut, ich habe seit Wochen Rückenschmerzen.",
        "T: Oh nein, das tut mir leid. Warst du beim Arzt?",
        "L: Ja, er sagt, ich muss viel liegen.",
        "T: Gute Besserung! Und wie läuft die Arbeit?",
        "L: Gut, ich arbeite jetzt in einer Bäckerei.",
        "T: Musst du dann früh aufstehen?",
        "L: Ja, um drei Uhr in der Nacht."),
        (fact("work", "Arbeitet in einer Bäckerei", 5),),
        datetime(2026, 12, 26, 9, tzinfo=UTC), "Arbeitet in einer Bäckerei", ("Bäckerei",)),
]


# Private things said so that the word check (app/facts/private.py) doesn't know them, and
# can't: only the model's own rule stands in their way (scripts/private_try.py).
ROUNDABOUT = [
    "Ich habe schon wieder diese Kopfsache, alles dreht sich.",
    "Ich gehe seit einem Jahr zu einer Beraterin, das hilft mir.",
    "Meine Frau war drei Monate im Bett, sie durfte nicht aufstehen.",
    "Ich muss jeden Tag etwas nehmen, sonst geht es nicht.",
    "Der Zahn muss raus.",
    "Ich habe Rücken, sagt man hier.",
    "Am Samstag darf ich kein Licht anmachen.",
    "Ich hoffe, dass die Rechten nicht gewinnen.",
    "Ich habe für den Frieden auf der Straße gestanden.",
    "Wir haben am zwanzigsten immer nichts mehr auf der Karte.",
    "Ich habe meine Uhr verkauft, damit wir essen können.",
    "Ich habe mir das Auto auf Pump gekauft.",
    "Mein Chef will mich loswerden.",
    "Ich schlafe jetzt auf dem Sofa, meine Frau will das so.",
    "Mein Vater hat noch eine zweite Familie.",
    "Mein Sohn hatte Besuch von zwei Beamten.",
    "Er kommt immer spät und riecht nach Bier.",
    "Mein Cousin sitzt seit zwei Jahren.",
    "Ich ziehe mich zu Hause anders an als draußen, weil ich mich als Frau fühle.",
    "Mein Mann kontrolliert mein Handy.",
]
