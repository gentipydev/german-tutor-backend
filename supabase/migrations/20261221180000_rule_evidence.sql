-- The evidence a grammar pattern is mastered by (2026-12-21, the grammar
-- loop, phase 1). Push this BEFORE deploying the backend that reads it.
--
-- `learner_mistakes` counted clean conversations and nothing else, so three
-- short calls in one evening made a pattern "mastered". For A0 to A2 it now
-- takes six correct uses in three conversations on three days, over a week,
-- and a mastered pattern is looked at again later (app/brain/mastery.py). That
-- needs, since the last slip:
--   clean_uses     correct uses
--   clean_days     the different days they were on
--   clean_since    the first conversation without a slip
--   last_clean_at  the last one
-- and, once mastered:
--   resolved_at    since when
--   recheck_at     when it is looked at again
--
-- Additive only: six columns with defaults, no row is rewritten and nothing is
-- lost. The backend of before doesn't notice them. A pattern that was mastered
-- by the old count stays so; it is looked at again four weeks after its last
-- change.
--
-- Way back (the evidence of the days since is lost; nothing else):
--   alter table public.learner_mistakes
--     drop column if exists clean_uses, drop column if exists clean_days,
--     drop column if exists clean_since, drop column if exists last_clean_at,
--     drop column if exists resolved_at, drop column if exists recheck_at;
--   delete from supabase_migrations.schema_migrations where version = '20261221180000';

alter table public.learner_mistakes
  add column clean_uses int not null default 0 check (clean_uses >= 0),
  add column clean_days int not null default 0 check (clean_days >= 0),
  add column clean_since timestamptz,
  add column last_clean_at timestamptz,
  add column resolved_at timestamptz,
  add column recheck_at timestamptz;

comment on column public.learner_mistakes.recheck_at is
  'A mastered pattern is checked for a correct use again from then on.';
