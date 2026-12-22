"""The brain's SQL, compiled for Postgres without a database, and the
migration it mirrors."""

import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.brain.catalog import CATALOG, KEY_RE, KEYS, OTHER
from app.brain.repository import NewWord, learner_lock, save_word_statement

MIGRATION = Path(__file__).parents[1] / "supabase/migrations/20261209120000_nicos_brain.sql"


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


def test_catalog_keys_match_the_migration_check():
    text = MIGRATION.read_text()
    checks = set(re.findall(r"pattern_key ~ '([^']+)'", text))
    assert checks == {KEY_RE.pattern}
    assert all(KEY_RE.match(k) for k in KEYS)
    assert len(KEYS) == 29 and OTHER in KEYS
    assert all(p.category == k.split(".")[0] for k, p in CATALOG.items())
    # Sixteen more are there for their grammar cards alone: the analyzer never
    # hears of them.
    beyond = {k for k, p in CATALOG.items() if not p.heard}
    assert len(beyond) == 16 and not beyond & set(KEYS) and len(CATALOG) == 45
    # Descriptions are ours and go into prompts: no double quotes in them.
    assert not any('"' in p.description for p in CATALOG.values())


def test_every_pattern_has_its_german_notebook_text():
    """For the learner's notebook only: German, with German quotation marks,
    never addressing the learner (examples in „…“ may)."""
    for key, p in CATALOG.items():
        if key == OTHER:
            assert p.label_de == p.description_de == ""  # never shown
            continue
        assert p.label_de and p.description_de, key
        # (A name made of the words it is about, "mein, dein, sein, ihr",
        # speaks to nobody.)
        names_words = key == "article.possessive"
        text = p.description_de if names_words else p.label_de + " " + p.description_de
        assert '"' not in text and "'" not in text, key
        assert text.count("„") == text.count("“"), key
        outside = re.sub(r"„[^“]*“", "", text)
        assert not re.search(r"\b(du|Sie|dein\w*|Ihr\w*|Ihnen)\b", outside), key


def test_a_pattern_for_a_card_alone_never_reaches_a_prompt():
    from app.brain.analyzer import ANALYZE_PROMPT, MistakeOut

    keys = MistakeOut.model_json_schema()["properties"]["pattern_key"]["enum"]
    assert sorted(keys) == sorted(KEYS)
    for key, p in CATALOG.items():
        if not p.heard:
            assert key not in ANALYZE_PROMPT and p.description not in ANALYZE_PROMPT


def test_the_german_text_never_reaches_a_prompt():
    from app.brain.analyzer import ANALYZE_PROMPT
    from app.brain.catalog import describe

    for key, p in CATALOG.items():
        if key == OTHER:
            continue
        assert p.label_de not in ANALYZE_PROMPT and p.description_de not in ANALYZE_PROMPT
        assert describe(key) == p.description


def test_the_migration_keeps_the_new_tables_to_the_backend():
    text = MIGRATION.read_text()
    for table in ("learner_mistakes", "learner_words", "session_findings"):
        assert f"alter table public.{table} enable row level security;" in text
        assert f"public.{table}" in text.split("revoke all on table")[1]
    assert "from anon, authenticated;" in text
    # Deleting a session must never be blocked by what was learned in it.
    assert text.count("references public.tutor_sessions (id) on delete set null") == 2
    assert "add column analysis_attempts smallint not null default 0" in text
    assert "where analysis_status in ('pending', 'running', 'failed')" in text


def test_a_saved_word_is_one_upsert_under_the_learners_lock():
    learner = uuid4()
    lock = sql(learner_lock(learner))
    assert "pg_advisory_xact_lock(hashtextextended(" in lock
    stmt = sql(save_word_statement(learner, None, NewWord("Brötchen", "noun", "das", "bread roll"),
                                   datetime(2026, 12, 9, tzinfo=UTC)))
    assert "INSERT INTO learner_words" in stmt
    assert "ON CONFLICT (learner_id, lemma_key, pos) DO UPDATE SET" in stmt
    assert "saved_at = %(param_1)s" in stmt or "saved_at =" in stmt
    assert "source =" in stmt
    assert "times_seen" not in stmt.split("DO UPDATE SET")[1]  # the review counts sessions
    assert "coalesce(learner_words.article, excluded.article)" in stmt
    assert NewWord("Brötchen").key == "brötchen"


def test_a_session_is_claimed_in_one_statement():
    from app.brain.repository import claim_statement

    stmt = sql(claim_statement(uuid4(), datetime(2026, 12, 9, tzinfo=UTC)))
    assert stmt.startswith("UPDATE tutor_sessions SET analysis_status=")
    assert "analysis_attempts=(tutor_sessions.analysis_attempts +" in stmt
    assert "WHERE tutor_sessions.id = " in stmt and "tutor_sessions.analysis_attempts < " in stmt
    # pending or failed, or running for too long
    assert ("(tutor_sessions.analysis_status IN (__[POSTCOMPILE_analysis_status_1]) OR "
            "tutor_sessions.analysis_status = ") in stmt
    assert stmt.endswith("RETURNING tutor_sessions.learner_id, tutor_sessions.analysis_attempts")


def test_the_sweep_finds_due_stuck_and_lost_sessions():
    from app.brain.repository import stale_statement

    stmt = sql(stale_statement(datetime(2026, 12, 9, tzinfo=UTC), 20))
    assert "tutor_sessions.ended_at IS NULL AND tutor_sessions.started_at <" in stmt
    assert "ORDER BY tutor_sessions.started_at" in stmt and "LIMIT" in stmt


def test_folded_memory_is_written_as_upserts_and_findings_once():
    from app.brain.analyzer import Finding
    from app.brain.memory import PatternState, WordState
    from app.brain.repository import findings_statement, pattern_upsert, word_upsert

    p = sql(pattern_upsert(uuid4(), PatternState("gender.noun", 2, 1)))
    assert "INSERT INTO learner_mistakes" in p
    assert "ON CONFLICT (learner_id, pattern_key) DO UPDATE SET" in p
    w = sql(word_upsert(uuid4(), WordState("Brötchen", "noun")))
    assert "ON CONFLICT (learner_id, lemma_key, pos) DO UPDATE SET article =" in w
    assert "saved_at =" not in w.split("DO UPDATE SET")[1]  # a saved word stays saved
    f = sql(findings_statement(uuid4(), uuid4(), [Finding(1, 0, "exchange", None, {}, None, "m")]))
    assert f.endswith("ON CONFLICT (session_id, turn_seq, kind, ord) DO NOTHING")
