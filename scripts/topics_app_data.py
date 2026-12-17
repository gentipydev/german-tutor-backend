"""Writes the topics the mobile app's tests take as this backend's answers:
`test/topics/topics.json`, exactly the body of GET /v1/content/topics?v=3
(every topic of every format with all its steps and, as a unit of the
course, its `course`; and the content's version), from
app/topics/content.json through the route's own models. The app itself has no
copy: it loads the topics from the backend and keeps what it loaded.

    uv run python scripts/topics_app_data.py ../german-tutor-mobile
    uv run python scripts/topics_app_data.py ../german-tutor-mobile --check

Run it after every change to content.json, as scripts/topics_seed.py.
tests/test_content.py also compares the file with content.json when the app
checkout is beside this one."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.content.topics import course_body_of  # noqa: E402
from app.topics.content import topics  # noqa: E402

ASSET = Path("test/topics/topics.json")


def app_data() -> str:
    body = course_body_of(topics())
    return json.dumps(body.model_dump(mode="json"), ensure_ascii=False, indent=1) + "\n"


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
