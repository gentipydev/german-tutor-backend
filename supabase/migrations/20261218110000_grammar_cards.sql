-- Grammatik in the piece catalog, part 1 of 2: `grammar_cards` and
-- `grammar_card_pieces` (2026-12-18).
--
-- A grammar card built as a topic is: a row of its own fields (the pattern
-- it explains, its rule in German and English) and its pieces in order: two
-- examples (`grammar.example`), then three or four exercises (`gap`, `build`,
-- `choice`). Its level and German name are the brain's catalog's
-- (app/brain/catalog.py), not columns.
--
-- Additive only: two new tables, their triggers and views, and two functions
-- of part 3 of the piece catalog taught about cards (`pieces_touch_topics`:
-- a piece's change also reaches the cards it is in; `pieces_stamp`: cards
-- count too). Nothing reads the tables yet: the running backend serves the
-- cards from its own code and doesn't notice. Part 2 (the cards' content)
-- comes AFTER this, and BEFORE the backend that reads them.
--
-- A card behaves as a topic does: a draft of yours until published; checked
-- by the backend for exactly what it is now; `owner` `repo` for the seed's
-- cards, marked `hand_edited` when changed by anyone else; served
-- (`grammar_cards_live`) when it is published, checked without errors, and
-- every one of its pieces is live. A card's pieces are free (none belongs to
-- a topic). The pattern key is the card's primary key: one card per pattern,
-- and learners' marks (`g:<pattern>`) are named after it.
--
-- Like the others, only the FastAPI backend reads and writes these: RLS is on
-- with no policies and the Data API roles have no grants.
--
-- Way back (ask first; cards made in the dashboard since are lost):
--   drop view if exists public.grammar_cards_problems, public.grammar_cards_live;
--   drop function if exists public.grammar_card_checksums(public.grammar_cards),
--     public.grammar_card_fields(public.grammar_cards);
--   drop table if exists public.grammar_card_pieces, public.grammar_cards;
--   drop function if exists public.grammar_cards_before_write(),
--     public.grammar_card_pieces_before_write(), public.grammar_card_pieces_touch_new(),
--     public.grammar_card_pieces_touch_old(), public.grammar_cards_touch(text[]);
--   create or replace function public.pieces_touch_topics()
--   returns trigger language plpgsql set search_path = '' as $f$
--   begin
--     perform public.topics_touch(array(
--       select distinct c.topic_id
--       from changed n join gone o on o.id = n.id
--         join public.topic_pieces c on c.piece_id = n.id
--       where n.checksum is distinct from o.checksum));
--     return null;
--   end;
--   $f$;
--   create or replace function public.pieces_stamp()
--   returns text language sql stable set search_path = '' as $f$
--     select md5(concat_ws('|',
--       (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
--          from public.pieces),
--       (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
--          from public.topics),
--       (select count(*) || '/' || coalesce(max(updated_at)::text, '') from public.piece_types)));
--   $f$;
--   delete from supabase_migrations.schema_migrations where version = '20261218110000';
-- (Take part 2 back first.)

create table public.grammar_cards (
  -- The brain's pattern the card explains. It never changes.
  pattern_key text primary key check (pattern_key ~ '^[a-z_]+\.[a-z0-9_]+$'),
  position smallint not null unique check (position >= 0),
  rule_de text not null check (char_length(rule_de) between 1 and 240),
  rule_en text not null check (char_length(rule_en) between 1 and 240),
  status text not null default 'draft' check (status in ('draft', 'published', 'retired')),
  owner text not null default 'manual' check (owner in ('repo', 'manual', 'import')),
  hand_edited boolean not null default false,
  rev int not null default 1 check (rev >= 1),
  own_checksum text not null default '',
  checksum text not null default '',
  checked_checksum text,
  checked_at timestamptz,
  checked_with text,
  check_report jsonb,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.grammar_cards is
  'A grammar card''s own fields; its examples and exercises are pieces '
  '(grammar_card_pieces). See catalog/AUTHORING.md. Never change a pattern_key.';

create table public.grammar_card_pieces (
  pattern_key text not null references public.grammar_cards (pattern_key) on delete cascade,
  position smallint not null check (position >= 0),
  piece_id text not null references public.pieces (id) on delete restrict,
  -- The two examples come first, then the exercises.
  role text not null check (role in ('example', 'exercise')),
  primary key (pattern_key, position),
  unique (pattern_key, piece_id)
);

comment on table public.grammar_card_pieces is
  'A grammar card''s pieces in order (position from 0): two with role example, then '
  'three or four with role exercise.';

create index grammar_card_pieces_piece_id on public.grammar_card_pieces (piece_id);

-- A card's own fields as its schema (piece_types `grammar_card`) reads them.
create function public.grammar_card_fields(c public.grammar_cards)
returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object('pattern_key', c.pattern_key, 'rule_de', c.rule_de,
                            'rule_en', c.rule_en);
$$;

-- (own, whole): as `topic_checksums`.
create function public.grammar_card_checksums(c public.grammar_cards)
returns text[] language sql stable set search_path = '' as $$
  with composed as (
    select coalesce(string_agg(g.position || ':' || g.piece_id || ':' || g.role, ','
                               order by g.position), '') as own,
           coalesce(string_agg(p.checksum, ',' order by g.position), '') as content
    from public.grammar_card_pieces g join public.pieces p on p.id = g.piece_id
    where g.pattern_key = c.pattern_key
  ), hashed as (
    select substr(encode(sha256(convert_to(
             public.grammar_card_fields(c)::text || chr(31) || c.position || chr(31) || own,
             'UTF8')), 'hex'), 1, 16) as own, content
    from composed
  )
  select array[own, substr(encode(sha256(convert_to(own || chr(31) || content, 'UTF8')),
                                  'hex'), 1, 16)]
  from hashed;
$$;

create function public.grammar_cards_before_write()
returns trigger language plpgsql set search_path = '' as $$
declare
  kind public.piece_types%rowtype;
  report jsonb;
  sums text[];
  seeding boolean := coalesce(current_setting('app.pieces_seed', true), '') = 'on';
  checking boolean := coalesce(current_setting('app.pieces_check', true), '') = 'on';
  changed boolean;
  own_changed boolean;
begin
  if tg_op = 'UPDATE' and new.pattern_key is distinct from old.pattern_key then
    raise exception 'A grammar card keeps its pattern (%): learners'' marks are named after it.',
      old.pattern_key using errcode = 'check_violation';
  end if;
  select * into kind from public.piece_types t where t.type = 'grammar_card' and t.v = 1;
  sums := public.grammar_card_checksums(new);
  new.own_checksum := sums[1];
  new.checksum := sums[2];
  changed := tg_op = 'INSERT' or new.checksum is distinct from old.checksum;
  own_changed := tg_op = 'INSERT' or new.own_checksum is distinct from old.own_checksum;
  if tg_op = 'UPDATE' and changed then
    new.rev := old.rev + 1;
  end if;
  report := case when kind.type is null
              then jsonb_build_object('ok', true, 'checked', false, 'by', 'database',
                                      'errors', '[]'::jsonb, 'warnings', '[]'::jsonb)
              else public.schema_report(kind.schema, public.grammar_card_fields(new)) end;

  if checking then
    null;
  elsif seeding and (tg_op = 'INSERT' or not old.hand_edited or not new.hand_edited) then
    if not (report ->> 'ok')::boolean then
      raise exception 'The seed''s grammar card % doesn''t match the card''s schema: %',
        new.pattern_key, report -> 'errors' using errcode = 'check_violation';
    end if;
    new.checked_checksum := new.checksum;
    new.checked_at := now();
    new.checked_with := coalesce(nullif(current_setting('app.pieces_catalog', true), ''),
                                 'seed');
    new.check_report := jsonb_build_object('ok', true, 'checked', true, 'by', 'seed',
                                           'errors', '[]'::jsonb, 'warnings', '[]'::jsonb);
    new.hand_edited := false;
  else
    if tg_op = 'UPDATE' then
      new.checked_checksum := old.checked_checksum;
      new.checked_at := old.checked_at;
      new.checked_with := old.checked_with;
      if not changed then
        new.check_report := old.check_report;
      end if;
    else
      new.checked_checksum := null;
      new.checked_at := null;
      new.checked_with := null;
    end if;
    if changed then
      new.check_report := report;
    end if;
    if new.owner = 'repo' and (own_changed
        or (tg_op = 'UPDATE' and (new.status, new.owner) is distinct from (old.status, old.owner)))
    then
      new.hand_edited := true;
    end if;
  end if;

  if new.status = 'published' and not (report ->> 'ok')::boolean
      and (tg_op = 'INSERT' or old.status <> 'published' or own_changed) then
    raise exception E'This grammar card can''t be published: its fields don''t match the card''s schema.\n%',
      (select string_agg('- ' || (e ->> 'message'), E'\n')
         from jsonb_array_elements(report -> 'errors') e)
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

create trigger grammar_cards_before_write
  before insert or update on public.grammar_cards
  for each row execute procedure public.grammar_cards_before_write();

create trigger grammar_cards_updated_at
  before update on public.grammar_cards
  for each row execute procedure extensions.moddatetime (updated_at);

create function public.grammar_cards_touch(keys text[])
returns void language sql set search_path = '' as $$
  update public.grammar_cards set pattern_key = pattern_key where pattern_key = any (keys);
$$;

create function public.grammar_card_pieces_before_write()
returns trigger language plpgsql set search_path = '' as $$
declare
  home text;
begin
  select p.topic_id into home from public.pieces p where p.id = new.piece_id;
  if home is not null then
    raise exception 'The piece % belongs to the topic %: a grammar card takes free pieces only.',
      new.piece_id, home using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

create trigger grammar_card_pieces_before_write
  before insert or update on public.grammar_card_pieces
  for each row execute procedure public.grammar_card_pieces_before_write();

create function public.grammar_card_pieces_touch_new()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.grammar_cards_touch(array(select distinct pattern_key from changed));
  return null;
end;
$$;

create function public.grammar_card_pieces_touch_old()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.grammar_cards_touch(array(select distinct pattern_key from gone));
  return null;
end;
$$;

create trigger grammar_card_pieces_inserted
  after insert on public.grammar_card_pieces
  referencing new table as changed
  for each statement execute procedure public.grammar_card_pieces_touch_new();

create trigger grammar_card_pieces_updated_new
  after update on public.grammar_card_pieces
  referencing new table as changed
  for each statement execute procedure public.grammar_card_pieces_touch_new();

create trigger grammar_card_pieces_updated_old
  after update on public.grammar_card_pieces
  referencing old table as gone
  for each statement execute procedure public.grammar_card_pieces_touch_old();

create trigger grammar_card_pieces_deleted
  after delete on public.grammar_card_pieces
  referencing old table as gone
  for each statement execute procedure public.grammar_card_pieces_touch_old();

-- A piece's content changed: the topics AND the cards it is in take their
-- checksums again.
create or replace function public.pieces_touch_topics()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.topics_touch(array(
    select distinct c.topic_id
    from changed n join gone o on o.id = n.id
      join public.topic_pieces c on c.piece_id = n.id
    where n.checksum is distinct from o.checksum));
  perform public.grammar_cards_touch(array(
    select distinct g.pattern_key
    from changed n join gone o on o.id = n.id
      join public.grammar_card_pieces g on g.piece_id = n.id
    where n.checksum is distinct from o.checksum));
  return null;
end;
$$;

-- A card is served when it is published and checked as it is, and every one
-- of its pieces is live.
create view public.grammar_cards_live with (security_invoker = true) as
  select c.*
  from public.grammar_cards c
  where c.status = 'published'
    and c.checked_checksum = c.checksum
    and (c.check_report ->> 'ok')::boolean is true
    and exists (select 1 from public.grammar_card_pieces g where g.pattern_key = c.pattern_key)
    and not exists (
      select 1 from public.grammar_card_pieces g
      where g.pattern_key = c.pattern_key
        and not exists (select 1 from public.pieces_live l where l.id = g.piece_id));

create view public.grammar_cards_problems with (security_invoker = true) as
  select c.pattern_key, c.status, c.owner,
    case
      when c.status = 'retired' then 'Retired.'
      when not coalesce((c.check_report ->> 'ok')::boolean, false)
        then 'It has errors: ' || coalesce(c.check_report -> 'errors' -> 0 ->> 'message', '?')
      when c.checked_checksum is distinct from c.checksum
        then 'Waiting for its check (a minute or two).'
      when not exists (select 1 from public.grammar_card_pieces g
                       where g.pattern_key = c.pattern_key)
        then 'It has no pieces (grammar_card_pieces).'
      when c.status = 'draft' then 'A draft with no errors: set status to published to show it.'
      else 'A piece of it isn''t live: ' || (
        select string_agg(g.piece_id, ', ' order by g.position)
        from public.grammar_card_pieces g
        where g.pattern_key = c.pattern_key
          and not exists (select 1 from public.pieces_live l where l.id = g.piece_id))
    end as why,
    c.check_report -> 'errors' as errors,
    c.check_report -> 'warnings' as warnings,
    c.updated_at
  from public.grammar_cards c
  where not exists (select 1 from public.grammar_cards_live l
                    where l.pattern_key = c.pattern_key);

create or replace function public.pieces_stamp()
returns text language sql stable set search_path = '' as $$
  select md5(concat_ws('|',
    (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
       from public.pieces),
    (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
       from public.topics),
    (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
       from public.grammar_cards),
    (select count(*) || '/' || coalesce(max(updated_at)::text, '') from public.piece_types)));
$$;

alter table public.grammar_cards enable row level security;
alter table public.grammar_card_pieces enable row level security;

revoke all on table public.grammar_cards, public.grammar_card_pieces,
  public.grammar_cards_live, public.grammar_cards_problems from anon, authenticated;
revoke execute on function public.grammar_cards_touch(text[]) from public, anon, authenticated;
