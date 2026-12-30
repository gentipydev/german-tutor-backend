"""A watched call as text, to read later or to hand to somebody."""

from app.watch.text import clock, many

_MARK = {"bad": "!!", "look": " !", "ok": " +", "blind": " ?", "broken": "!!", "open": " -",
         "unused": " -"}


def summary(story) -> str:
    call = story.item("call") or {}
    start = call.get("start") or 0.0
    lines = [
        f"{story.tutor}, level {story.level or '?'}, {clock(call.get('long') or 0)} min, "
        f"{many(len(story.turns), 'turn')}, about ${call.get('usd') or 0:.2f}. "
        f"{call.get('why') or ''}".rstrip(),
        f"{many(call.get('bad') or 0, 'problem')}, {call.get('look') or 0} to look at.",
        "",
        "WHAT TO LOOK AT",
    ]
    marks = sorted((m for c in story.checks for m in c.marks.values()), key=lambda m: m["t"])
    for m in marks:
        lines.append(f"{'!!' if m['level'] == 'bad' else ' !'} {clock(m['t'] - start)}  {m['title']}"
                     + (f"\n          {m['detail']}" if m["detail"] else ""))
    if not marks:
        lines.append("   nothing")
    lines += ["", "ALL CHECKS   (+ right, ! look, !! wrong, ? not checked, - nothing to check)"]
    for c in story.checks:
        shown = story.item(f"check:{c.id}") or {}
        lines.append(f"{_MARK.get(c.state, '  ')} {shown.get('title')}: "
                     f"{shown.get('says') or '…'}")
    lines += ["", "THE CONVERSATION"]
    did = [x for x in story.items_of("did")]
    for x in (d for d in did if d["turn"] < 0):
        lines.append(f"      · {x['title']}")
    for t in story.turns:
        who = story.tutor if t.who == "tutor" else "Learner"
        lines.append(f"{clock(t.at - start)}  {who}: {t.text}")
        for x in (d for d in did if d["turn"] == t.n):
            lines.append(f"      · {x['title']}" + (f" ({x['why']})" if x.get("why") else ""))
    return "\n".join(lines) + "\n"
