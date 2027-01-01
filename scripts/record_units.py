"""Records the course's words and dialogue lines (its units, A0 to B1) in a
tutor's voice, and turns them into the clips the app plays.

The lines are read from content/topics/ (the repo's content), never written here, and
never from what still waits for approval (content/drafts): every
word of a unit (a noun with its article, "die Kasse") and every line of its
dialogue (a partner's line, and a learner's line as its right reply, the
first of its choices). Each has a stable id in the content, and its clip is
named after it: `<topic>/w_<word id>` and `<topic>/l_<line id>`.

    uv run python scripts/record_units.py --tutor emma [WHAT...] [options]

WHAT picks the items (none: all of them): a clip key (`baecker/l_l5`), a
topic (`baecker`), a level (`A1`), `words` or `lines`; several narrow by
union. The order is always the content's: every word first, then the lines
of A0, A1, A2, B1.

    --plan        print the items, what is said and how, and the cost to
                  expect; record nothing
    --missing     only the items without a take yet
    --candidate   record into takes/units/<tutor>/candidates/ and change
                  nothing else (pick one with --pick)
    --pick KEY=STEM   copy the candidate STEM (its path under candidates/,
                  without .wav) over the take KEY, then build it
    --build-only  record nothing: align, write the masters, build the clips

It is the recorder of scripts/record_greetings.py, used as it is: the same
GPT-Live model and the tutor's voice (TUTORS), the same persona anchor and
instructions ("say exactly that line… nothing before or after it"), one
session per line ending after 2 s of quiet, the same clean pass (seams,
gates, clicks, no pause over 550 ms, every clip at LEVEL, the same fades),
and the same spend log (API_SPEND_LOG) and budget (API_BUDGET_USD), which
stop it before a session once reached. `--tutor nico` records his with no
change here.

How each is said: one delivery per kind of line (a word, the partner's line,
the learner's line), filled in with the unit's roles (SCENES), at the pace
that worked for short lines (2026-12-10, record_greetings' _SMOOTH and
_CLEAR_START: the slow pace made them halt between words, and soft starts
swallowed first words): calm, each phrase in one flow, a clear first word; a
little slower for A0.

Where everything goes:
- takes: scripts/takes/units/<tutor>/<topic>/<name>.wav, .raw.wav and
  .words.json (the transcript as GPT-Live sent it, as every take has, and
  `aligned`: when each spoken word is heard, by scripts/align_words.py, run
  with ALIGN_PYTHON; a line without it gets no word times);
- masters: ../german-tutor-mobile/audio_masters/units/<tutor>/<topic>/
  <name>.wav, and for a line <name>.words.json: the start of each word of
  the line AS SHOWN (split at spaces, as the app's SpokenText splits it), in
  ms into the master;
- clips: the app's tools/audio/build_clips.py makes <name>.m4a in
  assets/audio/units/<tutor>/<topic>/ (a line also gets its .frames, for the
  tutor's mouth) and the tutor's index.json there, with every clip's length
  and a line's word starts.

Numbers are said as words (SAY): the aligner needs the words that are heard,
and a line's shown "6,20" lights with the first of them.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import record_greetings as rg  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
CONTENT = BACKEND / "content" / "topics"
LEVELS = ("A0", "A1", "A2", "B1")
UNITS = "units"

# Lines whose numbers are said as words: the line as it is said (the shown
# text keeps its digits). Every other item is said as shown.
SAY = {
    "zahlen/l_l1": "Guten Tag! Die Tasse kostet zwei Euro.",
    "baecker/l_l5": "Alles klar. Das macht dann sechs Euro zwanzig.",
    "supermarkt/l_l9": "Das macht zwölf Euro vierzig.",
    "bahnhof/l_l5": "Der Zug um fünfzehn Uhr zwölf fährt direkt. Sie müssen "
    "nicht umsteigen.",
    "bahnhof/l_l7": "Das macht neunundsiebzig Euro. Möchten Sie auch einen "
    "Sitzplatz reservieren?",
    "bahnhof/l_l11": "Leider nicht. Er hat zehn Minuten Verspätung und fährt "
    "von Gleis sieben.",
    "wohnung/l_l7": "Die Miete ist achthundertfünfzig Euro im Monat, ohne "
    "Nebenkosten.",
}

# Who speaks in each unit's dialogue: the partner (as in English, with how
# they are) and the learner, for the deliveries. A unit without an entry
# here can't be recorded (test_record_units checks every unit has one; one that
# waits in content/drafts may have its entry already, and isn't recorded).
SCENES = {
    "hallo": ("a friendly new neighbour, meeting someone for the first time",
              "someone meeting their new neighbour for the first time"),
    "cafe": ("a friendly waiter in a café", "a guest ordering in a café"),
    "woher": ("a friendly classmate in a German class",
              "a classmate in a German class"),
    "zahlen": ("a friendly seller at a market stall",
               "a customer at a market stall"),
    "deutschkurs": ("a friendly German teacher in the classroom",
                    "a learner in a German class asking what something is called"),
    "uhrzeit": ("a friendly stranger waiting at a bus stop",
                "someone at a bus stop asking a stranger for the time"),
    "wetter": ("a friendly taxi driver chatting about the weather",
               "a passenger chatting with the taxi driver"),
    "adresse": ("a friendly pizza chef taking an order on the phone",
                "a customer ordering a pizza on the phone"),
    "baecker": ("a friendly shop assistant in a bakery",
                "a customer in a bakery"),
    "supermarkt": ("a friendly shop assistant in a supermarket",
                   "a customer in a supermarket"),
    "wochenende": ("a friend making plans for the weekend",
                   "a friend making plans for the weekend"),
    "familie": ("a friend looking at a family photo",
                "someone showing a friend a family photo"),
    "restaurant": ("a friendly waiter in a restaurant",
                   "a guest in a restaurant ordering and paying"),
    "weg": ("a helpful passer-by in the street",
            "a visitor asking a passer-by the way"),
    "hotel": ("a friendly hotel receptionist welcoming a guest",
              "a guest checking in at a hotel"),
    "mein_tag": ("a cheerful flatmate who works nights in a bar",
                 "an early riser talking to their flatmate in the morning"),
    "arzt": ("a kind doctor talking to a patient",
             "a patient telling the doctor what is wrong"),
    "bahnhof": ("a friendly clerk at a station ticket counter",
                "a traveller buying a train ticket"),
    "wohnung": ("a friendly landlady showing a flat",
                "someone viewing a flat to rent"),
    "telefon": ("a friendly hairdresser answering the salon's phone",
                "a customer phoning a hair salon for an appointment"),
    "kleidung": ("a friendly shop assistant in a clothes shop",
                 "a customer in a clothes shop exchanging a jumper"),
    "reparatur": ("a kind caretaker on the phone with a tenant",
                  "a tenant telling the caretaker what is broken"),
    "urlaub": ("a colleague curious about a holiday",
               "someone back at work telling a colleague about their holiday"),
    "einladung": ("a friend helping to plan a surprise party",
                  "someone planning a surprise party for a friend"),
    "wohnen": ("a property manager going through the lease with a new tenant, easy-going "
               "and a little set in their ways",
               "someone about to rent a flat, polite, who wants things in writing"),
}

_FLOW = (
    "each phrase in one smooth flow with no pause between its words, a short, "
    "natural pause only between sentences"
)
PACE = {
    "A0": "Speak a little slower than in everyday talk, as to someone in their "
    "first weeks of German, every word clear and given its full length, "
    f"{_FLOW}",
    "A1": f"Take your time: a calm, relaxed pace, every word clear, {_FLOW}",
    "A2": f"Take your time: a calm, relaxed pace, every word clear, {_FLOW}",
    "B1": f"At the calm pace of everyday talk, every word clear, {_FLOW}",
}

# A word on its own: no phrases to flow, every sound to hear.
WORD_PACE = {
    "A0": "A little slower than in everyday talk, every sound clear and given "
    "its full length, never drawn out",
    "A1": "A calm, relaxed pace, every sound clear, never drawn out",
    "A2": "A calm, relaxed pace, every sound clear, never drawn out",
    "B1": "A calm, relaxed pace, every sound clear, never drawn out",
}


@dataclass(frozen=True)
class Item:
    """One clip of a unit: a word or a line of its dialogue."""

    key: str  # <topic>/w_<id> or <topic>/l_<id>
    topic: str
    level: str
    kind: str  # word, partner or learner
    text: str  # as the app shows it
    say: str  # as it is said

    @property
    def name(self) -> str:
        return self.key.split("/", 1)[1]


def items(content: Path = CONTENT, levels: tuple[str, ...] = LEVELS) -> list[Item]:
    """Every word, then every line, of the units of [levels], in the
    content's order."""
    order = json.loads((content / "_order.json").read_text())
    topics = [
        t for t in (json.loads((content / f"{name}.json").read_text()) for name in order)
        if t["level"] in levels and t.get("course")
    ]
    topics.sort(key=lambda t: (levels.index(t["level"]), t["course"]["unit"]))
    words, lines = [], []
    for t in topics:
        for step in (p["data"] | {"kind": p["type"]} for p in t["pieces"]):
            if step["kind"] == "words":
                for w in step["words"]:
                    text = f"{w['article']} {w['de']}" if w.get("article") else w["de"]
                    key = f"{t['id']}/w_{w['id']}"
                    words.append(Item(key, t["id"], t["level"], "word", text,
                                      SAY.get(key, text)))
            elif step["kind"] == "dialogue":
                for line in step["lines"]:
                    text = line["choices"][0]["de"] if "choices" in line else line["de"]
                    key = f"{t['id']}/l_{line['id']}"
                    lines.append(Item(key, t["id"], t["level"], line["who"], text,
                                      SAY.get(key, text)))
    return words + lines


def delivery(item: Item) -> str:
    """How [item] is said, after "warmly and naturally,": one wording per kind
    of line, with the unit's roles and its level's pace."""
    pace, start = PACE[item.level], rg._CLEAR_START
    if item.kind == "word":
        pace = WORD_PACE[item.level]
        how = (
            "as a clear dictionary reading of one word or phrase for a beginner "
            "to repeat after you, said once, calm and natural, with the gently "
            "falling melody of a word said on its own"
        )
        if item.text != item.say or "…" in item.say:
            how += ", the ellipsis standing for the thing asked about: say nothing "\
                "for it, and end on the light, open melody of a question"
        elif " " in item.text and item.text.split()[0] in ("der", "die", "das"):
            how += ", with its article, the two as one unit, the article light"
        return f"{how}. {pace}. {start}"
    partner, learner = SCENES[item.topic]
    if item.kind == "partner":
        how = (
            f"in the role of {partner}, speaking to {learner}, friendly and "
            "natural, as in real life"
        )
    else:
        how = (
            f"as the reply of {learner}, friendly and natural, as in real life, "
            "a model for a learner to say after you"
        )
    return f"{how}. {pace}. {start}"


def session_start(item: Item, model: str, voice: str) -> dict:
    return {
        "type": "session.start",
        "session": {
            "model": model,
            "instructions": rg.INSTRUCTIONS.format(delivery=delivery(item)),
            "audio": {
                "format": {"type": "audio/pcm", "rate": rg.RATE},
                "output": {"voice": voice},
            },
            "input": [{
                "type": "message",
                "role": "developer",
                "content": [{"type": "input_text", "text": f"Say exactly: «{item.say}»"}],
            }],
        },
    }


# --- where things go ------------------------------------------------------------

def use_tutor(tutor: str) -> None:
    """Records and builds [tutor]'s clips: the recorder's voice, anchor and
    instructions, and the units' folders."""
    rg.use_tutor(tutor)
    rg.TAKES = rg.Path(__file__).resolve().parent / "takes" / UNITS / rg.TUTOR.id
    rg.CANDIDATES = rg.TAKES / "candidates"


def masters() -> Path:
    return rg.MASTERS / UNITS / rg.TUTOR.id


def take(item: Item) -> Path:
    return rg.TAKES / f"{item.key}.wav"


def meta_of(item: Item) -> Path:
    return rg.TAKES / f"{item.key}.words.json"


# --- word times -------------------------------------------------------------------

_SPACE = re.compile("[ \u00a0]+")  # spaces and no-break spaces, as SpokenText.words splits


def shown_words(text: str) -> list[str]:
    return [w for w in _SPACE.split(text) if w]


def _letters(token: str) -> str:
    return "".join(c for c in token.lower() if c.isalpha())


def _same(a: str, b: str) -> bool:
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def shown_starts(text: str, spoken: list[dict]) -> list[int] | None:
    """When each word of [text] as shown starts, in ms, from the [spoken]
    words' times (in order, as aligned): a word gets the time of the spoken
    word it is; a number ("6,20", "15:12") the first spoken word after the
    words before it, taking the spoken words up to the next shown word's; a
    token without letters or digits (a lone dash) the next word's. None
    when the words can't be matched (the line is then shown whole)."""
    tokens = shown_words(text)
    if not spoken:
        return None
    starts: list[int] = []
    j, n = 0, len(spoken)
    for i, token in enumerate(tokens):
        letters = _letters(token)
        if letters:
            found = next(
                (k for k in range(j, min(n, j + 3)) if _same(letters, spoken[k]["word"])),
                None,
            )
            if found is None:
                return None
            starts.append(spoken[found]["start"])
            j = found + 1
        elif any(c.isdigit() for c in token):
            if j >= n:
                return None
            starts.append(spoken[j]["start"])
            j += 1
            following = next((_letters(t) for t in tokens[i + 1:] if _letters(t)), None)
            while j < n and following and not _same(following, spoken[j]["word"]):
                j += 1
        else:
            starts.append(spoken[j]["start"] if j < n else spoken[-1]["end"])
    for k in range(1, len(starts)):
        starts[k] = max(starts[k], starts[k - 1])
    return starts


def to_clip(ms: float, kept: list[tuple[int, int, int]]) -> int:
    """A time in a take, in ms, as a time in the clip made of it: [kept] is
    what the clip kept of the take (record_greetings.KEPT: where in the clip,
    where in the take, how many samples). A time in a stretch that was cut
    goes to where the clip goes on."""
    at = ms * rg.RATE / 1000
    for clip_at, source, size in kept:
        if at < source:
            return round(clip_at * 1000 / rg.RATE)
        if at < source + size:
            return round((clip_at + at - source) * 1000 / rg.RATE)
    if not kept:
        return round(ms)
    clip_at, _, size = kept[-1]
    return round((clip_at + size) * 1000 / rg.RATE)


def align(chosen: list[Item]) -> None:
    """Aligns every take of [chosen] that has no `aligned` yet (or one made
    for other words), with ALIGN_PYTHON; without it, nothing is aligned."""
    todo = []
    for item in chosen:
        if item.kind == "word" or not take(item).exists():
            continue
        meta = json.loads(meta_of(item).read_text())
        if (meta.get("aligned") or {}).get("say") != item.say:
            todo.append(item)
    if not todo:
        return
    python = os.environ.get("ALIGN_PYTHON")
    if not python:
        print(f"{len(todo)} line(s) not aligned: set ALIGN_PYTHON (a Python with "
              "torch and torchaudio) for their word times")
        return
    jobs = "".join(
        json.dumps({"wav": str(take(i)), "say": i.say}, ensure_ascii=False) + "\n"
        for i in todo)
    print(f"Aligning {len(todo)} take(s)...")
    out = subprocess.run(
        [python, "-I", str(Path(__file__).resolve().parent / "align_words.py")],
        input=jobs, capture_output=True, text=True, check=True).stdout
    by_wav = {r["wav"]: r["words"] for r in map(json.loads, out.splitlines())}
    for item in todo:
        meta = json.loads(meta_of(item).read_text())
        meta["aligned"] = {"say": item.say, "words": by_wav[str(take(item))]}
        meta_of(item).write_text(json.dumps(meta, ensure_ascii=False, indent=1))


# --- recording and building ---------------------------------------------------------

async def record_all(chosen: list[Item], candidate: bool) -> None:
    s = rg.get_settings()
    key = s.openai_api_key.get_secret_value()
    voice = rg.TUTOR.voice or s.live_voice
    print(f"model {s.live_model}, voice {voice}, {len(chosen)} item(s)\n")
    for item in chosen:
        if rg.over_budget():
            print(f"Stopped before {item.key}: the spend log has reached "
                  f"API_BUDGET_USD ({rg.spent():.3f} of {rg.budget():.2f} USD).")
            break
        print(f"{item.key}: {item.say}")
        pcm, deltas, chunks, served = await rg.record(
            s.live_endpoint, key, session_start(item, s.live_model, voice))
        cost = rg.log_spend(item.key, rg.USAGE["session_s"], rg.USAGE["billed_s"])
        print(f"    session {rg.USAGE['session_s']:.1f} s, about {cost:.4f} USD")
        if not pcm or max(abs(v) for v in rg.array("h", pcm)) <= rg.LOUD:
            print("    no voice came back; record it again\n")
            continue
        raw = pcm
        pcm, first = rg.trim(raw)
        cut_ms = first / rg.RATE * 1000
        stem = rg.TAKES / item.key
        if candidate:
            stem = rg.CANDIDATES / f"{item.key}.{time.strftime('%H%M%S')}"
        stem.parent.mkdir(parents=True, exist_ok=True)
        rg.write_wav(stem.with_name(stem.name + ".wav"), pcm)
        rg.write_wav(stem.with_name(stem.name + ".raw.wav"), raw)
        said = "".join(d["text"] for d in deltas).strip()
        stem.with_name(stem.name + ".words.json").write_text(json.dumps({
            "line": item.text,
            "say": item.say,
            "said": said,
            "trimmed_ms": round(cut_ms, 1),
            "phase": first % rg.GRID,
            "raw_ms": round(len(raw) / 2 / rg.RATE * 1000, 1),
            "chunks": chunks,
            "model": s.live_model,
            "voice": voice,
            "served": served,
            "delivery": delivery(item),
            "deltas": [
                {**d,
                 "start_ms": None if d["start_ms"] is None else round(d["start_ms"] - cut_ms, 1),
                 "end_ms": None if d["end_ms"] is None else round(d["end_ms"] - cut_ms, 1)}
                for d in deltas
            ],
        }, ensure_ascii=False, indent=1))
        flag = "" if rg.norm(said) == rg.norm(item.say) else "   <-- differs, re-take?"
        print(f"    said: {said!r}{flag}")
        print(f"    {len(pcm) / 2 / rg.RATE:.2f} s -> {stem}.wav\n")


def write_masters(chosen: list[Item]) -> None:
    """Writes the master of every item of [chosen] that has a take (and a
    line's word starts beside it)."""
    for item in chosen:
        if not take(item).exists():
            print(f"  {item.key}: no take yet")
            continue
        said, gain = rg.leveled(rg.prepared(item.key), item.key)
        kept = list(rg.KEPT)
        clip = rg.fade(rg.fade(said, into=True), into=False)
        out = masters() / f"{item.key}.wav"
        rg.write_master(out, clip.tobytes())
        sidecar = out.with_suffix(".words.json")
        if item.kind != "word":
            aligned = json.loads(meta_of(item).read_text()).get("aligned") or {}
            spoken = [
                {**w, "start": to_clip(w["start"], kept), "end": to_clip(w["end"], kept)}
                for w in aligned.get("words", [])
            ] if aligned.get("say") == item.say else []
            starts = shown_starts(item.text, spoken)
            if starts is None:
                print(f"  {item.key}: no word times (not aligned, or its words "
                      "didn't match)")
                sidecar.unlink(missing_ok=True)
            else:
                sidecar.write_text(json.dumps(
                    {"text": item.text, "say": item.say, "starts": starts},
                    ensure_ascii=False) + "\n")
        print(f"  {item.key}: gain {20 * rg.math.log10(gain):+.1f} dB, "
              f"{len(clip) / rg.RATE:.2f} s")


def pick(spec: str) -> Item:
    """--pick KEY=STEM: the candidate becomes the take."""
    key, stem = spec.split("=", 1)
    source = rg.CANDIDATES / stem
    for suffix in (".wav", ".raw.wav", ".words.json"):
        shutil.copyfile(source.with_name(source.name + suffix),
                        rg.TAKES / f"{key}{suffix}")
    return next(i for i in items() if i.key == key)


def chosen_items(args: list[str], every: list[Item]) -> list[Item]:
    if not args:
        return every
    keys = {i.key for i in every}
    topics = {i.topic for i in every}
    picked = set()
    for a in args:
        if a in keys:
            picked.add(a)
        elif a in topics:
            picked |= {i.key for i in every if i.topic == a}
        elif a in LEVELS:
            picked |= {i.key for i in every if i.level == a}
        elif a in ("words", "lines"):
            picked |= {i.key for i in every if (i.kind == "word") == (a == "words")}
        else:
            raise SystemExit(f"{a}: not a clip key, topic, level, 'words' or 'lines'")
    return [i for i in every if i.key in picked]


def main() -> None:
    args = sys.argv[1:]
    tutor = "nico"
    if "--tutor" in args:
        at = args.index("--tutor")
        tutor = args[at + 1]
        if tutor not in rg.TUTORS:
            raise SystemExit(f"--tutor is one of {', '.join(rg.TUTORS)}")
        del args[at:at + 2]
    use_tutor(tutor)
    flags = {a for a in args if a.startswith("--")}
    picks = []
    while "--pick" in args:
        at = args.index("--pick")
        picks.append(args[at + 1])
        del args[at:at + 2]
    rest = [a for a in args if not a.startswith("--")]
    every = items()
    chosen = chosen_items(rest, every)
    if picks:
        chosen = [pick(p) for p in picks]
        flags.add("--build-only")
    if "--missing" in flags:
        chosen = [i for i in chosen if not take(i).exists()]
    if "--plan" in flags:
        seconds = 0.0
        for i in chosen:
            print(f"{i.key} [{i.kind}] {i.say}\n    {delivery(i)}")
            seconds += 7.5 if i.kind == "word" else 9.0
        print(f"\n{len(chosen)} item(s), about {seconds / 60 * rg.USD_PER_MIN:.2f} USD "
              "(7.5 s a word, 9 s a line)")
        return
    if "--build-only" not in flags:
        rg.TAKES.mkdir(parents=True, exist_ok=True)
        asyncio.run(record_all(chosen, "--candidate" in flags))
        if "--candidate" in flags:
            return
    align(chosen)
    print(f"Masters -> {masters()}")
    write_masters(chosen)
    rg.build_clips()


if __name__ == "__main__":
    main()
