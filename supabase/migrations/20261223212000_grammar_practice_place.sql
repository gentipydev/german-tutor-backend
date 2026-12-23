-- Wohin oder wo?, part 2 of 2: `grammar.place` is one more type a grammar card
-- practises with (2026-12-23).
--
--   * `grammar_practice_live` lists the types of the exercises offered under a
--     card. It is the same view with `grammar.place` in that list
--     (20261221150100 has the first one). Same columns, same rights.
--
-- Additive, and harmless by itself: no piece is of the type yet, and the
-- running backend leaves out what its own list (PRACTICE_TYPES) doesn't name.
-- To go in after 20261223211954 (the type itself) and BEFORE the backend that
-- knows the type: then a published piece of it is under its rule at once.
--
-- Way back (once no published piece is a grammar.place):
--   create or replace view public.grammar_practice_live with (security_invoker = true) as
--     select p.* from public.pieces_live p
--     where p.topic_id is null and p.pattern_key is not null
--       and p.level in ('A0', 'A1', 'A2') and p.tags @> array['practice']
--       and p.type in ('gap', 'build', 'choice', 'article',
--                      'grammar.sort', 'grammar.endings', 'grammar.change');
--   delete from supabase_migrations.schema_migrations where version = '20261223212000';

create or replace view public.grammar_practice_live with (security_invoker = true) as
  select p.*
  from public.pieces_live p
  where p.topic_id is null
    and p.pattern_key is not null
    and p.level in ('A0', 'A1', 'A2')
    and p.tags @> array['practice']
    and p.type in ('gap', 'build', 'choice', 'article',
                   'grammar.sort', 'grammar.endings', 'grammar.change', 'grammar.place');

comment on view public.grammar_practice_live is
  'The exercises offered under each grammar card (its pattern_key) beyond its own: live, free '
  'pieces tagged practice. The backend serves them as the card''s `practice` (grammar.v2).';

revoke all on table public.grammar_practice_live from anon, authenticated;
