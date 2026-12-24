"""Help for a learner who is stuck in a call (app/brain/help.py): `?can=help` says
that the app can show it. In an exam there is none."""

from app.brain.help import HelpPart
from app.live.extras import BrainPart, Extra, Moment


class HelpExtra(Extra):
    name = "help"

    def part(self, m: Moment) -> BrainPart | None:
        if self.name not in m.call.can or m.call.mode == "exam":
            return None
        return HelpPart()
