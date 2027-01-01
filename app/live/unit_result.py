"""What a unit's Sprechzeit is counted by. At A0 to A2 its three phrases are what is
learned, so they count nearly word for word (app/live/mission.py). After that the learner
talks: whoever got across "Ich suche etwas mit Balkon" in words of their own has said it, as
in a rehearsal of their own appointment (app/appointments/said.py)."""

from app.appointments.said import is_said
from app.core.course import BEGINNERS
from app.live.mission import result_of
from app.topics.schemas import TopicContent


def unit_result(unit: TopicContent, learner_turns: list[str], seconds: float) -> dict:
    """`mission_result` of a call in which the learner spoke a unit's role play."""
    mission = unit.course.mission
    result = result_of(mission, learner_turns, seconds)
    if unit.level in BEGINNERS:
        return result
    return result | {"used": [p.de for p in mission.phrases if is_said(p.de, learner_turns)]}
