"""Data shaped like production's, for the tests of the piece catalog's
migrations: learners of every level with results, stations, kept and topic
words, review cards of every kind of key, practice days, calls with a
mission, mistakes and idempotency keys. The content it points at is the
frozen answer of GET /v1/content/topics?v=3 (2026-12-18)."""

import json
from pathlib import Path
from uuid import UUID

FROZEN = Path(__file__).resolve().parents[1] / "snapshots" / "frozen_2026_12_18"
LEVELS = ["A0", "A1", "A2", "B1", "B2", "C1", "C2", "A1"]
LEARNER_TABLES = ["learners", "learner_topic_progress", "learner_station_progress",
                  "learner_words", "learner_course_cards", "learner_activity_days",
                  "tutor_sessions", "learner_mistakes", "idempotency_keys",
                  "session_turns", "session_findings"]
STATION_OF = {
    "words": "words", "listen": "listen", "dialogue": "dialogue", "gap": "exercises",
    "build": "exercises", "article": "exercises", "match": "exercises",
    "choice": "exercises", "hear_pick": "exercises", "hear_build": "exercises",
    "hear_word": "exercises", "grammar": "grammar", "reading": "reading",
    "expressions": "expressions", "argue": "argue",
}


def frozen_topics() -> list[dict]:
    return json.loads((FROZEN / "content_topics_v3.json").read_text(encoding="utf-8"))["topics"]


def fnv(text: str) -> str:
    """The app's `_hash` (lib/review/review_cards.dart): FNV-1a, 32 bits, over
    the text's UTF-16 code units, as 8 hex digits."""
    h = 0x811C9DC5
    raw = text.encode("utf-16-le")
    for n in range(0, len(raw), 2):
        h ^= raw[n] | (raw[n + 1] << 8)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def review_keys(topic: dict) -> list[str]:
    """Every review key the app forms from a topic's content
    (memory IDS.md): word:, line:, gap:, build:, and g: for its card."""
    out = []
    for step in topic["steps"]:
        match step["kind"]:
            case "words":
                out += [f"word:{topic['id']}/{w['id']}" for w in step["words"] if w.get("id")]
            case "dialogue":
                out += [f"line:{topic['id']}/{line['id']}" for line in step["lines"]
                        if line.get("id")]
            case "gap":
                out.append(f"gap:{topic['id']}/"
                           + fnv(f"{step['sentence']}|{step['options'][0]}"))
            case "build":
                out.append(f"build:{topic['id']}/"
                           + fnv(f"{step['sentence']}|{' '.join(step['tiles'])}"))
            case "grammar":
                out.append(f"g:{step['pattern']}")
    return out


def stations_of(topic: dict) -> list[str]:
    out = list(dict.fromkeys(STATION_OF[s["kind"]] for s in topic["steps"]))
    return out + (["probe", "sprechzeit"] if topic.get("course") else [])


def learner_id(n: int) -> UUID:
    return UUID(f"00000000-0000-4000-8000-{n:012d}")


def fill(db, learners: int = 8) -> None:
    """Writes the learners and everything of theirs. Deterministic: the same
    rows every time (apart from the database's own timestamps)."""
    topics = frozen_topics()
    by_level: dict[str, list[dict]] = {}
    for topic in topics:
        by_level.setdefault(topic["level"], []).append(topic)
    for n in range(1, learners + 1):
        uid, level = learner_id(n), LEVELS[(n - 1) % len(LEVELS)]
        db.exec("insert into auth.users (id) values ($1)", uid)
        db.exec("insert into public.learners (id, display_name, level) values ($1, $2, $3)",
                uid, f"Lerner {n}", level)
        mine = by_level[level][: 1 + n % 4] + (topics[:2] if n % 3 == 0 else [])
        session = db.val(
            "insert into public.tutor_sessions (learner_id, model, voice, level, topic_id, "
            "mode, limit_seconds, end_reason, mission_result) values ($1, 'gpt-live-1.1', "
            "'cedar', $2, $3, 'mission', 240, 'limit', '{\"phrases\": [true, false, true]}') "
            "returning id", uid, level, mine[0]["id"])
        db.exec("insert into public.tutor_sessions (learner_id, model, voice, level) "
                "values ($1, 'gpt-live-1.1', 'marin', $2)", uid, level)
        db.exec("insert into public.session_turns (session_id, seq, speaker, text) values "
                "($1, 1, 'learner', 'Ich möchte ein Brot.')", session)
        for k, topic in enumerate(mine):
            questions = max(1, topic["questions"])
            db.exec("insert into public.learner_topic_progress (learner_id, topic_id, "
                    "best_correct, best_total, last_correct, last_total, times_done) values "
                    "($1, $2, $3, $4, $5, $4, $6) on conflict do nothing", uid, topic["id"],
                    questions, questions, max(0, questions - k), 1 + k)
            for station in stations_of(topic)[: None if k % 2 == 0 else 3]:
                db.exec("insert into public.learner_station_progress (learner_id, topic_id, "
                        "station, times) values ($1, $2, $3, $4) on conflict do nothing",
                        uid, topic["id"], station, 1 + k)
            for step in topic["steps"]:
                for word in step.get("words", []) if step["kind"] == "words" else []:
                    db.exec("insert into public.learner_words (learner_id, lemma, lemma_key, "
                            "pos, article, gloss, source, topic_id) values ($1, $2, $3, $4, "
                            "$5, $6, 'topic', $7) on conflict do nothing", uid, word["de"],
                            word["de"].lower(), word["pos"], word.get("article"), word["en"],
                            topic["id"])
            for key in review_keys(topic):
                state = ({"done": True} if key.startswith("g:")
                         else {"due": "2026-12-20T08:00:00Z", "stability": 2.5, "reps": 1 + k})
                db.exec("insert into public.learner_course_cards (learner_id, key, state, "
                        "edited_at) values ($1, $2, $3::jsonb, now()) on conflict do nothing",
                        uid, key, json.dumps(state))
        word = db.val("insert into public.learner_words (learner_id, lemma, lemma_key, pos, "
                      "gloss, source, saved_at, first_session_id) values ($1, 'Zebra', "
                      "'zebra', 'noun', 'zebra', 'saved', now(), $2) returning id",
                      uid, session)
        db.exec("insert into public.learner_words (learner_id, lemma, lemma_key, pos, source) "
                "values ($1, 'ungewöhnlich', 'ungewöhnlich', 'adjective', 'taught'), "
                "($1, 'Wie war das?', 'wie war das?', 'phrase', 'asked')", uid)
        for key, state in ((f"nb:{word}", {"reps": 2}),
                           (f"fix:word_order.verb_second/{fnv('ich gehe heute|heute gehe ich')}",
                            {"reps": 1})):
            db.exec("insert into public.learner_course_cards (learner_id, key, state, "
                    "edited_at) values ($1, $2, $3::jsonb, now())", uid, key, json.dumps(state))
        db.exec("insert into public.learner_activity_days (learner_id, day, seconds, "
                "live_seconds) values ($1, '2026-12-17', 600, 240), ($1, '2026-12-18', 300, 0)",
                uid)
        db.exec("insert into public.learner_mistakes (learner_id, pattern_key, category, "
                "occurrences, last_session_id) values ($1, 'word_order.verb_second', "
                "'word_order', 3, $2)", uid, session)
        db.exec("insert into public.session_findings (session_id, learner_id, turn_seq, kind, "
                "pattern_key) values ($1, $2, 1, 'mistake', 'word_order.verb_second')",
                session, uid)
        db.exec("insert into public.idempotency_keys (learner_id, key, fingerprint, status, "
                "response) values ($1, $2, $3, 200, '{}'::jsonb)", uid, f"station-key-{n:04d}",
                f"{n:064x}")


def snapshot(db) -> dict[str, tuple[int, str]]:
    """Every learner table as (rows, a hash of all of them), to compare
    before and after."""
    return {table: tuple(db.row(
        f"select count(*) as n, coalesce(md5(string_agg(t::text, '|' order by t::text)), '') "
        f"as h from public.{table} t").values()) for table in LEARNER_TABLES}
