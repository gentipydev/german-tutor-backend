-- The course, part 4: the learner's practice (2026-12-17, "Themen as a
-- course", phase 4). Push this BEFORE deploying the backend that serves
-- /v1/me/course; nothing else needs to wait for it.
--
-- Additive only: two new tables. The backend of before doesn't notice them.
-- Like the others, only the FastAPI backend reads and writes these: RLS is
-- on with no policies and the Data API roles have no grants.
--
-- `learner_course_cards`: one row per learner and card, as the phone last
-- wrote it (app/course_state/): a review card's schedule (its FSRS state) or
-- a grammar card's "geübt" mark. `key` is the phone's name for the card
-- ("word:baecker/brot", "g:case.accusative", …); `state` is the phone's,
-- kept as sent. The latest edit wins (`edited_at`, the learner's time of the
-- change, never later than the server's now).
--
-- `learner_activity_days`: one row per learner and day (the learner's own
-- calendar day) with the seconds they practised on the course's pages and
-- the live seconds the phone saw that day. A count only grows: a resend or
-- an older phone's smaller count changes nothing.
--
-- Way back (ask first; the review's schedules and the days in a row are lost
-- on the server, a phone keeps its own until it signs out):
--   drop table if exists public.learner_course_cards;
--   drop table if exists public.learner_activity_days;
--   delete from supabase_migrations.schema_migrations where version = '20261217130000';

create table public.learner_course_cards (
  learner_id uuid not null references public.learners (id) on delete cascade,
  key text not null check (key ~ '^[a-z]{1,8}:\S{1,200}$'),
  state jsonb not null check (jsonb_typeof(state) = 'object'),
  edited_at timestamptz not null,
  updated_at timestamptz not null default now(),
  primary key (learner_id, key)
);

create trigger learner_course_cards_updated_at
  before update on public.learner_course_cards
  for each row execute procedure extensions.moddatetime (updated_at);

alter table public.learner_course_cards enable row level security;

revoke all on table public.learner_course_cards from anon, authenticated;

create table public.learner_activity_days (
  learner_id uuid not null references public.learners (id) on delete cascade,
  day date not null,
  seconds int not null default 0 check (seconds between 0 and 86400),
  live_seconds int not null default 0 check (live_seconds between 0 and 86400),
  updated_at timestamptz not null default now(),
  primary key (learner_id, day)
);

create trigger learner_activity_days_updated_at
  before update on public.learner_activity_days
  for each row execute procedure extensions.moddatetime (updated_at);

alter table public.learner_activity_days enable row level security;

revoke all on table public.learner_activity_days from anon, authenticated;
