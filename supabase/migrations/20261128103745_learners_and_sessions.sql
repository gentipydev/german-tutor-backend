-- Learner profiles and the history of their tutor sessions.
--
-- Only the FastAPI backend reads and writes these tables; it connects as the
-- table owner. The app never queries them directly, so RLS is on with no
-- policies and the Data API roles have no grants (see the end of this file).

create type public.cefr_level as enum ('A1', 'A2', 'B1', 'B2', 'C1', 'C2');

create extension if not exists moddatetime schema extensions;

-- One row per signed-in person. Deleting the auth user deletes everything.
create table public.learners (
  id uuid primary key references auth.users (id) on delete cascade,

  -- Who they are
  display_name text check (char_length(display_name) between 1 and 60),
  native_language text check (native_language ~ '^[a-z]{2,3}$'),  -- ISO 639
  other_languages text[] not null default '{}',
  timezone text,                                                    -- IANA

  -- Level and goals. Closed sets (goals, exam, level_source) are validated
  -- by the backend, so adding a goal needs no migration.
  level public.cefr_level not null default 'A1',
  level_source text not null default 'default'
    check (level_source in ('default', 'self_reported', 'placement', 'tutor')),
  target_level public.cefr_level,
  target_date date,
  goals text[] not null default '{}',                               -- first = primary
  exam text,
  goal_note text check (char_length(goal_note) <= 500),
  topics text[] not null default '{}',
  daily_goal_minutes smallint check (daily_goal_minutes between 1 and 240),

  -- How they like to be taught; validated by app.learners.schemas.Preferences.
  preferences jsonb not null default '{}',

  onboarded_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger learners_updated_at
  before update on public.learners
  for each row execute procedure extensions.moddatetime (updated_at);

-- One live conversation with the tutor.
create table public.tutor_sessions (
  id uuid primary key default gen_random_uuid(),
  learner_id uuid not null references public.learners (id) on delete cascade,
  started_at timestamptz not null default now(),
  ended_at timestamptz,
  end_reason text check (end_reason in ('client', 'upstream', 'error')),
  upstream_session_id text,          -- GPT-Live's id, from session.started
  model text not null,
  voice text not null,
  level public.cefr_level not null,  -- the level the prompt was written for
  instructions text,                 -- the exact system prompt sent
  billed_seconds numeric,            -- from session.usage.updated
  summary text,                      -- written by the post-session analyzer
  notes_for_next_time text           -- written by the post-session analyzer
);

create index tutor_sessions_learner_started
  on public.tutor_sessions (learner_id, started_at desc);

-- What was said, one row per turn. Audio is never stored.
create table public.session_turns (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.tutor_sessions (id) on delete cascade,
  seq int not null,
  speaker text not null check (speaker in ('tutor', 'learner')),
  text text not null,
  start_ms int,
  end_ms int,
  created_at timestamptz not null default now(),
  unique (session_id, seq)
);

-- Supabase exposes `public` through its Data API to anyone holding the
-- publishable key. These tables are for the backend only.
alter table public.learners enable row level security;
alter table public.tutor_sessions enable row level security;
alter table public.session_turns enable row level security;

revoke all on table public.learners, public.tutor_sessions, public.session_turns
  from anon, authenticated;
