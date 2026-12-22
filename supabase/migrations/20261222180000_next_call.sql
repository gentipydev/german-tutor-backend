-- The next call a learner and their tutor agreed on in a conversation
-- ("Ruf mich morgen um sechs an", app/brain/next_call.py): when, and the one
-- question the tutor asks then. The phone sets its own notification; here it is
-- kept so that the next call opens with that question, and to see how many of
-- the agreed calls happen.
--
-- Additive only; null for every conversation without one. Apply it BEFORE the
-- backend that uses it is deployed. Only the FastAPI backend reads and writes
-- them, as the rest of the table (RLS on, no grants).
--
-- Way back (ask first): alter table public.tutor_sessions
--   drop column next_call_at, drop column next_question;
alter table public.tutor_sessions
  add column next_call_at timestamptz,
  add column next_question text check (char_length(next_question) <= 120);
