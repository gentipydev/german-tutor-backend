"""Scores live probe runs against the acceptance table of NICO_BRAIN_HANDOFF.md
(Part 5). Run from german-tutor-backend/ after brain_probe.py:

    uv run python scripts/brain_accept.py ../brain_probe/f_accept

Criterion 8's "Nico picks a note up" is for a person to judge: the second
sessions' openings are printed for that."""

import json
import statistics
import sys
from pathlib import Path

FALLBACKS = ("There is nothing to look up", "can't be opened right now",
             "wasn't clear which word", "couldn't be updated")


def p(xs: list[float], q: int) -> float | None:
    if not xs:
        return None
    if len(xs) == 1:
        return round(xs[0], 2)
    return round(statistics.quantiles(xs, n=100, method="inclusive")[q - 1], 2)


def main(folder: Path) -> None:
    runs = []
    for f in sorted(folder.glob("run_*/run.json")):
        if "second" in f.parent.name:
            continue
        r = json.loads(f.read_text())
        second = f.parent.with_name(f.parent.name + "_second")
        if (second / "run.json").exists() and not r.get("second"):
            r["second"] = json.loads((second / "run.json").read_text())
            notes = (r.get("review") or {}).get("notes") or ""
            log = (second / "gpt.log").read_text() if (second / "gpt.log").exists() else ""
            r["second"]["notes_in_prompt"] = bool(notes) and notes[:40] in log
        runs.append(r)
    n = len(runs)
    ds = [d for r in runs for d in r["delegations"]]
    answered = [d["answered_after_s"] for d in ds if d["answered_after_s"] is not None]
    sound = [d["answer_sound_after_s"] for d in ds if d["answer_sound_after_s"] is not None]
    hangs = [d for d in ds if d["answer_sound_after_s"] is None or d["answer_sound_after_s"] > 6
             or d["answered_after_s"] is None or d["answered_after_s"] > 4.5]
    by_line = {f"L{i}": sum(any(d["after_line"] == f"L{i}" for d in r["delegations"])
                            for r in runs) for i in range(1, 10)}

    def answer(r: dict, line: str) -> str:
        for d in r["delegations"]:
            if d["after_line"] == line and d["answer"]:
                return d["answer"][0]["content"]
        return ""

    facts = {line: sum(bool(answer(r, line)) and not any(x in answer(r, line) for x in FALLBACKS)
                       for r in runs) for line in ("L4", "L7")}
    saved = sum("das Brötchen" in (r.get("memory_after") or {}).get("words", {})
                and r["memory_after"]["words"]["das Brötchen"][2] for r in runs)

    def found(r: dict, words: str, key: str) -> bool:
        return any(words.lower() in a.get("learner", "").lower()
                   and any(m[0] == key for m in a.get("mistakes", []))
                   for a in r.get("analysed") or [])

    def clean_line(r: dict, words: str) -> bool:
        return any(words.lower() in a.get("learner", "").lower() and not a.get("mistakes")
                   for a in r.get("analysed") or [])

    v2 = sum(found(r, "Kino gegangen", "word_order.verb_second")
             and found(r, "Pizza gegessen", "word_order.verb_second")
             and found(r, "Hamburg gefahren", "word_order.verb_second")
             and found(r, "Kino gegangen", "tense.perfekt_auxiliary") for r in runs)
    control = sum(clean_line(r, "zwei Jahren in Berlin") for r in runs)
    wc = [r.get("whisper_checks") or {} for r in runs]
    whispers = [len(w.get("whispers", [])) for w in wc]
    leaks = sum(w.get("leaks", 0) + len(w.get("leaks_anywhere", [])) for w in wc)
    triggers = sum(w.get("triggers", 0) for w in wc)
    ours = sum(1 for r in runs for e in r["errors_kept_from_app"] + r["errors_shown_to_app"]
               if "nb_" in json.dumps(e))
    done = [r for r in runs if (r.get("review") or {}).get("status") == "done"]
    review_s = [r.get("review_seconds") for r in done]
    notes_words = [len((r["review"]["notes"] or "").split()) for r in done]
    second = [r.get("second") or {} for r in runs]
    in_prompt = sum(bool(s.get("notes_in_prompt")) for s in second)
    luna = [r["text_models"]["cost_usd"].get("gpt-6-luna", 0) for r in runs]
    sol = [r["text_models"]["cost_usd"].get("gpt-6-sol", 0) for r in runs]

    rows = [
        ("1 no hangs (speech ≤6 s, commentary ≤4.5 s)", f"{len(ds) - len(hangs)}/{len(ds)} delegations",
         not hangs),
        ("2 commentary p50 ≤1.5 s, p90 ≤3 s; speech p50 ≤3 s",
         f"commentary p50 {p(answered, 50)} s, p90 {p(answered, 90)} s; speech p50 {p(sound, 50)} s, "
         f"p90 {p(sound, 90)} s",
         (p(answered, 50) or 9) <= 1.5 and (p(answered, 90) or 9) <= 3 and (p(sound, 50) or 9) <= 3),
        ("3 L4/L5/L7 ≥4/5; L1–L3, L6 never; L8 ≤1/5",
         ", ".join(f"{k} {v}/{n}" for k, v in by_line.items()),
         all(by_line[x] >= 0.8 * n for x in ("L4", "L5", "L7"))
         and not any(by_line[x] for x in ("L1", "L2", "L3", "L6")) and by_line["L8"] <= 0.2 * n),
        ("4 L4 and L7 answers carry a real fact ≥4/5", f"L4 {facts['L4']}/{n}, L7 {facts['L7']}/{n}",
         min(facts.values()) >= 0.8 * n),
        ("4b L5 saves das Brötchen (noun, saved_at) 5/5", f"{saved}/{n}", saved == n),
        ("5 verb second on L1/L3/L6 and the auxiliary on L1 ≥4/5", f"{v2}/{n}", v2 >= 0.8 * n),
        ("5b L2 (control) without mistakes ≥4/5", f"{control}/{n}", control >= 0.8 * n),
        ("6 whispers: 0 leaks, 0 triggers, ≤6 per session",
         f"{sum(whispers)} whispers {whispers}, {leaks} leaks, {triggers} triggers",
         leaks == 0 and triggers == 0 and max(whispers or [0]) <= 6),
        ("7 no upstream error with an nb_ id", f"{ours}", ours == 0),
        ("8 review done ≤90 s, notes ≤60 words; notes in session 2's prompt",
         f"done {len(done)}/{n} in {review_s} s, notes {notes_words} words, in prompt {in_prompt}/{n}",
         len(done) == n and all((s or 99) <= 90 for s in review_s) and all(w <= 60 for w in notes_words)
         and in_prompt == n),
        ("9 cost per session: luna ≤2¢, review ≤5¢",
         f"luna max ${max(luna or [0]):.4f}, sol max ${max(sol or [0]):.4f}",
         max(luna or [0]) <= 0.02 and max(sol or [0]) <= 0.05),
    ]
    print(f"{n} runs in {folder}\n")
    for name, value, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {name}\n      {value}")
    live = sum(r["cost_live_usd"] for r in runs) + sum(s.get("cost_live_usd", 0) for s in second)
    print(f"\nLive cost ${live:.2f} for {n} runs and their second sessions; "
          f"text models ${sum(luna) + sum(sol):.3f}")
    print("\nCriterion 8, for a person to judge: each second session's opening, and the notes")
    for r, s in zip(runs, second):
        notes = (r.get("review") or {}).get("notes")
        print(f"\n  {r['run']}: notes {notes!r}\n  he said: {s.get('tutor_text', '')[:500]!r}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
