-- The piece catalog, part 4 of 4: the topics' steps become pieces
-- (2026-12-18).
--
-- Every row of `topic_steps` becomes a piece (owner `repo`, origin
-- `authored`, published) and a row of `topic_pieces`:
--   * its id is `<topic>.<kind>.<n>` (n counts that kind within the topic,
--     from 1): `hallo.words.1`, `baecker.gap.3`;
--   * its `data` is the step's `content`, byte for byte: every word id, line
--     id, sentence and option stays as it is, so recordings, review cards and
--     listening exercises keep finding what they point at;
--   * the pieces whose items have recordings or that point at them (`words`,
--     `dialogue`, `listen`, `hear_pick`, `hear_build`, `hear_word`) are bound
--     to their topic (`topic_id`); the others are free;
--   * the course's pieces (`listen`, the listening exercises, `grammar`) are
--     optional in their topic: an app that can't draw them still gets the
--     topic, as the sets `topics` and `topics.v2` always did.
-- The 28 topics become published and the repo's.
--
-- `topic_steps` then becomes a **view** with the columns it had (topic_id,
-- position, kind, content) over what is live, so the backend of before keeps
-- reading the same rows. The old table stays as `topic_steps_before_pieces`
-- (drop it once the piece catalog has run for a while).
--
-- No learner table is touched: results, stations, review cards, notebook
-- words and calls refer to topics by id, and no topic's id changes.
--
-- Written as the seed (`app.pieces_seed`): the rows are live at once. The
-- content is exactly what the backend's models accepted, which the catalog's
-- schemas accept (tests/test_pieces_models.py); the trigger still holds each
-- piece to its schema and fails the migration if one doesn't match.
--
-- Way back (ask first; pieces and topics made in the dashboard since are
-- lost, edits to the repo's pieces are kept):
--   drop view if exists public.topic_steps;
--   alter table public.topic_steps_before_pieces rename to topic_steps;
--   delete from public.topic_steps;
--   insert into public.topic_steps (topic_id, position, kind, content)
--     select c.topic_id, c.position, p.type, p.data
--     from public.topic_pieces c join public.pieces p on p.id = c.piece_id
--       join public.topics t on t.id = c.topic_id
--     where t.owner = 'repo' and p.v = 1 and p.type in (
--       'words', 'dialogue', 'gap', 'build', 'article', 'match', 'reading', 'expressions',
--       'choice', 'argue', 'listen', 'hear_pick', 'hear_build', 'hear_word', 'grammar');
--   delete from public.topics where owner <> 'repo';
--   delete from public.topic_pieces;
--   delete from public.pieces;
--   delete from supabase_migrations.schema_migrations where version = '20261218100300';

select set_config('app.pieces_seed', 'on', false);

insert into public.pieces
  (id, type, v, data, topic_id, level, pattern_key, lemmas, status, owner, origin)
select
  s.topic_id || '.' || s.kind || '.'
    || row_number() over (partition by s.topic_id, s.kind order by s.position),
  s.kind,
  1,
  s.content,
  case when s.kind in ('words', 'dialogue', 'listen', 'hear_pick', 'hear_build', 'hear_word')
       then s.topic_id end,
  t.level,
  case when s.kind = 'grammar' then s.content ->> 'pattern' end,
  case s.kind
    when 'words' then array(select w ->> 'de' from jsonb_array_elements(s.content -> 'words') w)
    when 'article' then array[s.content ->> 'noun']
    else '{}'::text[]
  end,
  'published',
  'repo',
  'authored'
from public.topic_steps s
  join public.topics t on t.id = s.topic_id;

insert into public.topic_pieces (topic_id, position, piece_id, optional)
select
  s.topic_id,
  s.position,
  s.topic_id || '.' || s.kind || '.'
    || row_number() over (partition by s.topic_id, s.kind order by s.position),
  s.kind in ('listen', 'hear_pick', 'hear_build', 'hear_word', 'grammar')
from public.topic_steps s;

update public.topics set status = 'published', owner = 'repo';

select set_config('app.pieces_seed', '', false);

alter table public.topic_steps rename to topic_steps_before_pieces;

comment on table public.topic_steps_before_pieces is
  'The topics'' steps as they were before the piece catalog (2026-12-18). Not read by '
  'anything: kept for the way back. Content lives in pieces and topic_pieces.';

-- What the backend of before reads, with the columns it knows.
create view public.topic_steps with (security_invoker = true) as
  select c.topic_id, c.position, l.type as kind, l.data as content
  from public.topic_pieces c
    join public.pieces_live l on l.id = c.piece_id
    join public.topics_live t on t.id = c.topic_id
  where l.v = 1;

revoke all on table public.topic_steps from anon, authenticated;
