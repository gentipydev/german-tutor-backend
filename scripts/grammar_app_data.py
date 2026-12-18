"""Writes the app's test fixture of the grammar cards
(german-tutor-mobile/test/grammar/grammar.json): exactly what
GET /v1/content/grammar serves an app that sends no `X-Pieces`, from the
snapshot (content/snapshot/grammar/). Run it after a seed that changed a
card (tests/test_grammar.py checks they're equal).

`scripts/pieces.py app-data APP` writes this file and the three others."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.pieces import tools  # noqa: E402

APP = Path(__file__).resolve().parents[2] / "german-tutor-mobile"


def main() -> None:
    out = APP / "test" / "grammar" / "grammar.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(tools.app_grammar(), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
