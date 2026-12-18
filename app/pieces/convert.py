"""Converters between versions of a piece type.

When a type gets a new version, pieces of it reach apps (and the backend's
own models) that only know another one. A converter turns a piece's data of
one version into another's, when that can be done without the learner seeing
anything wrong. Where none exists the piece is left out for that app.

None is needed yet: every type has one version. catalog/ADDING_A_TYPE.md
says when to write one; each is tested with its type's examples
(tests/test_pieces_convert.py)."""

from collections.abc import Callable
from typing import Any

Json = dict[str, Any]
Converter = Callable[[Json], Json]

# (type, from version, to version) -> the function that converts the data.
CONVERTERS: dict[tuple[str, int, int], Converter] = {}


def converter(type_: str, src: int, dst: int):
    def register(fn: Converter) -> Converter:
        CONVERTERS[type_, src, dst] = fn
        return fn
    return register


def convert(type_: str, v: int, data: Json, wanted: set[int] | frozenset[int],
            ) -> tuple[int, Json] | None:
    """`data` of `type_`@`v` as one of the `wanted` versions: itself if `v`
    is wanted, else through a converter (the highest wanted version first).
    None: it can't be given in any of them."""
    if v in wanted:
        return v, data
    for target in sorted(wanted, reverse=True):
        fn = CONVERTERS.get((type_, v, target))
        if fn is not None:
            return target, fn(data)
    return None
