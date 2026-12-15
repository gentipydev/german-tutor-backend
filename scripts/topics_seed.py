"""Writes the topics' seed into their migration, from app/topics/content.json.

    uv run python scripts/topics_seed.py           # rewrite the seed block
    uv run python scripts/topics_seed.py --check   # exit 1 if it's out of date

Only the block between the seed's markers changes. Once a migration has been
pushed to the hosted database, a change to the content needs a new migration
(updates), not a rewrite of this one."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.topics.content import topics  # noqa: E402
from app.topics.seed import BEGIN, END, seed_sql  # noqa: E402

MIGRATION = (Path(__file__).resolve().parents[1]
             / "supabase/migrations/20261215120000_topics.sql")


def main() -> int:
    text = MIGRATION.read_text(encoding="utf-8")
    start, end = text.index(BEGIN), text.index(END) + len(END) + 1
    new = text[:start] + seed_sql(topics()) + text[end:]
    if "--check" in sys.argv:
        if new != text:
            print("the seed is out of date: run scripts/topics_seed.py")
            return 1
        print("the seed matches content.json")
        return 0
    MIGRATION.write_text(new, encoding="utf-8")
    print(f"wrote the seed of {len(topics())} topics into {MIGRATION.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
