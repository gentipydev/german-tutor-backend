-- The exam letter. Apply this before the backend that has app/letters/, also while
-- `letters` is off: forgetting old words (app/sessions/forget.py) looks here each time.
--
-- `letters`: what a learner wrote to one of the tasks (content/letters/dtz.json), and its
-- result once it is marked (app/letters/marking.py): the exam's sheet, the task's four
-- points and where the mistakes are. A letter is no conversation: it has no row in
-- `tutor_sessions`, and its mistakes go straight into `learner_mistakes`.
--   status: waiting (handed in), marking, marked, failed (it can be asked for again).
--   touched_at: when the status last changed; one that a stopped server left behind is
--     found by it.
--
-- Additive only. Way back (ask first; the letters are lost):
--   drop table public.letters;
--   delete from supabase_migrations.schema_migrations where version = '20261224180000';
create table public.letters (
  id uuid primary key default gen_random_uuid(),
  learner_id uuid not null references public.learners (id) on delete cascade,
  task text not null,
  body text not null,
  seconds int not null check (seconds >= 0),
  status text not null default 'waiting'
    check (status in ('waiting', 'marking', 'marked', 'failed')),
  attempts smallint not null default 0,
  touched_at timestamptz not null default now(),
  sheet jsonb,
  points jsonb,
  marks jsonb,
  handed_in_at timestamptz not null default now(),
  marked_at timestamptz,
  check (status <> 'marked' or (sheet is not null and marked_at is not null))
);

create index letters_learner on public.letters (learner_id, handed_in_at desc);
create index letters_unmarked on public.letters (touched_at)
  where status in ('waiting', 'marking');

-- For the backend only, like the conversations.
alter table public.letters enable row level security;
revoke all on table public.letters from anon, authenticated;
