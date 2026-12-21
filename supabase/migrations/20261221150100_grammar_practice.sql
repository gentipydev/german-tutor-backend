-- Rules to play with, part 2 of 2: a card's scene, and what there is to
-- practise under it (2026-12-21).
--
--   * `grammar_card_pieces.role` may be `scene`: the sentence to play with,
--     before the two examples.
--   * `grammar_practice_live`: every exercise offered under a grammar card
--     beyond the three or four that are part of it: a live, free piece with a
--     `pattern_key`, a level of A0 to A2 and the tag `practice`, of a type a
--     card can practise with. Nothing has to be put in order: publishing such
--     a piece puts it under its rule, retiring it takes it away.
--   * An index for that view.
--
-- Additive: the running backend reads none of it. To go in BEFORE the backend
-- that does.
--
-- Way back:
--   drop view if exists public.grammar_practice_live;
--   drop index if exists public.pieces_practice;
--   alter table public.grammar_card_pieces drop constraint grammar_card_pieces_role_check;
--   delete from public.grammar_card_pieces where role = 'scene';
--   alter table public.grammar_card_pieces add constraint grammar_card_pieces_role_check
--     check (role in ('example', 'exercise'));
--   delete from supabase_migrations.schema_migrations where version = '20261221150100';

alter table public.grammar_card_pieces drop constraint grammar_card_pieces_role_check;
alter table public.grammar_card_pieces add constraint grammar_card_pieces_role_check
  check (role in ('scene', 'example', 'exercise'));

comment on table public.grammar_card_pieces is
  'A grammar card''s pieces in order (position from 0): one with role scene (or none), two '
  'with role example, then three or four with role exercise. More to practise needs no row '
  'here: publish a piece with the card''s pattern_key and the tag practice.';

create index pieces_practice on public.pieces (pattern_key)
  where status = 'published' and topic_id is null and tags @> array['practice'];

create view public.grammar_practice_live with (security_invoker = true) as
  select p.*
  from public.pieces_live p
  where p.topic_id is null
    and p.pattern_key is not null
    and p.level in ('A0', 'A1', 'A2')
    and p.tags @> array['practice']
    and p.type in ('gap', 'build', 'choice', 'article',
                   'grammar.sort', 'grammar.endings', 'grammar.change');

comment on view public.grammar_practice_live is
  'The exercises offered under each grammar card (its pattern_key) beyond its own: live, free '
  'pieces tagged practice. The backend serves them as the card''s `practice` (grammar.v2).';

revoke all on table public.grammar_practice_live from anon, authenticated;
