-- A call as one reads a dialogue, and a title for every conversation, for the
-- notebook (docs/NOTEBOOK_HANDOFF.md §2.5). Apply this before a backend that
-- reads them, or its notebook stops working.
--
-- `clean_lines`: what was said, written down once after the call by the review
--   (app/brain/clean_copy.py): [{"seqs": [3, 5], "speaker": "learner", "text": "…"}].
--   `seqs` are the lines of `session_turns` it was made of. Those stay as they are:
--   the review, the corrections and the call log read them. Null: the call was
--   before this, it was a chat, or the model gave nothing usable. Then the notebook
--   makes its lines by rules alone (app/notebook/clean.py).
--   Forgetting old words (KEEP_TRANSCRIPTS_DAYS) empties it with them.
-- `title_de`, `title_en`: two to four words, by the review. They stay, as the recap.
--
-- Additive only. Only the FastAPI backend reads and writes them, as the rest of
-- the table (RLS on, no grants).
--
-- Way back (ask first; the notebook goes back to the rules, and the titles are lost):
--   alter table public.tutor_sessions
--     drop column clean_lines, drop column title_de, drop column title_en;
--   delete from supabase_migrations.schema_migrations where version = '20261226100000';
alter table public.tutor_sessions
  add column clean_lines jsonb check (jsonb_typeof(clean_lines) = 'array'),
  add column title_de text check (char_length(title_de) <= 60),
  add column title_en text check (char_length(title_en) <= 60);
