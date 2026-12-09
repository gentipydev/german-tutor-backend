from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.security import AuthUser, auth_user
from app.live.relay import SAMPLE_RATE

router = APIRouter(tags=["config"])


class ClientConfig(BaseModel):
    sample_rate: int


@router.get("/client-config")
def client_config(
    _: Annotated[AuthUser, Depends(auth_user)],
) -> ClientConfig:
    """What the app needs to know before it opens the live socket."""
    return ClientConfig(sample_rate=SAMPLE_RATE)
