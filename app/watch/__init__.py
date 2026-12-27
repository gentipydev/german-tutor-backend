"""The watch: a call seen from the inside, while it runs.

Whoever builds the app can't tell by listening whether it makes the right choices:
which mistake it found, what it looked up, which silent note it gave the tutor and why.
So a watched call reports everything it does (`reports.py`), and what passes between the
phone, us and GPT-Live is heard on the way (`ear.py`). It all goes, as it happens, into
one list of small events:

    recording.py   one call: keeps the events, on disk too (`disk.py`)
    story.py       reads them as a conversation, and what the app did in it
    choices.py     was that right? Rules for what the tutor and the app decide
    working.py     does it work? The connection, the sound, the database, ...
    judge.py       a model's second opinion on each answer (WATCH_JUDGE)
    routes.py      the page at /watch, which shows it live

The events are all there is: a call that is over is shown, and judged again, from its
file, by the same code.

Off unless WATCH_KEY is set, and then only for the people in ADMIN_USER_IDS, or everybody
with WATCH_EVERYONE (a server on one's own machine). Nothing in here can disturb a call:
what fails is noted and left out."""
