"""Tables that are read with a value from the database or the app ("their level comes from
…"). One of them had no line for a new value, and nobody who had passed the course's level
check could talk to their tutor any more (2026-12-30). So each has a line for every value,
or is read with .get()."""

import ast
import importlib
import pkgutil
from collections.abc import Iterator
from enum import Enum
from pathlib import Path

import app


def read_by_a_value() -> Iterator[tuple[str, set]]:
    """Where a table is read with [...], and the table's keys. Not `_STYLES[Style.GENTLE]`:
    whoever writes that sees whether the line is there."""
    for info in pkgutil.walk_packages(app.__path__, "app."):
        module = importlib.import_module(info.name)
        names = vars(module)
        for node in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Subscript):
                continue
            where, key, table = f"{info.name}:{node.lineno}", node.slice, node.value
            if isinstance(key, ast.Attribute) and isinstance(key.value, ast.Name) and isinstance(
                    names.get(key.value.id), type):
                continue
            if isinstance(table, ast.Dict):  # written where it is read
                yield where, {eval(ast.unparse(k), names) for k in table.keys if k is not None}
            elif isinstance(table, ast.Name) and isinstance(names.get(table.id), dict):
                yield where, set(names[table.id])


def test_a_table_has_a_line_for_every_value():
    checked, short = 0, {}
    for where, keys in read_by_a_value():
        kinds = {type(k) for k in keys}
        if len(kinds) == 1 and issubclass(kind := kinds.pop(), Enum):
            checked += 1
            if missing := set(kind) - keys:
                short[where] = sorted(missing)
    assert not short
    assert checked > 12  # (they are found at all)
