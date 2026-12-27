"""One thing that is checked all through a call.

A check looks at every event and at every turn. For each case it says either `fine(key)`
or `mark(key, ...)`; saying it again for the same key replaces the first, because what
looks wrong may turn out right a second later (a silence was a pause to think). What it
can't see it says so (`blind`): "not checked" is never shown as right."""

from typing import TYPE_CHECKING, ClassVar, Literal

if TYPE_CHECKING:
    from app.watch.story import Story, Turn

Level = Literal["look", "bad"]


class Check:
    id: ClassVar[str]
    group: ClassVar[str]
    title: ClassVar[str]  # {tutor} is the tutor's name
    about: ClassVar[str]  # what is looked at, and from where on it is marked

    def __init__(self, story: "Story") -> None:
        self.s = story
        self.good: set[object] = set()
        self.marks: dict[object, dict] = {}
        self.blind: str | None = None  # why it can't be checked
        self.unused: str | None = None  # why there is nothing to check in this call
        self.broken: str | None = None  # the check itself failed

    # ---- What each check writes ------------------------------------------------------

    def on(self, e: dict) -> None:
        """Every event, after the story has read it."""

    def turn(self, turn: "Turn") -> None:
        """A turn is over, or has been quiet for a while; again if it goes on."""

    def says(self) -> str:
        """The result so far, in a few words."""
        return ""

    # ---- What it says about a case ------------------------------------------------------

    def fine(self, key: object) -> None:
        self._unmark(key)
        self.good.add(key)

    def mark(self, key: object, level: Level, title: str, detail: str = "", *,
             turn: int | None = None, t: float | None = None) -> None:
        self.good.discard(key)
        self.marks[key] = {
            "type": "mark", "check": self.id, "level": level,
            "title": self.s.named(title), "detail": self.s.named(detail),
            "turn": self.s.turn_now if turn is None else turn,
            "t": round(self.s.t if t is None else t, 2),
        }
        self.s.put(self._id(key), **self.marks[key])

    def forget(self, key: object) -> None:
        self._unmark(key)
        self.good.discard(key)

    def _unmark(self, key: object) -> None:
        if self.marks.pop(key, None) is not None:
            self.s.drop(self._id(key))

    def _id(self, key: object) -> str:
        return f"mark:{self.id}:{key}"

    # ---- On the page ------------------------------------------------------------------------

    @property
    def state(self) -> str:
        if self.broken:
            return "broken"
        levels = {m["level"] for m in self.marks.values()}
        if levels:
            return "bad" if "bad" in levels else "look"
        if self.blind:
            return "blind"
        if self.good:
            return "ok"
        return "unused" if self.unused else "open"

    def show(self) -> None:
        text = (self.broken or (self.blind if self.state == "blind" else None)
                or (self.unused if self.state == "unused" else None) or self.says())
        self.s.put(f"check:{self.id}", type="check", check=self.id, group=self.group,
                   title=self.s.named(self.title), about=self.s.named(self.about),
                   state=self.state, says=self.s.named(text), good=len(self.good),
                   look=sum(m["level"] == "look" for m in self.marks.values()),
                   bad=sum(m["level"] == "bad" for m in self.marks.values()))


class PhoneCheck(Check):
    """What only the app can say about itself (`call.log`, from its lib/live/call_reporter.dart)."""

    def on(self, e: dict) -> None:
        if e["k"] == "phone":
            self.blind = None
            self.phone(e["what"], e.get("data") or {}, e["at"])
        elif e["k"] == "openai" and e["state"] == "started" and not self.s.phone_reports:
            self.blind = "Not checked: this version of the app does not report it"

    def phone(self, what: str, data: dict, at: float) -> None:
        """One of its reports; `at`: when it happened."""

    def then(self, key: object, level: Level, title: str, detail: str = "", *, at: float) -> None:
        """A mark at that time, and at the turn that was going on."""
        self.mark(key, level, title, detail, turn=self.s.turn_at(at), t=at)
