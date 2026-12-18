"""For admins (the server's setting ADMIN_USER_IDS): what a piece's check
says, without saving anything. The gallery's preview and the content
pipeline use it. Nothing here is on a learner's way."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import Settings, get_settings
from app.core.security import AuthUser, auth_user
from app.learners.schemas import CefrLevel
from app.pieces.service import checker_for
from app.pieces.store import PieceStore, get_piece_store

router = APIRouter(tags=["admin"])


def admin(user: Annotated[AuthUser, Depends(auth_user)],
          settings: Annotated[Settings, Depends(get_settings)]) -> AuthUser:
    """The signed-in user, if they are an admin; 403 otherwise."""
    if user.id not in settings.admin_user_ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admins only")
    return user


class ValidateIn(BaseModel):
    """A piece to check: one that is stored (`id`: a draft's too), or one
    given here (`type`, `v` and `data`, with what else its check reads)."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(max_length=81)] | None = None
    type: Annotated[str, Field(max_length=80)] | None = None
    v: Annotated[int, Field(ge=1)] = 1
    data: dict[str, Any] | None = None
    level: CefrLevel | None = None
    # For a bound piece: the topic whose words and lines it points at.
    topic_id: Annotated[str, Field(max_length=41)] | None = None
    origin: str | None = None
    licence: str | None = None
    attribution: str | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "ValidateIn":
        given = self.type is not None and self.data is not None
        if (self.id is not None) == given:
            raise ValueError("give `id`, or `type` and `data` (not both)")
        return self


class ValidateOut(BaseModel):
    """The piece as checked, and its report: `ok` (nothing blocks), `errors`
    and `warnings`, each with its rule, the place in the data and a plain
    sentence."""

    id: str | None
    type: str
    v: int
    data: dict[str, Any]
    level: CefrLevel | None
    topic_id: str | None
    status: str | None  # a stored piece's; null for one given here
    report: dict[str, Any]


@router.post("/admin/pieces/validate")
async def validate_piece(body: ValidateIn, _: Annotated[AuthUser, Depends(admin)],
                         store: Annotated[PieceStore, Depends(get_piece_store)],
                         settings: Annotated[Settings, Depends(get_settings)]) -> ValidateOut:
    """What the check says about a piece, saving nothing. A bound piece
    (with `topic_id`) is also held to the words and lines of its topic it
    points at."""
    if body.id is not None:
        row = await store.piece(body.id)
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such piece")
    else:
        row = {"id": None, "type": body.type, "v": body.v, "data": body.data,
               "level": body.level.value if body.level else None, "topic_id": body.topic_id,
               "origin": body.origin, "licence": body.licence,
               "attribution": body.attribution, "status": None}
    checker = await checker_for(settings, store)
    beside = (await store.topic_items(row["topic_id"], but=row["id"])
              if row["topic_id"] else None)
    return ValidateOut(id=row["id"], type=row["type"], v=row["v"], data=row["data"],
                       level=row["level"], topic_id=row["topic_id"], status=row["status"],
                       report=checker.piece(row, beside))
