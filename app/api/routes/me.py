import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.deps import current_learner
from app.core.config import Settings, get_settings
from app.core.idempotency import Idem, KeyProblem, fingerprint, idempotency_key
from app.core.security import AuthUser, auth_user
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import Automatic, Learner, LearnerPatch
from app.live.running import RunningCalls, get_running_calls

log = logging.getLogger(__name__)

router = APIRouter(tags=["me"])


class Me(Learner):
    email: str | None = None
    # What each preference left on automatic means for them now, for the
    # app's settings ("Automatisch · langsam").
    automatic: Automatic


def me_of(learner: Learner, user: AuthUser) -> Me:
    return Me.model_validate(
        learner.model_dump() | {"email": user.email, "automatic": learner.automatic_preferences},
    )


def edited_at(value: str | None) -> datetime | None:
    """`Edited-At`: when the learner made the change (ISO 8601). A value that
    can't be read counts as now: the change is never lost over it."""
    if value is None:
        return None
    try:
        at = datetime.fromisoformat(value.strip())
    except ValueError:
        log.warning("Edited-At %r can't be read; taken as now", value)
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


@router.get("/me")
async def read_me(
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
) -> Me:
    """The signed-in learner's profile, created on first sign-in."""
    return me_of(learner, user)


@router.patch("/me")
async def update_me(
    patch: LearnerPatch,
    request: Request,
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    settings: Annotated[Settings, Depends(get_settings)],
    key: Annotated[str | None, Depends(idempotency_key)],
    edited: Annotated[str | None, Header(alias="Edited-At")] = None,
) -> Me:
    """Changes only the fields sent. Onboarding sends its answers here, then
    `"onboarded": true`; the app's settings send one preference at a time.

    With an `Idempotency-Key`, a repeated request gets the same answer and
    changes nothing. With `Edited-At` (when the learner made the change), a
    field edited later than that keeps its value: the latest edit wins."""
    voice = patch.preferences.voice if patch.preferences else None
    if voice is not None and voice not in settings.allowed_voices:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"voice must be one of: {', '.join(settings.allowed_voices)}",
        )
    idem = None if key is None else Idem(
        learner.id, key,
        fingerprint("PATCH", request.url.path, patch.model_dump(mode="json", exclude_unset=True)),
    )
    try:
        updated = await learners.update(learner.id, patch, idem=idem,
                                        edited_at=edited_at(edited))
    except KeyProblem as e:
        raise e.http() from None
    return me_of(updated, user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    user: Annotated[AuthUser, Depends(auth_user)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    running: Annotated[RunningCalls, Depends(get_running_calls)],
) -> None:
    """Deletes the account and everything we keep about the learner: profile,
    conversations, notebook, progress, and their sign-in. There is no way back.
    A call that is running, on another phone, ends.

    Asked again, it answers the same: the app does so when the answer got
    lost. The account's tokens are refused from now on (401)."""
    await learners.delete(user.id)
    running.hang_up(user.id)
    log.info("an account was deleted")
