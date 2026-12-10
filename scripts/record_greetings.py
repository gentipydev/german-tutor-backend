"""Records Nico's sign-in and onboarding lines in the live tutor's own
voice, and turns them into the clips the app plays.

Each line is spoken by a real GPT-Live session with the same model and voice
the app gets (LIVE_MODEL / LIVE_VOICE from .env), so the clips match what
learners hear later. Run from german-tutor-backend/:

    uv run python scripts/record_greetings.py NAME [NAME...] [--gap MS] [--mp3]
    uv run python scripts/record_greetings.py --splice-only [--gap MS]

NAMEs are the lines below (e.g. `invite`, `noch_wach`). Each take is kept in
scripts/takes/: NAME.wav (mono 16-bit, 24 kHz) and NAME.words.json, the
transcript deltas with the start/end times GPT-Live sent, moved to the
trimmed take's clock. --mp3 also writes an MP3 of each take (add
`--with lameenc` to the uv command). The live model performs rather than
reads, so check the printed transcript and re-take a line you don't like.

The screen plays one clip per greeting: the greeting take, a pause (--gap,
the silence added between the two takes; default 280 ms) and the invitation
take, gain-matched to the greeting. After a sign-in it plays the welcome
(`willkommen`) on its own, gain-matched to the greetings. Recording any of
these rebuilds them in ../german-tutor-mobile/assets/audio/greetings/.

After the welcome, onboarding asks whether Nico may get to know the learner
(the bridge), asks three questions and answers what the learner picks (one
reply per level, three for the goals by level). His answer to the last thing he
asked is also the closing line: one after the styles, or one per level for a
learner who only gave that (`onboarding_*`). Each is its own clip, gain-matched
to the greetings, in ../german-tutor-mobile/assets/audio/onboarding/. Recording
one rebuilds those. Pauses longer than MAX_PAUSE_MS are shortened to it there;
the takes keep them.

Listen to a take, or have a speech recogniser transcribe it: the transcript
the script prints is the model's own text, and it matches even when a word
came out wrong, or when a dash was read out ("in Klammern"). That's why the
pauses are written as ellipses here, whatever the screen shows.

The mic page (`mic_*`, after onboarding, or when the orb is tapped without the
microphone) asks for the mic, asks the learner to say hello and answers what
happens. Each is its own clip, built the same way, in
../german-tutor-mobile/assets/audio/mic/. Recording one rebuilds those only.

--splice-only rebuilds every clip from the takes without recording, e.g. to
change the pause; --build-only rebuilds just the onboarding clips, or just the
mic page's if a `mic_*` line is named.

--candidate keeps each new take in scripts/takes/candidates/ (named with the
pace and the time) and touches neither the takes nor the clips: record a few,
pick one, copy it over scripts/takes/NAME.wav and .words.json, run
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
import json
import math
import re
import sys
import time
import wave
from array import array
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
    "onboarding_goals_reply_a": "Super… dann wähle ich Themen für dich.",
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
# the clip is named after the part after "mic_", in assets/audio/mic/.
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
LINES = {
    **GREETINGS, "invite": INVITE, "willkommen": WELCOME, **ONBOARDING, **MIC,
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
}

RATE = 24000
CHUNK_MS = 100
QUIET_MS = 2000  # this much silence after he has spoken = done
LOUD = 300  # a sample louder than this is speech, not silence
MAX_S = 25
GAP_MS = 280  # silence added between the greeting and the invitation
FADE_MS = 5  # at each join, so no click
MAX_PAUSE_MS = 700  # the longest pause an onboarding clip keeps
# Lines that keep shorter pauses: a pause near 700 ms in these sounded as if
# his voice had cut out (2026-12-04).
PAUSE_CAP_MS = {
    "onboarding_goals_reply_a": 550,
    "onboarding_goals_reply_b": 550,
    "onboarding_goals_reply_c": 550,
    "onboarding_closing": 550,
    **{name: 550 for name in MIC},
}
PACES = {"slow": _SLOW, "calm": _CALM, "first_week": _FIRST_WEEK}
CANDIDATES = Path(__file__).resolve().parent / "takes" / "candidates"

ROOT = Path(__file__).resolve().parents[2]
TAKES = Path(__file__).resolve().parent / "takes"
CLIPS = ROOT / "german-tutor-mobile/assets/audio/greetings"
ONBOARDING_CLIPS = ROOT / "german-tutor-mobile/assets/audio/onboarding"
MIC_CLIPS = ROOT / "german-tutor-mobile/assets/audio/mic"

INSTRUCTIONS = """\
You are Nico, a warm, patient German tutor with a calm voice. You are
recording short lines for your app. When given a line, say exactly that
line in German, word for word, warmly and naturally, {delivery}. Say
nothing before or after it. Then stay silent."""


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


async def record(url: str, key: str, start: dict) -> tuple[bytes, list[dict]]:
    """The spoken audio, and each transcript delta with GPT-Live's times and
    how much audio had arrived when it came (both in ms). The audio comes
    nonstop, silence included, so he's done once it has been quiet for a while."""
    audio, deltas = bytearray(), []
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
                elif "error" in kind or kind == "session.closed":
                    print(f"    {kind}: {json.dumps(e)[:300]}")
                    break
        finally:
            feeder.cancel()
            await ws.send(json.dumps({"type": "session.close"}))
    return bytes(audio), deltas


def trim(pcm: bytes, floor: int = LOUD, pad_ms: int = 60) -> tuple[bytes, float]:
    """Cuts the quiet before and after the line, keeping a short pad; also
    returns how many ms were cut from the start."""
    s = array("h", pcm)
    loud = [i for i, v in enumerate(s) if abs(v) > floor]
    if not loud:
        return pcm, 0.0
    pad = RATE * pad_ms // 1000
    first = max(0, loud[0] - pad)
    return s[first: loud[-1] + pad].tobytes(), first / RATE * 1000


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


def shorten_pauses(s: array, longest_ms: int = MAX_PAUSE_MS) -> array:
    """[s] with every pause longer than [longest_ms] cut to it: the middle of
    the silence goes, so his last sound dies away and his next breath comes
    in as he said them."""
    rms, floor = loudness(s)
    loud = [r > floor for r in rms]
    last = len(loud) - 1 - loud[::-1].index(True)
    keep = longest_ms // 10
    kept, start, i = [], 0, loud.index(True)
    while i <= last:
        if loud[i]:
            i += 1
            continue
        end = loud.index(True, i)
        if end - i > keep:
            before = keep * 2 // 5  # of it, right before the next sound
            kept.append((start, (i + keep - before) * FRAME))
            start = (end - before) * FRAME
            print(f"    pause at {i * 10} ms: {(end - i) * 10} -> {keep * 10} ms")
        i = end
    kept.append((start, len(s)))
    out = array("h")
    for k, (a, b) in enumerate(kept):
        part = s[a:b]
        if k > 0:
            part = fade(part, into=True)
        if k < len(kept) - 1:
            part = fade(part, into=False)
        out.extend(part)
    return out


def scaled(s: array, gain: float) -> array:
    return array("h", (max(-32768, min(32767, round(v * gain))) for v in s))


def fade(s: array, *, into: bool) -> array:
    n = min(len(s), RATE * FADE_MS // 1000)
    out = array("h", s)
    for i in range(n):
        k = i / n
        at = i if into else len(out) - 1 - i
        out[at] = round(out[at] * k)
    return out


def splice(gap_ms: int) -> None:
    """Writes each greeting's clip: greeting take, pause, invitation take."""
    invite = read_wav(TAKES / "invite.wav")
    CLIPS.mkdir(parents=True, exist_ok=True)
    print(f"Clips (pause {gap_ms} ms) -> {CLIPS}")
    for name in GREETINGS:
        greeting = read_wav(TAKES / f"{name}.wav")
        # The invitation starts on a 10 ms frame (the app analyses the voice
        # in 10 ms frames), so its times and frames shift exactly.
        start = len(greeting) + RATE * gap_ms // 1000
        start += -start % (RATE // 100)
        gain = speech_rms(greeting) / speech_rms(invite)
        peak = max(abs(v) for v in invite)
        gain = min(gain, 0.9 * 32767 / peak)  # never clip
        said = fade(scaled(invite, gain), into=True)
        clip = fade(greeting, into=False)
        clip.extend(array("h", bytes(2 * (start - len(greeting)))))
        clip.extend(said)
        write_wav(CLIPS / f"{name}.wav", clip.tobytes())
        print(
            f"  {name}: inviteAt {start * 1000 // RATE} ms, "
            f"invitation gain {20 * math.log10(gain):+.1f} dB, "
            f"{len(clip) / RATE:.2f} s"
        )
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


def alone(name: str, out: Path) -> None:
    """Writes the take [name] on its own to [out], as loud as the greetings,
    with a short fade at each end and no pause longer than MAX_PAUSE_MS (or
    the line's PAUSE_CAP_MS)."""
    take = TAKES / f"{name}.wav"
    if not take.exists():
        print(f"  {name}: no take yet (record `{name}`)")
        return
    said = shorten_pauses(read_wav(take), PAUSE_CAP_MS.get(name, MAX_PAUSE_MS))
    level = sum(speech_rms(read_wav(TAKES / f"{n}.wav")) for n in GREETINGS)
    gain = level / len(GREETINGS) / speech_rms(said)
    gain = min(gain, 0.9 * 32767 / max(abs(v) for v in said))  # never clip
    clip = fade(fade(scaled(said, gain), into=True), into=False)
    write_wav(out, clip.tobytes())
    print(
        f"  {name}: gain {20 * math.log10(gain):+.1f} dB, "
        f"{len(clip) / RATE:.2f} s -> {out.name}"
    )


def norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w ]", " ", text.lower()).split())


async def main() -> None:
    args = sys.argv[1:]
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
        # The mic page's clips if any of its lines is named, else onboarding's.
        if any(n in MIC for n in names):
            mic()
        if not names or any(n in ONBOARDING for n in names):
            onboarding()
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
        print(f"model {s.live_model}, voice {s.live_voice}\n")
    for name in names:
        line = LINES[name]
        print(f"{name}: {line}")
        pcm, deltas = await record(
            s.live_endpoint, key, session_start(s.live_model, s.live_voice, name))
        if not pcm:
            print("    no audio came back\n")
            continue
        # GPT-Live sometimes stays silent instead of speaking first: keep the
        # last good take rather than a silent one.
        if max(abs(v) for v in array("h", pcm)) <= LOUD:
            print("    he stayed silent; record it again\n")
            continue
        pcm, cut_ms = trim(pcm)
        # A candidate goes next to the others in takes/candidates/ and leaves
        # the take (and every clip) alone; copy the one you pick over the take
        # and run --build-only.
        stem = TAKES / name
        if candidate:
            CANDIDATES.mkdir(parents=True, exist_ok=True)
            stem = CANDIDATES / f"{name}.{pace or 'line'}.{time.strftime('%H%M%S')}"
        write_wav(stem.with_name(stem.name + ".wav"), pcm)
        said = "".join(d["text"] for d in deltas).strip()
        stem.with_name(stem.name + ".words.json").write_text(json.dumps({
            "line": line,
            "said": said,
            "trimmed_ms": round(cut_ms, 1),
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
        print(f"    {len(pcm) / 2 / RATE:.2f} s -> {stem}.wav\n")
    if candidate:
        return
    # Rebuild only what the takes recorded feed (everything for --splice-only),
    # so recording onboarding lines leaves the approved greeting clips alone.
    if splice_only or any(n not in ONBOARDING and n not in MIC for n in names):
        splice(gap)
    if splice_only or any(n in ONBOARDING for n in names):
        onboarding()
    if any(n in MIC for n in names):
        mic()


if __name__ == "__main__":
    asyncio.run(main())
