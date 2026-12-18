-- The piece catalog, part 3 of 4: `pieces`, `topic_pieces`, and the topics'
-- own check columns (2026-12-18).
--
-- Additive only: two new tables, nine new columns on `topics`, views and
-- functions. Nothing reads them yet (part 4 moves the content over); the
-- running backend doesn't notice. Like the others, only the FastAPI backend
-- reads and writes these: RLS is on with no policies and the Data API roles
-- have no grants. You work on them in the dashboard (catalog/AUTHORING.md).
--
-- `pieces`: one row of content: its type and version (`piece_types`), its
-- `data`, where it came from, and whether it may be shown.
--   * A draft is saved even with errors, so work is never lost; the errors
--     are written into `check_report` in plain words.
--   * A piece can only be set to `published` when its data matches its
--     type's schema: the trigger refuses, naming what is wrong.
--   * `checksum` is kept by the trigger; `rev` is raised when the data
--     changes. A piece is shown (`pieces_live`) only when it is published and
--     the backend's check passed for exactly its current content
--     (`checked_checksum = checksum`): an edit takes it off the air until it
--     is checked again, within a minute or two.
--   * `owner`: `repo` (written by the repo's seed), `manual` (yours, made in
--     the dashboard: no seed ever touches it), `import` (scripts/pieces.py
--     import). A `repo` row changed by anyone but the seed gets
--     `hand_edited = true`; the seed never overwrites such a row and lists it
--     as a conflict instead.
--
-- `topic_pieces`: a topic's pieces in order. A bound piece (one with
-- `topic_id`: its recordings are named after that topic) can only be in its
-- own topic.
--
-- `topics` gains what `pieces` has for checking: `status`, `owner`,
-- `hand_edited`, `rev`, `own_checksum` (its fields and which pieces in which
-- order), `checksum` (that, and its pieces' content), and the check columns.
-- The topics that exist are published and the repo's; a new one starts as a
-- draft of yours.
--
-- Who is writing is said by a session setting: the seed says
-- `app.pieces_seed = on` (its rows were checked when the seed was written,
-- so they are live at once), the backend's check says
-- `app.pieces_check = on`. Anything else is a hand.
--
-- Way back (ask first; content made in the dashboard since is lost):
--   drop view if exists public.topics_problems, public.pieces_problems,
--     public.topics_live, public.pieces_live;
--   drop table if exists public.topic_pieces, public.pieces;
--   drop trigger if exists topics_before_write on public.topics;
--   drop function if exists public.pieces_before_write(), public.topics_before_write(),
--     public.topic_pieces_before_write(), public.topic_pieces_touch_new(),
--     public.topic_pieces_touch_old(), public.pieces_touch_topics(),
--     public.topics_touch(text[]), public.topic_checksums(public.topics),
--     public.topic_fields(public.topics), public.pieces_stamp(),
--     public.piece_checksum(text, int, jsonb, text, text, text, text, text),
--     public.schema_report(jsonb, jsonb);
--   alter table public.topics drop column if exists status, drop column if exists owner,
--     drop column if exists hand_edited, drop column if exists rev,
--     drop column if exists own_checksum, drop column if exists checksum,
--     drop column if exists checked_checksum, drop column if exists checked_at,
--     drop column if exists checked_with, drop column if exists check_report,
--     drop column if exists notes;
--   delete from supabase_migrations.schema_migrations where version = '20261218100200';
-- (Take part 4 back first.)

-- ---- Helpers ---------------------------------------------------------------------------

-- What a check found, as `check_report` holds it, for the database's own
-- part: the schema. `checked: false`: the rules haven't run on this content
-- yet (the backend does that).
create function public.schema_report(kind_schema jsonb, data jsonb)
returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object(
    'ok', coalesce(cardinality(e.errors), 0) = 0,
    'checked', false,
    'by', 'database',
    'errors', coalesce((select jsonb_agg(jsonb_build_object(
                'rule', 'schema', 'path', '', 'message', m)) from unnest(e.errors) m),
              '[]'::jsonb),
    'warnings', '[]'::jsonb)
  from (select extensions.jsonschema_validation_errors(kind_schema::json, data::json)
          as errors) e;
$$;

-- A piece's checksum: everything its check depends on.
create function public.piece_checksum(
  ptype text, pv int, pdata jsonb, ptopic text, plevel text, porigin text,
  plicence text, pattribution text)
returns text language sql immutable set search_path = '' as $$
  select substr(encode(sha256(convert_to(concat_ws(chr(31),
    ptype, pv::text, coalesce(ptopic, ''), coalesce(plevel, ''), coalesce(porigin, ''),
    coalesce(plicence, ''), coalesce(pattribution, ''), pdata::text), 'UTF8')), 'hex'), 1, 16);
$$;

-- ---- pieces ----------------------------------------------------------------------------

create table public.pieces (
  -- Left empty, it is made up ("m.gap.3f9a1c2e07"). It never changes.
  id text primary key check (id ~ '^[a-z0-9][a-z0-9._-]{2,80}$'),
  type text not null,
  v int not null default 1,
  data jsonb not null default '{}'::jsonb check (jsonb_typeof(data) = 'object'),
  -- For a bound piece: the one topic it belongs to. Null: a free piece.
  topic_id text references public.topics (id) on delete cascade,
  level public.cefr_level,
  tags text[] not null default '{}',
  -- The mistake pattern it practises or explains (the brain's catalog).
  pattern_key text check (pattern_key ~ '^[a-z_]+\.[a-z0-9_]+$'),
  lemmas text[] not null default '{}',
  status text not null default 'draft' check (status in ('draft', 'published', 'retired')),
  owner text not null default 'manual' check (owner in ('repo', 'manual', 'import')),
  origin text not null default 'manual'
    check (origin in ('authored', 'manual', 'scraped', 'generated')),
  -- Where it came from. One source: its link and title here. Several (a
  -- sentence and the dictionary its words came from): the first here and all
  -- of them in `sources`, as delivered: [{url, title, licence, attribution}].
  source_url text,
  source_title text,
  -- The piece's own licence, by its exact name (catalog/common.json), and
  -- what the app shows as "Quelle" where the licence asks for it.
  licence text,
  attribution text,
  sources jsonb check (sources is null or jsonb_typeof(sources) = 'array'),
  external_id text,
  batch text,
  rev int not null default 1 check (rev >= 1),
  checksum text not null default '',
  checked_checksum text,
  checked_at timestamptz,
  checked_with text,                 -- the catalog's hash it was checked with
  check_report jsonb,
  hand_edited boolean not null default false,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (type, v) references public.piece_types (type, v)
);

comment on table public.pieces is
  'Content: one exercise, scene or animation per row. See catalog/AUTHORING.md. '
  'Never change an id; never edit the word and line ids inside data.';
comment on column public.pieces.check_report is
  'What the last check found, in plain words: ok, errors, warnings.';
comment on column public.pieces.checked_checksum is
  'Kept by the backend''s check. The piece is live only while it equals checksum.';

create index pieces_topic_id on public.pieces (topic_id) where topic_id is not null;
create index pieces_type on public.pieces (type, v);
create index pieces_unchecked on public.pieces (id)
  where checked_checksum is distinct from checksum;
create index pieces_external_id on public.pieces (external_id) where external_id is not null;
create index pieces_batch on public.pieces (batch) where batch is not null;

create function public.pieces_before_write()
returns trigger language plpgsql set search_path = '' as $$
declare
  kind public.piece_types%rowtype;
  report jsonb;
  seeding boolean := coalesce(current_setting('app.pieces_seed', true), '') = 'on';
  checking boolean := coalesce(current_setting('app.pieces_check', true), '') = 'on';
  changed boolean;
begin
  if tg_op = 'UPDATE' then
    if new.id is distinct from old.id then
      raise exception 'A piece keeps its id (%). Make a new piece instead.', old.id
        using errcode = 'check_violation';
    end if;
    if new.type is distinct from old.type then
      raise exception 'A piece never changes its type (% is a %). Make a new piece instead.',
        old.id, old.type using errcode = 'check_violation';
    end if;
  end if;

  select * into kind from public.piece_types t where t.type = new.type and t.v = new.v;
  if not found then
    raise exception 'There is no piece type %@% (see the table piece_types).', new.type, new.v
      using errcode = 'foreign_key_violation';
  end if;
  if kind.category = 'composition' then
    raise exception '% is a composition, not a piece type.', new.type
      using errcode = 'check_violation';
  end if;

  if new.id is null or new.id = '' then
    new.id := 'm.' || new.type || '.'
      || substr(md5(random()::text || clock_timestamp()::text), 1, 10);
  end if;

  new.checksum := public.piece_checksum(new.type, new.v, new.data, new.topic_id,
    new.level::text, new.origin, new.licence, new.attribution);
  changed := tg_op = 'INSERT' or new.checksum is distinct from old.checksum;
  if tg_op = 'UPDATE' then
    new.rev := old.rev + (new.data is distinct from old.data or new.v <> old.v)::int;
  end if;

  report := public.schema_report(kind.schema, new.data);

  if checking then
    -- The backend's check: it wrote the check columns for the content it
    -- read. Nothing else is its to change.
    null;
  elsif seeding and (tg_op = 'INSERT' or not old.hand_edited or not new.hand_edited) then
    -- The seed writing a row of its own. (A row edited by hand stays a
    -- hand's until the seed is told to take it back: it then clears
    -- `hand_edited` itself. The seed's own statements never touch such rows.)
    if not (report ->> 'ok')::boolean then
      raise exception 'The seed''s piece % doesn''t match its type %@%: %', new.id, new.type,
        new.v, report -> 'errors' using errcode = 'check_violation';
    end if;
    -- Checked when the seed was written, for exactly this content.
    new.checked_checksum := new.checksum;
    new.checked_at := now();
    new.checked_with := coalesce(nullif(current_setting('app.pieces_catalog', true), ''),
                                 'seed');
    new.check_report := jsonb_build_object('ok', true, 'checked', true, 'by', 'seed',
                                           'errors', '[]'::jsonb, 'warnings', '[]'::jsonb);
    new.hand_edited := false;
  else
    -- A hand: the dashboard, SQL.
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
    if new.owner = 'repo' and (tg_op = 'INSERT' or changed
        or (new.status, new.tags, new.pattern_key, new.lemmas, new.owner)
           is distinct from (old.status, old.tags, old.pattern_key, old.lemmas, old.owner))
    then
      new.hand_edited := true;
    end if;
  end if;

  if new.status = 'published' and (tg_op = 'INSERT' or old.status <> 'published' or changed)
  then
    if not (report ->> 'ok')::boolean then
      raise exception E'This piece can''t be published: its data doesn''t match the type %@%.\n%',
        new.type, new.v,
        (select string_agg('- ' || (e ->> 'message'), E'\n')
           from jsonb_array_elements(report -> 'errors') e)
        using errcode = 'check_violation',
              hint = 'Fix the data (catalog/types/' || new.type || '/v' || new.v
                     || '/template.json shows a valid one), or save it as a draft.';
    end if;
    if kind.status = 'retired' then
      raise exception 'This piece can''t be published: its type %@% is retired.', new.type,
        new.v using errcode = 'check_violation';
    end if;
    if kind.meta ->> 'binding' = 'bound' and new.topic_id is null then
      raise exception 'This piece can''t be published: a % belongs to one topic. Set topic_id.',
        new.type using errcode = 'check_violation';
    end if;
    if not checking and new.checked_checksum = new.checksum
        and not coalesce((new.check_report ->> 'ok')::boolean, false) then
      raise exception E'This piece can''t be published: its last check found errors.\n%',
        (select string_agg('- ' || (e ->> 'message'), E'\n')
           from jsonb_array_elements(new.check_report -> 'errors') e)
        using errcode = 'check_violation';
    end if;
  end if;
  return new;
end;
$$;

create trigger pieces_before_write
  before insert or update on public.pieces
  for each row execute procedure public.pieces_before_write();

create trigger pieces_updated_at
  before update on public.pieces
  for each row execute procedure extensions.moddatetime (updated_at);

-- ---- topics: their own check columns ---------------------------------------------------

alter table public.topics
  add column status text not null default 'draft'
    check (status in ('draft', 'published', 'retired')),
  add column owner text not null default 'manual' check (owner in ('repo', 'manual', 'import')),
  add column hand_edited boolean not null default false,
  add column rev int not null default 1 check (rev >= 1),
  add column own_checksum text not null default '',
  add column checksum text not null default '',
  add column checked_checksum text,
  add column checked_at timestamptz,
  add column checked_with text,
  add column check_report jsonb,
  add column notes text;

-- ---- topic_pieces ----------------------------------------------------------------------

create table public.topic_pieces (
  topic_id text not null references public.topics (id) on delete cascade,
  position smallint not null check (position >= 0),
  piece_id text not null references public.pieces (id) on delete restrict,
  -- true: the topic is still shown to an app that can't draw this piece
  -- (the course's listening and grammar pieces). false: without it, no topic.
  optional boolean not null default false,
  primary key (topic_id, position),
  unique (topic_id, piece_id)
);

comment on table public.topic_pieces is
  'A topic''s pieces in order (position from 0). See catalog/AUTHORING.md.';

create index topic_pieces_piece_id on public.topic_pieces (piece_id);

-- A topic's own fields as its schema (piece_types `topic`) reads them.
create function public.topic_fields(t public.topics)
returns jsonb language sql stable set search_path = '' as $$
  select jsonb_strip_nulls(jsonb_build_object(
    'id', t.id, 'level', t.level, 'title_de', t.title_de, 'title_en', t.title_en,
    'blurb_de', t.blurb_de, 'blurb_en', t.blurb_en, 'drawing', t.drawing,
    'minutes', t.minutes, 'course', t.course));
$$;

-- (own, whole): the hash of a topic's fields and which pieces in which order,
-- and the hash of that with its pieces' content.
create function public.topic_checksums(t public.topics)
returns text[] language sql stable set search_path = '' as $$
  with composed as (
    select coalesce(string_agg(c.position || ':' || c.piece_id || ':' || c.optional, ','
                               order by c.position), '') as own,
           coalesce(string_agg(p.checksum, ',' order by c.position), '') as content
    from public.topic_pieces c join public.pieces p on p.id = c.piece_id
    where c.topic_id = t.id
  ), hashed as (
    select substr(encode(sha256(convert_to(
             public.topic_fields(t)::text || chr(31) || t.position || chr(31) || own,
             'UTF8')), 'hex'), 1, 16) as own, content
    from composed
  )
  select array[own, substr(encode(sha256(convert_to(own || chr(31) || content, 'UTF8')),
                                  'hex'), 1, 16)]
  from hashed;
$$;

create function public.topics_before_write()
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
  if tg_op = 'UPDATE' and new.id is distinct from old.id then
    raise exception 'A topic keeps its id (%): learners'' results, recordings and review cards are named after it.',
      old.id using errcode = 'check_violation';
  end if;
  select * into kind from public.piece_types t where t.type = 'topic' and t.v = 1;
  sums := public.topic_checksums(new);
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
             else public.schema_report(kind.schema, public.topic_fields(new)) end;

  if checking then
    null;
  elsif seeding and (tg_op = 'INSERT' or not old.hand_edited or not new.hand_edited) then
    if not (report ->> 'ok')::boolean then
      raise exception 'The seed''s topic % doesn''t match the topic''s schema: %', new.id,
        report -> 'errors' using errcode = 'check_violation';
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
    raise exception E'This topic can''t be published: its fields don''t match the topic''s schema.\n%',
      (select string_agg('- ' || (e ->> 'message'), E'\n')
         from jsonb_array_elements(report -> 'errors') e)
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

-- Before `topics_updated_at` (alphabetical order), so a touch that changes
-- nothing else still gets its checksums.
create trigger topics_before_write
  before insert or update on public.topics
  for each row execute procedure public.topics_before_write();

-- Topics whose composition or pieces changed: their checksums are taken again
-- (an update that changes nothing by itself; the trigger above does the rest).
create function public.topics_touch(ids text[])
returns void language sql set search_path = '' as $$
  update public.topics set id = id where id = any (ids);
$$;

create function public.topic_pieces_before_write()
returns trigger language plpgsql set search_path = '' as $$
declare
  home text;
begin
  select p.topic_id into home from public.pieces p where p.id = new.piece_id;
  if home is not null and home <> new.topic_id then
    raise exception 'The piece % belongs to the topic %: its recordings and ids are named after it. It can''t be put into %.',
      new.piece_id, home, new.topic_id using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

create trigger topic_pieces_before_write
  before insert or update on public.topic_pieces
  for each row execute procedure public.topic_pieces_before_write();

create function public.topic_pieces_touch_new()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.topics_touch(array(select distinct topic_id from changed));
  return null;
end;
$$;

create function public.topic_pieces_touch_old()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.topics_touch(array(select distinct topic_id from gone));
  return null;
end;
$$;

create trigger topic_pieces_inserted
  after insert on public.topic_pieces
  referencing new table as changed
  for each statement execute procedure public.topic_pieces_touch_new();

create trigger topic_pieces_updated_new
  after update on public.topic_pieces
  referencing new table as changed
  for each statement execute procedure public.topic_pieces_touch_new();

create trigger topic_pieces_updated_old
  after update on public.topic_pieces
  referencing old table as gone
  for each statement execute procedure public.topic_pieces_touch_old();

create trigger topic_pieces_deleted
  after delete on public.topic_pieces
  referencing old table as gone
  for each statement execute procedure public.topic_pieces_touch_old();

-- A piece's content changed: the topics it is in take their checksums again.
create function public.pieces_touch_topics()
returns trigger language plpgsql set search_path = '' as $$
begin
  perform public.topics_touch(array(
    select distinct c.topic_id
    from changed n join gone o on o.id = n.id
      join public.topic_pieces c on c.piece_id = n.id
    where n.checksum is distinct from o.checksum));
  return null;
end;
$$;

create trigger pieces_touch_topics
  after update on public.pieces
  referencing new table as changed old table as gone
  for each statement execute procedure public.pieces_touch_topics();

-- ---- What is live ----------------------------------------------------------------------

-- What may be served: published, checked for exactly its current content
-- with no error, its type version not retired.
create view public.pieces_live with (security_invoker = true) as
  select p.*
  from public.pieces p
    join public.piece_types t on t.type = p.type and t.v = p.v
  where p.status = 'published'
    and p.checked_checksum = p.checksum
    and (p.check_report ->> 'ok')::boolean is true
    and t.status <> 'retired';

-- A topic is served when it is published and checked as it is, has pieces,
-- and all its non-optional pieces are live.
create view public.topics_live with (security_invoker = true) as
  select t.*
  from public.topics t
  where t.status = 'published'
    and t.checked_checksum = t.checksum
    and (t.check_report ->> 'ok')::boolean is true
    and exists (select 1 from public.topic_pieces c where c.topic_id = t.id)
    and not exists (
      select 1 from public.topic_pieces c
      where c.topic_id = t.id and not c.optional
        and not exists (select 1 from public.pieces_live l where l.id = c.piece_id));

-- For the dashboard: what isn't live, and why, in plain words.
create view public.pieces_problems with (security_invoker = true) as
  select p.id, p.type, p.v, p.status, p.topic_id, p.owner, p.batch,
    case
      when t.status = 'retired' then 'Its type version is retired.'
      when p.status = 'retired' then 'Retired.'
      when not coalesce((p.check_report ->> 'ok')::boolean, false)
        then 'It has errors: ' || coalesce(p.check_report -> 'errors' -> 0 ->> 'message', '?')
      when p.checked_checksum is distinct from p.checksum
        then 'Waiting for its check (a minute or two).'
      when p.status = 'draft' then 'A draft with no errors: set status to published to show it.'
    end as why,
    p.check_report -> 'errors' as errors,
    p.check_report -> 'warnings' as warnings,
    p.updated_at
  from public.pieces p
    join public.piece_types t on t.type = p.type and t.v = p.v
  where not exists (select 1 from public.pieces_live l where l.id = p.id);

create view public.topics_problems with (security_invoker = true) as
  select t.id, t.status, t.owner,
    case
      when t.status = 'retired' then 'Retired.'
      when not coalesce((t.check_report ->> 'ok')::boolean, false)
        then 'It has errors: ' || coalesce(t.check_report -> 'errors' -> 0 ->> 'message', '?')
      when t.checked_checksum is distinct from t.checksum
        then 'Waiting for its check (a minute or two).'
      when not exists (select 1 from public.topic_pieces c where c.topic_id = t.id)
        then 'It has no pieces (topic_pieces).'
      when t.status = 'draft' then 'A draft with no errors: set status to published to show it.'
      else 'A piece it needs isn''t live: ' || (
        select string_agg(c.piece_id, ', ' order by c.position)
        from public.topic_pieces c
        where c.topic_id = t.id and not c.optional
          and not exists (select 1 from public.pieces_live l where l.id = c.piece_id))
    end as why,
    t.check_report -> 'errors' as errors,
    t.check_report -> 'warnings' as warnings,
    t.updated_at
  from public.topics t
  where not exists (select 1 from public.topics_live l where l.id = t.id);

-- One short text that changes whenever content or the catalog changes: the
-- backend compares it to know when to read the content again.
create function public.pieces_stamp()
returns text language sql stable set search_path = '' as $$
  select md5(concat_ws('|',
    (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
       from public.pieces),
    (select count(*) || '/' || coalesce(sum(rev), 0) || '/' || coalesce(max(updated_at)::text, '')
       from public.topics),
    (select count(*) || '/' || coalesce(max(updated_at)::text, '') from public.piece_types)));
$$;

-- For the backend only, like the other tables.
alter table public.pieces enable row level security;
alter table public.topic_pieces enable row level security;

revoke all on table public.pieces, public.topic_pieces, public.pieces_live,
  public.topics_live, public.pieces_problems, public.topics_problems
  from anon, authenticated;
revoke execute on function public.pieces_stamp(), public.topics_touch(text[]),
  public.schema_report(jsonb, jsonb) from public, anon, authenticated;
