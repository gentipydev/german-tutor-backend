"""What the tutor knows about the learner's life. An empty place until it is built."""

from fastapi import APIRouter, Depends

from app.api.deps import only_if_on

router = APIRouter(tags=["facts"], dependencies=[Depends(only_if_on("facts"))])
