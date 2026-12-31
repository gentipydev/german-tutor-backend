"""What becomes of the suggestions, for our own numbers (app/numbers/)."""

from app.learners.schemas import CefrLevel, Learner, LevelOffer, LevelSource
from app.numbers.events import note


def note_level(before: Learner, after: Learner) -> None:
    """A suggested level taken or refused, or another one set by hand. The first one,
    picked as they begin, is no change."""
    said = after.preferences.level_offer
    if said is not None and said != before.preferences.level_offer:
        offer = LevelOffer.named(said.offer)
        note(after.id, "level.taken" if said.taken else "level.refused", kind=str(offer.kind),
             **_step(offer.level, offer.to))
    elif (before.onboarded and before.level != after.level
          and after.level_source == LevelSource.SELF_REPORTED):
        note(after.id, "level.by_hand", **_step(before.level, after.level))


def _step(level: CefrLevel, to: CefrLevel) -> dict[str, str]:
    return {"from": str(level), "to": str(to)}
