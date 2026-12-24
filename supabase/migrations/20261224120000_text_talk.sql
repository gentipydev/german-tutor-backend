-- Text talk: the learner writes with the tutor. Apply this before a backend with
-- `chat` in FEATURES or FEATURES_EARLY.
--
-- A conversation in writing is a `tutor_sessions` row with the mode 'text'
-- (allowed since 20261223090000_call_modes.sql), so the notebook, the review and
-- forgetting old words work on it as they do on calls. It has no live seconds
-- (`billed_seconds` 0), and `ended_at` is when its last message was written, set
-- once it has been quiet for a while (app/chat/repository.py).
--
-- `tutor_sessions_writing`: only one is open per learner.
-- `answer_reports`: answers of the tutor's that a learner reported ("Antwort
--   melden"), with their text as it was, because a conversation's own words can be
--   forgotten. For the team to read by hand.
--
-- Additive only. Way back (ask first; the reports are lost):
--   drop table public.answer_reports;
--   drop index public.tutor_sessions_writing;
--   delete from supabase_migrations.schema_migrations where version = '20261224120000';
create unique index tutor_sessions_writing
  on public.tutor_sessions (learner_id)
  where mode = 'text' and ended_at is null;

create table public.answer_reports (
  id bigint generated always as identity primary key,
  learner_id uuid not null references public.learners (id) on delete cascade,
  session_id uuid not null references public.tutor_sessions (id) on delete cascade,
  turn_seq int not null,
  reason text not null check (reason in ('wrong', 'offensive', 'other')),
  answer text not null,
  created_at timestamptz not null default now(),
  unique (session_id, turn_seq)
);

create index answer_reports_learner on public.answer_reports (learner_id);

-- For the backend only, like the conversations themselves.
alter table public.answer_reports enable row level security;
revoke all on table public.answer_reports from anon, authenticated;
