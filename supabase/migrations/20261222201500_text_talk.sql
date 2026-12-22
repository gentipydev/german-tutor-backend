-- Text talk: the learner writes with the tutor (2026-12-22). Apply this
-- BEFORE deploying the backend that has it (it writes the new mode).
--
-- Additive only. A written conversation is a `tutor_sessions` row like a call,
-- so the notebook, the review and forgetting old words work on it as they do
-- on calls. The backend of before never writes the new mode.
--
-- `mode` may also be 'text'. Such a row has no live seconds
--   (`billed_seconds` 0); `ended_at` is when its last message was written, set
--   once it has been quiet for a while (app/chat/repository.py).
-- One written conversation is open per learner (`tutor_sessions_writing`).
-- `answer_reports`: answers of the tutor's a learner reported ("Antwort
--   melden"), with the text as it was, because a conversation's own words can
--   be forgotten. For the team to read by hand.
--
-- Way back (ask first; the written conversations and reports are lost; deploy
-- the backend of before first):
--   drop table if exists public.answer_reports;
--   drop index if exists public.tutor_sessions_writing;
--   delete from public.tutor_sessions where mode = 'text';
--   alter table public.tutor_sessions drop constraint tutor_sessions_mode_check;
--   alter table public.tutor_sessions add constraint tutor_sessions_mode_check
--     check (mode in ('free', 'mission'));
--   delete from supabase_migrations.schema_migrations where version = '20261222201500';

alter table public.tutor_sessions drop constraint tutor_sessions_mode_check;
alter table public.tutor_sessions add constraint tutor_sessions_mode_check
  check (mode in ('free', 'mission', 'text'));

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

alter table public.answer_reports enable row level security;

revoke all on table public.answer_reports from anon, authenticated;
