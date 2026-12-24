"""What features add to a conversation today (app/live/extras.py), in the order in
which they may ask first: the learner's own news before anything else."""

from app.appointments.extra import AppointmentsExtra
from app.brain.check_in import CheckInExtra
from app.brain.help_extra import HelpExtra
from app.brain.reminder import ReminderExtra
from app.brain.table import TableExtra
from app.exam.extra import ExamExtra
from app.facts.extra import FactsExtra
from app.live.extras import Extra

EXTRAS: tuple[Extra, ...] = (
    AppointmentsExtra(), FactsExtra(), ExamExtra(), HelpExtra(), ReminderExtra(),
    TableExtra(), CheckInExtra())
