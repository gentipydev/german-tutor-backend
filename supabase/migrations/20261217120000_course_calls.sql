-- The course, part 3: live calls with a purpose and a limit (2026-12-17,
-- "Themen as a course", phase 3). Push this BEFORE deploying the backend
-- that limits calls (it writes the new columns and end reasons); it can go
-- together with part 1 (20261217100000_course_schema.sql).
--
-- Additive only: four new columns on tutor_sessions and one check widened.
-- The backend of before doesn't notice any of it: its rows get mode 'free'
-- and nulls, and its end reasons are still allowed. Like the others, only
-- the FastAPI backend reads and writes this table.
--
-- `topic_id`: the topic the call is about (the app's Themen), or null.
-- `mode`: 'free' (a conversation, today's call) or 'mission' (a unit's
--   Sprechzeit: a role play with three things to say, app/tutor/persona.py).
-- `limit_seconds`: how long the call could run (the smaller of the call's
--   own limit and what was left of the learner's day), or null: no limit.
-- `mission_result`: for a mission, what the learner managed (which of the
--   unit's phrases they used, their turns, the seconds, whether it counts as
--   done), written when the call ends (app/live/mission.py).
-- `end_reason` may also be 'limit' (the call's time was up), 'idle' (the
--   learner said nothing for too long) and 'allowance' (the day's live
--   minutes were used up during the call).
--
-- Way back (ask first; the calls' topics, modes and results are lost):
--   update public.tutor_sessions set end_reason = 'client'
--     where end_reason in ('limit', 'idle', 'allowance');
--   alter table public.tutor_sessions drop constraint tutor_sessions_end_reason_check;
--   alter table public.tutor_sessions add constraint tutor_sessions_end_reason_check
--     check (end_reason in ('client', 'upstream', 'error'));
--   alter table public.tutor_sessions drop column if exists mission_result,
--     drop column if exists limit_seconds, drop column if exists mode,
--     drop column if exists topic_id;
--   delete from supabase_migrations.schema_migrations where version = '20261217120000';
-- (Deploy the backend of before first: this one writes the columns.)

alter table public.tutor_sessions
  add column topic_id text references public.topics (id) on delete set null,
  add column mode text not null default 'free' check (mode in ('free', 'mission')),
  add column limit_seconds int check (limit_seconds > 0),
  add column mission_result jsonb
    check (mission_result is null or jsonb_typeof(mission_result) = 'object');

alter table public.tutor_sessions drop constraint tutor_sessions_end_reason_check;
alter table public.tutor_sessions add constraint tutor_sessions_end_reason_check
  check (end_reason in ('client', 'upstream', 'error', 'limit', 'idle', 'allowance'));
