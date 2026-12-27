"""Does everything work? The phone, GPT-Live, the sound, and what the server does meanwhile.

What only the phone can know (whether the sound plays without gaps, whether the mouth
moves) comes from its own reports (`call.log`). An app that doesn't send them leaves those
checks at "not checked"."""

from app.watch.check import Check, Level, PhoneCheck
from app.watch.story import Turn
from app.watch.text import clip, many, middle, quoted, secs

LINE, SOUND, INSIDE = "line", "sound", "inside"


# ---- The connection ------------------------------------------------------------------------

class Phone(Check):
    id, group, title = "phone", LINE, "Your phone is connected"
    about = "Sound must come from the phone all the time, also while you are quiet."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.breaks = 0
        self.away = 0.0
        self._quiet = 0
        self._muted = False

    def on(self, e: dict) -> None:
        s = self.s
        event = e.get("event") or {}
        if e["k"] == "in" and event.get("type") in (
                "session.input_audio.mute", "session.input_audio.unmute"):
            self._muted = event["type"].endswith(".mute")
        elif e["k"] == "phone" and s.left_app(e["at"]):
            if f"break{self.breaks}" in self.marks and s.aways and s.left_app(s.aways[-1].at):
                self.forget(f"break{self.breaks}")
        elif e["k"] == "line":
            if e["state"] == "broke":
                if s.left_app(e["t"]):
                    return
                self.breaks += 1
                self.mark(f"break{self.breaks}", "look", "Your phone lost the connection",
                          "The call goes on; it has 30 seconds to come back.")
            elif e["state"] == "back" and not s.left_app(s.aways[-1].at if s.aways else e["t"]):
                self.away += e.get("away") or 0.0
                self._again(f"break{self.breaks}",
                            f"Your phone lost the connection for {secs(e.get('away') or 0.0)}")
        elif e["k"] == "result" and s.reason == "gone" and f"break{self.breaks}" in self.marks:
            self._again(f"break{self.breaks}",
                        "Your phone lost the connection and did not come back", "bad")
        elif e["k"] == "flow" and s.state == "live":
            self._quiet = 0 if e["up"] or self._muted else self._quiet + 1
            if e["up"]:
                self.good.add(0)
            if self._quiet == 3:
                self.mark("quiet", "look", "No sound data comes from your phone",
                          "It should send sound all the time.")
            elif not self._quiet:
                self._again("quiet", "For some seconds no sound data came from your phone")

    def _again(self, key: str, title: str, level: Level = "look") -> None:
        """It is over: said anew, where it began."""
        if (first := self.marks.get(key)) is not None:
            self.mark(key, level, title, turn=first["turn"], t=first["t"])

    def says(self) -> str:
        if self.breaks:
            return f"{many(self.breaks, 'break')}, {secs(self.away)} away"
        return "all the time" if self.good else ""


class OpenAI(Check):
    id, group, title = "openai", LINE, "OpenAI is connected"
    about = "The voice comes from OpenAI in small pieces, ten a second, without a break."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.took: float | None = None
        self._quiet = 0
        self._gaps = 0

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] == "openai":
            if e["state"] == "connected":
                self.took = e.get("s")
                if (self.took or 0) > 4.0:
                    self.mark("slow", "look", f"OpenAI took {secs(self.took)} to answer")
            elif e["state"] == "started":
                self.fine(0)
            elif e["state"] == "failed":
                self.mark(0, "bad", "OpenAI did not take the call", str(e.get("error") or ""))
        elif e["k"] == "refused":
            self.mark(f"refused{e['n']}", "bad", "OpenAI refused a message of ours",
                      str(e.get("error") or ""))
        elif e["k"] == "flow" and s.is_live and s.started is not None and s.t - s.started > 3:
            if e["down"]:
                if self._quiet >= 2:
                    self.mark(f"gap{self._gaps}", "bad" if self._quiet > 4 else "look",
                              f"Nothing came from OpenAI for {self._quiet} s")
                self._quiet = 0
            else:
                self._quiet += 1
                if self._quiet == 2:
                    self._gaps += 1
                    self.mark(f"gap{self._gaps}", "bad", "Nothing comes from OpenAI")
        elif e["k"] == "result" and s.reason in ("upstream", "error"):
            self.mark("end", "bad", "The connection to OpenAI ended the call")

    def says(self) -> str:
        return f"connected in {secs(self.took)}" if self.took is not None else ""


# ---- Sound and face ---------------------------------------------------------------------------

class Microphone(Check):
    id, group, title = "mic", SOUND, "The microphone works"
    about = "Your voice must be in the sound that the phone sends."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.loudest = -120.0

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] != "flow" or s.started is None or not s.is_live:
            return
        self.loudest = max(self.loudest, e["db_up"])
        if s.spans["learner"]:
            self.fine(0)
        elif s.t - s.started > 45 and s.spans["tutor"]:
            self.mark(0, "look", "Nothing was heard from your microphone yet",
                      "Only silence came. If you have spoken, the microphone is not working.")
        if self.loudest > -1.0:
            self.mark("loud", "look", "Your microphone is too loud",
                      "The sound is cut off at the top, which makes words harder to understand.")

    def says(self) -> str:
        return f"your voice: up to {round(self.loudest)} dB" if self.s.spans["learner"] else ""


class SmoothSound(PhoneCheck):
    id, group, title = "sound", SOUND, "{tutor}'s voice plays without gaps"
    about = ("Marked when the voice is cut off in a word for 0.15 seconds or more, when you hear it "
             "more than 1.5 seconds late, and when the first words of an answer are thrown away.")
    TINY, LATE, STUCK = 0.15, 1.5, 4.0
    LEAVING = 3.0

    def __init__(self, story) -> None:
        super().__init__(story)
        self.tiny = 0
        self._waits: list[tuple[float, float]] = []  # when, and how long none came from OpenAI
        self._late: float | None = None  # the worst since it is late
        self._stopped: float | None = None
        self._gaps: list[tuple[float, str]] = []

    def on(self, e: dict) -> None:
        if e["k"] == "flow" and e.get("gap_down"):
            self._waits = [*self._waits[-4:], (e["t"], e["gap_down"])]
        super().on(e)

    def phone(self, what: str, data: dict, at: float) -> None:
        if what == "heard":
            self.good.add(at)
        elif what == "gap":
            self._gap(float(data.get("ms") or 0) / 1000, at,
                      float(data.get("behind") or 0) / 1000)
        elif what == "stopped":
            self._stopped = at
            if data.get("why") == "left":  # a phone that goes to another app plays badly
                for _, key in [g for g in self._gaps if g[0] > at - self.LEAVING]:
                    self.forget(key)
        elif what == "beat":
            self._behind(float(data.get("behind") or 0) / 1000, at)
            lost = float(data.get("dropped") or 0) / 1000
            # (Stopped, the tutor needs a moment to be quiet: that is thrown away rightly.)
            if lost >= 0.3 and (self._stopped is None or at - self._stopped > 3.0):
                self.then(f"lost{at}", "look", f"{secs(lost)} of {{tutor}}'s voice was thrown away",
                          "The app still took it for the answer that you had stopped.", at=at)

    def _gap(self, long: float, at: float, waits: float) -> None:
        if long < self.TINY:
            self.tiny += 1
            return
        # (What came late from OpenAI came late to the phone, and a little after that.)
        theirs = any(gap > 0.7 * long + 0.1 for t, gap in self._waits if at - 3.0 < t < at + 1.5)
        self._gaps.append((at, f"gap{at}"))
        self.then(f"gap{at}", "bad" if long > 0.6 else "look",
                  f"{{tutor}}'s voice had a gap of {secs(long)}",
                  "The next piece of sound was on the phone already: the app played it too late."
                  if waits >= 0.06 else
                  "The next piece of sound came late from OpenAI." if theirs else
                  "The next piece of sound was slow on the way from the server to your phone.", at=at)

    def _behind(self, late: float, at: float) -> None:
        if late < self.LATE:
            self._late = None
            return
        first = self._late is None
        if first:
            self._key = f"late{at}"
        if first or late > self._late + 0.5:
            self._late = late
            self.then(self._key, "bad" if late > self.STUCK else "look",
                      f"You hear {{tutor}} {secs(late)} late" if late <= self.STUCK else
                      f"{{tutor}}'s voice is stuck: {secs(late)} of it have not been played",
                      "The sound has reached your phone, but is not played yet.", at=at)

    def says(self) -> str:
        text = many(len(self.good), "stretch", "stretches") if self.good else ""
        return text + (f", {many(self.tiny, 'tiny gap')}" if self.tiny else "")


_STEPS = {
    "microphone": "asking for the microphone", "signIn": "your sign-in",
    "player": "starting the sound", "server": "reaching the server",
    "micOpen": "opening the microphone", "tutor": "OpenAI", "heard": "the first word",
}


class FirstSound(PhoneCheck):
    id, group, title = "start", SOUND, "The call starts quickly"
    about = "From your tap until {tutor} is heard. Up to 6 seconds is normal."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.steps: dict[str, float] = {}

    def phone(self, what: str, data: dict, at: float) -> None:
        if what != "start" or "heard" in self.steps:
            return
        self.steps |= {k: float(v) / 1000 for k, v in data.items() if isinstance(v, int | float)}
        if (heard := self.steps.get("heard")) is not None:
            if heard <= 6.0:
                self.fine(0)
            else:
                slow, took = max(self._each().items(), key=lambda x: x[1])
                self.mark(0, "look", f"{{tutor}} was heard only {secs(heard)} after your tap",
                          f"The longest step: {_STEPS.get(slow, slow)} ({secs(took)}).", turn=0)

    def _each(self) -> dict[str, float]:
        """How long each step took by itself."""
        out, before = {}, 0.0
        for name, at in sorted(self.steps.items(), key=lambda x: x[1]):
            out[name], before = at - before, at
        return out

    def says(self) -> str:
        heard = self.steps.get("heard")
        return f"heard after {secs(heard)}" if heard is not None else ""


class MouthMoves(PhoneCheck):
    id, group, title = "mouth", SOUND, "The mouth moves with the voice"
    about = "While {tutor} is heard, the shape of the mouth must change."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._still = 0
        self._stills = 0

    def phone(self, what: str, data: dict, at: float) -> None:
        if what != "beat" or not isinstance(data.get("mouth"), int):
            return
        speaking = (data.get("spoke") or 0) > 600  # of the last second, in ms
        if not speaking:
            self._still = 0
            return
        if data["mouth"] >= 2:
            self._still = 0
            self.good.add(at)
            return
        self._still += 1
        if self._still == 2:
            self._stills += 1
            self.then(f"still{self._stills}", "bad",
                      "{tutor} was heard, but the mouth did not move", at=at)

    def says(self) -> str:
        return f"in {many(len(self.good), 'second')} of speech" if self.good else ""


class NoSmileMode(PhoneCheck):
    id, group, title = "smile", SOUND, "{tutor} speaks without the smile mode"
    about = ("In four moods (happy, delighted, amused, greeting) the mouth stood still behind a "
             "smile. They are off in calls since 26 December 2026.")
    GRINS = frozenset({"happy", "delighted", "amused", "greeting"})

    def __init__(self, story) -> None:
        super().__init__(story)
        self._why: list[str] = []

    def phone(self, what: str, data: dict, at: float) -> None:
        if what != "face":
            return
        if data.get("mood") not in self.GRINS:
            self.good.add(at)
            return
        self._why.append(f"{data['mood']} ({data.get('why')})")
        self.then(0, "bad", f"{{tutor}}'s face went into the smile mode {many(len(self._why), 'time')}",
                  "; ".join(self._why[-6:]), at=at)

    def says(self) -> str:
        return f"{many(len(self.good), 'change')} of the face" if self.good else ""


class SmoothPicture(PhoneCheck):
    id, group, title = "picture", SOUND, "The picture moves smoothly"
    about = ("Marked when more than one picture in ten comes late for three seconds, and when the "
             "app stands still for 0.4 seconds or more.")

    def __init__(self, story) -> None:
        super().__init__(story)
        self._bad = self._runs = self.late = self.of = 0

    def phone(self, what: str, data: dict, at: float) -> None:
        if what != "beat" or not isinstance(data.get("frames"), int):
            return
        frames, late = data["frames"], int(data.get("late") or 0)
        self.of += frames
        self.late += late
        still = float(data.get("stall") or 0) / 1000
        self._bad = self._bad + 1 if frames and late / frames > 0.1 else 0
        if still >= 0.4:
            self.then(f"still{at}", "bad" if still > 1.5 else "look",
                      f"The app stood still for {secs(still)}", at=at)
        if self._bad == 3:
            self._runs += 1
            self.then(f"slow{self._runs}", "look", "The picture stuttered",
                      f"{late} of {frames} pictures came late in the last second.", at=at)
        elif frames:
            self.good.add(0)

    def says(self) -> str:
        return f"{100 * self.late / self.of:.1f} % late" if self.of else ""


class HeardByPhone(PhoneCheck):
    """The phone hears the learner itself, and closes the microphone while the tutor is heard."""

    id, group, title = "gate", SOUND, "The microphone is open when you speak"
    about = ("The app closes the microphone while {tutor} is heard, so that the voice is not taken "
             "for yours. Marked when it was closed although you were speaking, and when you speak "
             "with the microphone switched off.")
    ALONE, BOTH = 0.5, 0.8  # seconds of a second's sound that were left out

    def __init__(self, story) -> None:
        super().__init__(story)
        self._off = False
        self._lost = 0.0  # in the second before

    def phone(self, what: str, data: dict, at: float) -> None:
        if what == "microphone":
            self.then(f"again{at}", "look", "The microphone had stopped",
                      "The app opened it again. What you said in between was not heard.", at=at)
        if what != "beat":
            return
        lost = float(data.get("lost") or 0) / 1000  # they spoke, and it wasn't sent
        spoken = float(data.get("spoken") or 0) / 1000
        if data.get("muted"):
            if spoken >= 0.6 and not self._off:
                self._off = True  # (once is enough)
                self.then(f"off{at}", "look", "You spoke while the microphone was switched off",
                          "{tutor} could not hear you.", at=at)
            return
        self._off = False
        # While he is heard, it is his own voice from the speaker that is left out, as it should
        # be: up to 0.7 s of a second in the call of 2026-12-25. More than that, two seconds
        # running, is somebody who talks over him.
        alone = lost - float(data.get("spoke") or 0) / 1000
        both, self._lost = min(lost, self._lost), lost
        if alone >= self.ALONE or both >= self.BOTH:
            self.then(f"{at}", "look", f"{secs(lost)} of your voice was not sent",
                      "The app took it for {tutor}'s voice from the speaker, or for a noise.", at=at)
        elif spoken:
            self.good.add(at)

    def says(self) -> str:
        return "" if not self.good else "your voice was sent"


def _letters(text: str) -> list[tuple[str, int]]:
    """What is left of a text when spaces and signs don't count, and where each stood."""
    return [(c.lower()[:1], i) for i, c in enumerate(text) if c.isalnum()]


class Captions(PhoneCheck):
    id, group, title = "words", SOUND, "The words on the screen are right"
    about = ("The words that your phone showed are compared with what was said, turn by turn. What "
             "{tutor} could not say any more, because you interrupted, need not be there.")
    SOME = 12  # letters: a short word more or less says nothing

    def __init__(self, story) -> None:
        super().__init__(story)
        self._said = {"tutor": "", "learner": ""}
        self._to = {"tutor": 0, "learner": 0}  # so many letters of it were shown
        self._cut = {"tutor": 0, "learner": 0}  # for so many captions more, some may be missing

    def on(self, e: dict) -> None:
        if e["k"] == "say":
            self._said[e["who"]] += e["d"]
        elif e["k"] == "line":
            self._cut = {"tutor": 2, "learner": 2}
        super().on(e)

    def phone(self, what: str, data: dict, at: float) -> None:
        if what == "stopped":
            self._cut["tutor"] = 2  # the one that was cut off, and the one after it
        who = data.get("who")
        if what != "shown" or who not in self._said:
            return
        text = str(data.get("text") or "")
        said, shown = _letters(self._said[who]), "".join(c for c, _ in _letters(text))
        if not shown:
            return
        whole, before = "".join(c for c, _ in said), self._to[who]
        start = whole.find(shown, before)
        if start < 0:
            start = whole.find(shown)  # (a very long turn: its beginning has made way)
        cut, self._cut[who] = self._cut[who] > 0, max(0, self._cut[who] - 1)
        whose = "{tutor}" if who == "tutor" else "you"
        if start < 0:
            if not cut:
                self.then(f"other{at}{who}", "look",
                          f"The screen showed other words than {whose} said", quoted(text), at=at)
            return
        self._to[who] = max(before, start + len(shown))
        if start - before >= self.SOME and not cut:
            missing = self._said[who][said[before][1]:said[start][1]]
            self.then(f"never{at}{who}", "look",
                      f"Some words that {whose} said were never on the screen",
                      quoted(missing), at=at)
        else:
            self.good.add(at)

    def says(self) -> str:
        return many(len(self.good), "turn") + " compared" if self.good else ""


# ---- Behind the scenes ---------------------------------------------------------------------------

class Records(Check):
    id, group, title = "records", INSIDE, "Your records were loaded"
    about = "Before the call: what {tutor} knows about you. Later than 2 seconds, it starts without."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.took: dict[str, float] = {}

    def on(self, e: dict) -> None:
        if e["k"] != "load":
            return
        self.took[e["what"]] = e.get("s") or 0.0
        if e.get("ok"):
            self.fine(e["what"])
        else:
            self.mark(e["what"], "bad", f"Could not load: {e['what']}",
                      f"{e.get('error') or 'It took too long'}. The call started without it.",
                      turn=-1)

    def says(self) -> str:
        return f"in {secs(max(self.took.values()))}" if self.took else ""


class Checked(Check):
    id, group, title = "checked", INSIDE, "Your sentences are checked"
    about = "Each sentence of three words or more, within 15 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._open: dict[int, float] = {}
        self._done: set[int] = set()
        self.took: list[float] = []
        self._any = False

    def turn(self, turn: Turn) -> None:
        if turn.who == "learner" and len(turn.words) >= 3 and turn.n not in self._done:
            self._open.setdefault(turn.n, self.s.t)

    def on(self, e: dict) -> None:
        if e["k"] == "call" and e.get("brain") is False:
            self.unused = "The app's analysis is switched off (BRAIN_ENABLED)"
        if e["k"] == "found":
            self._any = True
            for n in e.get("seqs") or [e["seq"]]:
                self._open.pop(n, None)
                self._done.add(n)
            if e.get("failed"):
                self.mark(e["seq"], "look", "A sentence could not be checked", str(e["failed"]),
                          turn=(e.get("seqs") or [e["seq"]])[-1])
            else:
                self.took.append(e.get("s") or 0.0)
                self.fine(e["seq"])
        elif e["k"] == "flow" and not self.unused and self.s.is_live:
            for n, since in list(self._open.items()):
                if self.s.t - since > 25.0:  # (it waits up to 10 s for his answer first)
                    del self._open[n]
                    self.mark(n, "look", "A sentence of yours was not checked", turn=n)

    def says(self) -> str:
        return f"{len(self.took)} checked, usually in {secs(middle(self.took))}" if (
            self.took) else ""


class Saved(Check):
    id, group, title = "saved", INSIDE, "Everything is saved"
    about = "The conversation, your mistakes and words go to the database every 5 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.counts: dict[str, int] = {}
        self._failed = 0

    def on(self, e: dict) -> None:
        if e["k"] == "call" and "session" in e and not e["session"]:
            self.mark("none", "bad", "This call is not being saved",
                      "It has no entry in the database.", turn=-1)
        elif e["k"] == "saved":
            if e.get("ok"):
                self.counts[e["what"]] = self.counts.get(e["what"], 0) + (e.get("count") or 0)
                self.fine(e["what"])
                self.forget("fail" + e["what"])
            else:
                self._failed += 1
                self.mark("fail" + e["what"], "bad", f"Could not save: {e['what']}",
                          f"{e.get('error') or ''} It is tried again.")
        elif e["k"] == "flow" and self.s.is_live and "turns" not in self.counts and (
                self.s.started is not None and self.s.t - self.s.started > 40
                and len(self.s.turns) > 2 and "none" not in self.marks
                and self.s.about.get("saves")):
            self.mark("late", "look", "Nothing of this conversation has been saved yet")

    def says(self) -> str:
        parts = [f"{n} {what}" for what, n in self.counts.items() if n]
        return ", ".join(parts) + (f"; {self._failed} tried again" if self._failed else "")


class KeepsUp(Check):
    id, group, title = "pace", INSIDE, "The server keeps up"
    about = ("Marked when the server was busy for more than half a second and could not pass on "
             "sound, and when it was stopped during the call.")

    def __init__(self, story) -> None:
        super().__init__(story)
        self.worst = 0.0

    def on(self, e: dict) -> None:
        if e["k"] == "result" and self.s.reason == "cut":
            self.mark("cut", "bad", "The server was stopped during the call")
        if e["k"] != "flow":
            return
        late = e.get("late") or 0.0
        self.worst = max(self.worst, late)
        if late > 0.5:
            self.mark(e["n"], "bad" if late > 1.5 else "look",
                      f"The server was busy for {secs(late)}",
                      "Nothing could be passed on in this time.")
        else:
            self.good.add(0)

    def says(self) -> str:
        return f"at most {round(1000 * self.worst)} ms late" if self.good else ""


class NoErrors(Check):
    id, group, title = "errors", INSIDE, "No errors on the server"
    about = "Every warning and every error that the server writes down during this call."

    def on(self, e: dict) -> None:
        if e["k"] == "trouble":
            bad = e.get("level") in ("ERROR", "CRITICAL")
            self.mark(e["n"], "bad" if bad else "look",
                      f"{'An error' if bad else 'A warning'} on the server",
                      f"{clip(str(e.get('text') or ''), 300)} ({e.get('where')})")
        elif e["k"] == "openai" and e["state"] == "started":
            self.good.add(0)

    def says(self) -> str:
        return "none" if self.good and not self.marks else ""


class AppErrors(PhoneCheck):
    id, group, title = "app", INSIDE, "No errors in the app"
    about = "Everything that goes wrong in the app on your phone during this call."

    def phone(self, what: str, data: dict, at: float) -> None:
        if what == "error":
            where = data.get("where") or data.get("doing")
            self.then(f"{at}", "bad", "Something went wrong in the app",
                      clip(str(data.get("text") or "Unknown"), 300)
                      + (f" ({where})" if where else ""), at=at)
        else:
            self.good.add(0)

    def says(self) -> str:
        return "none" if self.good and not self.marks else ""


class ModelsAnswer(Check):
    id, group, title = "models", INSIDE, "The small models answer"
    about = "They check sentences, understand requests and write help. Each has a time limit."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.took: list[float] = []

    def on(self, e: dict) -> None:
        if e["k"] != "model":
            return
        if e.get("ok"):
            self.took.append(e.get("s") or 0.0)
            self.good.add(e["n"])
        else:
            self.mark(e["n"], "look", f"A small model gave no answer ({e.get('what')})",
                      f"{e.get('error') or ''} after {secs(e.get('s') or 0.0)}")

    def says(self) -> str:
        return f"{many(len(self.took), 'answer')}, usually in {secs(middle(self.took))}" if (
            self.took) else ""


class Billed(Check):
    id, group, title = "billed", INSIDE, "OpenAI bills a normal time"
    about = ("GPT-Live's own clock runs ahead of the real one: by 1 to 7 % in real calls, by about "
             "30 % in simulated ones. What it counts is what is paid; the week's minutes go by the "
             "real clock. Marked from 20 % on.")
    real = 0.0

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] != "usage" or s.started is None or not s.billed:
            return
        real = e["t"] - s.started
        if real < 60:
            return
        self.real = real
        if s.billed > real * 1.2 + 5:
            self.mark(0, "look", f"OpenAI counts {round(s.billed)} s, the call lasted {round(real)} s",
                      f"{round((s.billed / real - 1) * 100)} % more, and that is what is paid.")
        else:
            self.fine(0)

    def says(self) -> str:
        if not self.real:
            return ""
        return f"counts {round(self.s.billed)} s for {round(self.real)} s"


class Room(Check):
    id, group, title = "room", INSIDE, "{tutor} can remember the whole call"
    about = "How full the model's memory for this conversation is. Marked from 75 % on."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.ratio: float | None = None

    def on(self, e: dict) -> None:
        if e["k"] == "usage" and isinstance(e.get("ratio"), int | float):
            self.ratio = e["ratio"]
            if self.ratio >= 0.75:
                self.mark(0, "look", f"The model's memory is {round(100 * self.ratio)} % full",
                          "{tutor} may forget how the call began.")
            else:
                self.fine(0)

    def says(self) -> str:
        return "" if self.ratio is None else f"{100 * self.ratio:.0f} % full"


_NO_REVIEW = {
    "skipped": "You said too little for it",
    "none": "It is switched off, or the call was not saved",
    "taken": "Another part of the server does it",
    "stopped": "The server was stopped; it is done after the next start",
}


class Reviewed(Check):
    id, group, title = "review", INSIDE, "The call is looked over afterwards"
    about = "When it is over, a larger model writes the recap and keeps your mistakes and words."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.took: float | None = None

    def on(self, e: dict) -> None:
        if e["k"] == "review":
            if e["state"] == "done":
                self.took = e.get("s")
                self.fine(0)
            elif e["state"] == "failed":
                self.mark(0, "bad", "The look back on the call failed", str(e.get("error") or ""))
            elif e["state"] == "late":
                self.mark(0, "look", "The look back on the call takes very long")
            elif e["state"] in _NO_REVIEW:
                self.unused = _NO_REVIEW[e["state"]]

    def says(self) -> str:
        if self.took is not None:
            return f"done in {secs(self.took)}"
        return "after the call" if self.s.state != "over" else "running …"


class ThisLog(Check):
    id, group, title = "log", INSIDE, "This log is complete"
    about = "Whether everything was written down, and kept on disk."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._where = ""

    def on(self, e: dict) -> None:
        if e["k"] != "watch":
            return
        if e["state"] == "on":
            self._where = "kept on disk" if e.get("disk") else "in the server's memory only"
            self.fine(0)
        elif e["state"] == "disk":
            self.mark("disk", "bad", "The log can no longer be written to disk",
                      str(e.get("error") or ""))
        elif e["state"] == "missed":
            self.mark(e["n"], "look", f"The log missed something ({e.get('what')})",
                      str(e.get("error") or ""))

    def says(self) -> str:
        return self._where


WORKING: tuple[type[Check], ...] = (
    Phone, OpenAI,
    FirstSound, Microphone, HeardByPhone, SmoothSound, MouthMoves, NoSmileMode, SmoothPicture,
    Captions,
    Records, Checked, Saved, ModelsAnswer, KeepsUp, NoErrors, AppErrors, Billed, Room, Reviewed,
    ThisLog,
)
