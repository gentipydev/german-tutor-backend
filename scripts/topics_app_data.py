"""Writes the topics the mobile app's tests take as this backend's answers:
`test/topics/topics.json`, each topic as GET /v1/topics/{id} sends it
(without the learner's own fields: help, saved, progress), from
app/topics/content.json through the routes' own models. The app itself has
no copy: it reads the topics from Supabase through this backend.

    uv run python scripts/topics_app_data.py ../german-tutor-mobile
    uv run python scripts/topics_app_data.py ../german-tutor-mobile --check

Run it after every change to content.json, as scripts/topics_seed.py."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.routes.topics import _summary  # noqa: E402
from app.topics.content import topics  # noqa: E402
from app.topics.schemas import TopicDetail  # noqa: E402

ASSET = Path("test/topics/topics.json")
_LEARNERS_OWN = ("help", "saved", "progress")


def app_data() -> str:
    out = []
    for t in topics():
        detail = TopicDetail(**_summary(t, None), help=False, steps=t.steps, saved=[])
        data = json.loads(detail.model_dump_json())
        out.append({k: v for k, v in data.items() if k not in _LEARNERS_OWN})
    return json.dumps({"topics": out}, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 2
    path = Path(args[0]) / ASSET
    text = app_data()
    if "--check" in sys.argv:
        same = path.exists() and path.read_text(encoding="utf-8") == text
        print("the app's test topics match content.json" if same
              else f"{path} is out of date: run scripts/topics_app_data.py")
        return 0 if same else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"wrote {len(topics())} topics into {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
