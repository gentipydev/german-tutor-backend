"""The learner's own appointments. An empty place until it is built."""

from fastapi import APIRouter, Depends

from app.api.deps import only_if_on

router = APIRouter(tags=["appointments"], dependencies=[Depends(only_if_on("appointments"))])
