-- The course, part 1 of 2: the schema (2026-12-17, "Themen as a course",
-- phase 1). Push this BEFORE deploying the backend that knows the course;
-- part 2 (20261217110000_course_content.sql, the content) AFTER it.
--
-- Additive only: one new table, two new columns, two checks widened. The
-- backend of before doesn't notice any of it. Like the others, only the
-- FastAPI backend reads and writes these: RLS is on with no policies and the
-- Data API roles have no grants.
--
-- `topics.course`: a topic as a unit of the course: its place in its level
-- and the mission of its Sprechzeit (app/topics/schemas.py `Course`); null
-- for a topic outside the course. Written by part 2's seed.
--
-- `learner_station_progress`: one row per learner, topic and station they
-- have done (app/topics/stations.py): the first time, the last (the latest
-- report wins) and how often. A training's result from before the course
-- needs no rows: it stands for its words, dialogue and exercises when read.
-- A preparation (B1–C2) is finished when all its stations are done, so the
-- results there are from before are written into the table here, as done in
-- every station (whether a step was skipped then isn't known).
--
-- `learner_words.source` may be 'topic' (the word came with a topic the
-- learner finished), and `learner_words.topic_id` names the topic a word
-- belongs to, whatever its source.
--
-- `learners.level_source` may be 'course' (the course's level check).
--
-- Way back (ask first; the stations done since are lost, and words that came
-- with a topic alone go from the notebooks):
--   drop table if exists public.learner_station_progress;
--   alter table public.topics drop column if exists course;
--   delete from public.learner_words where source = 'topic';
--   alter table public.learner_words drop column if exists topic_id;
--   alter table public.learner_words drop constraint learner_words_source_check;
--   alter table public.learner_words add constraint learner_words_source_check
--     check (source in ('taught', 'asked', 'saved'));
--   update public.learners set level_source = 'self_reported' where level_source = 'course';
--   alter table public.learners drop constraint learners_level_source_check;
--   alter table public.learners add constraint learners_level_source_check
--     check (level_source in ('default', 'self_reported', 'placement', 'tutor'));
--   delete from supabase_migrations.schema_migrations where version = '20261217100000';
-- (Take part 2 back first, if it was pushed.)

alter table public.topics
  add column course jsonb check (course is null or jsonb_typeof(course) = 'object');

create table public.learner_station_progress (
  learner_id uuid not null references public.learners (id) on delete cascade,
  topic_id text not null references public.topics (id) on delete cascade,
  station text not null
    check (station in ('words', 'listen', 'dialogue', 'exercises', 'grammar', 'probe',
                       'sprechzeit', 'reading', 'expressions', 'argue')),
  first_done_at timestamptz not null default now(),
  done_at timestamptz not null default now(),          -- the last time
  times int not null default 1 check (times >= 1),
  updated_at timestamptz not null default now(),
  primary key (learner_id, topic_id, station),
  check (first_done_at <= done_at)
);

create trigger learner_station_progress_updated_at
  before update on public.learner_station_progress
  for each row execute procedure extensions.moddatetime (updated_at);

alter table public.learner_station_progress enable row level security;

revoke all on table public.learner_station_progress from anon, authenticated;

-- The preparations finished before the course: done in every station.
insert into public.learner_station_progress
  (learner_id, topic_id, station, first_done_at, done_at, times)
select p.learner_id, p.topic_id, s.station, p.first_done_at, p.last_done_at, 1
from public.learner_topic_progress p
join lateral (
  select distinct case k.kind
           when 'reading' then 'reading'
           when 'expressions' then 'expressions'
           when 'argue' then 'argue'
           else 'exercises'
         end as station
  from public.topic_steps k
  where k.topic_id = p.topic_id
) s on true
where exists (
  select 1 from public.topic_steps f
  where f.topic_id = p.topic_id and f.position = 0 and f.kind = 'reading'
)
on conflict do nothing;

alter table public.learner_words drop constraint learner_words_source_check;
alter table public.learner_words add constraint learner_words_source_check
  check (source in ('taught', 'asked', 'saved', 'topic'));

alter table public.learner_words
  add column topic_id text references public.topics (id) on delete set null;

alter table public.learners drop constraint learners_level_source_check;
alter table public.learners add constraint learners_level_source_check
  check (level_source in ('default', 'self_reported', 'placement', 'tutor', 'course'));
