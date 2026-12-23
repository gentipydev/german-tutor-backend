-- "Noch einmal sagen": up to three of the learner's own sentences from a
-- conversation, corrected, to say once more right after it. The review picks
-- them (app/brain/review.py, app/say_again/pick.py); the tutor's voice reads
-- them when the app asks (app/say_again/).
--
-- They belong to their conversation and go with it. What the learner records
-- never comes here: it stays on their phone.
--
-- Additive only, and needed before the backend that reads it is deployed.
-- Way back (ask first): drop table public.session_sentences;
create table public.session_sentences (
  session_id uuid not null references public.tutor_sessions (id) on delete cascade,
  ord smallint not null check (ord between 0 and 2),
  learner_id uuid not null references public.learners (id) on delete cascade,
  pattern_key text not null check (pattern_key ~ '^[a-z_]+\.[a-z0-9_]+$'),
  said text not null check (char_length(said) <= 400),
  sentence text not null check (char_length(sentence) <= 400),
  -- The tutor's voice: null (nobody has asked), coming, ready, or none (it
  -- didn't work: the phone's own voice reads it).
  voice text check (voice in ('coming', 'ready', 'none')),
  voice_at timestamptz,
  voice_tries smallint not null default 0,
  -- IMA ADPCM, 24 kHz mono (app/say_again/sound.py): about 12 kB a second.
  clip bytea check (octet_length(clip) <= 400000),
  clip_samples int,
  -- When the learner said it again.
  practised_at timestamptz,
  created_at timestamptz not null default now(),
  primary key (session_id, ord),
  check ((voice is not distinct from 'ready') = (clip is not null and clip_samples is not null))
);

create index session_sentences_practised
  on public.session_sentences (learner_id, practised_at desc)
  where practised_at is not null;

-- For the backend only, like the conversations themselves.
alter table public.session_sentences enable row level security;
revoke all on table public.session_sentences from anon, authenticated;
