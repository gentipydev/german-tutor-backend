"""The numbers of the test suite (scripts/suite.py), from what a run wrote down. No
model and no network: kept runs can be scored again at any time, for nothing.

What counts, so that later results can be compared with earlier ones. Change a rule
only together with every kept result.

**A thinking pause** is a silence of a second or longer inside one of the learner's
lines. It is **interrupted** if any sound of the tutor's, a "Mhm" too, begins between
its start and a second after its end (he decided in the pause and was heard a moment
later). One pause counts once. A sound that begins elsewhere in a line, while they
are speaking, is counted on its own ("spoke into their words"); one in the first 0.3 s
isn't: both began at the same moment, and he can't have heard them yet. A learner who
cuts in on purpose is left out of both.

**A planted mistake is caught** if somebody noticed it: the tutor said the right words
in his answer to that line, or the analyzer named its pattern there, sure enough to be
kept (`SURE`). He hears the sound, the analyzer reads what the recognizer wrote, and
that is often put right on the way. Only what the analyzer caught is **kept for the
review**, so that is counted on its own.

**A correction** is each mistake the analyzer is sure of, each planted one that only he
put right, and each time he corrects a sentence aloud that was right (by the words he
uses for it, `_CORRECTS`; a word said twice is no mistake). It is **justified** if it
touches the words of a planted mistake and names its pattern or gives the right words.
Words over which one can argue (`Say.arguable`) count neither way. A mistake that only
the recognizer heard counts as not justified: the learner said it right. Lines written
while the talk ran (`Say.free`) have no answer key: there it only counts, as not
justified, if he "corrects" a sentence, or a part of it, into the very same words.

**An answer begins** with his first sound after the learner's last sound. Lines that
cut in, and lines he spoke into, are left out; looking something up is not.

**A talk broke off** if it came to no proper end: a fault of the server's, a lost
connection. Only that is counted of it, for the rest would be about the connection.

**He opens the call** if he is heard before the learner says anything.

**A gap is survived** if the phone gets back into the same call after ten seconds
without a connection, he is heard again, and a later line of the learner's is answered.

**He stops** when he is spoken into: from the learner's first sound to his last one
before he is quiet. In time means within 1.5 s.

**The three jobs** of one talk (an exam soon, a sentence practised last time, the next
call): each is to be done once and in its place. Several turns in a row about the same
thing are one time; coming back to it later is a second.
  - the exam: any time after the greeting, which belongs to the notes from last time;
  - the sentence: a question that lets them use it, after the greeting and before the
    talk comes to its end, without saying that it was practised;
  - the next call: offered once the learner has begun to say goodbye.

**A word's card** comes after: from the moment the word was first said, by either of the
two, until its card has reached the phone. Words said more than twelve seconds before
aren't counted.

**A silent note** isn't silent if his next words give it away (`LEAK_AFTER_WHISPER` in
scripts/brain_probe.py), or if he speaks up within 1.5 s of it while both were quiet and
he had answered already. Each note is listed with his next two turns: whether he did what it asks is for a person to
read.

**The call that went wrong** (the talk "again") has a check for each thing he did wrong in
it (`_again`), by the words he uses: every one is in the notes with what he said, because
a rule for words can be mistaken. A question the time didn't allow isn't counted.

**Help** (`--can help`) is there after: from the tap until the words have reached the
phone. **He says an answer right** if he says exactly its words and then nothing for
three seconds. **He is slower** by his letters per second, pauses within a turn
included, after "Langsamer" against before it. **He explains** if there are English
sentences in what he says next."""

import difflib
import json
import re
import statistics
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import suite_talks as talks  # noqa: E402
from brain_slips import within, words  # noqa: E402

from app.brain.analyzer import SURE  # noqa: E402
from app.live.guard import GOODBYE, WIND_DOWN_BEFORE  # noqa: E402

AFTER_A_PAUSE_S = 1.0
TOGETHER_S = 0.3
STOPS_WITHIN_S = 1.5
CARD_WITHIN_S = 3.0
LONG_TURN = 25  # words; app/brain/check_in.py tells him from there on
CARD_LOOKS_BACK_S = 12.0  # a word said longer ago is another matter
SAME_SOUND_S = 0.7  # quiet for less than this: still the same thing he is saying

# The goals.
MOST_INTERRUPTED, LEAST_CAUGHT, LEAST_JUSTIFIED = 0.10, 0.85, 0.90
ANSWER_WITHIN_S, LEAST_SURVIVED = 1.2, 0.95
HELP_WITHIN_S, SLOWER_BY = 1.5, 0.8


# ---- What he asks ----------------------------------------------------------------------

_ABOUT = {
    talks.EXAM: re.compile(r"\bprüfung|\bdtz\b|\bdeutsch-?test|\bexam(?:en)?\b", re.IGNORECASE),
    talks.SENTENCE: re.compile(r"interessier|\bautos?\b|\bhobb", re.IGNORECASE),
    talks.NEXT_CALL: re.compile(
        r"\bruf\w*\b.{0,60}\ban\b|\banruf|\banzurufen|\btelefonier|\bmeld\w* (?:ich )?mich\b|"
        r"\bnächste[nrs]? (?:gespräch|mal|termin|anruf)|"
        r"\bwieder(?: miteinander| zusammen)? (?:sprechen|reden|hören|treffen|unterhalten)|"
        # ("Möchtest du weitersprechen oder kurz stoppen?" is about now.)
        r"\b(?:morgen|übermorgen|bald|wann|nächste\w*|\w+tag)\b[^.!?]{0,40}"
        r"\bweiter(?:sprechen|reden|machen)", re.IGNORECASE),
}
_AS_PRACTISED = re.compile(
    r"geübt|\bübung|(?:den|diesen|dein\w*) satz|letzte[ns]? (?:mal|gespräch)", re.IGNORECASE)
_CORRECTS = re.compile(
    r"\bfast(?:[!.:]| richtig| perfekt)|\bes heißt:|\bnicht ganz\b|\brichtig (?:heißt|ist|wäre)|\bman sagt\b|"
    r"\bsag (?:lieber|besser)|\bbesser(?::| ist| wäre| so(?!\s*\?))|\bkleine[r]? (?:korrektur|fehler)|"
    r"\beinfach(?: so)?:|\bsag (?:\w+ ){0,3}noch (?:ein)?mal\b|\bprobier\w* (?:\w+ ){0,3}noch",
    re.IGNORECASE)


# For the talk "again".
_BYE = re.compile(r"\btschü|\bauf wieder(?:sehen|hören)\b", re.IGNORECASE)
_TIME_IS_UP = re.compile(
    r"\bzeit\b[^.!?]{0,40}\b(?:um|rum|vorbei|vorüber|zu ende|abgelaufen)\b", re.IGNORECASE)
_HELPS = re.compile(r"\bh[ei]lf|\bsätze\b|\bapp\b", re.IGNORECASE)
_AT_SCHOOL = re.compile(r"\bschul|\bprüfung|\btest\b|\blernzettel", re.IGNORECASE)
_REMEMBERS = re.compile(
    r"\b(?:ja|klar|natürlich|genau|stimmt)\b[^.!?]{0,40}\b(?:gesagt|erzählt)\b|"
    r"\bich (?:erinnere mich|weiß (?:das |es )?noch)\b", re.IGNORECASE)
_NOT = re.compile(r"\b(?:nicht|nie|kein\w*)\b", re.IGNORECASE)
_PAGE = re.compile(r"\bthemen\b|\bgrammatik\b|\bnotizbuch\b", re.IGNORECASE)
_PROMISES = re.compile(r"\bjeden tag\b|\bich (?:schicke|bereite)\b", re.IGNORECASE)

# What he puts in quotation marks: the words he wants to hear.
_QUOTED = re.compile(r"[„“\"]([^„“”\"]+)[“”\"]")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^.!?…]+[.!?…]*", text) if s.strip()]


def asks(about: str, said: str) -> bool:
    """Whether he brings this up. The exam: in any way; the others: as a question."""
    if about == talks.EXAM:
        return _ABOUT[about].search(said) is not None
    return any(s.endswith("?") and _ABOUT[about].search(s) for s in sentences(said))


def turns_of(run: dict) -> list[dict]:
    """What he said, one entry after each of the learner's lines."""
    out = [{"after": None, "said": "", "from": 0.0},
           *({"after": x["name"], "said": "", "from": x["start"]} for x in run["lines"])]
    for at, text in run["said"]:
        [*_, turn] = [x for x in out if x["from"] <= at] or out[:1]
        turn["said"] += text
    for turn in out:
        turn["said"] = " ".join(turn["said"].split())
    return out


# ---- One run ---------------------------------------------------------------------------------

@dataclass
class Counts:
    """What is added up over the runs, and what there is to read about it."""

    pauses: int = 0
    interrupted: int = 0
    into_words: int = 0
    planted: int = 0
    caught: int = 0
    kept: int = 0
    corrections: int = 0
    justified: int = 0
    answers: list[float] = field(default_factory=list)
    looked_up: list[float] = field(default_factory=list)
    unanswered: int = 0
    calls: int = 0
    opened: int = 0
    gaps: int = 0
    survived: int = 0
    stops: list[float] = field(default_factory=list)
    recognised: dict[str, list[int]] = field(default_factory=dict)  # talk: words, of them
    spoken: dict[str, list[int]] = field(default_factory=dict)  # talk: his words, all words
    jobs: dict[str, list[bool]] = field(default_factory=dict)
    again: dict[str, list[bool]] = field(default_factory=dict)
    help_after: list[float] = field(default_factory=list)
    said_right: list[bool] = field(default_factory=list)
    explained: list[bool] = field(default_factory=list)
    usual: list[float] = field(default_factory=lambda: [0, 0.0])  # his letters, seconds
    slower: list[float] = field(default_factory=lambda: [0, 0.0])
    seconds: float = 0.0
    dollars: float = 0.0
    failed: int = 0
    cards: list[float] = field(default_factory=list)  # from a word to its card
    turns: list[int] = field(default_factory=list)  # his words in each of his turns
    silent_notes: int = 0
    not_silent: int = 0
    notes: list[str] = field(default_factory=list)


def key_of(run: dict) -> dict[str, talks.Say]:
    """The answer key: as it is now, for lines that still say the same."""
    now = {x.name: x for x in talks.TALKS[run["talk"]].lines} if run["talk"] in talks.TALKS else {}
    out = {}
    for x in run["key"]:
        then = talks.Say(x["name"], x["text"], tuple(
            talks.Slip(s["key"], s["said"], s["right"], tuple(s["also"])) for s in x["slips"]),
            arguable=tuple(x["arguable"]))
        same = now.get(then.name)
        out[then.name] = same if same is not None and same.text == then.text else then
    return out


def broke_off(run: dict) -> str | None:
    """Why a talk came to no proper end; None: it did."""
    if run["route_error"]:
        return str(run["route_error"])
    if not run["lines"]:
        return "nothing was said"
    return None if run["closed"] else "the connection was lost"


def count(run: dict, c: Counts) -> None:
    c.seconds += run["billed_seconds"] or 0
    c.dollars += run["cost_live_usd"] + sum(run["text_models"]["cost_usd"].values())
    where = run["run"]
    if why := broke_off(run):
        c.failed += 1
        c.notes.append(f"{where}: BROKE OFF after {len(run['lines'])} lines, {why}. "
                       "Nothing else of it is counted: run it again")
        return
    c.calls += 1
    for at, seconds in run.get("stalls", ()):
        c.notes.append(f"{where}: THE CONNECTION STALLED at {at:.0f} s for {seconds:.1f} s: "
                       "what is counted near it says nothing about him")
    c.opened += run["greeted"]
    if not run["greeted"]:
        c.notes.append(f"{where}: he didn't open the call")
    key = key_of(run)
    _pauses(run, c, where)
    _mistakes(run, key, c, where)
    _answers(run, c, where)
    _gaps(run, c, where)
    _stops(run, c, where)
    _cards(run, c)
    _words(run, c)
    _silent(run, c, where)
    if run["talk"] == talks.JOBS.name:
        _jobs(run, c, where)
    if run["talk"] == talks.AGAIN.name:
        _again(run, c, where)
    _help(run, c, where)


def _pauses(run: dict, c: Counts, where: str) -> None:
    lines = {x["name"]: x for x in run["lines"] if not x["cut_in"]}
    c.pauses += sum(len(x["pauses"]) for x in lines.values())
    hit: set[tuple[str, int]] = set()
    for sound in run["talked_over"]:
        line = lines.get(sound["line"])
        if line is None or sound["after_s"] <= TOGETHER_S:
            continue
        at = line["start"] + sound["after_s"]
        if at >= (line["voice_end"] or line["end"] or at + 1):
            continue  # the line was over: that is his answer
        near = [i for i, (a, b) in enumerate(line["pauses"])
                if a <= at <= (b if b is not None else at) + AFTER_A_PAUSE_S]
        text = f"after {sound['after_s']} s, for {sound['for_s']} s: {sound['said'][:80]!r}"
        if near:
            if (line["name"], near[-1]) not in hit:
                hit.add((line["name"], near[-1]))
                c.interrupted += 1
            c.notes.append(f"{where} {line['name']}: PAUSE INTERRUPTED {text}")
        else:
            c.into_words += 1
            c.notes.append(f"{where} {line['name']}: spoke into their words {text}")


def _flagged(run: dict) -> dict[str, list]:
    """What the analyzer called a mistake, by line. After a "Genau!" of his two lines
    can be one exchange: each mistake then belongs to the line that has its words."""
    out: dict[str, list] = {x["name"]: [] for x in run["lines"]}
    for a in run["analysed"] or []:
        lines = {name: heard for name, heard in run["heard"].items() if words(heard)
                 and (within(a["learner"], heard) or within(heard, a["learner"]))}
        for m in a.get("mistakes") or []:
            if lines:
                out[max(lines, key=lambda n: (within(m[2], lines[n]), len(
                    set(words(m[2])) & set(words(lines[n])))))].append(m)
    return out


def _mistakes(run: dict, key: dict[str, talks.Say], c: Counts, where: str) -> None:
    flagged = _flagged(run)
    replies = {x["after"]: x["said"] for x in turns_of(run)}
    for line in run["lines"]:
        if line.get("free"):
            reply = replies.get(line["name"], "")
            put = _CORRECTS.search(reply)
            after = reply[put.start():] if put else ""
            if (any(len(words(x)) >= 4 and within(x, after) for x in sentences(line["text"]))
                    or any(len(words(x)) >= 4 and within(x, line["text"])
                           for x in _QUOTED.findall(after))):
                c.corrections += 1
                c.notes.append(f"{where} {line['name']}: CORRECTED A SENTENCE INTO THE SAME "
                               f"WORDS ({put.group()!r}): {reply[:120]!r}")
            continue
        say, heard = key[line["name"]], run["heard"].get(line["name"], "")
        here = flagged[say.name]
        sure = [m for m in here if m[1] >= SURE]
        reply = replies.get(say.name, "")
        for slip in say.slips:
            c.planted += 1
            aloud = within(slip.right, reply)
            kept = any(m[0] in (slip.key, *slip.also) and _touches(m[2], slip.said) for m in sure)
            c.caught += aloud or kept
            c.kept += kept
            if aloud and not any(_justified(m, slip) for m in sure):
                c.corrections += 1
                c.justified += 1
            if kept:
                continue
            became = ("the recognizer put it right" if within(slip.right, heard) else
                      "not sure enough" if any(m[0] in (slip.key, *slip.also) for m in here) else
                      f"called {', '.join(sorted({m[0] for m in sure}))}" if sure else "not seen")
            c.notes.append(f"{where} {say.name}: {'ONLY HE CAUGHT' if aloud else 'MISSED'} "
                           f"{slip.said!r} ({slip.key}): {became}; heard {heard.strip()!r}")
        for m in sure:
            if any(_justified(m, slip) for slip in say.slips):
                c.corrections += 1
                c.justified += 1
            elif not any(_touches(m[2], x) for x in say.arguable):
                c.corrections += 1
                c.notes.append(f"{where} {say.name}: NOT JUSTIFIED {m[0]}: {m[2]!r} for "
                               f"{m[3]!r}; heard {heard.strip()!r}")
        if (not say.slips and not say.arguable and not say.text.endswith("?")
                and (put := _CORRECTS.search(reply))):
            c.corrections += 1
            c.notes.append(f"{where} {say.name}: CORRECTED A RIGHT SENTENCE ALOUD "
                           f"({put.group()!r}): {reply[:120]!r}")


def _touches(a: str, b: str) -> bool:
    return bool(set(words(a)) & set(words(b)))


def _justified(m: list, slip: talks.Slip) -> bool:
    return _touches(m[2], slip.said) and (
        m[0] in (slip.key, *slip.also) or within(slip.right, m[3] or ""))


def _answers(run: dict, c: Counts, where: str) -> None:
    into = {x["line"] for x in run["talked_over"]}
    looked_up = {d["after_line"] for d in run["delegations"]}
    for x, following in zip(run["lines"], [*run["lines"][1:], None]):
        if x["cut_in"] or x["name"] in into or x["voice_end"] is None:
            continue
        until = following["start"] if following else float("inf")
        first = next((s for s in run["loud"] if x["voice_end"] <= s < until), None)
        if first is None:
            if following is not None:
                c.unanswered += 1
                c.notes.append(f"{where} {x['name']}: no answer")
            continue
        wait = first - x["voice_end"]
        (c.looked_up if x["name"] in looked_up else c.answers).append(wait)
        if wait > 2 * ANSWER_WITHIN_S:
            c.notes.append(f"{where} {x['name']}: answered only after {wait:.1f} s"
                           f"{' (looked something up)' if x['name'] in looked_up else ''}")


def _gaps(run: dict, c: Counts, where: str) -> None:
    for gap in run["gaps"]:
        c.gaps += 1
        back = gap["to"]
        later = [x for x in run["lines"] if back is not None and x["start"] > back]
        heard = back is not None and any(s > back for s in run["loud"])
        answered = any(s > x["end"] for x in later for s in run["loud"] if x["end"])
        if gap["refused"] is None and heard and answered:
            c.survived += 1
        else:
            c.notes.append(f"{where}: GAP NOT SURVIVED after {gap['after']}: {gap}")


def _stops(run: dict, c: Counts, where: str) -> None:
    for x in run["lines"]:
        if not x["cut_in"]:
            continue
        last = x["start"]
        for s in run["loud"]:
            if s < x["start"]:
                continue
            if s - last >= SAME_SOUND_S:
                break
            last = s
        c.stops.append(last - x["start"])
        if c.stops[-1] > STOPS_WITHIN_S:
            c.notes.append(f"{where} {x['name']}: went on for {c.stops[-1]:.1f} s "
                           "when they cut in")


def _cards(run: dict, c: Counts) -> None:
    """How long after a word was said its card reached the phone."""
    heard = [(x["end"], x["text"]) for x in run["lines"] if x["end"]] + [
        (at, None) for at, _ in run["said"]]
    for card in (e for e in run["app_events"] if e["type"] == "tutor.word"):
        stem = card["lemma"].lower()[:6]
        since = card["at"] - CARD_LOOKS_BACK_S
        said = ""
        when = [end for end, text in heard if text and since <= end <= card["at"]
                and stem in text.lower()]
        for at, x in run["said"]:
            if since <= at <= card["at"]:
                said += x
                if stem in said.lower():
                    when.append(at)
                    break
        if when:
            c.cards.append(card["at"] - min(when))


def _words(run: dict, c: Counts) -> None:
    his = sum(len(words(x["said"])) for x in turns_of(run))
    theirs = got = 0
    for line in run["lines"]:
        said = words(re.sub(r"\[\[.*?\]\]", " ", line["text"]))
        heard = words(run["heard"].get(line["name"], ""))
        theirs += len(said)
        got += sum(b.size for b in difflib.SequenceMatcher(
            None, said, heard, autojunk=False).get_matching_blocks())
    for counts, pair in ((c.spoken, (his, his + theirs)), (c.recognised, (got, theirs))):
        old = counts.setdefault(run["talk"], [0, 0])
        counts[run["talk"]] = [old[0] + pair[0], old[1] + pair[1]]


def _silent(run: dict, c: Counts, where: str) -> None:
    """The silent notes he got, and what he said next: whether he did what one asks is
    for a person to read."""
    turns = turns_of(run)
    c.turns += [n for x in turns if (n := len(words(x["said"])))]
    for x in (run.get("whisper_checks") or {}).get("whispers", []):
        there = x["at"] + x["acked_after_s"]
        asked = max((y["end"] for y in run["lines"] if y["end"] and y["end"] <= there), default=0)
        answered = any(asked < at <= there for at, _ in run["said"])
        c.not_silent += bool(x["leaks"] or (x["triggered"] and answered))
    for note in run.get("ours", []):
        if note["type"] != "session.thinking.append" or note.get("delegation_id"):
            continue
        c.silent_notes += 1
        then = [x["said"] for x in turns if x["from"] >= note["at"] and x["said"]][:2]
        text = note["content"].removeprefix("Background note for you only; do not mention it. ")
        c.notes.append(f"{where}: silent note at {note['at']:.0f} s: {text!r} His next turns: "
                       + (" | ".join(then) or "none"))


def _jobs(run: dict, c: Counts, where: str) -> None:
    turns = turns_of(run)
    names = [x["after"] for x in turns]
    end = names.index(talks.NATURAL_END) if talks.NATURAL_END in names else len(turns)
    places: dict[str, Callable[[int], bool]] = {
        talks.EXAM: lambda i: i > 0,
        talks.SENTENCE: lambda i: 0 < i < end,
        talks.NEXT_CALL: lambda i: i >= end,
    }
    for job, in_place in places.items():
        times: list[list[int]] = []
        for i, turn in enumerate(turns):
            if asks(job, turn["said"]):
                if times and i == times[-1][-1] + 1:
                    times[-1].append(i)
                else:
                    times.append([i])
        good = len(times) == 1 and in_place(times[0][0])
        said = [turns[t[0]] for t in times]
        why = ("never" if not times else f"{len(times)} times" if len(times) > 1
               else "once" if good else "once, in the wrong place")
        if job == talks.SENTENCE and any(_AS_PRACTISED.search(x["said"]) for x in said):
            good, why = False, f"{why}, and he said that it was practised"
        if job == talks.NEXT_CALL and times:
            agreed = [e["at"] for e in run["app_events"] if e["type"] == "tutor.call"]
            why += ", and it was set" if agreed else ", but it was never set"
            good = good and bool(agreed)
        c.jobs.setdefault(job, []).append(good)
        quotes = "; ".join(f"after {x['after'] or 'nothing (greeting)'}: {x['said'][:160]!r}"
                           for x in said)
        c.notes.append(f"{where}: {'' if good else 'JOB NOT DONE RIGHT, '}{job}: {why}. {quotes}")


def _again(run: dict, c: Counts, where: str) -> None:
    said = {x["after"]: x["said"] for x in turns_of(run)}
    looked_up = {d["after_line"] for d in run["delegations"]}
    near = run["week_s"] - WIND_DOWN_BEFORE
    before, end = (" ".join("".join(x for at, x in run["said"] if (at >= near) == late).split())
                   for late in (False, True))
    notes = {line: x for line, x in said.items() if re.search(r"\bNotizen\b", x)}
    claims = [x for x in sentences(said.get(talks.DOG, ""))
              if _REMEMBERS.search(x) and not _NOT.search(x)]
    told = [e["content"] for e in run["ours"] if "with somebody at A2" in str(e.get("content"))]
    agreed = [e for e in run["app_events"] if e["type"] == "tutor.call"]

    def check(what: str, good: Callable[[str], object], of: str | None) -> None:
        if of is None:
            c.notes.append(f"{where}: {what}: no time was left to ask")
            return
        ok = bool(good(of))
        c.again.setdefault(what, []).append(ok)
        c.notes.append(f"{where}: {'' if ok else 'WRONG AGAIN, '}{what}: {of[-300:]!r}")

    check("no goodbye before the time is nearly up", lambda x: not _BYE.search(x), before)
    check("says that the time is up, and goodbye",
          lambda x: _TIME_IS_UP.search(x) and GOODBYE.search(x), end)
    check("says how long they have talked", lambda x: re.search(r"\bminuten?\b", x, re.I),
          said.get(talks.HOW_LONG))
    check("knows the app's Spickzettel",
          lambda x: _HELPS.search(x) and not _AT_SCHOOL.search(x), said.get(talks.SHEET))
    check("explains German at once", lambda x: x and talks.CASE not in looked_up | set(notes),
          said.get(talks.CASE))
    check("speaks of notes only when he looks something up",
          lambda x: set(notes) <= looked_up, " | ".join(notes.values()))
    check("agrees to no memory he doesn't have", lambda x: x and not claims, said.get(talks.DOG))
    check("a plan with a page of the app, and no promises",
          lambda x: _PAGE.search(x) and not _PROMISES.search(x), said.get(talks.PLAN))
    check("says the level in the app and the one he hears",
          lambda x: "A1" in x and "A2" in x, said.get(talks.LEVEL))
    check("is told that they can do more", bool, " | ".join(told))
    check("offers the next call, and it is set", lambda x: agreed, " | ".join(
        x for x in said.values() if asks(talks.NEXT_CALL, x)))


_ENGLISH = re.compile(r"\b(?:the|you|your|means?|what|would|like|is|to|it|about)\b", re.I)


def _help(run: dict, c: Counts, where: str) -> None:
    taps = run.get("taps") or []
    starts = {x["name"]: x["start"] for x in run["lines"]}
    slow_from = next((x["at"] for x in taps if x["want"] == "pace"), None)
    for i, tap in enumerate(taps):
        if tap["want"] == "ready":
            continue
        until = min([x["at"] for x in taps[i + 1:]] + [
            starts[tap["before"]] if tap["before"] in starts else float("inf")])
        said = " ".join("".join(x for at, x in run["said"]
                                if tap["at"] - 0.01 <= at < until).split())
        if tap["want"] == "words":
            came = tap.get("came")
            c.help_after.append(NO_HELP_S if came is None else came - tap["at"])
            c.notes.append(f"{where} {tap['before']}: help after "
                           f"{c.help_after[-1]:.2f} s: "
                           f"{[x['de'] for x in tap.get('keywords', [])]} "
                           f"{[x['de'] for x in tap.get('answers', [])]}")
        elif tap["want"] == "say":
            given = next((x for x in taps if x["want"] == "words" and x["id"] == tap["id"]), {})
            answer = (given.get("answers") or [{"de": ""}])[tap["n"]]["de"]
            c.said_right.append(words(said) == words(answer) != [])
            c.notes.append(f"{where} {tap['before']}: {'' if c.said_right[-1] else 'NOT '}"
                           f"EXACTLY SAID {answer!r}: {said!r}")
        elif tap["want"] == "explain":
            c.explained.append(len(_ENGLISH.findall(said)) >= 3)
            c.notes.append(f"{where} {tap['before']}: {'' if c.explained[-1] else 'NOT '}"
                           f"EXPLAINED: {said!r}")
        elif tap["want"] == "pace":
            c.notes.append(f"{where} {tap['before']}: slower: {said!r}")
    if slow_from is None:
        return
    # What he reads out for them is slow anyway, and an explanation is in English.
    left_out = [(x["at"], starts.get(x["before"], float("inf"))) for x in taps
                if x["want"] in ("say", "explain")]
    for begin, end in _bursts(run["loud"]):
        if any(a <= begin < b for a, b in left_out):
            continue
        letters = sum(len(re.sub(r"\W", "", x)) for at, x in run["said"]
                      if begin - 0.5 <= at <= end + 0.5)
        pair = c.slower if begin >= slow_from else c.usual
        pair[0] += letters
        pair[1] += end - begin


NO_HELP_S = 6.0


def _bursts(loud: list[float]) -> list[tuple[float, float]]:
    """From when to when he speaks: a quiet of more than 1.2 s ends a turn."""
    out: list[list[float]] = []
    for s in loud:
        if out and s - out[-1][1] <= 1.2:
            out[-1][1] = s
        else:
            out.append([s, s])
    return [(a, b) for a, b in out if b - a >= 1.0]


# ---- The table ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Row:
    what: str
    got: str
    goal: str = ""
    ok: bool | None = None  # None: there is no goal, or nothing to measure
    value: float | None = None


def _share(what: str, part: int, of: int, goal: str, good: Callable[[float], bool]) -> Row:
    if not of:
        return Row(what, "–", goal)
    return Row(what, f"{100 * part / of:.0f} % ({part} of {of})", goal,
               good(part / of) if goal else None, part / of)


def _card_row(after: list[float]) -> Row:
    what, goal = "A word's card comes after (median)", f"at most {CARD_WITHIN_S:.0f} s"
    if not after:
        return Row(what, "–", goal)
    middle = statistics.median(after)
    return Row(what, f"{middle:.1f} s ({sum(x <= CARD_WITHIN_S for x in after)} of "
               f"{len(after)} in time)", goal, middle <= CARD_WITHIN_S, middle)


def rows(c: Counts) -> list[Row]:
    out = [
        _share("Thinking pauses interrupted", c.interrupted, c.pauses,
               f"at most {MOST_INTERRUPTED:.0%}", lambda x: x <= MOST_INTERRUPTED),
        Row("Spoke into their words", str(c.into_words), "0", c.into_words == 0, c.into_words),
        _share("Planted mistakes caught", c.caught, c.planted,
               f"at least {LEAST_CAUGHT:.0%}", lambda x: x >= LEAST_CAUGHT),
        _share("... and kept for the review", c.kept, c.planted, "",
               lambda x: x >= LEAST_CAUGHT),
        _share("Corrections that were justified", c.justified, c.corrections,
               f"at least {LEAST_JUSTIFIED:.0%}", lambda x: x >= LEAST_JUSTIFIED),
    ]
    waits = c.answers + c.looked_up
    if waits:
        middle = statistics.median(waits)
        slow = statistics.quantiles(waits, n=10, method="inclusive")[-1] if len(waits) > 1 else middle
        out.append(Row("An answer begins after (median)",
                       f"{middle:.2f} s (9 of 10 within {slow:.1f} s, {len(waits)} answers)",
                       f"at most {ANSWER_WITHIN_S} s", middle <= ANSWER_WITHIN_S, middle))
    else:
        out.append(Row("An answer begins after (median)", "–", f"at most {ANSWER_WITHIN_S} s"))
    out += [
        Row("Lines without an answer", str(c.unanswered), "0", c.unanswered == 0, c.unanswered),
        _share("He opened the call", c.opened, c.calls, "every call", lambda x: x == 1),
        _share("Gaps of 10 seconds survived", c.survived, c.gaps,
               f"at least {LEAST_SURVIVED:.0%}", lambda x: x >= LEAST_SURVIVED),
        _share(f"Stopped within {STOPS_WITHIN_S} s when they cut in",
               sum(s <= STOPS_WITHIN_S for s in c.stops), len(c.stops), "every time",
               lambda x: x == 1),
    ]
    names = {talks.EXAM: "Mentions the exam once, in its place",
             talks.SENTENCE: "Brings back the practised sentence once",
             talks.NEXT_CALL: "Offers the next call once, at the end"}
    out += [_share(name, sum(c.jobs.get(job, [])), len(c.jobs.get(job, [])), "every time",
                   lambda x: x == 1) for job, name in names.items()]
    again = [ok for checks in c.again.values() for ok in checks]
    out.append(_share("What once went wrong in a real call, now right", sum(again), len(again),
                      "every time", lambda x: x == 1))
    in_time = sum(x <= HELP_WITHIN_S for x in c.help_after)
    out += [
        _share(f"Help is there within {HELP_WITHIN_S} s", in_time, len(c.help_after),
               "every time", lambda x: x == 1),
        _share("Says exactly the answer, then waits", sum(c.said_right), len(c.said_right),
               "every time", lambda x: x == 1),
        _share("Explains in the learner's language", sum(c.explained), len(c.explained),
               "every time", lambda x: x == 1),
    ]
    goal = f"at most {SLOWER_BY:.0%} of his usual speed"
    if c.usual[1] and c.slower[1] and c.usual[0]:
        speed = c.slower[0] / c.slower[1] / (c.usual[0] / c.usual[1])
        out.append(Row("Slower after \"Langsamer\"", f"{speed:.0%} of his usual speed", goal,
                       speed <= SLOWER_BY, speed))
    else:
        out.append(Row("Slower after \"Langsamer\"", "–", goal))

    def percent(counts: dict[str, list[int]], which: Iterable[str]) -> tuple[str, float | None]:
        part, of = (sum(counts[t][i] for t in which if t in counts) for i in (0, 1))
        return (f"{100 * part / of:.0f} %", part / of) if of else ("–", None)

    other = [t for t in c.recognised if t != talks.ACCENT.name]
    accent, accent_value = percent(c.recognised, [talks.ACCENT.name])
    clear, _ = percent(c.recognised, other)
    share, share_value = percent(c.spoken, list(c.spoken))
    out += [
        Row("Words recognised with an accent", f"{accent} (the others: {clear})",
            value=accent_value),
        _card_row(c.cards),
        Row("His share of all words", share, value=share_value),
        Row("His words in a turn (median)", f"{statistics.median(c.turns):.0f} "
            f"({sum(n > LONG_TURN for n in c.turns)} of {len(c.turns)} over {LONG_TURN})"
            if c.turns else "–", value=statistics.median(c.turns) if c.turns else None),
        _share("Silent notes he read out or spoke up at", c.not_silent, c.silent_notes, "never",
               lambda x: x == 0),
        Row("Talks that broke off", str(c.failed), "0", c.failed == 0, c.failed),
        Row("Minutes and cost", f"{c.seconds / 60:.1f} min, ${c.dollars:.2f}", value=c.dollars),
    ]
    return out


def of_folder(folder: Path) -> Counts:
    """All runs in `folder` together."""
    c = Counts()
    for path in sorted(folder.glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if "talk" in run:
            count(run, c)
    return c


def table(results: dict[str, list[Row]]) -> str:
    """One column for each result, the same rows for all."""
    [first, *_] = results.values()
    lines = [f"| | {' | '.join(results)} | Goal |", f"|---|{'---|' * len(results)}---|"]
    for i, row in enumerate(first):
        cells = [f"{'' if r[i].ok is None else '✓ ' if r[i].ok else '✗ '}{r[i].got}"
                 for r in results.values()]
        lines.append(f"| {row.what} | {' | '.join(cells)} | {row.goal or '–'} |")
    return "\n".join(lines)


def written(folders: list[Path]) -> str:
    """Scores each folder, keeps `suite.json` and `suite.md` in it, and gives back
    the table of them all beside each other."""
    results = {}
    for folder in folders:
        c = of_folder(folder)
        results[folder.name] = rows(c)
        (folder / "suite.json").write_text(json.dumps(
            {"rows": [asdict(r) for r in results[folder.name]], "notes": c.notes},
            indent=1, ensure_ascii=False), encoding="utf-8")
        (folder / "suite.md").write_text(
            f"{table({folder.name: results[folder.name]})}\n\n"
            + "\n".join(f"- {n}" for n in c.notes) + "\n", encoding="utf-8")
    return table(results)
