-- Every kind of conversation the next features need, in one step
-- (2026-12-23). Apply this before deploying a backend that writes one of them.
--
-- `mode` may also be 'text' (a conversation in writing) and 'exam' (a part of an
-- exam). One list for all: two features that each replace this check with their
-- own list would take each other's value away, whichever runs last.
--
-- Way back (only while no row has a new value):
--   alter table public.tutor_sessions drop constraint tutor_sessions_mode_check;
--   alter table public.tutor_sessions add constraint tutor_sessions_mode_check
--     check (mode in ('free', 'mission'));
--   delete from supabase_migrations.schema_migrations where version = '20261223090000';

alter table public.tutor_sessions drop constraint tutor_sessions_mode_check;
alter table public.tutor_sessions add constraint tutor_sessions_mode_check
  check (mode in ('free', 'mission', 'text', 'exam'));
