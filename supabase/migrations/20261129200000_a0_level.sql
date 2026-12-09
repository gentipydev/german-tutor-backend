-- A0, for a complete beginner: onboarding's "A0 · Ganz neu". Not a CEFR
-- level, but the tutor teaches it differently from A1 (see
-- app/learners/schemas.py and app/tutor/persona.py). Mirrored by `CEFR` in
-- app/learners/models.py.

alter type public.cefr_level add value if not exists 'A0' before 'A1';
