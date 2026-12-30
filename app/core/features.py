"""Which of the newer features are on: one switch for each, by its name, on the server
alone, and the same for every learner. All that are built are on (`_EVERY_FEATURE` in
app/core/config.py). The setting FEATURES is there to take one back without a release:
with it, only those it names are on.

    FEATURES=chat,help

One that is off isn't there at all: the app isn't told (`features` in GET
/v1/bootstrap), its routes answer 404 (`only_if_on`, app/api/deps.py), and a
conversation goes on without what it adds (app/live/extras.py). So what isn't finished
can be on the server, too, as long as its name isn't in the list."""

from app.core.config import Settings


def is_on(name: str, settings: Settings) -> bool:
    return name in settings.features
