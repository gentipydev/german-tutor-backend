# Decisions made while working alone

Each: what was decided, why, and how to undo it. Newest last. The ones to look
at first are marked **CHECK**.

## Set-up

**D1. Integration tests run against a throwaway database.**
A second local Supabase database with its own project id (`grammar-loop-test`)
on the same port, made from this repo's migrations. The local database that was
already on this machine is not started, reset or changed.
Undo: `supabase stop --project-id grammar-loop-test --no-backup`.

**D2. How the backend tells the new app from older ones.**
Older app versions must receive exactly what they receive today. The app already
says what it can draw with every request (`X-Pieces`). The new app adds one
entry, `grammar_path@1`. Everything new (the path, the new meaning of
"mastered", how far a rule is) goes only to an app that sends it; a backend that
doesn't know the entry passes over it.
Undo: remove the entry in the app (`Pieces.reads`): it is then served as an
older app.

**D3. New rules apply to A0, A1 and A2 only.**
Behaviour for B1 to C2 must not change, so the stricter "mastered", the longer
list the analyzer checks and the grammar turn in Heute are tied to the learner's
level. A learner at B1 or above keeps the rules of before.
Undo: `GRAMMAR_LEVELS` in `app/brain/mastery.py`.
