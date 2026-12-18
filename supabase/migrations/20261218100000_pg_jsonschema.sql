-- The piece catalog, part 1 of 4: pg_jsonschema (2026-12-18).
--
-- The extension that validates a piece's `data` against its type's JSON
-- Schema, inside the database: `extensions.jsonschema_validation_errors`
-- gives the errors, so a mistake made in the dashboard is named as it is
-- saved (part 3's trigger). Nothing uses it yet: the running backend
-- doesn't notice.
--
-- Push the four parts in order, BEFORE deploying the backend that knows
-- pieces; the backend of before keeps working after each of them.
--
-- Way back:
--   drop extension if exists pg_jsonschema;
--   delete from supabase_migrations.schema_migrations where version = '20261218100000';
-- (Take parts 2 to 4 back first.)

create extension if not exists pg_jsonschema with schema extensions;
