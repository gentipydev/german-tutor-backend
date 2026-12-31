"""What a conversation is, decided once as it starts (app/api/routes/live.py)
and handed as one thing to all who need to know: the tutor's instructions, the
brain, the guard, the review. Something new about a conversation is a field
here, never one more argument from the route down."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from app.sessions.allowance import Mode
from app.topics.schemas import TopicContent


@dataclass
class Scene:
    """A role play that comes to an end of its own, not only when its time is up: the
    guard (app/live/guard.py) sees when, and tells him."""

    # Whether the learner has said all they came to say, from their turns so far.
    all_said: Callable[[list[str]], bool]
    # What he is told then, silently: to come to the scene's natural end.
    settle: str
    # And once they have said goodbye in it: to step out of his role.
    step_out: str
    # When the learner looks for words; None: the guard's own.
    easier: str | None = None
    # Something that comes in between, once: what he is told then, silently.
    surprise: str | None = None
    # He was told to step out: the scene came to its end.
    over: bool = False


@dataclass(frozen=True)
class Play:
    """A conversation with a script of its own in place of the usual one: a part
    of an exam, the learner's own appointment. An extra brings it
    (`Extra.play`); the app asks for it with `?play=<extra>&item=<what>`."""

    mode: Mode
    # What he does in it. Who he is, who they are and how he listens come with it;
    # how he usually teaches them doesn't.
    instructions: str
    first: str
    # How long it lasts; None: as long as its mode does.
    seconds: int | None = None
    # What is kept of it (`tutor_sessions.mission_result`), from the learner's
    # turns and the seconds.
    result: Callable[[list[str], float], dict | None] | None = None
    # `instructions` has words of the learner's own that they were told nobody
    # keeps: the stored prompt goes without it.
    private: bool = False
    # What `mission_result` says from the call's first moment: a server that stops in the
    # middle leaves nothing else. `result` says it, too.
    begun: dict | None = None
    # A message to the app as the call starts, after `call.limits`.
    tells: dict | None = None
    scene: Scene | None = None


@dataclass(frozen=True)
class CallSpec:
    # What `tutor_sessions.mode` keeps of it.
    mode: Mode = "free"
    # What it is about: a topic of Themen, or one an extra brought.
    topic: TopicContent | None = None
    # What the app said that it can do (`?can=call,help`): the tutor promises
    # nothing that this phone can't show.
    can: frozenset[str] = frozenset()
    # What each extra loaded for it, by the extra's name (app/live/extras.py).
    brought: Mapping[str, object] = field(default_factory=dict)
    play: Play | None = None
    # Which of its rounds the app asked for (`?round=2`), for a play that has some.
    round: int | None = None
    # How long it may last (the guard ends it then); None: no limit, or not known yet.
    seconds: int | None = None
    # The lines about the learner's life that his instructions got (`Extra.private`):
    # noted here as they are written.
    private: list[str] = field(default_factory=list)

    @property
    def scripted(self) -> bool:
        """The tutor plays a role: nothing else is agreed on or asked in it."""
        return self.mission or self.play is not None

    @property
    def mission(self) -> bool:
        return self.mode == "mission"

    @property
    def not_kept(self) -> list[str]:
        """What of his instructions the stored prompt goes without."""
        play = self.play
        return [*self.private, *([play.instructions] if play and play.private else [])]

    @classmethod
    def of(cls, topic: TopicContent | None = None, mission: bool = False,
           can: Iterable[str] = (), brought: Mapping[str, object] | None = None) -> "CallSpec":
        """Only a unit of the course has a mission; any other topic gets its
        one line in the instructions."""
        unit = topic is not None and topic.course is not None
        return cls("mission" if mission and unit else "free", topic, frozenset(can),
                   brought or {})


def asked_for(can: str | None) -> frozenset[str]:
    """`?can=call,help` as names."""
    return frozenset(name for raw in (can or "").split(",") if (name := raw.strip()))
