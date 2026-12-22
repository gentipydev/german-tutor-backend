"""Records Nico's sign-in and onboarding lines in the live tutor's own
voice, and turns them into the clips the app plays.

Every clip is written as a WAV master to ../german-tutor-mobile/audio_masters/
(the app doesn't bundle them), then built into what the app plays by the
app's tools/audio/build_clips.py: an AAC .m4a and its loudness frames, at the
same path under ../german-tutor-mobile/assets/audio/ (it needs ffmpeg and
Flutter's dart; since 2026-12-16). Nothing here writes into assets/ itself.

Each line is spoken by a real GPT-Live session with the same model and voice
the app gets (LIVE_MODEL / LIVE_VOICE from .env), so the clips match what
learners hear later. Every clip, from the greetings to the placement check, is
gpt-live-1.1 with cedar (2026-12-10: one voice from the first greeting on).
Run from german-tutor-backend/:

    uv run python scripts/record_greetings.py NAME [NAME...] [--gap MS] [--mp3]
    uv run python scripts/record_greetings.py --splice-only [--gap MS]

NAMEs are the lines below (e.g. `invite`, `noch_wach`). Each take is kept in
scripts/takes/: NAME.wav (mono 16-bit, 24 kHz, trimmed to the line),
NAME.raw.wav (everything GPT-Live sent, since 2026-12-10) and
NAME.words.json: the transcript deltas with the start/end times GPT-Live
sent, moved to the trimmed take's clock, where the stream's 20 ms grid falls
in the take (`phase`, see deseam), and the model, voice and delivery asked
for. --mp3 also writes an MP3 of each take (add
`--with lameenc` to the uv command). The live model performs rather than
reads, so check the printed transcript and re-take a line you don't like.

The screen plays one clip per greeting: the greeting take, a pause (--gap,
the silence added between the two takes; default 280 ms) and the invitation
take. After a sign-in it plays the welcome (`willkommen`) on its own.
Recording any of these rebuilds them in
../german-tutor-mobile/audio_masters/greetings/.

What a clip is, whichever line (the clean pass, 2026-12-10; see prepared()
and tools/face_check/voice_clean_2026_12_10/README.md):
- as loud as every other clip: its speech RMS is LEVEL, greetings included
  (until then every clip followed the mean of the four greeting takes, and
  the greetings themselves differed by 5 dB);
- free of the stream's seams (deseam: single-sample steps on GPT-Live's
  20 ms grid, faint ticks) and of mouth clicks deep in its long pauses
  (declick_pauses);
- without a pause over MAX_PAUSE_MS (550 ms), the cut made where the pause
  is quietest and crossfaded; the takes keep their pauses;
- faded in over 10 ms and out over 40, ending 60 ms after its last sound.
Check a build with tools/face_check/voice_clean_2026_12_10/audit.py clips;
test/screens/clip_audio_test.dart holds the level, the ends and the pauses.

After the welcome, onboarding asks whether Nico may get to know the learner
(the bridge), asks three questions and answers what the learner picks (one
reply per level, three for the goals by level). His answer to the last thing he
asked is also the closing line: one after the styles, or one per level for a
learner who only gave that (`onboarding_*`). Each is its own clip in
../german-tutor-mobile/audio_masters/onboarding/. Recording one rebuilds
those.

--tutor emma records, or rebuilds the clips of, another tutor (TUTORS, since
2026-12-14): the same lines, deliveries, paces and build, with her name in the
words, her voice and her persona. Her takes are in scripts/takes/emma/ and her
clips in ../german-tutor-mobile/audio_masters/emma/, laid out as Nico's are.
Without it everything is Nico's, as it always was.

--alone rebuilds, for the tutor carousel, each greeting without the invitation
and the invitation on its own, in greetings/alone/: the same samples as in the
spliced clips, so every time in them is the spliced clip's (the invitation's
counted from `inviteAt`). --splice-only writes them too.

Listen to a take, or have a speech recogniser transcribe it: the transcript
the script prints is the model's own text, and it matches even when a word
came out wrong, or when a dash was read out ("in Klammern"). That's why the
pauses are written as ellipses here, whatever the screen shows.

The mic page (`mic_*`, after onboarding, or when the orb is tapped without the
microphone) asks for the mic, asks the learner to say hello and answers what
happens. Each is its own clip, built the same way, in
../german-tutor-mobile/audio_masters/mic/. Recording one rebuilds those only.

The placement check after onboarding (`placement_*`) offers a little game,
asks each card's question and reacts to the answers, then gives his estimate.
Each is its own clip, built the same way, in
../german-tutor-mobile/audio_masters/placement/. Recording one rebuilds those
only.

The tutor page's gift (`minutes_gift`, 2026-12-18) gives the week's minutes in
words, once. Its clip is built the same way, in
../german-tutor-mobile/audio_masters/minutes/.

The warm-up before a call (`warmup_*`, 2026-12-16) says one line as it opens
and one of two as the learner starts, in turn. Each is its own clip, built the
same way, in ../german-tutor-mobile/audio_masters/warmup/. Recording one
rebuilds those only.

API_SPEND_LOG=FILE (a CSV) logs what each recording session costs (GPT-Live's
billed seconds, at USD_PER_MIN), and API_BUDGET_USD=N stops before a session
once the log's total has reached N (2026-12-16). Without them nothing is
logged or stopped, as before.

--splice-only rebuilds every clip from the takes without recording, e.g. to
change the pause; --build-only rebuilds just the onboarding clips, or just the
mic page's or the placement check's if a `mic_*` or `placement_*` line is
named.

--candidate keeps each new take in scripts/takes/candidates/ (named with the
pace and the time) and touches neither the takes nor the clips: record a few,
score them (tools/face_check/voice_clean_2026_12_10/audit.py files --words:
the words a recogniser hears, halts inside a phrase, seams, loudness), pick
one, copy it over scripts/takes/NAME.wav, .raw.wav and .words.json, run
--build-only. --pace slow|calm|first_week says them at another pace than the
line's own (see DELIVERY).

Nico's mouth, his look down and the moments the sign-in buttons appear are
timed by hand to these takes, in german-tutor-mobile/lib/screens/greetings.dart:
- a greeting re-take needs that greeting's track re-timed;
- an invitation re-take needs `Invitation` re-timed;
- a welcome re-take needs `Welcome` re-timed;
- a new pause, or a greeting take of another length, moves that greeting's
  `inviteAt`, printed below.
test/screens/greetings_test.dart fails until they fit the clips again. The
onboarding lines are timed the same way in lib/screens/onboarding_lines.dart,
checked by test/screens/onboarding_lines_test.dart.
"""

import asyncio
import base64
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
import wave
from array import array
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import websockets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings

# The greetings must match Greeting in
# german-tutor-mobile/lib/screens/greetings.dart; each ends on "Ich bin Nico.".
GREETINGS = {
    "guten_morgen": "Guten Morgen! Ich bin Nico.",
    "hallo": "Hallo! Ich bin Nico.",
    "guten_abend": "Guten Abend! Ich bin Nico.",
    "noch_wach": "Na, noch wach? Ich bin Nico.",
}
# Said after every greeting, while the sign-in buttons come in.
INVITE = "Melde dich mit Google oder Facebook an, dann können wir sprechen."
# Said once a learner has signed in, as the screen shows it.
WELCOME = "Herzlich willkommen!"
# Onboarding, after the welcome: the bridge, three questions and his replies to
# the answers, the last of which also wraps up. The words must match its
# OnboardingLine in german-tutor-mobile/lib/screens/onboarding_lines.dart (an
# ellipsis here may be a dash or a full stop there); the clip is named after the
# part after "onboarding_".
ONBOARDING = {
    "onboarding_bridge": "Bevor wir loslegen: Darf ich dich kurz kennenlernen?",
    "onboarding_level": "Auf welchem Niveau bist du gerade in Deutsch?",
    "onboarding_goals": "Wofür möchtest du Deutsch vor allem nutzen?",
    "onboarding_style": "Wie lernst du am liebsten?",
    # His reply to the level picked.
    "onboarding_level_a0": "Perfekt… dann starten wir ganz entspannt von Grund auf.",
    "onboarding_level_a1": "Super… auf deinen Grundlagen bauen wir jetzt Schritt für "
    "Schritt auf.",
    "onboarding_level_a2": "Klasse… da können wir gleich mit echten Sätzen anfangen.",
    "onboarding_level_b1": "Stark… ab jetzt bringen wir noch mehr Fluss in deine "
    "Gespräche.",
    "onboarding_level_b2": "Sehr gut… dann feilen wir an Ausdruck, Tempo und feinen "
    "Nuancen.",
    "onboarding_level_c1": "Beeindruckend… da unterhalten wir uns auf Augenhöhe und "
    "gehen ins Detail.",
    # His reply to the goals, whatever was picked, in words for the learner's
    # level: A0–A2, B1–B2, C1+ (so nothing in them is about one goal). He
    # promises topics that fit (the backend picks them by goal) and, from B1,
    # leads into the last question.
    # "Dann wähle ich Themen für dich" until 2026-12-13: it came out rushed and
    # slurred in every one of 21 takes (the user heard it).
    "onboarding_goals_reply_a": "Super! Dann suche ich passende Themen für dich "
    "aus.",
    "onboarding_goals_reply_b": "Alles klar… dann suche ich Themen aus, die dir "
    "wirklich etwas bringen… und jetzt noch eine letzte Frage.",
    "onboarding_goals_reply_c": "Gut zu wissen… dann richte ich unsere Gespräche "
    "ganz danach aus… bleibt nur noch eine letzte Frage.",
    # The closing line after all three questions: his reply to the styles,
    # whatever was picked, and that he has what he needs.
    "onboarding_closing": "Wunderbar… jetzt habe ich ein gutes Bild von dir und "
    "passe mich deinem Lernstil an… dann können wir gerne loslegen!",
    # The same after just the level: his reply to it, one per level.
    "onboarding_closing_a0": "Perfekt… jetzt weiß ich, wo du stehst… dann können wir "
    "gerne loslegen… ganz entspannt und von Grund auf!",
    "onboarding_closing_a1": "Super… jetzt weiß ich, wo du stehst… dann können wir "
    "gerne loslegen und Schritt für Schritt auf deinen Grundlagen aufbauen!",
    "onboarding_closing_a2": "Klasse… jetzt weiß ich, wo du stehst… dann können wir "
    "gerne gleich mit echten Sätzen loslegen!",
    "onboarding_closing_b1": "Stark… jetzt weiß ich, wo du stehst… dann können wir "
    "gerne loslegen… mit noch mehr Fluss in deinen Gesprächen!",
    "onboarding_closing_b2": "Sehr gut… jetzt weiß ich, wo du stehst… dann können wir "
    "gerne loslegen und an Ausdruck, Tempo und Nuancen feilen!",
    "onboarding_closing_c1": "Beeindruckend… jetzt weiß ich, wo du stehst… dann können "
    "wir gerne loslegen… auf Augenhöhe und bis ins Detail!",
}
# The mic page, after onboarding or when the orb is tapped without the mic: he
# asks for it, asks the learner to say hello, and answers what happens. The
# words must match MicLines in german-tutor-mobile/lib/screens/mic_lines.dart;
# the clip is named after the part after "mic_", in audio_masters/mic/.
MIC = {
    "mic_ask": "Gleich sprechen wir zusammen… dafür brauche ich dein Mikrofon.",
    "mic_say": "Sag mal: Hallo, Nico!",
    "mic_heard": "Super… ich höre dich gut!",
    "mic_quiet": "Hmm… ich höre dich noch nicht. Versuche es noch einmal!",
    "mic_denied": "Kein Problem! Du kannst das Mikrofon später in den "
    "Einstellungen erlauben.",
    "mic_off": "Dein Mikrofon ist noch aus… du kannst es in den Einstellungen "
    "anschalten.",
}
# The placement check after onboarding (2026-12-10): his offer, the item
# prompts, his reactions to an answer, and his estimate. The words must match
# PlacementLines in german-tutor-mobile/lib/screens/placement_lines.dart (the
# screen writes "A2" where he says "A zwei": the aligner keeps letters only);
# the clip is named after the part after "placement_", in
# audio_masters/placement/. Recorded with LIVE_MODEL=gpt-live-1.1 and cedar
# (the user's decision).
PLACEMENT = {
    # Offering it, and what he says to a yes or a no.
    "placement_offer": "Eine Sache noch… Lust auf ein kleines Spiel? In zwei "
    "Minuten kann ich dein Deutsch noch besser einschätzen.",
    "placement_intro": "Prima! Ich frage, du tippst… ganz ohne Druck!",
    "placement_decline": "Kein Problem! Dann legen wir direkt los.",
    # His estimate, and how it compares with the level they gave him.
    "placement_result_a0": "Du fängst gerade erst an… genau dafür bin ich da. "
    "Wir lernen alles Schritt für Schritt!",
    "placement_result_a1": "Ich schätze… ungefähr A eins. Die Grundlagen sitzen "
    "schon!",
    "placement_result_a2": "Ich schätze… ungefähr A zwei. Einfache Gespräche "
    "klappen schon richtig gut!",
    "placement_result_b1": "Ich schätze… ungefähr B eins. Im Alltag kommst du "
    "schon gut zurecht!",
    # "eher B zwei" came out as "RB2" (2026-12-10): "sogar" is clearer.
    "placement_result_b2": "Wow… ich schätze sogar B zwei!",
    "placement_same": "Das passt genau zu deiner Einschätzung!",
    "placement_higher": "Du kannst mehr, als du denkst! Das behalte ich im "
    "Hinterkopf.",
    "placement_lower": "Ganz entspannt… das behalte ich im Hinterkopf.",
    # The picture cards' and the talk cards' own questions.
    "placement_p_kaffee": "Wo ist der Kaffee?",
    "placement_p_drei": "Zeig mir die Drei!",
    "placement_p_hund": "Wo ist der Hund?",
    "placement_p_banane": "Wo ist die Banane?",
    "placement_p_schluessel": "Wo ist der Schlüssel?",
    "placement_p_zug": "Wo ist der Zug?",
    "placement_t_hallo": "Hallo! Wie geht's dir?",
    "placement_t_woher": "Woher kommst du?",
    "placement_t_trinken": "Was möchtest du trinken?",
    "placement_t_wochenende": "Was hast du am Wochenende gemacht?",
    "placement_t_helfen": "Kannst du mir kurz helfen?",
    "placement_t_warum": "Warum lernst du eigentlich Deutsch?",
    "placement_t_lust": "Hättest du Lust, am Samstag wandern zu gehen?",
    "placement_t_ausgefallen": "Was hättest du gemacht, wenn dein Zug "
    "ausgefallen wäre?",
    # The gap and build cards share these.
    "placement_s_fehlt": "Was fehlt hier?",
    "placement_s_passt": "Welches Wort passt?",
    "placement_s_hier": "Und hier?",
    "placement_s_bau": "Bau den Satz!",
    "placement_s_jetzt": "Und jetzt… bau den Satz!",
    # His reactions: right, wrong, "Weiß nicht".
    "placement_r_genau": "Genau!",
    "placement_r_richtig": "Richtig!",
    # "Super!" until 2026-12-10: it came out English (the user heard it;
    # a recogniser took the take for English, 98 %), so "Klasse!".
    "placement_r_klasse": "Klasse!",
    "placement_r_stimmt": "Stimmt!",
    "placement_r_perfekt": "Perfekt!",
    "placement_r_sehr_gut": "Sehr gut!",
    "placement_w_nicht_ganz": "Nicht ganz.",
    "placement_w_knifflig": "Das war knifflig!",
    "placement_w_weiter": "Okay… weiter geht's!",
    "placement_u_macht_nichts": "Macht nichts!",
    "placement_u_alles_gut": "Alles gut!",
    # The moments of the game.
    "placement_m_kniffliger": "Jetzt wird's kniffliger!",
    "placement_m_letzte": "Und die letzte!",
    "placement_m_fertig": "Fertig! Mal sehen…",
}
# The warm-up before a call (2026-12-16): one line as it opens, every time,
# and one of two, in turn, as the learner starts ("Los geht's", "Direkt
# starten"); the call connects while it plays. The words must match the
# tutor's WarmUpScript (german-tutor-mobile/lib/screens/warm_up_lines.dart);
# the clip is named after the part after "warmup_", in audio_masters/warmup/.
WARMUP = {
    "warmup_opening": "Bevor wir anfangen: ein paar Dinge für heute.",
    "warmup_go_a": "Bereit? Dann los!",
    "warmup_go_b": "Gut, fangen wir an!",
}
# The tutor page's gift (2026-12-18, "deine 10 Minuten"): said once, the
# first time a learner reaches the orb with the week's minutes. The takes and
# the app's clips still say "jeden Tag" (from before 2026-12-22, when the
# minutes became a week's), so the app leaves the line out until both tutors
# are recorded with these words. The words must
# match the tutor's MinutesScript (german-tutor-mobile/lib/screens/
# minutes_lines.dart, Emma's in lib/tutors/emma/emma_minutes.dart); the clip
# is named after the part after "minutes_", in audio_masters/minutes/.
MINUTES = {
    "minutes_gift": "Ich schenke dir jede Woche zehn Minuten mit mir. "
    "Tipp einfach aufs Mikro!",
}
LINES = {
    **GREETINGS, "invite": INVITE, "willkommen": WELCOME, **ONBOARDING, **MIC,
    **PLACEMENT, **WARMUP, **MINUTES,
}

# How the replies are paced: nobody is in a hurry.
_PAUSE = (
    "At the ellipsis, pause for a moment, about half a second, as people do when "
    "they smile before going on"
)
_SLOW = (
    "Speak slowly, about 100 words a minute, unhurried and relaxed, as if you had "
    "all the time in the world, pronouncing every word clearly"
)
_CALM = "Take your time: a calm, relaxed pace, every word clear"
# Short placement lines (2026-12-10 round 2): the slow pace made them halt
# between words, and soft onsets swallowed first words ("Genau", "Woher").
_SMOOTH = (
    "Say it as one smooth phrase at a calm, easy pace, with no pause between "
    "the words"
)
_CLEAR_START = (
    "Start the first word clearly and fully voiced, with no soft or breathy "
    "onset"
)
_FIRST_WEEK = (
    "Speak slowly, about 85 words a minute, with every word clear, as to someone in "
    "their first week of German, but each word said as naturally as ever, never "
    "drawn out"
)


# Each level: how he takes it, what they told him, and his pace with them.
_LEVELS = (
    ("a0", "gentle, reassuring", "they are a complete beginner", _SLOW),
    ("a1", "warm, encouraging", "they know the basics", _SLOW),
    ("a2", "happy, encouraging", "they can make simple sentences", _SLOW),
    ("b1", "happy, appreciative", "they can hold everyday conversations", _CALM),
    ("b2", "delighted, appreciative", "they speak fluently", _CALM),
    ("c1", "truly impressed", "they are advanced, as between equals", _CALM),
)


def _reply(how: str, pace: str) -> str:
    return f"{how}, with a smile in your voice. {pace}. {_PAUSE}"


# How each line is said, after "warmly and naturally,".
GREETING_DELIVERY = "as if greeting someone you have just noticed"
DELIVERY = {
    "invite": "as a friendly, easy invitation to someone you have just "
    "introduced yourself to, at the same calm pace",
    "willkommen": "as a heartfelt welcome to someone who has just signed in, "
    "glad they are here",
    **{
        name: "as a warm, curious question to someone you have just welcomed, "
        "slowly and clearly enough for a beginner to follow"
        for name in ("onboarding_level", "onboarding_goals", "onboarding_style")
    },
    "onboarding_bridge": "as a warm, unhurried ask to someone you have just "
    "welcomed, a little pause after the colon, slowly and clearly enough for a "
    "beginner to follow",
    **{
        f"onboarding_level_{level}": _reply(
            f"as a {how} reply to someone who has just told you {what}", pace
        )
        for level, how, what, pace in _LEVELS
    },
    **{
        f"onboarding_goals_reply_{band}": _reply(
            f"as a {how} reply to {who} who has just told you what they are learning "
            "for", pace
        )
        for band, how, who, pace in (
            ("a", "warm, happy, encouraging", "a beginner", _FIRST_WEEK),
            ("b", "warm, appreciative", "someone who speaks some German", _CALM),
            ("c", "warm, thoughtful", "an advanced learner, as between equals,", _CALM),
        )
    },
    "onboarding_closing": _reply(
        "as a warm, glad reply to someone who has just told you how they like to "
        "learn, ending on an inviting note, looking forward to talking with them",
        _SLOW,
    ),
    **{
        f"onboarding_closing_{level}": _reply(
            f"as a {how} reply to someone who has just told you {what}, ending on an "
            "inviting note, looking forward to talking with them",
            pace,
        )
        for level, how, what, pace in _LEVELS
    },
    # The mic page: any level may hear these, so slowly, for a beginner.
    "mic_ask": _reply(
        "as a warm, easy ask to someone you have just got to know, just before "
        "your first conversation together, so they know why you need their "
        "microphone", _SLOW,
    ),
    "mic_say": "as a playful, inviting prompt, with a smile in your voice, a "
    "little pause after the colon, then 'Hallo, Nico!' said clearly as the words "
    f"for the learner to say to you, not as your own greeting. {_SLOW}",
    "mic_heard": _reply(
        "as a delighted, warm reply to someone who has just said hello to you, "
        "glad you can hear them well", _SLOW,
    ),
    "mic_quiet": _reply(
        "as a gentle, kind reply to someone you could not hear yet, as if "
        "listening closely, then warmly encouraging them to try once more", _SLOW,
    ),
    "mic_denied": "as a calm, kind, reassuring reply to someone who has just "
    "chosen not to let you use their microphone, with no hint of disappointment, "
    f"with a smile in your voice. {_SLOW}",
    "mic_off": _reply(
        "as a calm, kind, gentle reminder to someone whose microphone is still "
        "switched off, with no hint of reproach", _SLOW,
    ),
    # The placement check: A0 to B1 learners hear it, so slowly, for a
    # beginner, except the B1 and B2 questions.
    "placement_offer": _reply(
        "as a warm, playful offer of a little game to someone you have just got "
        "to know, light and inviting, never pushy, no pauses inside a sentence",
        _SLOW,
    ),
    "placement_intro": _reply(
        "as a bright, easy explanation of a simple game to someone who has just "
        f"said yes to it, relaxed and encouraging. {_CLEAR_START}", _SLOW,
    ),
    "placement_decline": "as a calm, kind, easy-going reply to someone who would "
    "rather not play a little game now, with no hint of disappointment, with a "
    f"smile in your voice, every word clear. {_SLOW}",
    **{
        f"placement_result_{level}": _reply(
            f"as a {how} verdict at the end of a little game, kind and honest, "
            f"glad for them, every word clear. {_CLEAR_START}", _SLOW,
        )
        for level, how in (
            ("a0", "warm, reassuring"),
            ("a1", "warm, encouraging"),
            ("a2", "happy, encouraging"),
            ("b1", "happy, appreciative"),
            ("b2", "delighted, genuinely impressed"),
        )
    },
    "placement_same": _reply(
        "as a warm, pleased remark that they judged their own level just right",
        _SLOW,
    ),
    "placement_higher": _reply(
        "as a warm, delighted remark that they know more than they think, then "
        "a calm promise to keep it in mind", _SLOW,
    ),
    "placement_lower": _reply(
        "as a calm, kind, reassuring remark, with no hint of disappointment, "
        "then a calm promise to keep it in mind, no pause inside the second "
        "sentence", _SLOW,
    ),
    **{
        name: "as a playful, clear question in a little picture game for a "
        f"beginner, the last word a little stressed. {_SMOOTH}. {_CLEAR_START}"
        for name in (
            "placement_p_kaffee", "placement_p_drei", "placement_p_hund",
            "placement_p_banane", "placement_p_schluessel", "placement_p_zug",
        )
    },
    **{
        name: "as a friendly, natural question in a conversation, as if you "
        f"really want to know the answer. {pace}. {_SMOOTH}. {_CLEAR_START}"
        for name, pace in (
            ("placement_t_hallo", _SLOW),
            ("placement_t_woher", _SLOW),
            ("placement_t_trinken", _SLOW),
            ("placement_t_wochenende", _SLOW),
            ("placement_t_helfen", _SLOW),
            ("placement_t_warum", _CALM),
            ("placement_t_lust", _CALM),
            ("placement_t_ausgefallen", _CALM),
        )
    },
    **{
        name: "as a light, playful prompt in a little game, about a sentence "
        f"on the screen. {_SMOOTH}. {_CLEAR_START}"
        for name in (
            "placement_s_fehlt", "placement_s_passt", "placement_s_hier",
            "placement_s_bau",
        )
    },
    "placement_s_jetzt": "as a light, playful prompt in a little game, about "
    "a sentence on the screen, a short pause at the ellipsis, both parts "
    f"equally loud and clear. {_CLEAR_START}",
    **{
        name: "as a quick, bright, genuinely pleased reaction to a right answer "
        f"in a little game, natural and warm, never shouted, not rushed. {_CLEAR_START}"
        for name in (
            "placement_r_genau", "placement_r_richtig", "placement_r_klasse",
            "placement_r_stimmt", "placement_r_perfekt", "placement_r_sehr_gut",
        )
    },
    **{
        name: "as a gentle, kind, light reaction to a wrong answer in a little "
        "game, with no hint of disappointment, already moving on, not rushed, "
        f"a short pause at an ellipsis only. {_CLEAR_START}"
        for name in (
            "placement_w_nicht_ganz", "placement_w_knifflig", "placement_w_weiter",
        )
    },
    **{
        name: "as a warm, easy reaction to someone who has just said they don't "
        f"know, reassuring, with no hint of disappointment, not rushed. {_CLEAR_START}"
        for name in ("placement_u_macht_nichts", "placement_u_alles_gut")
    },
    # Third pass (2026-12-10): what the first two takes got wrong.
    "placement_intro": _reply(
        "as a bright, easy explanation of a simple game to someone who has just "
        "said yes to it, relaxed and encouraging, the P of 'Prima' clearly "
        f"heard. {_CLEAR_START}", _SLOW,
    ),
    "placement_result_a0": _reply(
        "as a warm, reassuring verdict at the end of a little game, kind and "
        "honest, the last words 'Schritt für Schritt' as loud and clear as the "
        f"rest, with no pause inside them. {_CLEAR_START}", _SLOW,
    ),
    "placement_result_b1": _reply(
        "as a happy, appreciative verdict at the end of a little game, no pause "
        "after 'Ich', the word 'Alltag' clearly pronounced with a clear double L "
        f"and a final K sound. {_CLEAR_START}", _SLOW,
    ),
    "placement_result_b2": _reply(
        "as a delighted, genuinely impressed verdict at the end of a little "
        f"game, 'B zwei' said clearly. {_CLEAR_START}", _SLOW,
    ),
    "placement_t_woher": "as a friendly, natural question in a conversation, as "
    f"if you really want to know the answer, the last word 'du' clearly said. "
    f"{_SMOOTH}. {_CLEAR_START}",
    "placement_t_trinken": "as a friendly, natural question in a conversation, "
    f"as if you really want to know the answer. {_SMOOTH}. {_CLEAR_START}",
    "placement_s_passt": "as a light, playful prompt in a little game, about a "
    f"sentence on the screen, a clear W at the start. {_SMOOTH}. {_CLEAR_START}",
    "placement_r_genau": "as a quick, bright, genuinely pleased reaction to a "
    "right answer in a little game, natural and warm, never shouted, not "
    f"rushed, a clear G at the start. {_CLEAR_START}",
    "placement_m_kniffliger": "as a playful, teasing announcement that the next "
    "card in a little game is a bit harder, with a smile in your voice, not rushed",
    "placement_m_letzte": "as a light, cheerful announcement of the last card in "
    "a little game, with a smile in your voice, not rushed",
    "placement_m_fertig": "as a cheerful 'Fertig!' at the end of a little game, "
    "then, after a short pause, a curious, thoughtful 'Mal sehen…' as you are "
    "about to give your verdict, 'Mal' said clearly, the last word trailing off "
    f"with anticipation. {_CLEAR_START}",
    # gpt-live-1.1 for every line (2026-12-10, the user's choice, so his voice
    # is the same from the greeting on): what its first takes got wrong.
    "noch_wach": f"{GREETING_DELIVERY}. {_CLEAR_START}",
    **{
        name: f"{GREETING_DELIVERY}, then a short pause, a breath, before "
        f"'Ich bin Nico.' {_CLEAR_START}"
        for name in ("guten_morgen", "guten_abend")
    },
    "onboarding_bridge": "as a warm, unhurried ask to someone you have just "
    "welcomed, a little pause after the colon, then 'Darf ich dich kurz "
    "kennenlernen?' as one smooth phrase with no pause inside it, as loud and "
    "clear to its last word as the rest",
    "onboarding_style": "as a warm, curious question to someone you have just "
    f"welcomed, clearly enough for a beginner to follow. {_SMOOTH}",
    "onboarding_level_a1": _reply(
        "as a warm, encouraging reply to someone who has just told you they know "
        "the basics, 'Schritt für Schritt' said as one phrase with no pause "
        "inside it", _SLOW,
    ),
    "onboarding_goals_reply_a": _reply(
        "as a warm, happy, encouraging reply to a beginner who has just told you "
        "what they are learning for, no pause inside the sentence after the "
        f"ellipsis. {_CLEAR_START}", _FIRST_WEEK,
    ),
    "onboarding_goals_reply_b": _reply(
        "as a warm, appreciative reply to someone who speaks some German who has "
        "just told you what they are learning for, 'und jetzt noch eine letzte "
        "Frage' said as one phrase with no pause inside it", _CALM,
    ),
    "onboarding_closing": _reply(
        "as a warm, glad reply to someone who has just told you how they like to "
        "learn, ending on an inviting note, looking forward to talking with them, "
        f"no pauses inside a phrase. {_CLEAR_START}", _SLOW,
    ),
    **{
        f"onboarding_closing_{level}": _reply(
            f"as a {how} reply to someone who has just told you {what}, ending on an "
            "inviting note, looking forward to talking with them, pausing only at "
            "the ellipses, never inside a phrase, and saying the whole line to its "
            "last word",
            pace,
        )
        for level, how, what, pace in _LEVELS
        if level != "a2"
    },
    # Calm made every B2 closing longer than the onboarding allows (7.75 s).
    "onboarding_closing_b2": _reply(
        "as a delighted, appreciative reply to someone who has just told you they "
        "speak fluently, ending on an inviting note, looking forward to talking "
        "with them, pausing only at the ellipses, never inside a phrase, and "
        "saying the whole line to its last word, the last word 'feilen' with a "
        "clear L",
        "A natural, easy pace, as to someone fluent, every word clear, never slow",
    ),
    "mic_ask": _reply(
        "as a warm, easy ask to someone you have just got to know, just before "
        "your first conversation together, so they know why you need their "
        "microphone, saying the whole line to its last word", _SLOW,
    ),
    "mic_say": "as a playful, inviting prompt, with a smile in your voice, a "
    "little pause after the colon, then 'Hallo, Nico!' said clearly as the words "
    f"for the learner to say to you, not as your own greeting. {_SLOW}. "
    f"{_CLEAR_START}",
    "mic_denied": "as a calm, kind, reassuring reply to someone who has just "
    "chosen not to let you use their microphone, with no hint of disappointment, "
    "with a smile in your voice, a short pause after 'Kein Problem!', then the "
    f"rest as one smooth sentence with no pause inside it. {_SLOW}",
    # The clean pass (2026-12-10, tools/face_check/voice_clean_2026_12_10):
    # the takes that halted 150 ms or more inside a phrase, or left a word
    # unclear. Each note names the place it halted.
    "onboarding_goals": "as a warm, curious question to someone you have just "
    "welcomed, clearly enough for a beginner to follow, 'vor allem nutzen' said "
    f"together with no pause before 'nutzen'. {_SMOOTH}",
    "onboarding_level_c1": _reply(
        "as a truly impressed reply to someone who has just told you they are "
        "advanced, as between equals, 'Beeindruckend' as loud and full as the "
        "rest, then the sentence after the ellipsis as one flowing phrase with "
        "no pause inside it, every word clear", _CALM,
    ),
    "onboarding_closing_a0": _reply(
        "as a gentle, reassuring reply to someone who has just told you they are "
        "a complete beginner, ending on an inviting note, looking forward to "
        "talking with them, pausing only at the ellipses, never inside a phrase "
        "or a word, 'Perfekt' said in one go, every part equally loud, and "
        f"saying the whole line to its last word. {_CLEAR_START}", _SLOW,
    ),
    # Slowly, it halted around "Schritt für Schritt" in every take: calm.
    "onboarding_closing_a1": _reply(
        "as a warm, encouraging reply to someone who has just told you they know "
        "the basics, ending on an inviting note, looking forward to talking with "
        "them, pausing only at the ellipses, the words 'loslegen und Schritt "
        "für Schritt auf deinen Grundlagen aufbauen' flowing on without a "
        "single pause between them, 'deinen Grundlagen' clearly pronounced, "
        "every part equally loud, and saying the whole line to its last word",
        _CALM,
    ),
    "onboarding_closing_c1": _reply(
        "as a truly impressed reply to someone who has just told you they are "
        "advanced, as between equals, ending on an inviting note, looking "
        "forward to talking with them, pausing only at the ellipses, never "
        "inside a phrase, every phrase equally loud and clear, and saying the "
        f"whole line to its last word. {_CLEAR_START}", _CALM,
    ),
    "placement_offer": _reply(
        "as a warm, playful offer of a little game to someone you have just got "
        "to know, light and inviting, never pushy, every sentence equally loud "
        "and clear, the last sentence from 'In zwei Minuten' to 'einschätzen' "
        "as one flowing sentence with no pause inside it", _SLOW,
    ),
    "placement_result_a0": _reply(
        "as a warm, reassuring verdict at the end of a little game, kind and "
        "honest, 'Wir lernen alles Schritt für Schritt' as one flowing sentence "
        "with no pause inside it, as loud and clear as the rest. "
        f"{_CLEAR_START}", _SLOW,
    ),
    "placement_result_b1": _reply(
        "as a happy, appreciative verdict at the end of a little game, no pause "
        "after 'Ich', every syllable of 'ungefähr' clearly pronounced, the word "
        "'Alltag' with a clear double L and a final K sound. "
        f"{_CLEAR_START}", _SLOW,
    ),
    "placement_result_b2": _reply(
        "as a delighted, genuinely impressed verdict at the end of a little "
        "game, 'ich schätze sogar B zwei' as one flowing phrase with no pause "
        f"before 'B zwei', 'B zwei' said clearly. {_CLEAR_START}", _SLOW,
    ),
    "placement_higher": _reply(
        "as a warm, delighted remark that they know more than they think, then "
        "a calm promise to keep it in mind, 'Das behalte ich im Hinterkopf' as "
        "one flowing sentence with no pause inside it", _SLOW,
    ),
    "placement_t_helfen": "as a friendly, natural question in a conversation, "
    f"as if you really want to know the answer. {_CALM}. {_SMOOTH}. "
    f"{_CLEAR_START}",
    "placement_m_kniffliger": "as a playful, teasing announcement that the next "
    "card in a little game is a bit harder, with a smile in your voice, not "
    f"rushed. {_SMOOTH}. {_CLEAR_START}",
    "placement_u_macht_nichts": "as a warm, easy reaction to someone who has "
    "just said they don't know, reassuring, with no hint of disappointment, "
    f"not rushed, at your normal speaking volume. {_CLEAR_START}",
    # The goals reply's new sentence (2026-12-13): all three takes came out
    # clean with this (tools/face_check/voice_match_2026_12_13/README.md).
    "onboarding_goals_reply_a": "as a warm, encouraging reply to a beginner who "
    "has just told you what they are learning for, with a smile in your voice. "
    "Speak slowly, unhurried and relaxed, every word clear and given its full "
    "length, all equally loud. After 'Super!' a short breath, then the sentence "
    "in one calm, natural flow, its melody falling gently to the end",
    # `onboarding_style` (2026-12-13): alone, it kept coming out in a tone
    # unlike his other lines, whatever the delivery said. Its take was cut from
    # a longer passage: record_together.py in the same folder.
    # The warm-up (2026-12-16): any level hears them, an A0 learner too.
    "warmup_opening": "as a warm, calm lead-in to someone just before your "
    "conversation together starts, with a smile in your voice, a short pause "
    "after the colon, then 'ein paar Dinge für heute' as one smooth phrase with "
    f"no pause inside it. {_SLOW}. {_CLEAR_START}",
    "warmup_go_a": "as a bright, warm, easy 'let's go' to someone who is ready "
    "to start talking with you, with a smile in your voice, a short, natural "
    f"pause after 'Bereit?', then 'Dann los!' brightly, not rushed. {_CALM}. "
    f"{_CLEAR_START}",
    "warmup_go_b": "as a bright, warm, easy 'let's go' to someone who is ready "
    "to start talking with you, with a smile in your voice, as one smooth phrase "
    f"with no pause inside it, not rushed. {_CALM}. {_CLEAR_START}",
    # Second pass (2026-12-16): what the first takes got wrong. "Bereit?" rose
    # far above his usual pitch or came out much quieter than "Dann los!", and
    # both start lines were rushed (over 6 syllables a second).
    "warmup_go_a": "as a warm, easy 'let's go' to someone who is ready to start "
    "talking with you, with a smile in your voice, in your usual calm speaking "
    "pitch, never high: 'Bereit?' as a gentle question, a short, natural pause, "
    "then 'Dann los!', both parts equally loud and unhurried, each word given "
    f"its full length. {_CALM}. {_CLEAR_START}",
    "warmup_go_b": "as a warm, easy 'let's go' to someone who is ready to start "
    "talking with you, with a smile in your voice, in your usual calm speaking "
    "pitch, as one smooth phrase with no pause inside it, unhurried, each word "
    f"given its full length. {_CALM}. {_CLEAR_START}",
    # The gift (2026-12-18): any level hears it, an A0 learner too.
    "minutes_gift": "as a warm, glad little gift to someone you have just got to "
    "know, happy to give it, with a smile in your voice, in your usual calm "
    "speaking pitch: the first sentence as one smooth phrase with 'zehn Minuten' "
    "said clearly and warmly, a short, natural pause, then 'Tipp einfach aufs "
    "Mikro!' as a light, inviting nudge, never rushed, each word given its full "
    f"length. {_SLOW}. {_CLEAR_START}",
}

RATE = 24000
CHUNK_MS = 100
QUIET_MS = 2000  # this much silence after he has spoken = done
LOUD = 300  # a sample louder than this is speech, not silence
MAX_S = 25
GAP_MS = 280  # silence added between the greeting and the invitation
HEAD_FADE_MS = 10  # into a clip: short, his first sound is 60 ms in
TAIL_FADE_MS = 40  # out of a clip: his last sound dies away, never stops
JOIN_MS = 20  # the crossfade where the middle of a long pause was cut out
TAIL_PAD_MS = 150  # a new take keeps this much after its last sound
# A clip ends this long after its last sound, as every clip has since the
# first: his mouth holds its last shape until the clip ends, so a longer tail
# would leave it open that much longer.
TAIL_KEEP_MS = 60
# The longest pause any clip keeps (the user's decision, 2026-12-10; a pause
# near 700 ms sounded as if his voice had cut out, 2026-12-04). The takes
# keep theirs.
MAX_PAUSE_MS = 550
# How loud every clip is: the speech RMS (see speech_rms) each take is brought
# to, greetings included. It was the mean of the four greeting takes until
# 2026-12-10; frozen, so a greeting re-take no longer moves every other clip.
LEVEL = 2540.1  # -22.2 dBFS
# GPT-Live's audio comes in 20 ms frames, and now and then one doesn't meet
# the next: a single-sample step in an otherwise smooth waveform, a faint tick
# (up to 880 of 32767 in the 2026-12-10 takes, about 80 in the 76 takes).
# deseam() smooths each away. The numbers were set on those takes: with
# them 76 steps are found on the grid's three sample places and one in three
# anywhere else, per place (tools/face_check/voice_clean_2026_12_10/README.md).
GRID = RATE // 50
SEAM_STEP = 60  # a step this far off the slopes on either side...
SEAM_SHAPE = 0.3  # ...whose two sides are alike and smooth to this share of it...
SEAM_OVER_MEDIAN = 6  # ...this many times the unevenness of the 2 ms around...
SEAM_TURNS = 8  # ...in a waveform whose slope turns no oftener in 1 ms: not hiss
SEAM_RAMP = RATE * 2 // 1000  # each side of a seam gives way over 2 ms
PACES = {"slow": _SLOW, "calm": _CALM, "first_week": _FIRST_WEEK}
CANDIDATES = Path(__file__).resolve().parent / "takes" / "candidates"

ROOT = Path(__file__).resolve().parents[2]
TAKES = Path(__file__).resolve().parent / "takes"
# Where the clips' WAV masters go; the app's build_clips.py makes the clips it
# plays (assets/audio/, AAC) from them.
APP = ROOT / "german-tutor-mobile"
MASTERS = APP / "audio_masters"
BUILD_CLIPS = APP / "tools/audio/build_clips.py"
CLIPS = MASTERS / "greetings"
ONBOARDING_CLIPS = MASTERS / "onboarding"
MIC_CLIPS = MASTERS / "mic"
PLACEMENT_CLIPS = MASTERS / "placement"
WARMUP_CLIPS = MASTERS / "warmup"
MINUTES_CLIPS = MASTERS / "minutes"
# The masters this run wrote, for build_clips().
WRITTEN: list[Path] = []

# What a recording session costs (2026-12-16, API_SPEND_LOG / API_BUDGET_USD):
# GPT-Live bills by the minute, and says how many seconds it has billed
# (`session.usage.updated`); a session that doesn't say is counted by its own
# length, OpenAI's clock running about 5 % fast (measured 2026-11-30).
USD_PER_MIN = 0.05
CLOCK = 1.055
SPEND_FIELDS = (
    "when_utc", "what", "tutor", "session_s", "billed_s", "cost_usd", "total_usd",
)


def spent() -> float:
    """What the spend log (API_SPEND_LOG) has so far, in USD; 0 without one."""
    log = os.environ.get("API_SPEND_LOG")
    if not log or not Path(log).exists():
        return 0.0
    with open(log, newline="") as f:
        return sum(float(row["cost_usd"]) for row in csv.DictReader(f))


def budget() -> float | None:
    """The most all recording may cost (API_BUDGET_USD); None: no limit."""
    limit = os.environ.get("API_BUDGET_USD")
    return float(limit) if limit else None


def over_budget() -> bool:
    """Whether the spend log has reached the budget: no session starts then."""
    limit = budget()
    return limit is not None and spent() >= limit


def log_spend(what: str, session_s: float, billed_s: float | None) -> float:
    """Logs one session (its length, what GPT-Live billed) and returns its
    cost in USD; written to API_SPEND_LOG if set."""
    billed = billed_s if billed_s else session_s * CLOCK
    cost = billed / 60 * USD_PER_MIN
    log = os.environ.get("API_SPEND_LOG")
    if log:
        total = spent() + cost
        new = not Path(log).exists()
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SPEND_FIELDS)
            if new:
                w.writeheader()
            w.writerow({
                "when_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "what": what,
                "tutor": TUTOR.id,
                "session_s": f"{session_s:.1f}",
                "billed_s": "" if billed_s is None else f"{billed_s:.1f}",
                "cost_usd": f"{cost:.5f}",
                "total_usd": f"{total:.5f}",
            })
    return cost


INSTRUCTIONS = """\
You are Nico, a warm, patient German tutor with a calm voice. You are
recording short lines for your app. When given a line, say exactly that
line in German, word for word, warmly and naturally, {delivery}. Say
nothing before or after it. Then stay silent."""


@dataclass(frozen=True)
class Tutor:
    """Who says the lines. The persona anchor (the first sentence of
    INSTRUCTIONS) is the same in every take, so the voice stays one person's."""

    id: str
    name: str
    voice: str | None  # None: LIVE_VOICE, as the live tutor's
    anchor: str


TUTORS = {
    "nico": Tutor("nico", "Nico", None,
                  "You are Nico, a warm, patient German tutor with a calm voice."),
    "emma": Tutor("emma", "Emma", "marin",
                  "You are Emma, a warm, patient German tutor with a calm, bright "
                  "voice."),
}
TUTOR = TUTORS["nico"]


def use_tutor(tutor: str) -> None:
    """From here on the script records and builds [tutor]'s lines: the name in
    the words and the deliveries, the voice, the anchor, and the folders. Nico
    changes nothing."""
    global TUTOR, TAKES, CANDIDATES, CLIPS, ONBOARDING_CLIPS, MIC_CLIPS
    global PLACEMENT_CLIPS, WARMUP_CLIPS, MINUTES_CLIPS, INSTRUCTIONS
    if tutor == TUTOR.id:
        return
    before, TUTOR = TUTOR, TUTORS[tutor]
    for words in (GREETINGS, ONBOARDING, MIC, PLACEMENT, WARMUP, MINUTES, LINES,
                  DELIVERY):
        for name, text in words.items():
            words[name] = text.replace(before.name, TUTOR.name)
    assert before.anchor in INSTRUCTIONS
    INSTRUCTIONS = INSTRUCTIONS.replace(before.anchor, TUTOR.anchor)
    TAKES = TAKES / TUTOR.id
    CANDIDATES = TAKES / "candidates"
    audio = MASTERS / TUTOR.id
    CLIPS, ONBOARDING_CLIPS = audio / "greetings", audio / "onboarding"
    MIC_CLIPS, PLACEMENT_CLIPS = audio / "mic", audio / "placement"
    WARMUP_CLIPS = audio / "warmup"
    MINUTES_CLIPS = audio / "minutes"


def session_start(model: str, voice: str, name: str) -> dict:
    delivery = DELIVERY.get(name, GREETING_DELIVERY)
    return {
        "type": "session.start",
        "session": {
            "model": model,
            "instructions": INSTRUCTIONS.format(delivery=delivery),
            "audio": {
                "format": {"type": "audio/pcm", "rate": RATE},
                "output": {"voice": voice},
            },
            "input": [{
                "type": "message",
                "role": "developer",
                "content": [{
                    "type": "input_text",
                    "text": f"Say exactly: «{LINES[name]}»",
                }],
            }],
        },
    }


async def record(
    url: str, key: str, start: dict
) -> tuple[bytes, list[dict], list[int], dict]:
    """The spoken audio, each transcript delta with GPT-Live's times and how
    much audio had arrived when it came (both in ms), the size of each audio
    chunk as it came (in samples), and the model and voice GPT-Live says it
    used. The audio comes nonstop, silence
    included, so he's done once it has been quiet for a while.

    How long the session took and what GPT-Live billed for it (or None) are
    left in USAGE, for the spend log."""
    audio, deltas, chunks, served = bytearray(), [], [], {}
    USAGE.update(session_s=0.0, billed_s=None)
    opened = time.monotonic()
    async with websockets.connect(
        url, additional_headers={"Authorization": f"Bearer {key}"}, max_size=None
    ) as ws:
        await ws.send(json.dumps(start))
        silence = base64.b64encode(bytes(RATE * 2 * CHUNK_MS // 1000)).decode()

        async def feed_silence() -> None:  # a live session expects a mic stream
            while True:
                await ws.send(json.dumps(
                    {"type": "session.input_audio.append", "audio": silence}))
                await asyncio.sleep(CHUNK_MS / 1000)

        feeder = asyncio.create_task(feed_silence())
        began, loud_ms = time.monotonic(), None
        try:
            while time.monotonic() - began < MAX_S:
                try:
                    e = json.loads(await asyncio.wait_for(ws.recv(), 0.2))
                except TimeoutError:
                    continue
                kind = e.get("type", "")
                if kind == "session.output_audio.delta" and e.get("delta"):
                    chunk = base64.b64decode(e["delta"])
                    audio += chunk
                    chunks.append(len(chunk) // 2)
                    now_ms = len(audio) / 2 / RATE * 1000
                    if max((abs(v) for v in array("h", chunk)), default=0) > LOUD:
                        loud_ms = now_ms
                    elif loud_ms is not None and now_ms - loud_ms > QUIET_MS:
                        break
                elif kind == "session.output_transcript.delta":
                    deltas.append({
                        "text": e.get("delta", ""),
                        "start_ms": e.get("start_ms"),
                        "end_ms": e.get("end_ms"),
                        "audio_ms": round(len(audio) / 2 / RATE * 1000),
                    })
                elif kind == "session.usage.updated":
                    seconds = (e.get("usage") or {}).get("seconds")
                    if isinstance(seconds, (int, float)):
                        USAGE["billed_s"] = float(seconds)
                elif kind == "session.started":
                    said = e.get("session") or e
                    out = (said.get("audio") or {}).get("output") or {}
                    served = {"model": said.get("model"), "voice": out.get("voice")}
                elif "error" in kind or kind == "session.closed":
                    print(f"    {kind}: {json.dumps(e)[:300]}")
                    break
        finally:
            feeder.cancel()
            await ws.send(json.dumps({"type": "session.close"}))
            USAGE["session_s"] = time.monotonic() - opened
    return bytes(audio), deltas, chunks, served


# The last session's length and billed seconds (record()).
USAGE: dict = {"session_s": 0.0, "billed_s": None}


def trim(
    pcm: bytes, floor: int = LOUD, pad_ms: int = 60, tail_ms: int = TAIL_PAD_MS
) -> tuple[bytes, int]:
    """Cuts the quiet before and after the line, keeping a short pad before
    (his first sound comes 60 ms in) and a longer one after (his last sound
    dies away below [floor] for a while); also returns how many samples were
    cut from the start."""
    s = array("h", pcm)
    loud = [i for i, v in enumerate(s) if abs(v) > floor]
    if not loud:
        return pcm, 0
    first = max(0, loud[0] - RATE * pad_ms // 1000)
    return s[first: loud[-1] + RATE * tail_ms // 1000].tobytes(), first


def read_wav(path: Path) -> array:
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise SystemExit(f"{path}: need mono 16-bit {RATE} Hz")
        return array("h", w.readframes(w.getnframes()))


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def write_master(path: Path, pcm: bytes) -> None:
    """Writes a clip's WAV master (under MASTERS, never the app's assets/), to
    be built into the clip the app plays by build_clips()."""
    if MASTERS not in path.parents:
        raise ValueError(f"{path}: a clip's master goes under {MASTERS}")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_wav(path, pcm)
    WRITTEN.append(path)


def build_clips() -> None:
    """Builds the clips the app plays (AAC + loudness frames, in the app's
    assets/audio/) from the masters this run wrote, with the app's
    tools/audio/build_clips.py."""
    if not WRITTEN:
        return
    masters = sorted({str(p) for p in WRITTEN})
    print(f"Building {len(masters)} clips (AAC + frames) from their masters...")
    subprocess.run([sys.executable, str(BUILD_CLIPS), *masters], cwd=APP, check=True)
    WRITTEN.clear()


def to_mp3(pcm: bytes) -> bytes:
    import lameenc  # only for --mp3

    enc = lameenc.Encoder()
    enc.set_bit_rate(96)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(2)
    return enc.encode(pcm) + enc.flush()


FRAME = RATE // 100  # 10 ms, as the app analyses the voice


def loudness(s: array) -> tuple[list[float], float]:
    """The RMS of each 10 ms frame, and what counts as sound: louder than 8 %
    of the loud end (95th percentile), as the app's tests use."""
    rms = [
        math.sqrt(sum(v * v for v in s[i:i + FRAME]) / FRAME)
        for i in range(0, len(s) - FRAME + 1, FRAME)
    ]
    return rms, sorted(rms)[int((len(rms) - 1) * 0.95)] * 0.08


def speech_rms(s: array) -> float:
    """RMS of the frames that count as sound."""
    rms, floor = loudness(s)
    loud = [r for r in rms if r > floor]
    return math.sqrt(sum(r * r for r in loud) / len(loud))


# What the last shorten_pauses() kept: (where in its result, where in what it
# was given, how many samples), in order. With it a time in a clip can be
# traced to its take and into another build of it (the re-timing tools).
KEPT: list[tuple[int, int, int]] = []


def shorten_pauses(s: array, longest_ms: int = MAX_PAUSE_MS) -> array:
    """[s] with every pause longer than [longest_ms] cut to it.

    A stretch from inside the silence goes, so his last sound dies away and
    his next breath comes in as he said them. Which stretch: by default the
    one that leaves 60 % of the pause after his last sound and 40 % before
    his next; but if he breathes there, the quietest place for the two ends
    of the cut instead, at least 60 ms from either sound, so a breath is kept
    whole or goes whole and never starts halfway. The two ends are crossfaded
    over JOIN_MS (the quiet has a soft tone of its own: a fade to nothing and
    back would leave a notch in it).

    What counts as a pause is read from the result too (cutting silence
    raises what counts as sound a little, and the app reads the clip, not the
    take), until none is longer."""
    out = s
    kept = [(0, 0, len(s))]
    for _ in range(4):
        shorter, cuts = _shorten_once(out, longest_ms)
        if not cuts:
            break
        for a, b in reversed(cuts):  # from the last, so earlier places hold
            after = []
            for at, source, size in kept:
                if at + size <= a:
                    after.append((at, source, size))
                elif at >= b:
                    after.append((at - (b - a), source + 0, size))
                else:
                    if at < a:
                        after.append((at, source, a - at))
                    if at + size > b:
                        after.append((a, source + (b - at), at + size - b))
            kept = after
        out = shorter
    KEPT[:] = kept
    return out


def _shorten_once(s: array, longest_ms: int) -> tuple[array, list[tuple[int, int]]]:
    rms, floor = loudness(s)
    loud = [r > floor for r in rms]
    last = len(loud) - 1 - loud[::-1].index(True)
    keep, edge = longest_ms // 10, 6
    cuts, i = [], loud.index(True)
    while i <= last:
        if loud[i]:
            i += 1
            continue
        end = loud.index(True, i)
        if end - i > keep:
            gone = end - i - keep
            usual = i + keep - keep * 2 // 5

            def cost(a: int) -> float:  # how loud it is where the ends meet
                return max(rms[a - 1], rms[a], rms[a + gone - 1], rms[a + gone])

            best = min(range(i + edge, end - edge - gone + 1), key=cost)
            a = usual if cost(usual) <= 1.5 * cost(best) else best
            cuts.append((a * FRAME, (a + gone) * FRAME))
            print(
                f"    pause at {i * 10} ms: {(end - i) * 10} -> {keep * 10} ms"
                + ("" if a == usual else f" (cut moved to {a * 10} ms, quieter)")
            )
        i = end
    out, at = array("h"), 0
    for a, b in cuts:  # s[a:b] goes
        n = min(RATE * JOIN_MS // 1000, 2 * (b - a))
        half = n // 2
        out.extend(s[at:a - half])
        for k in range(2 * half):
            w = 0.5 - 0.5 * math.cos(math.pi * (k + 0.5) / (2 * half))
            out.append(round(s[a - half + k] * (1 - w) + s[b - half + k] * w))
        at = b + half
    out.extend(s[at:])
    return out, cuts


def scaled(s: array, gain: float) -> array:
    return array("h", (max(-32768, min(32767, round(v * gain))) for v in s))


def fade(s: array, *, into: bool, ms: int | None = None) -> array:
    """[s] rising from nothing ([into]) or dying away to it, over [ms]
    (HEAD_FADE_MS in, TAIL_FADE_MS out), on a raised cosine."""
    if ms is None:
        ms = HEAD_FADE_MS if into else TAIL_FADE_MS
    n = min(len(s), RATE * ms // 1000)
    out = array("h", s)
    for i in range(n):
        k = 0.5 - 0.5 * math.cos(math.pi * i / n)
        at = i if into else len(out) - 1 - i
        out[at] = round(out[at] * k)
    return out


def phase_of(name: str) -> int | None:
    """Where the stream's 20 ms grid falls in the take [name]: the stream's
    index of its first sample, mod GRID. A take recorded since 2026-12-10
    says ("phase"); an older one says how many ms were trimmed (to 0.1 ms, so
    deseam() looks a sample or two around). None if it can't be known."""
    meta = TAKES / f"{name}.words.json"
    if not meta.exists():
        return None
    data = json.loads(meta.read_text())
    if "phase" in data:
        return int(data["phase"])
    if data.get("trimmed_ms") is None:
        return None
    return round(data["trimmed_ms"] * RATE / 1000) % GRID


def _off_slope(s: array, j: int) -> float:
    """How far the step into sample [j] is from the slopes on either side:
    about nothing in a smooth waveform, the step's size at a seam."""
    return (s[j] - s[j - 1]) - 0.5 * ((s[j - 1] - s[j - 2]) + (s[j + 1] - s[j]))


def _seam_at(s: array, j: int, least: float = SEAM_STEP) -> float:
    """The size of the seam at the step into sample [j], or 0 if it isn't
    one. A seam is a step and nothing else: the slopes just before and just
    after it are alike, and each side is smooth (a plosive's burst is a
    spike, rough after it; a steep vowel pulse bends, its slopes differ),
    and it stands far above the unevenness of the 2 ms around it."""
    step = _off_slope(s, j)
    if abs(step) < least:
        return 0.0
    before, after = s[j - 1] - s[j - 2], s[j + 1] - s[j]
    if abs(before - after) > SEAM_SHAPE * abs(step):
        return 0.0
    rough = max(
        abs(before - (s[j - 2] - s[j - 3])), abs((s[j + 2] - s[j + 1]) - after)
    )
    if rough > SEAM_SHAPE * abs(step):
        return 0.0
    around = sorted(
        abs(_off_slope(s, m))
        for m in range(j - SEAM_RAMP, j + SEAM_RAMP + 1)
        if abs(m - j) > 2
    )
    if abs(step) < SEAM_OVER_MEDIAN * (around[len(around) // 2] + 1):
        return 0.0
    # An s or a sch is noise: its slope turns at nearly every sample, and a
    # "step" in it is only its loudest sample. Smoothing that would add a
    # thump. In his voice, and in the quiet, the slope turns a few times.
    turns = 0
    for a, b in ((j - 13, j - 1), (j, j + 12)):  # the 12 steps either side
        signs = [(s[m + 1] > s[m]) - (s[m + 1] < s[m]) for m in range(a, b)]
        turns += sum(1 for m in range(1, len(signs)) if signs[m] != signs[m - 1])
    if turns > SEAM_TURNS:
        return 0.0
    return step


def deseam(
    s: array, phase: int | None, name: str = "", least: float = SEAM_STEP
) -> array:
    """[s] with the stream's seams of [least] or more smoothed away (see
    GRID, _seam_at): each side of a seam gives way by half the step over
    2 ms, on a raised cosine, so the tick becomes a 4 ms swell far below his
    voice.

    Only steps on the grid are looked at, a sample either side (an older
    take knows its grid to 0.1 ms), and every 10 ms rather than 20: a clip's
    pause cuts are whole 10 ms frames, so that is where the check of a built
    clip (tools/face_check/voice_clean_2026_12_10/audit.py) has to look, and
    the repair looks where the check does."""
    if phase is None:
        return s
    out = array("h", s)
    fixed = []
    for grid in range((-phase) % (GRID // 2), len(out), GRID // 2):
        for again in range(3):  # a seam can be two samples wide
            best, step = None, 0.0
            for j in (grid - 1, grid, grid + 1):
                if j < SEAM_RAMP + 16 or j > len(out) - SEAM_RAMP - 16:
                    continue
                found = _seam_at(out, j, least)
                if abs(found) > abs(step):
                    best, step = j, found
            if best is None:
                break
            for k in range(SEAM_RAMP):
                w = 0.5 + 0.5 * math.cos(math.pi * (k + 0.5) / SEAM_RAMP)
                before, after = best - 1 - k, best + k
                out[before] = max(
                    -32768, min(32767, round(out[before] + step / 2 * w)))
                out[after] = max(
                    -32768, min(32767, round(out[after] - step / 2 * w)))
            if not again:
                fixed.append((best, step))
    if fixed:
        worst = max(fixed, key=lambda f: abs(f[1]))
        print(
            f"    {name or 'take'}: {len(fixed)} seam(s) smoothed, the largest "
            f"{worst[1]:+.0f} at {worst[0] * 1000 / RATE:.1f} ms"
        )
    return out


def soften_gates(s: array, least_ms: int = 5, ms: int = 10) -> array:
    """[s] with each dead-silent stretch inside it (GPT-Live gates its own
    quiet to exact zero now and then) entered and left over [ms], not at a
    single sample."""
    out = array("h", s)
    least, n = RATE * least_ms // 1000, RATE * ms // 1000
    i, size = 0, len(out)
    while i < size:
        if out[i] != 0:
            i += 1
            continue
        j = i
        while j < size and out[j] == 0:
            j += 1
        if j - i >= least and i > 2 * n and j < size - 2 * n:
            for k in range(n):
                w = 0.5 - 0.5 * math.cos(math.pi * k / n)
                out[i - 1 - k] = round(out[i - 1 - k] * w)
                out[j + k] = round(out[j + k] * w)
        i = j
    return out


# A mouth click in a pause: a short sound standing alone in the quiet, well
# away from his words. In a long pause it is the only thing to hear.
CLICK_PAUSE_MS = 300  # only in pauses this long (a short gap holds a t or a k)
CLICK_AFTER_MS = 100  # this long after his last sound (it dies away first)...
CLICK_BEFORE_MS = 60  # ...and this long before his next (its onset is his)
CLICK_LONGEST_MS = 24
CLICK_OVER = 6  # times the pause's own level (above its low tone)
CLICK_LEAST = 25  # and at least this, as the RMS of 2 ms of sample steps


def declick_pauses(s: array, name: str = "", least: float = CLICK_LEAST) -> array:
    """[s] with the mouth clicks in its long pauses healed: each is replaced
    by the quiet next to it (crossfaded over 3 ms), so the pause keeps its
    soft tone and loses the click. Nothing within CLICK_AFTER_MS of his last
    sound or CLICK_BEFORE_MS of his next is touched."""
    rms, floor = loudness(s)
    loud = [r > floor for r in rms]
    last = len(loud) - 1 - loud[::-1].index(True)
    out = array("h", s)
    step = RATE * 2 // 1000  # 2 ms
    healed, i = [], loud.index(True)
    while i <= last:
        if loud[i]:
            i += 1
            continue
        end = loud.index(True, i)
        if (end - i) * 10 >= CLICK_PAUSE_MS:
            lo = i * FRAME + RATE * CLICK_AFTER_MS // 1000
            hi = end * FRAME - RATE * CLICK_BEFORE_MS // 1000
            # How rough each 2 ms is (sample steps: the quiet's own tone is low).
            rough = []
            for a in range(lo, hi - step + 1, step):
                rough.append(math.sqrt(
                    sum((out[m] - out[m - 1]) ** 2 for m in range(a, a + step)) / step))
            if len(rough) >= 10:
                level = sorted(rough)[len(rough) // 2] + 1
                k = 0
                while k < len(rough):
                    if rough[k] <= CLICK_OVER * level or rough[k] <= least:
                        k += 1
                        continue
                    a = k
                    while a > 0 and rough[a - 1] > 3 * level:
                        a -= 1
                    b = k
                    while b < len(rough) and rough[b] > 3 * level:
                        b += 1
                    if (b - a) * 2 <= CLICK_LONGEST_MS:
                        pad = RATE * 4 // 1000
                        start, stop = lo + a * step - pad, lo + b * step + pad
                        size = stop - start
                        quiet = lambda x, y: all(
                            r <= 3 * level
                            for r in rough[max(0, (x - lo) // step):max(0, (y - lo) // step)]
                        )
                        if start - size >= lo and quiet(start - size, start):
                            source = out[start - size:start]
                        elif stop + size <= hi and quiet(stop, stop + size):
                            source = out[stop:stop + size]
                        else:
                            source = None
                        ramp = RATE * 3 // 1000
                        for m in range(size):
                            w = min(1.0, (m + 0.5) / ramp, (size - m - 0.5) / ramp)
                            w = 0.5 - 0.5 * math.cos(math.pi * w)
                            if source is None:  # no clean quiet beside it: turn it down
                                out[start + m] = round(out[start + m] * (1 - 0.95 * w))
                            else:
                                out[start + m] = round(
                                    out[start + m] * (1 - w) + source[m] * w)
                        healed.append((lo + a * step) * 1000 // RATE)
                    k = b
        i = end
    if healed:
        print(f"    {name or 'take'}: mouth click(s) healed in a pause at "
              f"{', '.join(str(t) for t in healed)} ms")
    return out


def prepared(name: str) -> array:
    """The take [name] as a clip uses it: seams smoothed, dead-silent
    stretches softened, mouth clicks in long pauses healed, no pause longer
    than MAX_PAUSE_MS. A seam or a click counts by its size in the clip, so
    a quiet take's (turned up later) count from a smaller one."""
    take = read_wav(TAKES / f"{name}.wav")
    last = max(i for i, v in enumerate(take) if abs(v) > LOUD)
    take = take[: last + RATE * TAIL_KEEP_MS // 1000]
    gain = max(1.0, LEVEL / speech_rms(take))
    take = deseam(take, phase_of(name), name, 0.85 * SEAM_STEP / gain)
    take = declick_pauses(soften_gates(take), name, 0.85 * CLICK_LEAST / gain)
    said = shorten_pauses(take, MAX_PAUSE_MS)
    # BUILD_LOG=DIR: what each clip kept of its take, for the re-timing tools.
    log = os.environ.get("BUILD_LOG")
    if log:
        Path(log).mkdir(parents=True, exist_ok=True)
        (Path(log) / f"{name}.kept.json").write_text(json.dumps(KEPT))
    return said


def leveled(s: array, name: str) -> tuple[array, float]:
    """The prepared take [name] as loud as every clip (LEVEL), and the gain
    that took. Its seams are looked for once more at the clip's own scale
    (the grid survives the pause cuts: they are whole 10 ms frames), so what
    the check of a built clip would find is what was smoothed."""
    gain = LEVEL / speech_rms(s)
    gain = min(gain, 0.9 * 32767 / max(abs(v) for v in s))  # never clip
    return deseam(scaled(s, gain), phase_of(name), name, 0.85 * SEAM_STEP), gain


def splice(gap_ms: int, alone_only: bool = False) -> None:
    """Writes each greeting's clip: greeting take, pause, invitation take,
    each as loud as every clip (LEVEL); and the two parts on their own, sample
    for sample as they are in it, in greetings/alone/ (only those with
    [alone_only])."""
    said, said_gain = leveled(prepared("invite"), "invite")
    said = fade(fade(said, into=True), into=False)
    CLIPS.mkdir(parents=True, exist_ok=True)
    alone_dir = CLIPS / "alone"
    alone_dir.mkdir(exist_ok=True)
    write_master(alone_dir / "invite.wav", said.tobytes())
    print(f"Clips (pause {gap_ms} ms) -> {CLIPS}")
    for name in GREETINGS:
        greeting, gain = leveled(prepared(name), name)
        # The invitation starts on a 10 ms frame (the app analyses the voice
        # in 10 ms frames), so its times and frames shift exactly.
        start = len(greeting) + RATE * gap_ms // 1000
        start += -start % (RATE // 100)
        clip = fade(fade(greeting, into=True), into=False)
        write_master(alone_dir / f"{name}.wav", clip.tobytes())
        clip.extend(array("h", bytes(2 * (start - len(greeting)))))
        clip.extend(said)
        if not alone_only:
            write_master(CLIPS / f"{name}.wav", clip.tobytes())
        print(
            f"  {name}: inviteAt {start * 1000 // RATE} ms, "
            f"gain {20 * math.log10(gain):+.1f} dB, "
            f"invitation gain {20 * math.log10(said_gain):+.1f} dB, "
            f"{len(clip) / RATE:.2f} s"
        )
    if alone_only:
        return
    welcome()
    print("Re-time anything that moved in german-tutor-mobile/lib/screens/greetings.dart.")


def welcome() -> None:
    """Writes the welcome's clip: its take alone, as loud as the greetings."""
    alone("willkommen", CLIPS / "willkommen.wav")


def onboarding() -> None:
    """Writes each onboarding line's clip: its take alone, as loud as the
    greetings."""
    ONBOARDING_CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Onboarding clips -> {ONBOARDING_CLIPS}")
    for name in ONBOARDING:
        alone(name, ONBOARDING_CLIPS / f"{name.removeprefix('onboarding_')}.wav")
    print(
        "Re-time anything that moved in "
        "german-tutor-mobile/lib/screens/onboarding_lines.dart."
    )


def mic() -> None:
    """Writes each mic page line's clip: its take alone, as loud as the
    greetings."""
    MIC_CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Mic page clips -> {MIC_CLIPS}")
    for name in MIC:
        alone(name, MIC_CLIPS / f"{name.removeprefix('mic_')}.wav")
    print("Re-time anything that moved in german-tutor-mobile/lib/screens/mic_lines.dart.")


def placement() -> None:
    """Writes each placement check line's clip: its take alone, as loud as
    the greetings."""
    PLACEMENT_CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Placement clips -> {PLACEMENT_CLIPS}")
    for name in PLACEMENT:
        alone(name, PLACEMENT_CLIPS / f"{name.removeprefix('placement_')}.wav")
    print(
        "Re-time anything that moved in "
        "german-tutor-mobile/lib/screens/placement_lines.dart."
    )


def warmup() -> None:
    """Writes each warm-up line's clip: its take alone, as loud as every
    clip."""
    WARMUP_CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Warm-up clips -> {WARMUP_CLIPS}")
    for name in WARMUP:
        alone(name, WARMUP_CLIPS / f"{name.removeprefix('warmup_')}.wav")
    print(
        "Re-time anything that moved in the tutor's WarmUpScript "
        "(german-tutor-mobile/lib/screens/warm_up_lines.dart, Emma's in "
        "lib/tutors/emma/emma_warm_up.dart)."
    )


def minutes() -> None:
    """Writes the tutor page's gift line's clip: its take alone, as loud as
    every clip."""
    MINUTES_CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Minutes clips -> {MINUTES_CLIPS}")
    for name in MINUTES:
        alone(name, MINUTES_CLIPS / f"{name.removeprefix('minutes_')}.wav")
    print(
        "Re-time anything that moved in the tutor's MinutesScript "
        "(german-tutor-mobile/lib/screens/minutes_lines.dart, Emma's in "
        "lib/tutors/emma/emma_minutes.dart)."
    )


def alone(name: str, out: Path) -> None:
    """Writes the take [name] on its own to [out], as loud as every clip
    (LEVEL), with its seams smoothed, a fade at each end and no pause longer
    than MAX_PAUSE_MS."""
    take = TAKES / f"{name}.wav"
    if not take.exists():
        print(f"  {name}: no take yet (record `{name}`)")
        return
    said, gain = leveled(prepared(name), name)
    clip = fade(fade(said, into=True), into=False)
    write_master(out, clip.tobytes())
    print(
        f"  {name}: gain {20 * math.log10(gain):+.1f} dB, "
        f"{len(clip) / RATE:.2f} s -> {out.name}"
    )


def norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w ]", " ", text.lower()).split())


async def main() -> None:
    args = sys.argv[1:]
    if "--tutor" in args:
        at = args.index("--tutor")
        if args[at + 1:at + 2] == [] or args[at + 1] not in TUTORS:
            raise SystemExit(f"--tutor is one of {', '.join(TUTORS)}")
        use_tutor(args[at + 1])
        del args[at:at + 2]
    if "--alone" in args:
        splice(GAP_MS, alone_only=True)
        build_clips()
        return
    mp3 = "--mp3" in args
    splice_only = "--splice-only" in args
    build_only = "--build-only" in args
    candidate = "--candidate" in args
    gap = GAP_MS
    if "--gap" in args:
        gap = int(args[args.index("--gap") + 1])
    pace = None
    if "--pace" in args:
        pace = args[args.index("--pace") + 1]
        if pace not in PACES:
            raise SystemExit(f"--pace is one of {', '.join(PACES)}")
    names = [a for a in args if a in LINES]
    unknown = [
        a for a in args
        if not a.startswith("--") and a not in LINES and not a.isdigit()
        and a not in PACES
    ]
    if unknown or (not names and not splice_only and not build_only):
        raise SystemExit(f"Name the lines to record ({', '.join(LINES)}), "
                         "or pass --splice-only or --build-only.")
    if build_only:
        # The mic page's or the placement check's clips if any of their lines
        # is named, else onboarding's.
        if any(n in MIC for n in names):
            mic()
        if any(n in PLACEMENT for n in names):
            placement()
        if any(n in WARMUP for n in names):
            warmup()
        if any(n in MINUTES for n in names):
            minutes()
        if not names or any(n in ONBOARDING for n in names):
            onboarding()
        build_clips()
        return
    if pace:
        # The same delivery, at another pace, for these takes only.
        for name in names:
            d = DELIVERY.get(name, GREETING_DELIVERY)
            for other in PACES.values():
                d = d.replace(other, PACES[pace])
            DELIVERY[name] = d

    TAKES.mkdir(parents=True, exist_ok=True)
    if names:
        s = get_settings()
        key = s.openai_api_key.get_secret_value()
        voice = TUTOR.voice or s.live_voice
        print(f"model {s.live_model}, voice {voice}\n")
    for name in names:
        line = LINES[name]
        if over_budget():
            print(f"Stopped before {name}: the spend log has reached "
                  f"API_BUDGET_USD ({spent():.3f} of {budget():.2f} USD).")
            break
        print(f"{name}: {line}")
        pcm, deltas, chunks, served = await record(
            s.live_endpoint, key, session_start(s.live_model, voice, name))
        cost = log_spend(name, USAGE["session_s"], USAGE["billed_s"])
        print(f"    session {USAGE['session_s']:.1f} s, about {cost:.4f} USD")
        if not pcm:
            print("    no audio came back\n")
            continue
        # GPT-Live sometimes stays silent instead of speaking first: keep the
        # last good take rather than a silent one.
        if max(abs(v) for v in array("h", pcm)) <= LOUD:
            print("    he stayed silent; record it again\n")
            continue
        raw = pcm
        pcm, first = trim(raw)
        cut_ms = first / RATE * 1000
        # A candidate goes next to the others in takes/candidates/ and leaves
        # the take (and every clip) alone; copy the one you pick over the take
        # and run --build-only.
        stem = TAKES / name
        if candidate:
            CANDIDATES.mkdir(parents=True, exist_ok=True)
            stem = CANDIDATES / f"{name}.{pace or 'line'}.{time.strftime('%H%M%S')}"
        write_wav(stem.with_name(stem.name + ".wav"), pcm)
        # What GPT-Live sent, untrimmed: a trim can't be undone without it.
        write_wav(stem.with_name(stem.name + ".raw.wav"), raw)
        said = "".join(d["text"] for d in deltas).strip()
        stem.with_name(stem.name + ".words.json").write_text(json.dumps({
            "line": line,
            "said": said,
            "trimmed_ms": round(cut_ms, 1),
            # The stream's 20 ms grid in the take (see deseam).
            "phase": first % GRID,
            "raw_ms": round(len(raw) / 2 / RATE * 1000, 1),
            "chunks": chunks,
            "model": s.live_model,
            "voice": voice,
            "served": served,  # what GPT-Live said it used
            "delivery": DELIVERY.get(name, GREETING_DELIVERY),
            "deltas": [
                {
                    **d,
                    "start_ms": None if d["start_ms"] is None
                    else round(d["start_ms"] - cut_ms, 1),
                    "end_ms": None if d["end_ms"] is None
                    else round(d["end_ms"] - cut_ms, 1),
                }
                for d in deltas
            ],
        }, ensure_ascii=False, indent=1))
        if mp3:
            stem.with_name(stem.name + ".mp3").write_bytes(to_mp3(pcm))
        flag = "" if norm(said) == norm(line) else "   <-- differs, re-take?"
        print(f"    said: {said!r}{flag}")
        print(f"    {len(pcm) / 2 / RATE:.2f} s -> {stem}.wav")
        print(f"    GPT-Live says: {served.get('model')}, {served.get('voice')}\n")
    if candidate:
        return
    # Rebuild only what the takes recorded feed (everything for --splice-only),
    # so recording onboarding lines leaves the approved greeting clips alone.
    if splice_only or any(
        n not in ONBOARDING and n not in MIC and n not in PLACEMENT
        and n not in WARMUP and n not in MINUTES for n in names
    ):
        splice(gap)
    if splice_only or any(n in ONBOARDING for n in names):
        onboarding()
    if any(n in MIC for n in names):
        mic()
    if any(n in PLACEMENT for n in names):
        placement()
    if any(n in WARMUP for n in names):
        warmup()
    if any(n in MINUTES for n in names):
        minutes()
    build_clips()


if __name__ == "__main__":
    asyncio.run(main())
