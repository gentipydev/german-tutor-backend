-- What the tutor knows about a learner's life, and the learner's own
-- appointment, which is one of those facts.
--
-- `learner_facts`: one short German sentence each, with a date if it is a plan,
-- and always with an end. Written by the backend alone, after a check
-- (app/facts/private.py): nothing about health, religion, politics, residence,
-- money trouble or other people's private matters. `kind` has no list here: a
-- new kind needs no migration (app/facts/models.py has them).
--
-- `appointments`: where the appointment is and, if there is nothing private in
-- it, the wording of its rehearsal. It goes with its fact.
--
-- Additive only, and needed before the backend that reads it is deployed.
-- Way back (ask first):
--   drop table public.appointments; drop table public.learner_facts;
--   delete from supabase_migrations.schema_migrations where version = '20261224100000';
create table public.learner_facts (
  id uuid primary key default gen_random_uuid(),
  learner_id uuid not null references public.learners (id) on delete cascade,
  kind text not null check (kind ~ '^[a-z][a-z_]{1,29}$'),
  text_de text not null check (char_length(text_de) between 1 and 120),
  -- A plan's moment; `day_only`: only its day is known, and this is its noon on
  -- the learner's clock.
  happens_at timestamptz,
  day_only boolean not null default false,
  expires_at timestamptz not null,
  -- When the tutor asked about it: once, whatever they answered.
  asked_at timestamptz,
  created_at timestamptz not null default now(),
  check (not day_only or happens_at is not null)
);

create index learner_facts_of on public.learner_facts (learner_id, expires_at);
create index learner_facts_expired on public.learner_facts (expires_at);

create table public.appointments (
  id uuid primary key,  -- the app chooses it, so a retry never makes two
  fact_id uuid not null unique references public.learner_facts (id) on delete cascade,
  learner_id uuid not null references public.learners (id) on delete cascade,
  situation text not null check (situation ~ '^[a-z][a-z_]{1,39}$'),
  -- The learner's own wording of the rehearsal (app/topics/schemas.py, Mission).
  -- Null: that of the situation, or one that must not be kept here.
  mission jsonb check (mission is null or jsonb_typeof(mission) = 'object'),
  created_at timestamptz not null default now()
);

create index appointments_of on public.appointments (learner_id);

-- For the backend only, like the conversations themselves.
alter table public.learner_facts enable row level security;
revoke all on table public.learner_facts from anon, authenticated;
alter table public.appointments enable row level security;
revoke all on table public.appointments from anon, authenticated;
