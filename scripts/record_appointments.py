"""Records the sentences of "Termin üben" in the tutors' voices, and turns them into the
clips the app plays.

What is read comes from app/appointments/reasons.json, each sentence once: first every
question people there ask, then the three sentences of every reason, then the card's for
the day. The places alternate between Emma and Nico; a sentence of several places has the
voice of the first. A sentence with a "…" has no recording (app/appointments/sound.py,
which also names them all).

    uv run python scripts/record_appointments.py --plan     what is missing, and what it
                                                            would cost; records nothing
    uv run python scripts/record_appointments.py --trial    ten of them, five in each voice
    uv run python scripts/record_appointments.py            all that are missing
    uv run python scripts/record_appointments.py --build    records nothing: cleans the
                                                            takes and builds the clips

Recording costs money. It needs API_BUDGET_USD (the most the whole work may cost) and
API_SPEND_LOG (what it has cost so far), and begins no session that could go over it.

One GPT-Live session reads several sentences (app/say_again/voice.py); a session for each,
as the units have it, costs about twice as much. Each one counts only if a speech
recogniser hears exactly the sentence. What came out wrong is read once more, and what was
wrong twice stays without sound: it stands in wrong_twice.json among the takes, and isn't
tried again until its line is taken out there.

The takes of 1 and 2 January 2027, all 216, aren't GPT-Live's: OpenAI's speech model
gpt-4o-mini-tts-2025-12-15 read them for a third of the price, in the same two voices and
checked in the same way. OpenAI switches it off on 6 January 2027, so a sentence that is
changed or new is read by this script, and may sound a little different from the others.

The cleaning and the loudness are scripts/record_greetings.py's, as for every other clip.
- takes: scripts/takes/appointments/<tutor>/<name>.wav and .words.json
- masters: ../german-tutor-mobile/audio_masters/appointments/<name>.wav
- clips: the app's tools/audio/build_clips.py makes them in assets/audio/appointments/,
  with the index.json the app reads to know which there are. No mouth follows them.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import record_greetings as rg  # noqa: E402

from app.appointments.situations import (  # noqa: E402
    LETTERS,
    NOT_UNDERSTOOD,
    NOT_UNDERSTOOD_PHONE,
    REASONS,
    SHOW,
    SITUATIONS,
    every,
)
from app.appointments.sound import clip_name  # noqa: E402
from app.say_again.heard import letters  # noqa: E402
from app.say_again.voice import OpenAIVoice  # noqa: E402
from app.tutor.registry import EMMA, NICO, Tutor  # noqa: E402

FOLDER = "appointments"
TAKES = Path(__file__).resolve().parent / "takes" / FOLDER

# One session ends after 45 seconds (voice.py): so many sentences fit, at most so many
# seconds are billed for it, and about so many for each sentence.
IN_A_SESSION = 8
MOST_BILLED, EACH = 50.0, 5.0
# What the speech recogniser costs (gpt-transcribe, read on 1 January 2027 on
# developersdigest.tech, not with OpenAI itself), and how long a sentence is at most.
HEARD_PER_MIN, LONGEST = 0.0045, 6.0


@dataclass(frozen=True)
class Line:
    name: str
    text: str
    tutor: Tutor

    @property
    def take(self) -> Path:
        return TAKES / self.tutor.id / f"{self.name}.wav"


def lines() -> list[Line]:
    """Every sentence once, in the order they are recorded."""
    places = [(p.id, (EMMA, NICO)[i % 2]) for i, p in enumerate((*SITUATIONS, *LETTERS))]
    said = [
        *((q.de, t) for p, t in places for s in every(p) for q in s.questions),
        *((x.de, t) for p, t in places for s in REASONS[p] for x in s.mission.phrases),
        *((x.de, EMMA) for x in (SHOW, *NOT_UNDERSTOOD, *NOT_UNDERSTOOD_PHONE)),
    ]
    found: dict[str, Line] = {}
    for text, tutor in said:
        if (name := clip_name(text)) is not None:
            found.setdefault(name, Line(name, text, tutor))
    return list(found.values())


# ---- What was wrong twice --------------------------------------------------------------

def wrong_twice() -> dict[str, dict]:
    file = TAKES / "wrong_twice.json"
    return json.loads(file.read_text()) if file.exists() else {}


def leave_out(line: Line, heard: str) -> None:
    TAKES.mkdir(parents=True, exist_ok=True)
    (TAKES / "wrong_twice.json").write_text(json.dumps(
        wrong_twice() | {line.name: {"line": line.text, "heard": heard}},
        ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def missing() -> list[Line]:
    out = wrong_twice()
    return [x for x in lines() if x.name not in out and not x.take.exists()]


# ---- Recording --------------------------------------------------------------------------

def sessions(todo: list[Line]) -> Iterator[list[Line]]:
    """One voice in each, the sentences in their order."""
    while todo:
        tutor = todo[0].tutor
        now = [x for x in todo if x.tutor is tutor][:IN_A_SESSION]
        todo = [x for x in todo if x not in now]
        yield now


def most(batch: list[Line]) -> float:
    """What a session can cost at most, with the recogniser."""
    return (MOST_BILLED * rg.USD_PER_MIN + len(batch) * LONGEST * HEARD_PER_MIN) / 60


def expected(todo: list[Line]) -> float:
    return len(todo) * EACH * (rg.USD_PER_MIN + HEARD_PER_MIN) / 60


class OverBudget(Exception):
    pass


async def record(todo: list[Line], voice: OpenAIVoice, default_voice: str) -> list[Line]:
    """Records them, each at most twice; what is left without a take."""
    heard: dict[str, list[str]] = {}
    for _ in range(2):
        left = []
        for batch in sessions(todo):
            if rg.spent() + most(batch) > (rg.budget() or 0):
                raise OverBudget(f"stopped before {batch[0].text!r}: "
                                 f"{rg.spent():.3f} of {rg.budget():.2f} USD are spent")
            left += await _session(batch, voice, default_voice, heard)
        todo = left
    for x in todo:
        # (Not what never came, or couldn't be checked: that is only missing.)
        if len(heard.get(x.name, [])) == 2:
            leave_out(x, heard[x.name][-1])
    return todo


async def _session(batch: list[Line], voice: OpenAIVoice, default_voice: str,
                   heard: dict[str, list[str]]) -> list[Line]:
    """One session; what has no take after it. What was wrong is noted in `heard`."""
    tutor = batch[0].tutor
    rg.TUTOR = rg.TUTORS[tutor.id]  # (the spend log names them)
    read: dict[int, bytes] = {}
    try:
        async for i, raw in voice.read(tutor, tutor.voice or default_voice,
                                       [x.text for x in batch]):
            read[i] = raw
    except Exception as e:  # what came is paid for
        print(f"  the session broke off: {type(e).__name__}")
    left, seconds = [], 0.0
    for i, x in enumerate(batch):
        if i not in read:
            left.append(x)
            print(f"  {x.text}\n      didn't come")
            continue
        pcm, first = rg.trim(read[i])
        seconds += len(pcm) / 2 / rg.RATE
        try:
            said = await voice.heard(pcm)
        except Exception as e:
            left.append(x)
            print(f"  {x.text}\n      couldn't be checked: {type(e).__name__}")
            continue
        if letters(said) != letters(x.text):
            left.append(x)
            heard.setdefault(x.name, []).append(said)
            print(f"  {x.text}\n      heard: {said!r}")
            continue
        x.take.parent.mkdir(parents=True, exist_ok=True)
        rg.write_wav(x.take, pcm)
        x.take.with_suffix(".words.json").write_text(json.dumps(
            {"line": x.text, "phase": first % rg.GRID}, ensure_ascii=False) + "\n")
        print(f"  {x.text}  {len(pcm) / 2 / rg.RATE:.1f} s")
    # (The log counts in GPT-Live's seconds.)
    rg.log_spend("speech recogniser", seconds, seconds * HEARD_PER_MIN / rg.USD_PER_MIN)
    return left


# ---- Building ---------------------------------------------------------------------------

def build() -> None:
    """Every take as the clip the app plays. What no sentence says any more goes."""
    masters, kept = rg.MASTERS / FOLDER, set()
    for x in lines():
        if not x.take.exists():
            continue
        rg.TAKES = x.take.parent  # (the clean pass finds the take there)
        said, _ = rg.leveled(rg.prepared(x.name), x.name)
        rg.write_master(masters / f"{x.name}.wav",
                        rg.fade(rg.fade(said, into=True), into=False).tobytes())
        kept.add(x.name)
    for old in (m for m in masters.glob("*.wav") if m.stem not in kept):
        print(f"{old.name}: no sentence says it any more, or it has no take")
        old.unlink()
    print(f"{len(kept)} of {len(lines())} sentences have a clip")
    rg.build_clips()


def main() -> None:
    args = set(sys.argv[1:])
    if args - {"--plan", "--trial", "--build"}:
        raise SystemExit(__doc__)
    todo = missing()
    if "--trial" in args:
        todo = [x for t in (EMMA, NICO) for x in [y for y in todo if y.tutor is t][:5]]
    if "--plan" in args:
        for x in todo:
            print(f"{x.tutor.name:5} {x.text}")
        batches = list(sessions(todo))
        print(f"\n{len(todo)} of {len(lines())} sentences in {len(batches)} sessions, about "
              f"{expected(todo):.2f} USD, never more than {sum(map(most, batches)):.2f}")
        for name, x in wrong_twice().items():
            print(f"wrong twice, no sound: {x['line']} ({name})")
        return
    if "--build" not in args:
        if rg.budget() is None or not os.environ.get("API_SPEND_LOG"):
            raise SystemExit("Recording costs money: set API_BUDGET_USD and API_SPEND_LOG.")
        s = rg.get_settings()
        voice = OpenAIVoice(s, cut=bytes, closed=lambda lasted, billed: rg.log_spend(
            "appointments", lasted, billed))
        try:
            left = asyncio.run(record(todo, voice, s.live_voice))
            print(f"{len(todo) - len(left)} recorded, {len(left)} wrong twice")
        except OverBudget as e:
            print(e)
        print(f"{rg.spent():.3f} USD spent in all")
    build()


if __name__ == "__main__":
    main()
