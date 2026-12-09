-- The learner's recap of each conversation, for their notebook
-- (NOTEBOOK_HANDOFF.md in the project root): two or three warm sentences,
-- in German at their level and in English, written by the review after the
-- session (app/brain/review.py) next to Nico's own summary.
--
-- Additive only. Null for sessions reviewed before this, and for any the
-- review never finishes; the app then shows the date and minutes alone.
-- Only the FastAPI backend reads and writes them, as the rest of the table
-- (RLS on, no grants).
--
-- Way back (ask first): alter table public.tutor_sessions
--   drop column recap_de, drop column recap_en;
alter table public.tutor_sessions
  add column recap_de text check (char_length(recap_de) <= 400),
  add column recap_en text check (char_length(recap_en) <= 400);
