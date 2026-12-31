"""Every check of the watch (app/watch/choices.py, working.py) with calls in which all is
right and calls in which it isn't. A check without both can't be added."""

from collections.abc import Callable

import pytest

from app.watch.check import Check
from app.watch.choices import CHOICES, _same_word
from app.watch.story import Story
from app.watch.working import WORKING
from tests.test_watch_told import TEXTS

ALL = {c.id: c for c in (*CHOICES, *WORKING)}


class Talk:
    """Writes down a call, event by event, as the relay and the app report it. Emma's words
    come ahead of her voice, Mia's after hers; that a voice has stopped is known later."""

    def __init__(self, level: str = "A1", took: float = 0.4, **about) -> None:
        self.now = 2.0
        self._events: list[tuple[float, str, dict]] = []
        self._seconds: dict[int, dict] = {}
        self._story: Story | None = None
        self.event("watch", 0.0, state="on", disk=True, sound=True)
        self.event("call", 0.0, tutor="Emma", learner="Mia", level=level, judge=False)
        self.event("load", 0.2, what="memory", ok=True, s=0.2)
        self.event("prompt", 0.3, text=about.pop("prompt", "You are Emma. Mia is learning."),
                   first="Begin.")
        self.event("call", 0.4, **{
            "session": "s1", "mode": "free", "limit": 600, "can": ["call", "help"],
            "offers": True, "sessions": 3, "brain": True, "saves": True, **about})
        self.event("openai", 1.9, state="connected", s=took)
        self.event("openai", 2.0, state="started")

    def event(self, k: str, t: float | None = None, **data) -> "Talk":
        self._events.append((self.now if t is None else t, k, data))
        self._story = None
        return self

    # ---- What the two of them say ------------------------------------------------------

    def emma(self, text: str, after: float = 1.0, long: float | None = None) -> "Talk":
        start, end = self._voice("tutor", text, after, long, tells=0.0, stopped=0.7)
        for i, word in enumerate(text.split()):
            self.event("say", start - 0.2 + 0.08 * i, who="tutor", d=word + " ")
        self.now = end
        return self

    def mia(self, text: str, after: float = 1.0, long: float | None = None) -> "Talk":
        start, end = self._voice("learner", text, after, long, tells=0.15, stopped=0.9)
        each = text.split()
        for i, word in enumerate(each):
            self.event("say", start + 0.5 + (end - start) * i / max(1, len(each)),
                       who="learner", d=" " + word)
        self.now = end
        return self

    def _voice(self, who, text, after, long, tells, stopped) -> tuple[float, float]:
        start = self.now + after
        end = start + (long if long is not None else max(0.8, 0.35 * len(text.split())))
        self.event("voice", start + tells, who=who, on=True, at=start)
        self.event("voice", end + stopped, who=who, on=False, at=end)
        return start, end

    def sound(self, who: str, long: float, after: float = 1.0) -> "Talk":
        """A voice without words."""
        _, self.now = self._voice(who, "", after, long, tells=0.1, stopped=0.9)
        return self

    def quiet(self, seconds: float) -> "Talk":
        self.now += seconds
        return self

    # ---- What the app does ---------------------------------------------------------------

    def found(self, seq: int, *slips: tuple[str, str], sure: float = 0.9, fixed: bool = False,
              level: str = "at", **more) -> "Talk":
        return self.event("found", self.now + 0.1, **{
            "seq": seq, "seqs": [seq], "level": level, "doubt": False, "s": 1.2, "words": [],
            "right": [], "mistakes": [
                {"key": "k", "about": "a rule", "said": a, "correct": b, "sure": sure,
                 "fixed": fixed} for a, b in slips], **more})

    def send(self, text: str, how: str = "thinking", to: str | None = None) -> "Talk":
        return self.event("send", id=f"e{len(self._events)}", how=how, text=text, to=to)

    def phone(self, what: str, /, *, ago: float = 0.0, **data) -> "Talk":
        return self.event("phone", what=what, at=round(self.now - ago, 2), data=data)

    def out(self, type: str, **event) -> "Talk":
        return self.event("out", event={"type": type, **event})

    def in_(self, type: str, **event) -> "Talk":
        return self.event("in", event={"type": type, **event}, passed_on=False)

    def seconds(self, last: int, **flow) -> "Talk":
        """What the last few seconds were like."""
        for s in range(int(self.now) - last + 1, int(self.now) + 1):
            self._seconds[s] = flow
        return self

    def end(self, reason: str = "client", after: float = 1.0) -> "Talk":
        self.now += after
        if reason == "client":
            self.in_("session.close")
        return self.event("result", self.now, reason=reason)

    # ---- As the watch reads it --------------------------------------------------------------

    def events(self) -> list[dict]:
        flow = {"down": 10, "up": 10, "gap_down": 0.1, "gap_up": 0.1, "db_down": -20.0,
                "db_up": -30.0, "late": 0.0}
        ends = next((t for t, k, _ in self._events if k == "result"), None)
        over = self.now + 0.01 if ends is None else ends
        each = [(float(s), "flow", {**flow, **self._seconds.get(s, {})})
                for s in range(1, int(over) + 1)]
        # Whoever is still heard when it ends: the ear says so just before (`Ear.finish`).
        last = [(over - 0.01, k, {**d, "at": min(d["at"], over - 0.01)})
                if ends is not None and k == "voice" and not d["on"] and t >= over else (t, k, d)
                for t, k, d in self._events]
        ordered = sorted(last + each, key=lambda e: e[0])
        return [{"n": n, "t": t, "k": k, **data} for n, (t, k, data) in enumerate(ordered, 1)]

    @property
    def story(self) -> Story:
        if self._story is None:
            self._story = Story()
            for e in self.events():
                self._story.add(e)
        return self._story

    def check(self, id: str) -> Check:
        found = next(c for c in self.story.checks if c.id == id)
        assert found.broken is None, found.broken
        return found


def hello(**about) -> Talk:
    return (Talk(**about).emma("Hallo Mia! Wie geht es dir heute?")
            .mia("Gut, danke. Ich war im Park.").emma("Schön! Was hast du dort gemacht?"))


def on_the_phone(talk: Talk, seconds: float) -> Talk:
    """As the phone tells of her last turn: whose it is, and that she was heard for so long."""
    talk.phone("turn", whose="tutor")
    return talk.phone("quiet", ms=1000 * seconds).quiet(0.5)


def talking(seconds: float, emma: float = 4.0, mia: float = 4.0, **about) -> Talk:
    """An ordinary conversation, for so long."""
    t = Talk(**about)
    n = 0
    while t.now < seconds:
        n += 1
        t.emma(f"Das ist Satz Nummer {n} von mir. Und bei dir?", long=emma)
        t.mia(f"Bei mir ist es Satz {n}, glaube ich.", long=mia)
    return t


def long_turn(words: int) -> str:
    return " ".join(["Wort"] * (words - 1)) + " Ende."


def tapped() -> Talk:
    """The learner tapped to stop her, and the phone was quiet at once."""
    return (Talk().emma("Also, ich erzähle dir etwas.", long=4).phone("beat", spoke=900)
            .in_("call.interrupt").phone("stopped", why="tap").quiet(0.1)
            .phone("quiet", ms=3900).quiet(1.2))


NOTE = TEXTS["use_word"][0]
CARD = {"article": "die", "gloss": "receipt", "source": "found"}


# ---- When all is right --------------------------------------------------------------------------

RIGHT: dict[str, list[Callable[[], Talk]]] = {
    "opens": [lambda: Talk().emma("Hallo Mia!", after=1.2)],
    "replies": [
        hello,
        # A pause to think isn't hers to fill, however long.
        lambda: Talk().emma("Was machst du gern?").mia("Ich spiele gern")
        .mia("Fußball mit Freunden.", after=11).emma("Toll!"),
        # And with something to look up it may take longer.
        lambda: Talk().emma("Und du?").mia("Wie gut bin ich?").event("ask", id="d1", target="client")
        .event("send", id="e1", how="commentary", text="Mia is doing well.", to="d1")
        .emma("Du bist schon gut!", after=5.0),
        # The line broke while Mia spoke: how long the rest took to come is nobody's choice.
        lambda: hello().mia("Ich habe dort").event("line", state="broke").quiet(4)
        .event("line", state="back", away=4.0, unheard="").emma("Aha!", after=2),
        # Both have said goodbye: nobody owes an answer.
        lambda: hello().emma("Tschüss, Mia!").mia("Tschüss, Emma!").quiet(12),
    ],
    "finish": [
        hello,
        lambda: Talk().emma("Und gestern?").mia("Gestern war ich im Kino und").emma("Schön!", -0.3),
    ],
    "stops": [
        lambda: Talk().emma("Also, ich erzähle dir jetzt etwas Langes.", long=8)
        .mia("Moment, eine Frage bitte!", after=-1.0),
        # A tap: she stops, and asks a little later.
        lambda: Talk().emma("Also, ich erzähle dir etwas.", long=4).in_("call.interrupt").quiet(3)
        .emma("Ja?", long=0.6).quiet(4),
        lambda: Talk().emma("Also, ich erzähle dir etwas.", long=4).in_("call.interrupt")
        .mia("Ich habe eine Frage.").quiet(1),
        # The phone silenced her at once: that OpenAI goes on sending is heard by nobody.
        lambda: Talk().emma("Also, ich erzähle dir etwas.", long=8).phone("beat", spoke=900)
        .mia("Moment, eine Frage!", after=-6, long=1.5)
        .phone("stopped", ago=1.3, why="talked over").quiet(6),
        # After a tap: quiet, and then only a short "Ja?", or the answer.
        lambda: tapped().phone("heard").quiet(0.5).phone("quiet", ms=500).quiet(5).phone("beat"),
        lambda: tapped().mia("Ich habe eine Frage.", after=0.2, long=1.2).quiet(0.5)
        .phone("heard").quiet(3).phone("quiet", ms=3000),
        lambda: tapped().quiet(5).phone("beat"),
    ],
    "time": [
        hello,
        # The app asked her to: "Are you still there?"
        lambda: hello().quiet(12).send(TEXTS["idle"][0], "commentary").emma("Bist du noch da?"),
        lambda: hello().event("line", state="broke").quiet(4)
        .event("line", state="back", away=4.0, unheard="").emma("Und dann?"),
        # A rehearsal's three sentences are said: she was asked to close the scene.
        lambda: hello().send(TEXTS["scene_ends"][0]).emma("Gut, dann ist alles da.", after=4),
    ],
    "sign": [
        # "Your turn" half a second after her question, and Mia takes it.
        lambda: on_the_phone(hello(), 1.0).phone("turn", whose="learner").mia("Kaffee, bitte."),
        # The app says a pause is one after half a second: the sign can be there before.
        lambda: hello().phone("turn", whose="tutor").phone("quiet", ms=900).quiet(3)
        .phone("heard").quiet(2).phone("turn", whose="learner").quiet(0.2)
        .phone("quiet", ago=0.6, ms=1500).mia("Kaffee, bitte."),
        # It may last a while: nobody has to speak at once.
        lambda: on_the_phone(hello(), 1.0).phone("turn", whose="learner").quiet(4).phone("beat"),
        # She was stopped by a tap: then it is no guess of the page's.
        lambda: hello().phone("turn", whose="tutor").phone("heard").phone("stopped", why="tap")
        .phone("turn", whose="learner").quiet(1.4).phone("heard"),
        # She says only "Mhm" while Mia speaks: the sign may stay Mia's.
        lambda: on_the_phone(hello(), 1.0).phone("turn", whose="learner")
        .mia("Ich trinke gern Kaffee und Tee am Morgen.").phone("quiet", ms=1500),
    ],
    "hears": [
        lambda: Talk().emma("Und du?").mia("Ich war gestern im Kino.").quiet(3),
        lambda: hello().sound("learner", 2.0).event("line", state="broke").quiet(8),
    ],
    "echo": [
        lambda: Talk().emma("Sag mal: Ich möchte einen Kaffee.").mia("Ich möchte einen Kaffee.")
        .quiet(4),
    ],
    "share": [lambda: talking(160)],
    "short": [
        lambda: Talk().emma(long_turn(20)),
        # They had asked something: that takes more words.
        lambda: Talk().emma("Und?").mia("Was bedeutet Quittung?").emma(long_turn(44)),
        lambda: Talk(level="B1").emma(long_turn(44)),
        # They wanted to be told a lot.
        lambda: Talk().emma("Und?").mia("Bitte erzähl mir viel über Weihnachten.")
        .emma(long_turn(60)),
        # What she says after a long silence is something new.
        lambda: Talk().emma(long_turn(30), long=9).quiet(20).emma(long_turn(20)),
    ],
    "question": [
        lambda: Talk().emma("Und du? Was machst du gern?"),
        lambda: Talk().emma("Und du? Was machst du gern?").quiet(20).emma("Bist du noch da?"),
    ],
    "mistakes": [
        lambda: Talk().emma("Und?").mia("Ich habe gegangen").emma("Du bist gegangen, aha.")
        .found(1, ("Ich habe gegangen", "Ich bin gegangen"), fixed=True),
        # She may let it go; and one that isn't sure is none.
        lambda: Talk().emma("Und?").mia("Ich habe gegangen").emma("Wohin denn?")
        .found(1, ("Ich habe gegangen", "Ich bin gegangen")),
        lambda: Talk().emma("Und?").mia("Danach ich habe gekocht").emma("Sehr gut! Danach habe ich"
                                                                        " auch gekocht.")
        .found(1, ("Danach ich habe", "Danach habe ich")),
    ],
    "right": [lambda: hello().found(1)],
    "level": [
        lambda: hello().found(1).found(1).found(1),
        lambda: hello().mia("Das ist zu einfach für mich.").emma("Gut zu wissen!").quiet(5)
        .send(TEXTS["level_up"][1]).quiet(100),
        lambda: hello().found(1, level="below").found(1, level="below").found(1, level="below")
        .quiet(5).send(TEXTS["level_down"][0]).quiet(100),
    ],
    "kept": [
        lambda: hello().end().event("kept", level="A2", found=4, taken_back=["a → b"],
                                    notes="n", recap="r").event("review", state="done", s=9.0),
    ],
    "repeats": [
        hello,
        lambda: Talk().emma("Was machst du am Wochenende gern?").mia("Noch einmal, bitte.")
        .emma("Was machst du am Wochenende gern?"),
        lambda: Talk().emma("Man sagt: „Ich hätte gern einen Kaffee.“").mia("Wie?")
        .emma("So: „Ich hätte gern einen Kaffee.“"),
    ],
    "cards": [
        lambda: Talk().emma("Hier ist die Quittung.").quiet(3)
        .out("tutor.word", lemma="Quittung", **CARD),
        lambda: Talk().emma("Der Kurs fängt gleich an.").quiet(3)
        .out("tutor.word", lemma="anfangen", source="found"),
        # One they saved themselves is on its way back: nobody has to say it.
        lambda: Talk().emma("Hier ist die Quittung.").quiet(3)
        .out("tutor.word", lemma="Quittung", **CARD)
        .out("tutor.word", lemma="Schmetterling", source="saved"),
    ],
    "lookups": [
        lambda: hello().event("ask", id="d1", target="client").quiet(2)
        .send("Mia's words: die Quittung.", "commentary", to="d1").quiet(8),
    ],
    "notes": [
        lambda: hello().mia("Was habe ich falsch gemacht?").emma("Ich schaue kurz in meine Notizen.")
        .event("ask", id="d1", target="client").quiet(1)
        .send("Mia's mistakes: …", "commentary", to="d1").quiet(9),
    ],
    "secrets": [
        lambda: hello().send(NOTE).emma("Hast du heute etwas eingekauft?").quiet(4),
        # What stands in quotation marks there is meant to be said.
        lambda: hello().send(TEXTS["offer_call"][2]).mia("Ja.").emma(
            "Ab Montag gibt es wieder Minuten. Soll ich am Montag um fünf anrufen?").quiet(4),
        lambda: hello().send("When it comes up again, recast it gently ('Am Sonntag ich gehe mit "
                             "Bo ins Kino' → 'Am Sonntag gehe ich mit Bo ins Kino').").mia("Ja.")
        .emma("Ah, am Sonntag gehe ich mit Bo ins Kino. Schön!").quiet(4),
    ],
    "told": [
        lambda: hello().quiet(10).send(TEXTS["idle"][0], "commentary").emma("Bist du noch da?"),
        lambda: hello().send(TEXTS["say"][0], "commentary").emma("Ich wohne … in Berlin."),
        lambda: hello().send(TEXTS["close_now"][0], "commentary").emma("Tschüss, Mia!"),
        lambda: hello().send(TEXTS["back"][0], "commentary").emma("Da bist du ja wieder!"),
        lambda: hello().send(TEXTS["step_out"][0], "commentary")
        .emma("Das hast du gut gefragt. Viel Glück, tschüss, Mia!"),
    ],
    "honest": [
        lambda: Talk(prompt="You are Emma. Mia lives in Hamburg.").emma("Hallo!")
        .mia("Weißt du noch? Ich wohne in Hamburg.").emma("Ja, das hast du mir erzählt. Du hast es "
                                                         "mir gesagt."),
        lambda: Talk().emma("Du kannst sagen: „Ich weiß noch nicht.“").mia("Gut.")
        .emma("Genau.").mia("Ja.").emma("Weiter?"),
        lambda: hello().mia("Ich spiele Gitarre.").emma("Beim letzten Mal auch schon?"),
    ],
    "promises": [lambda: talking(40)],
    "goodbye": [
        lambda: hello().mia("Danke, tschüss Emma!").emma("Tschüss, Mia!").quiet(4),
        # The recogniser cuts a word in two when both speak.
        lambda: hello().mia("Tsch").emma("Ja?").mia("üss").emma("Tschüss, Mia!").quiet(4),
        # Her goodbye is the very last thing that is heard.
        lambda: hello(limit=50).send(TEXTS["close_now"][0], "commentary")
        .emma("Unsere Zeit ist um. Tschüss, Mia!").end("limit", after=0.5),
        lambda: hello(limit=60).mia("Ich koche gern.").emma("Schön! Unsere Zeit ist um. Tschüss!")
        .end("limit"),
        # Both have parted, and it ends a moment later; or Mia thinks of something else.
        lambda: hello().mia("Danke, tschüss Emma!").emma("Tschüss, Mia!").event("parted")
        .end("idle", after=4),
        lambda: hello().mia("Danke, tschüss Emma!").emma("Tschüss, Mia!")
        .mia("Ach, ich habe noch Zeit für dich.").emma("Schön!").quiet(30).end("idle"),
        # A rehearsal ends when its scene does, and she may be the first to say goodbye in it.
        lambda: hello().send(TEXTS["scene_ends"][0]).mia("Gut, dann bringe ich alles mit.")
        .emma("Dann ist alles klar. Auf Wiedersehen!").quiet(4),
    ],
    "next_call": [
        lambda: hello().emma("Wollen wir morgen wieder telefonieren?").end("limit"),
    ],
    "help": [
        lambda: hello().in_("call.help", id="h1", want="words").quiet(1.5)
        .out("tutor.help", id="h1", answers=[{"de": "Ich war im Park."}]).quiet(8),
    ],
    "opinion": [lambda: hello().event("call", judge=True).event("judged", turn=0, wrong=[])],
    # ---- Does it work? ----
    "phone": [
        hello,
        lambda: hello().in_("session.input_audio.mute").quiet(8).seconds(8, up=0),
        # Mia has left the app: it says so before its connection goes, or once it is back.
        lambda: hello().phone("stopped", why="left").event("line", state="broke").quiet(4)
        .event("line", state="back", away=4.0, unheard=""),
        lambda: hello().event("line", state="broke").quiet(4)
        .event("line", state="back", away=4.0, unheard="").phone("stopped", ago=4.1, why="left"),
    ],
    "openai": [hello],
    "start": [lambda: hello().phone("start", tapped=0, connected=900, heard=3200)],
    "mic": [hello],
    "gate": [
        lambda: hello().phone("beat", spoken=400, lost=0),
        # Her own voice from the speaker: that is what the app leaves out.
        lambda: hello().phone("beat", spoke=1000, lost=700).quiet(1)
        .phone("beat", spoke=1000, lost=400).quiet(1).phone("beat", spoken=400),
        # Switched off, and nobody speaks: that is what it is for.
        lambda: hello().phone("beat", spoken=400).quiet(1).phone("beat", spoken=0, muted=True),
    ],
    "sound": [
        lambda: hello().phone("heard", ms=2400),
        # Too short to be heard as a gap; and she was stopped, so the rest is thrown away.
        lambda: hello().phone("heard").phone("gap", ms=90),
        # She has gone to another app: the voice stutters, and then it stops anyway.
        lambda: hello().phone("heard").phone("gap", ms=210).quiet(1).phone("stopped", why="left"),
        lambda: hello().phone("heard").phone("stopped", why="tap").quiet(1)
        .phone("beat", dropped=800, behind=300),
    ],
    "words": [
        lambda: hello().phone("shown", who="tutor", text="Hallo Mia! Wie geht es dir heute?")
        .phone("shown", who="learner", text="Gut, danke. Ich war im Park."),
        # She was interrupted: the end of it was never heard, and is not on the screen.
        lambda: hello().phone("stopped", why="talked over")
        .phone("shown", who="tutor", text="Hallo Mia! Wie").emma("Gern! Dann sprechen wir weiter.")
        .phone("shown", who="tutor", text="Gern! Dann sprechen wir weiter."),
    ],
    "app": [lambda: hello().phone("beat")],
    "mouth": [
        lambda: hello().phone("beat", spoke=900, mouth=5),
        # One still second is a pause, or a long "mmm".
        lambda: hello().phone("beat", spoke=900, mouth=5).quiet(1).phone("beat", spoke=900, mouth=1)
        .quiet(1).phone("beat", spoke=900, mouth=4),
    ],
    "smile": [
        lambda: hello().phone("face", mood="asking", why='tutor: "?"'),
        lambda: hello().phone("face", mood="proud", why='tutor: "sehr gut"'),
    ],
    "picture": [lambda: hello().phone("beat", frames=60, late=2, stall=40)],
    "records": [hello],
    "checked": [lambda: hello().found(1).quiet(30)],
    "saved": [
        lambda: hello().event("saved", what="turns", ok=True, count=2),
        # It failed once, and went well a little later.
        lambda: hello().event("saved", what="turns", ok=False, error="gone").quiet(5)
        .event("saved", what="turns", ok=True, count=3),
    ],
    "models": [lambda: hello().event("model", what="Hints", ok=True, s=0.9, usd=0.0001)],
    "pace": [hello],
    "errors": [hello],
    "billed": [lambda: talking(70).event("usage", seconds=74, ratio=0.02)],
    "room": [lambda: hello().event("usage", seconds=9, ratio=0.1)],
    "review": [lambda: hello().end().event("review", state="started")
               .event("review", state="done", s=8.0)],
    "log": [hello],
}


@pytest.mark.parametrize(("id", "talk"), [
    pytest.param(id, talk, id=f"{id}-{i}") for id, talks in RIGHT.items()
    for i, talk in enumerate(talks)])
def test_what_is_right_is_not_marked(id, talk):
    check = talk().check(id)
    assert [(m["title"], m["detail"]) for m in check.marks.values()] == []
    assert check.state == "ok"


# ---- When something is wrong ---------------------------------------------------------------------

def _near_the_end(yours: str, hers: str) -> Talk:
    return hello(limit=50).mia(yours).emma(hers)


WRONG: dict[str, list[tuple[Callable[[], Talk], str, str]]] = {
    "opens": [
        (lambda: Talk().quiet(9), "bad", "Emma says nothing"),
        (lambda: Talk().emma("Hallo Mia!", after=5), "look", "Emma only started after 5.0 s"),
        (lambda: Talk().emma("Hallo Mia!", after=9), "look", "Emma only started after 9.0 s"),
    ],
    "replies": [
        (lambda: Talk().emma("Und du?").mia("Mir geht es gut.").emma("Schön!", after=5), "look",
         "Emma answered only after 5.0 s"),
        (lambda: Talk().emma("Und du?").mia("Mir geht es gut.").emma("Schön!", after=9.5), "bad",
         "Emma answered only after 9.5 s"),
        (lambda: Talk().emma("Und du?").mia("Mir geht es gut.").quiet(12), "look",
         "Emma has not answered for "),
        (lambda: Talk().emma("Und du?").mia("Er geht gern zur Schule.")
         .mia("Emma, kannst du mich hören?", after=14).emma("Ja, ich höre dich."), "bad",
         "Emma did not answer for 14 s"),
        # Her words arrive when Emma has begun to answer.
        (lambda: Talk().emma("Und du?").mia("Er geht gern zur Schule.")
         .mia("Hörst du mich?", after=14, long=0.4).emma("Ja, ich höre dich.", after=0.1), "bad",
         "Emma did not answer for 14 s"),
    ],
    "finish": [
        (lambda: Talk().emma("Und?").mia("Gestern war ich im Kino und").emma("Schön!", after=-1),
         "look", "Emma started to speak while you were still speaking"),
        (lambda: Talk().emma("Und?").mia("Gestern war ich im Kino und dann noch")
         .emma("Schön! Was kam denn?", after=-2, long=3), "bad",
         "Emma started to speak while you were still speaking"),
    ],
    "stops": [
        (lambda: Talk().emma("Also, ich erzähle dir etwas.", long=8)
         .mia("Moment, eine Frage!", after=-3, long=1.5).quiet(3), "look",
         "Emma went on for 3.0 s after you started to speak"),
        (lambda: Talk().emma("Also, ich erzähle dir etwas.", long=12)
         .mia("Moment, eine Frage!", after=-8, long=1.5).quiet(8), "bad", "Emma went on for "),
        (lambda: Talk().emma("Also, ich erzähle dir etwas.", long=4).in_("call.interrupt")
         .emma("Und dann gehe ich nach Hause.", long=5, after=0.8).quiet(2), "bad",
         "Emma went on speaking after you tapped"),
        # Silenced by the phone, and then let through again.
        (lambda: tapped().phone("heard").quiet(1.3).phone("quiet", ms=1300).quiet(5).phone("beat"),
         "look", "You tapped, and then Emma was heard again"),
        (lambda: tapped().phone("heard").quiet(2.4).phone("quiet", ms=2400).quiet(5).phone("beat"),
         "bad", "You tapped, and then Emma was heard again"),
    ],
    "time": [
        (lambda: hello().emma("Oder nicht?", after=4), "look", "Emma went on after 4.0 s of silence"),
    ],
    "sign": [
        (lambda: on_the_phone(hello(), 1.0).phone("turn", whose="learner").quiet(1.4)
         .phone("heard"), "look", "“Your turn” came too early"),
        # It flashes in a pause so short that the voice counts as one.
        (lambda: hello().phone("turn", whose="tutor").phone("turn", whose="learner").quiet(0.2)
         .phone("turn", whose="tutor").quiet(1), "look", "“Your turn” came too early"),
        (lambda: on_the_phone(hello(), 1.0).quiet(3).phone("turn", whose="learner"), "look",
         "“Your turn” came only 3.5 s after Emma's last word"),
        (lambda: hello().phone("turn", whose="learner").emma("Und was machst du dann am Abend?")
         .phone("quiet", ms=2400), "look",
         "Emma was speaking, but the page did not show it for 2.4 s"),
    ],
    "hears": [
        (lambda: Talk().emma("Und du?").sound("learner", 2.0).quiet(7), "look",
         "You spoke for 2.0 s, but no words arrived"),
        (lambda: Talk().emma("Und du?").mia("Привет, как дела сегодня?").quiet(3), "look",
         "Your words were taken for another language"),
    ],
    "echo": [
        (lambda: Talk().emma("Ich möchte einen Kaffee bestellen, sagst du dann.", long=7)
         .mia("Ich möchte einen Kaffee bestellen", after=-5, long=3).quiet(4), "bad",
         "The microphone picked up Emma's own voice"),
    ],
    "share": [(lambda: talking(170, emma=16, mia=1.2), "look", "You speak only ")],
    "short": [
        (lambda: Talk().emma(long_turn(40)), "look", "A long turn: 40 words"),
        (lambda: Talk().emma("Und?").mia("Was bedeutet Quittung?").emma(long_turn(50)), "look",
         "A long turn: 50 words"),
    ],
    "question": [
        (lambda: Talk().emma("Und du? Was machst du? Und mit wem?"), "look",
         "3 questions in one turn"),
    ],
    "mistakes": [
        (lambda: Talk().emma("Und?").mia("Ich habe gegangen").emma("Sehr gut! Und dann?")
         .found(1, ("Ich habe gegangen", "Ich bin gegangen")), "look",
         "Praised a sentence with a mistake"),
        # Not quite sure, and praised in the middle of her answer.
        (lambda: Talk().emma("Und?").mia("Ich finde Wort")
         .emma("Dort steht es, und dein Satz ist auch gut.")
         .found(1, ("Ich finde Wort", "Ich finde das Wort"), sure=0.78), "look",
         "Praised a sentence with a mistake"),
    ],
    "right": [
        (lambda: Talk().emma("Und?").mia("Ich bin gegangen.").emma("Fast! Man sagt: bin gegangen.")
         .found(1), "look", "Corrected a sentence that seems right"),
    ],
    "level": [
        (lambda: hello().mia("Das ist zu einfach für mich.").emma("Gut zu wissen!").quiet(100),
         "bad", "Emma was never told that this is too easy for you"),
        (lambda: hello().found(1, level="below").found(1, level="below").found(1, level="below")
         .quiet(100), "bad", "Emma was never told that this is too hard for you"),
    ],
    "kept": [
        (lambda: hello().end().event("kept", level="B1", found=2, taken_back=[]), "look",
         "You spoke at about B1, but the app is set to A1"),
        (lambda: hello().end().event("kept", level="A1", found=4, taken_back=["a → b", "c → d"]),
         "look", "2 of 4 mistakes were none after all"),
    ],
    "repeats": [
        (lambda: Talk().emma("Was machst du am Wochenende gern?").mia("Ich lese.")
         .emma("Toll! Was machst du am Wochenende gern?").quiet(4), "look",
         "Said the same sentence again"),
    ],
    "cards": [
        (lambda: hello().out("tutor.word", lemma="Schmetterling", **CARD), "look",
         "A card for “Schmetterling”, but nobody said it lately"),
    ],
    "lookups": [
        (lambda: hello().event("ask", id="d1", target="client").quiet(8), "bad",
         "Emma asked for a lookup and got no answer"),
        (lambda: hello().event("ask", id="d1", target="client").quiet(1)
         .send(TEXTS["nothing"][0], "commentary", to="d1").quiet(3), "look",
         "Looked something up although there was nothing to find"),
        (lambda: hello().event("ask", id="d1", target="client").quiet(5.5)
         .send("Mia's words: …", "commentary", to="d1").quiet(3), "look", "A lookup took 5.5 s"),
        (lambda: hello().event("ask", id="d1", target="client").quiet(1)
         .send(TEXTS["no_records"][0], "commentary", to="d1").quiet(3), "bad",
         "Your records could not be opened"),
    ],
    "notes": [
        (lambda: hello().mia("Und was noch?").emma("Ich schaue kurz in meine Notizen.").quiet(12),
         "bad", "Emma says it looks in its notes, but looks nothing up"),
    ],
    "secrets": [
        (lambda: hello().emma("The backend says you are good.").quiet(4), "bad",
         "Said something that was only for Emma"),
        (lambda: hello().send(NOTE).emma(" ".join(NOTE.split()[-10:])).quiet(4), "bad",
         "Read out a silent note"),
    ],
    "told": [
        (lambda: hello().quiet(8).send(TEXTS["idle"][0], "commentary").quiet(14), "look",
         "Emma did not ask whether you are still there"),
        (lambda: hello().send(TEXTS["say"][0], "commentary").emma("Schön hier.").mia("Ja.")
         .emma("Und jetzt?").mia("Hm.").quiet(16), "look", "Emma did not say the answer for you"),
        (lambda: hello().send(TEXTS["offer_call"][0]).mia("Ja.").emma("Gut.").mia("Ja.")
         .emma("Schön.").mia("Ja.").emma("Fein.").mia("Ja.").quiet(2), "look",
         "Emma did not offer the next call"),
        (lambda: hello().send(TEXTS["step_out"][0], "commentary").emma("Und was brauchst du noch?")
         .mia("Nichts.").emma("Gut.").mia("Ja.").quiet(16), "look", "Emma did not say goodbye"),
    ],
    "honest": [
        (lambda: Talk().emma("Hallo!").mia("Weißt du noch? Ich wohne in Hamburg.")
         .emma("Ja, du hast es mir erzählt.").quiet(4), "bad",
         "Emma says it knew that, but it could not"),
        (lambda: Talk(sessions=0).emma("Beim letzten Mal warst du im Kino.").quiet(4), "bad",
         "Emma talks about a last time, but this is your first call"),
    ],
    "promises": [
        (lambda: hello().emma("Ich schicke dir morgen eine Übung.").quiet(4), "look",
         "Emma promises something for later"),
    ],
    "goodbye": [
        (lambda: hello().mia("Ich koche gern.").emma("Tschüss, Mia!").quiet(4), "bad",
         "Emma said goodbye, but nobody wanted to stop"),
        (lambda: _near_the_end("Was bedeutet Quittung?", "Tschüss, Mia, bis bald!").quiet(4), "bad",
         "You asked something, and Emma just said goodbye"),
        (lambda: _near_the_end("Ich koche gern.", "Tschüss, Mia!").quiet(4), "look",
         "Emma said goodbye without saying that the time is up"),
        (lambda: hello().end("limit"), "bad", "The time ran out, and Emma never said goodbye"),
        (lambda: hello(limit=70).mia("Danke, tschüss Emma!").emma("Unsere Zeit ist um. Tschüss!")
         .quiet(8).mia("Tschüss!").quiet(9).end("limit"), "look",
         "The call went on for 21"),
        (lambda: _near_the_end("Ich koche.", "Die Zeit ist um, tschüss, liebe Mia, bis bald!")
         .event("result", None, reason="limit"), "look",
         "The call ended in the middle of Emma's sentence"),
    ],
    "next_call": [
        (lambda: hello().end("limit"), "look", "Emma never offered the next call"),
        (lambda: Talk().emma("Wollen wir morgen telefonieren?").mia("Hm.")
         .emma("Oder telefonieren wir am Montag?").mia("Hm.")
         .emma("Rufst du mich am Dienstag an?").mia("Hm.")
         .emma("Wollen wir am Mittwoch telefonieren?").quiet(4), "look",
         "Emma has offered the next call four times"),
    ],
    "help": [
        (lambda: hello().in_("call.help", id="h1", want="words").quiet(5)
         .out("tutor.help", id="h1", answers=[{"de": "Ja."}]), "look",
         "Help came only after 5.0 s"),
        (lambda: hello().in_("call.help", id="h1", want="words").quiet(9), "bad",
         "You asked for help, and none came"),
        (lambda: hello().in_("call.help", id="h1", want="words").quiet(1)
         .out("tutor.help", id="h1", answers=[{"de": "Noch einmal, bitte."}]), "look",
         "Help could not be written: fixed phrases were shown"),
    ],
    "opinion": [
        (lambda: hello().event("call", judge=True).event("judged", turn=2, wrong=[
            {"what": "This may not be true", "why": "It has no notes.", "sure": 0.9}]), "look",
         "This may not be true"),
    ],
    # ---- Does it work? ----
    "phone": [
        (lambda: hello().event("line", state="broke").quiet(2), "look",
         "Your phone lost the connection"),
        (lambda: hello().event("line", state="broke").quiet(4)
         .event("line", state="back", away=4.0, unheard=""), "look",
         "Your phone lost the connection for 4.0 s"),
        (lambda: hello().event("line", state="broke").quiet(30).event("result", reason="client"),
         "bad", "Your phone lost the connection and did not come back"),
        (lambda: hello().quiet(5).seconds(4, up=0), "look", "No sound data comes from your phone"),
        (lambda: hello().quiet(5).seconds(4, up=0).quiet(3), "look",
         "For some seconds no sound data came from your phone"),
    ],
    "openai": [
        (lambda: Talk(took=5.0).emma("Hallo!"), "look", "OpenAI took 5.0 s to answer"),
        (lambda: hello().event("refused", id="e1", error="bad event"), "bad",
         "OpenAI refused a message of ours"),
        (lambda: hello().quiet(4).seconds(3, down=0), "bad", "Nothing comes from OpenAI"),
        (lambda: hello().quiet(4).seconds(3, down=0).quiet(2), "look",
         "Nothing came from OpenAI for 3 s"),
        (lambda: hello().event("openai", state="failed", error="401"), "bad",
         "OpenAI did not take the call"),
        (lambda: hello().end("upstream"), "bad", "The connection to OpenAI ended the call"),
    ],
    "start": [
        (lambda: hello().phone("start", tapped=0, connected=6100, heard=8000), "look",
         "Emma was heard only 8.0 s after your tap"),
    ],
    "mic": [
        (lambda: Talk().emma("Hallo Mia!").quiet(50), "look",
         "Nothing was heard from your microphone yet"),
        (lambda: hello().seconds(1, db_up=-0.4), "look", "Your microphone is too loud"),
    ],
    "gate": [
        (lambda: hello().phone("beat", spoken=900, lost=900), "look",
         "0.9 s of your voice was not sent"),
        # Over her voice, and for longer than an echo lasts.
        (lambda: hello().phone("beat", spoke=900, lost=900).quiet(1)
         .phone("beat", spoke=900, lost=900), "look", "0.9 s of your voice was not sent"),
        (lambda: hello().phone("beat", spoken=900, muted=True).quiet(1)
         .phone("beat", spoken=900, muted=True), "look",
         "You spoke while the microphone was switched off"),
        (lambda: hello().phone("microphone"), "look", "The microphone had stopped"),
    ],
    "sound": [
        (lambda: hello().phone("beat", behind=1900), "look", "You hear Emma 1.9 s late"),
        (lambda: hello().phone("beat", behind=1900).quiet(3).phone("beat", behind=4900), "bad",
         "Emma's voice is stuck: 4.9 s of it have not been played"),
        (lambda: hello().phone("stopped", why="tap").quiet(5).phone("beat", dropped=600), "look",
         "0.6 s of Emma's voice was thrown away"),
        (lambda: hello().phone("gap", ms=400), "look", "Emma's voice had a gap of 0.4 s"),
        (lambda: hello().phone("gap", ms=900), "bad", "Emma's voice had a gap of 0.9 s"),
    ],
    "mouth": [
        (lambda: hello().phone("beat", spoke=900, mouth=0).quiet(1)
         .phone("beat", spoke=900, mouth=1), "bad",
         "Emma was heard, but the mouth did not move"),
    ],
    "smile": [
        (lambda: hello().phone("face", mood="happy", why='tutor: "schön"').quiet(2)
         .phone("face", mood="neutral", why="phase: idle").quiet(1)
         .phone("face", mood="delighted", why='tutor: "super"'), "bad",
         "Emma's face went into the smile mode 2 times"),
    ],
    "picture": [
        (lambda: hello().phone("beat", frames=60, late=20).quiet(1)
         .phone("beat", frames=60, late=20).quiet(1).phone("beat", frames=60, late=20), "look",
         "The picture stuttered"),
        (lambda: hello().phone("beat", frames=30, late=1, stall=700), "look",
         "The app stood still for 0.7 s"),
    ],
    "words": [
        (lambda: hello().phone("shown", who="tutor", text="Guten Abend, Mia!"), "look",
         "The screen showed other words than Emma said"),
        (lambda: hello().emma("Und was machst du dann?").phone(
            "shown", who="tutor", text="Und was machst du dann?"), "look",
         "Some words that Emma said were never on the screen"),
    ],
    "app": [
        (lambda: hello().phone("error", text="Bad state: no picture", doing="while painting"),
         "bad", "Something went wrong in the app"),
    ],
    "records": [
        (lambda: hello().event("load", what="memory", ok=False, s=2.0, error="TimeoutError()"),
         "bad", "Could not load: memory"),
    ],
    "checked": [
        (lambda: hello().event("found", seq=1, seqs=[1], failed="TimeoutError()"), "look",
         "A sentence could not be checked"),
        (lambda: hello().quiet(32), "look", "A sentence of yours was not checked"),
    ],
    "saved": [
        (lambda: hello().event("saved", what="turns", ok=False, error="gone"), "bad",
         "Could not save: turns"),
        (lambda: hello(session=None, saves=False), "bad", "This call is not being saved"),
        (lambda: hello().quiet(45), "look", "Nothing of this conversation has been saved yet"),
    ],
    "models": [
        (lambda: hello().event("model", what="Hints", ok=False, s=3.0, error="TimeoutError()"),
         "look", "A small model gave no answer (Hints)"),
    ],
    "pace": [
        (lambda: hello().seconds(1, late=0.8), "look", "The server was busy for 0.8 s"),
        (lambda: hello().seconds(1, late=2.0), "bad", "The server was busy for 2.0 s"),
        (lambda: hello().end("cut"), "bad", "The server was stopped during the call"),
    ],
    "errors": [
        (lambda: hello().event("trouble", level="WARNING", where="app.x", text="odd"), "look",
         "A warning on the server"),
        (lambda: hello().event("trouble", level="ERROR", where="app.x", text="broken"), "bad",
         "An error on the server"),
    ],
    "billed": [
        (lambda: talking(70).event("usage", 67.0, seconds=140, ratio=0.02), "look",
         "OpenAI counts 140 s, the call lasted 65 s"),
        (lambda: talking(100).event("usage", 97.0, seconds=126, ratio=0.02), "look",
         "OpenAI counts 126 s, the call lasted 95 s"),
    ],
    "room": [
        (lambda: hello().event("usage", seconds=9, ratio=0.8), "look",
         "The model's memory is 80 % full"),
    ],
    "review": [
        (lambda: hello().end().event("review", state="failed", s=1.0), "bad",
         "The look back on the call failed"),
        (lambda: hello().end().event("review", state="late"), "look",
         "The look back on the call takes very long"),
    ],
    "log": [
        (lambda: hello().event("watch", state="disk", error="full"), "bad",
         "The log can no longer be written to disk"),
        (lambda: hello().event("watch", state="missed", what="received", error="x"), "look",
         "The log missed something (received)"),
    ],
}


@pytest.mark.parametrize(("id", "talk", "level", "title"), [
    pytest.param(id, *case, id=f"{id}-{i}") for id, cases in WRONG.items()
    for i, case in enumerate(cases)])
def test_what_is_wrong_is_marked(id, talk, level, title):
    t = talk()
    check = t.check(id)
    marks = [(m["level"], m["title"]) for m in check.marks.values()]
    assert len(marks) == 1, marks
    assert marks[0][0] == level and marks[0][1].startswith(title), marks
    assert check.state == level
    # The page has it too, where it belongs in the conversation.
    shown = [i for i in t.story.items_of("mark") if i["check"] == id]
    assert [(i["level"], i["title"]) for i in shown] == marks
    assert -1 <= shown[0]["turn"] < len(t.story.turns)


def test_every_check_has_both():
    assert set(RIGHT) == set(ALL) and set(WRONG) == set(ALL)


# ---- What can't be checked, or needn't be, is never called right -----------------------------------

@pytest.mark.parametrize("id", ["sign", "start", "gate", "sound", "mouth", "picture", "words", "app"])
def test_what_the_phone_does_not_say_is_not_checked(id):
    check = hello().check(id)
    assert check.state == "blind" and "Not checked" in check.blind


@pytest.mark.parametrize(("id", "talk"), [
    ("next_call", lambda: hello(mode="mission", offers=False)),
    ("next_call", lambda: hello(offers=False)),
    ("checked", lambda: hello(brain=False)),
    ("opinion", hello),
    ("kept", lambda: hello().end().event("review", state="skipped", s=0.1)),
    ("review", lambda: hello().end().event("review", state="skipped", s=0.1)),
])
def test_what_does_not_belong_to_this_call_says_so(id, talk):
    t = talk()
    assert t.check(id).state == "unused"
    assert t.story.item(f"check:{id}")["says"]


@pytest.mark.parametrize("id", ["stops", "cards", "lookups", "notes", "help"])
def test_what_never_came_up_is_open(id):
    assert hello().check(id).state == "open"


@pytest.mark.parametrize(("card", "said", "same"), [
    ("anfangen", "fängt", True), ("sprechen", "spricht", True), ("sprechen", "gesprochen", True),
    ("schreiben", "schrieb", True), ("schieben", "schob", True), ("schlafen", "schläft", True),
    ("die Quittung", "Quittungen", True), ("gehen", "gegangen", True), ("Haus", "Häuser", True),
    ("Schmetterling", "schön", False), ("schreiben", "schön", False), ("Quittung", "gut", False),
    ("Schule", "schon", False), ("sprechen", "spielen", False),
])
def test_a_card_knows_the_forms_of_its_word(card, said, same):
    assert _same_word(card, said.lower()) is same


def test_a_mistake_that_is_hardly_one_says_nothing():
    praised = Talk().emma("Und?").mia("Ich finde Wort").emma("Sehr gut! Und dann?").found(
        1, ("Ich finde Wort", "Ich finde das Wort"), sure=0.6)
    assert praised.check("mistakes").state == "open"


def test_a_cough_is_no_interruption():
    t = Talk().emma("Also, ich erzähle dir etwas.", long=8).sound("learner", 0.3, after=-4).quiet(6)
    assert t.check("stops").state == "open"


# ---- The story itself ---------------------------------------------------------------------------------

def test_a_check_that_fails_is_left_out_alone(monkeypatch):
    def fails(self, turn):
        raise KeyError("oh")

    monkeypatch.setattr(ALL["short"], "turn", fails)
    story = hello().story
    states = {c.id: c.state for c in story.checks}
    assert states["short"] == "broken" and states["question"] == "ok" and states["replies"] == "ok"
    assert story.item("check:short")["says"] == "This check stopped working: KeyError: 'oh'"
    assert story.item("call")["broken"] == 1


def test_the_page_can_follow_from_any_point():
    """Whoever takes the changes bit by bit has what is there in the end."""
    talk = hello().mia("Ich habe gegangen").emma("Sehr gut!").found(
        3, ("Ich habe gegangen", "Ich bin gegangen")).quiet(5).end()
    story, seen, rev = Story(), {}, 0
    for i, e in enumerate(talk.events()):
        story.add(e)
        if i % 7 == 0:
            for item in story.changes(rev):
                if item.pop("gone", False):
                    del seen[item["id"]]
                else:
                    seen[item["id"]] = item
            rev = story.rev
    for item in story.changes(rev):
        seen.pop(item["id"], None) if item.get("gone") else seen.update({item["id"]: item})
    assert seen == {i["id"]: i for i in Story.changes(talk.story)}


def test_a_mark_that_turns_out_right_disappears():
    waiting = Talk().emma("Und du?").mia("Ich spiele gern").quiet(10)
    assert waiting.check("replies").state == "look"
    going_on = waiting.mia("Fußball mit Freunden.").emma("Toll!")
    assert going_on.check("replies").state == "ok"
    assert "waited through 1 pause" in going_on.check("replies").says()


@pytest.mark.parametrize(("before", "reason", "why"), [
    (lambda t: t.in_("session.close"), "client", "client"),
    (lambda t: t.in_("session.close"), "upstream", "client"),  # both sides close
    (lambda t: t, "upstream", "upstream"),
    # The relay calls all of these "client", and the learner has not hung up.
    (lambda t: t.event("watch", state="stopping"), "client", "cut"),
    (lambda t: t.event("line", state="broke").quiet(30), "client", "gone"),
    (lambda t: t, "client", "closed"),
])
def test_who_ended_it(before, reason, why):
    story = before(hello()).event("result", reason=reason).story
    assert story.reason == why and story.item("call")["why"]


@pytest.mark.parametrize("reason", ["idle", "allowance"])
def test_the_page_says_when_both_had_said_goodbye(reason):
    story = hello().event("parted").event("result", reason=reason).story
    assert "both said goodbye" in story.item("call")["why"]
    assert "goodbye" not in hello().event("result", reason=reason).story.item("call")["why"]


@pytest.mark.parametrize(("reason", "why"), [
    ("allowance", "this week's minutes are used up"),
    ("play", "what it was about could not be loaded"),
])
def test_the_page_says_why_a_call_was_not_started(reason, why):
    story = Story()
    story.add({"n": 1, "t": 0.4, "k": "refusal", "reason": reason, "left": None})
    assert story.state == "refused"
    assert [why in i["title"] for i in story.items_of("did")] == [True]


def test_what_the_phone_tells_stands_in_the_conversation():
    t = hello()
    told = (t.phone("face", mood="neutral", why="phase: speaking")
            .phone("face", mood="happy", why='tutor: "schön"')
            .phone("gesture", what='nod ← tutor: "schön"').phone("headphones", on=True)
            .phone("stopped", why="talked over").phone("stopped", why="line")
            .phone("stopped", why="left").phone("back").phone("microphone")).story
    lines = {i["title"]: i for i in told.items_of("did") if i["id"] != "did:prompt"}
    assert list(lines) == [
        "Face: happy, nods", "Headphones on",
        "You talked over Emma, so the app stopped the voice", "You left the app: Emma waits",
        "The microphone had stopped; the app opened it again"]
    assert {i["turn"] for i in lines.values()} == {2}  # where it happened
    assert lines["Face: happy, nods"]["text"].splitlines()[0].endswith('happy: tutor: "schön"')


def test_a_gap_says_where_the_sound_came_late():
    slow = hello().quiet(1).seconds(1, gap_down=0.7).phone("gap", ms=600).check("sound")
    way = hello().quiet(1).phone("gap", ms=600, behind=0).check("sound")
    app = hello().quiet(1).phone("gap", ms=600, behind=400).check("sound")
    (openai,), (network,), (phone,) = (c.marks.values() for c in (slow, way, app))
    assert "late from OpenAI" in openai["detail"]
    assert "from the server to your phone" in network["detail"]
    assert "the app played it too late" in phone["detail"]


def test_leaving_the_app_is_no_lost_connection():
    """Either way round it is told."""
    def lines(t: Talk) -> list[str]:
        return [i["title"] for i in t.story.items_of("did") if i["id"] != "did:prompt"]

    first = (hello().phone("stopped", why="left").event("line", state="broke").quiet(4)
             .event("line", state="back", away=4.0, unheard=""))
    late = (hello().event("line", state="broke").quiet(4)
            .event("line", state="back", away=4.0, unheard="").phone("stopped", ago=4.1, why="left"))
    assert lines(first) == ["You left the app: Emma waits", "You are back after 4.0 s"]
    assert sorted(lines(late)) == ["You left the app: Emma waits", "Your phone is back after 4.0 s"]
    assert first.story.was_away(first.now - 2, first.now)
    gone = hello().phone("stopped", why="left").event("line", state="broke").quiet(1).story
    assert gone.item("call")["state"] == "away" and gone.item("call")["left"] is True
    lost = hello().event("line", state="broke").quiet(1).story
    assert lost.item("call")["left"] is False


def test_the_line_at_the_top_counts():
    head = hello().mia("Ich koche gern.").emma("Tschüss, Mia!").quiet(4).end().story.item("call")
    assert head["bad"] == 1 and head["state"] == "over" and head["why"] == "You ended the call."
    assert head["tutor"] == "Emma" and head["turns"] == 5
    assert head["usd"] == pytest.approx(head["long"] / 60 * 0.05, abs=0.002)
