"""Writes the app's test fixture of the grammar cards
(german-tutor-mobile/test/grammar/grammar.json): exactly what
GET /v1/content/grammar serves. Run it after a change to
app/grammar/content.json (tests/test_grammar.py checks they're equal)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.grammar.cards import grammar  # noqa: E402

APP = Path(__file__).resolve().parents[2] / "german-tutor-mobile"


def main() -> None:
    out = APP / "test" / "grammar" / "grammar.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    body = grammar().model_dump(mode="json", by_alias=True)
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(body['cards'])} cards, version {body['version']} → {out}")


if __name__ == "__main__":
    main()
