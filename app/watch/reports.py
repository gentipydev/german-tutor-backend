"""How a call tells the watch what it does: `report("load", what="memory", ok=True)`.

Any code may call it. While nobody watches it does nothing, and it never fails. Whose
call it is, is known from the context: the live route sets it, and every task that the
call starts has it from there. So this imports nothing of the app."""

import logging
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, Protocol

log = logging.getLogger(__name__)


class Watcher(Protocol):
    ear: Any  # what the relay tells (app/watch/ear.py)

    def report(self, kind: str, **data: Any) -> None: ...


watcher: ContextVar[Watcher | None] = ContextVar("the call's watcher", default=None)


def report(kind: str, more: Callable[[], dict[str, Any]] | None = None, /, **data: Any) -> None:
    """`more` gives data that has to be worked out: it is only asked while somebody watches,
    and what goes wrong in it stays in here."""
    if (w := watcher.get()) is None:
        return
    try:
        w.report(kind, **data, **(more() if more is not None else {}))
    except Exception as e:
        log.warning("could not tell the watch about %r", kind, exc_info=True)
        w.report("watch", state="missed", what=kind, error=repr(e)[:200])
