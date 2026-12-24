"""The exam letter. An empty place until it is built."""

from fastapi import APIRouter, Depends

from app.api.deps import only_if_on

router = APIRouter(tags=["letters"], dependencies=[Depends(only_if_on("letters"))])
