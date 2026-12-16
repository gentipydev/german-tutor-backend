-- Safe retries and the latest edit (the data job, 2026-12-16).
--
-- Additive only: one new table and one new column. Like the others, only the
-- FastAPI backend reads and writes them: RLS is on with no policies and the
-- Data API roles have no grants.
--
-- `idempotency_keys`: one row per write the app sent with an
-- `Idempotency-Key` header (PATCH /v1/me, a topic's progress, "Merken"),
-- written in the write's own transaction (app/core/idempotency.py). A repeated
-- key answers with `response` and changes nothing; the same key with another
-- request (`fingerprint`) is refused. Keys belong to one learner and are kept
-- 48 hours (older ones go with that learner's next keyed write).
--
-- `learners.edited_at`: when each field, and each `preferences.<key>`, was
-- last edited (ISO times by name). An edit made earlier than that, arriving
-- later (an offline phone, a second device), leaves the newer value: the
-- latest edit wins (LearnerPatch.apply).
--
-- Way back (ask first):
--   drop table if exists public.idempotency_keys;
--   alter table public.learners drop column if exists edited_at;
--   delete from supabase_migrations.schema_migrations where version = '20261216120000';

create table public.idempotency_keys (
  learner_id uuid not null references public.learners (id) on delete cascade,
  key text not null check (key ~ '^[A-Za-z0-9_.:-]{8,128}$'),
  fingerprint text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
  status smallint not null default 200 check (status between 200 and 299),
  response jsonb check (response is null or jsonb_typeof(response) = 'object'),
  created_at timestamptz not null default now(),
  primary key (learner_id, key)
);

-- A learner's old keys, for the cleanup that runs with their keyed writes.
create index idempotency_keys_age on public.idempotency_keys (learner_id, created_at);

alter table public.learners
  add column edited_at jsonb not null default '{}'::jsonb
    check (jsonb_typeof(edited_at) = 'object');

alter table public.idempotency_keys enable row level security;

revoke all on table public.idempotency_keys from anon, authenticated;
