-- Nico's Brain: what the tutor remembers about a learner between sessions,
-- and what it noticed in each one (NICO_BRAIN_HANDOFF.md in the project root).
--
-- Additive only: three new tables and three new columns on tutor_sessions.
-- Like the first migration, only the FastAPI backend reads and writes them:
-- RLS is on with no policies and the Data API roles have no grants.

-- The review after each session (app/brain/review.py). Null: the brain was
-- off for that session, so there is nothing to review.
alter table public.tutor_sessions
  add column analysis_status text
    check (analysis_status in ('pending', 'running', 'done', 'failed', 'skipped')),
  add column analysis_attempts smallint not null default 0,
  add column analysis_at timestamptz;  -- when the status last changed

create index tutor_sessions_analysis_open
  on public.tutor_sessions (analysis_status, started_at)
  where analysis_status in ('pending', 'running', 'failed');

-- Mistakes a learner makes again and again: one row per pattern of the
-- backend's catalog (app/brain/catalog.py), folded in after each session.
create table public.learner_mistakes (
  learner_id uuid not null references public.learners (id) on delete cascade,
  pattern_key text not null check (pattern_key ~ '^[a-z_]+\.[a-z0-9_]+$'),
  category text not null,
  -- The last few times, newest last: [{said, correct, session_id, at}].
  examples jsonb not null default '[]'
    check (jsonb_typeof(examples) = 'array' and jsonb_array_length(examples) <= 5),
  occurrences int not null default 0 check (occurrences >= 0),
  sessions_seen int not null default 0 check (sessions_seen >= 0),
  correct_uses int not null default 0 check (correct_uses >= 0),
  clean_sessions int not null default 0 check (clean_sessions >= 0),
  status text not null default 'active'
    check (status in ('active', 'improving', 'resolved')),
  first_seen_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  last_session_id uuid references public.tutor_sessions (id) on delete set null,
  updated_at timestamptz not null default now(),
  primary key (learner_id, pattern_key)
);

create index learner_mistakes_status
  on public.learner_mistakes (learner_id, status, last_seen_at desc);

create trigger learner_mistakes_updated_at
  before update on public.learner_mistakes
  for each row execute procedure extensions.moddatetime (updated_at);

-- Words and phrases the learner met: taught by Nico, asked about, or saved
-- when they asked him to remember one.
create table public.learner_words (
  id bigint generated always as identity primary key,
  learner_id uuid not null references public.learners (id) on delete cascade,
  lemma text not null check (char_length(lemma) between 1 and 60),
  lemma_key text not null check (char_length(lemma_key) between 1 and 60),  -- lower(lemma)
  pos text not null default 'other'
    check (pos in ('noun', 'verb', 'adjective', 'adverb', 'phrase', 'other')),
  article text check (article in ('der', 'die', 'das')),
  plural text check (char_length(plural) <= 60),
  gloss text check (char_length(gloss) <= 80),       -- in their explanation language
  example text check (char_length(example) <= 200),
  source text not null check (source in ('taught', 'asked', 'saved')),
  saved_at timestamptz,                               -- when they asked to keep it
  times_seen int not null default 1 check (times_seen >= 0),
  first_seen_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  first_session_id uuid references public.tutor_sessions (id) on delete set null,
  updated_at timestamptz not null default now(),
  unique (learner_id, lemma_key, pos)
);

create index learner_words_recent
  on public.learner_words (learner_id, last_seen_at desc);

create trigger learner_words_updated_at
  before update on public.learner_words
  for each row execute procedure extensions.moddatetime (updated_at);

-- What the brain noticed in one session, per learner turn. turn_seq has no
-- foreign key: the turns are written a few seconds later than the findings.
create table public.session_findings (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.tutor_sessions (id) on delete cascade,
  learner_id uuid not null references public.learners (id) on delete cascade,
  turn_seq int not null,
  ord smallint not null default 0,
  kind text not null check (kind in ('exchange', 'mistake', 'word', 'correct_use')),
  pattern_key text check (pattern_key ~ '^[a-z_]+\.[a-z0-9_]+$'),
  payload jsonb not null default '{}',
  confidence real check (confidence between 0 and 1),
  rejected boolean not null default false,  -- set by the review
  model text,
  created_at timestamptz not null default now(),
  unique (session_id, turn_seq, kind, ord)
);

create index session_findings_learner
  on public.session_findings (learner_id, created_at desc);

-- For the backend only, like the first migration's tables.
alter table public.learner_mistakes enable row level security;
alter table public.learner_words enable row level security;
alter table public.session_findings enable row level security;

revoke all on table public.learner_mistakes, public.learner_words, public.session_findings
  from anon, authenticated;
