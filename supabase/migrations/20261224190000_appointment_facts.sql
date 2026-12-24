-- An appointment is a fact of its own kind. The first backend that made appointments
-- stored them as `plan`, like what a learner tells the tutor about; the one that
-- remembers talks (app/facts/extra.py) would ask about such a one a second time and
-- could put something newer in its place.
--
-- Changes the kind of those rows alone, never their words or dates. Apply it before
-- that backend; for the older one the kind is only a name.
--
-- Way back:
--   update public.learner_facts f set kind = 'plan'
--     from public.appointments a where a.fact_id = f.id and f.kind = 'appointment';
--   delete from supabase_migrations.schema_migrations where version = '20261224190000';
update public.learner_facts f
set kind = 'appointment'
from public.appointments a
where a.fact_id = f.id and f.kind = 'plan';
