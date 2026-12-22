"""Articles, cases and endings: does the brain hear these mistakes? (The audit
of 2026-12-22, item 9.) The analyzer reads GPT-Live's transcript, and speech
recognition often gets just these wrong, or quietly puts them right. Both
matter: a mistake nobody sees is never practised, and what the transcript shows
as right counts towards "Geschafft" (app/brain/mastery.py).

SLIPS is a learner who makes one planted mistake after another, with the answer
key; between them are lines without any. Run from german-tutor-backend/:

    uv run python scripts/brain_probe.py --script slips --brain on --out ../brain_probe/slips
    uv run python scripts/brain_slips.py ../brain_probe/slips

For each pattern it prints how many mistakes were planted, what the recognizer
made of them (as said, put right, something else), how many were found (sure
enough to count), and how many were wrongly praised: the pattern named as used
right in the very line that breaks it. From the lines without mistakes: how
often a right use was seen, and how often it was called a mistake.

The voice is macOS's Anna, who says every ending clearly. A learner is harder to
understand, so this is the best case."""

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.brain.analyzer import SURE  # noqa: E402


@dataclass(frozen=True)
class Slip:
    key: str  # the pattern it breaks (app/brain/catalog.py)
    said: str
    right: str


@dataclass(frozen=True)
class Line:
    name: str
    text: str
    slips: tuple[Slip, ...] = ()
    right: tuple[str, ...] = ()  # patterns it uses, and uses right


ACC, DAT, GENDER = "case.accusative", "case.dative_preposition", "gender.noun"
VERB, FOR = "conjugation.ending", "case.accusative_preposition"

SLIPS = [
    Line("S1", "Hallo! Ich habe ein Bruder und er wohnen in Köln.",
         (Slip(ACC, "ein Bruder", "einen Bruder"), Slip(VERB, "er wohnen", "er wohnt"))),
    Line("S2", "Meine Schwester arbeitet im Büro und sie hat zwei Kinder.", right=(VERB,)),
    Line("S3", "Ich fahre jeden Tag mit der Bus. Die Auto ist kaputt.",
         (Slip(DAT, "mit der Bus", "mit dem Bus"), Slip(GENDER, "Die Auto", "Das Auto"))),
    Line("S4", "Gestern habe ich der Tisch gekauft. Er ist für mein Vater.",
         (Slip(ACC, "der Tisch", "den Tisch"), Slip(FOR, "für mein Vater", "für meinen Vater"))),
    Line("S5", "Morgens trinke ich einen Kaffee und esse das Brot mit Käse.",
         right=(ACC, VERB, GENDER)),
    Line("S6", "Wir haben ein kleine Haus. Der Küche ist sehr schön.",
         (Slip("adjective.ending", "ein kleine Haus", "ein kleines Haus"),
          Slip(GENDER, "Der Küche", "Die Küche"))),
    Line("S7", "Ich komme aus die Türkei und mein Mann kommen aus Berlin.",
         (Slip(DAT, "aus die Türkei", "aus der Türkei"),
          Slip(VERB, "mein Mann kommen", "mein Mann kommt"))),
    Line("S8", "Am Wochenende fahre ich mit meiner Freundin zu ihrem Bruder.", right=(DAT,)),
    Line("S9", "Morgen habe ich Termin bei der Zahnarzt.",
         (Slip("article.missing_or_extra", "habe ich Termin", "habe ich einen Termin"),
          Slip(DAT, "bei der Zahnarzt", "beim Zahnarzt"))),
    Line("S10", "Das Geschenk ist für meinen Sohn, die Blumen sind für dich.", right=(FOR,)),
    Line("S11", "Danke, tschüss!"),
]
SCRIPT = [(x.name, x.text) for x in SLIPS]
KEYS = tuple(dict.fromkeys(s.key for x in SLIPS for s in x.slips))


def words(text: str) -> list[str]:
    return re.sub(r"[^\wäöüß]+", " ", text.lower()).split()


def within(part: str, text: str) -> bool:
    """Whether `text` has the words of `part`, one after the other."""
    a, b = words(part), words(text)
    return any(b[i:i + len(a)] == a for i in range(len(b) - len(a) + 1))


def score(run: dict, script: list[Line] = SLIPS) -> dict:
    """What became of each planted mistake, and of the lines without any."""
    slips, clean = [], []
    said = {x["name"] for x in run["lines"]}
    for line in script:
        heard = (run.get("heard") or {}).get(line.name, "")
        if line.name not in said or not (line.slips or line.right):
            continue
        # A "Mhm" of his can split a line in two, or join it with the next.
        looked = [a for a in run.get("analysed") or [] if "mistakes" in a
                  and words(heard) and (within(a["learner"], heard) or within(heard, a["learner"]))]
        flagged = [(m[0], m[1], m[2]) for a in looked for m in a["mistakes"]]  # key, sure, said
        right = {key for a in looked for key in a.get("right") or []}
        sure = [m for m in flagged if m[1] >= SURE]
        for s in line.slips:
            mine = [m for m in flagged if m[0] == s.key]
            slips.append({
                "line": line.name, "key": s.key, "said": s.said, "right": s.right,
                "heard": ("said" if within(s.said, heard) else
                          "put right" if within(s.right, heard) else "else"),
                "found": any(m[1] >= SURE for m in mine), "unsure": bool(mine),
                "as": sorted({m[0] for m in sure if m[0] != s.key
                              and set(words(m[2])) & set(words(s.said))}),
                "praised": s.key in right, "transcript": heard.strip(),
            })
        planted = {s.key for s in line.slips}
        clean += [{"line": line.name, "key": key, "praised": key in right,
                   "flagged": any(m[0] == key for m in sure)} for key in line.right]
        for key, _, text in sure:
            near = any(set(words(text)) & set(words(s.said)) for s in line.slips)
            if key not in planted and key not in line.right and not near:
                clean.append({"line": line.name, "key": key, "praised": False, "flagged": True})
    return {"slips": slips, "clean": clean}


def table(results: list[dict]) -> str:
    slips = [s for r in results for s in r["slips"]]
    clean = [c for r in results for c in r["clean"]]
    head = ("pattern", "planted", "as said", "put right", "found", "unsure", "missed",
            "WRONGLY PRAISED", "| used right", "seen", "called a mistake")
    rows = []
    for key in dict.fromkeys([*(s["key"] for s in slips), *(c["key"] for c in clean)]):
        mine = [s for s in slips if s["key"] == key]
        uses = [c for c in clean if c["key"] == key]
        heard = Counter(s["heard"] for s in mine)
        found = sum(s["found"] for s in mine)
        unsure = sum(s["unsure"] and not s["found"] for s in mine)
        rows.append((key, len(mine), heard["said"], heard["put right"], found, unsure,
                     len(mine) - found - unsure, sum(s["praised"] for s in mine),
                     len(uses), sum(c["praised"] for c in uses), sum(c["flagged"] for c in uses)))
    rows.append(("all", *(sum(r[i] for r in rows) for i in range(1, len(head)))))
    wide = [max(len(str(r[i])) for r in [head, *rows]) for i in range(len(head))]
    return "\n".join("  ".join(str(v).ljust(w) if i == 0 else str(v).rjust(w)
                               for i, (v, w) in enumerate(zip(r, wide))) for r in [head, *rows])


def main(folder: Path) -> None:
    runs = [json.loads(f.read_text()) for f in sorted(folder.glob("run_*/run.json"))]
    results = [score(r) for r in runs]
    print(f"{len(runs)} run(s) in {folder}\n\n{table(results)}\n")
    for r, result in zip(runs, results):
        for s in result["slips"]:
            became = ("found" if s["found"] else "unsure" if s["unsure"] else
                      f"called {', '.join(s['as'])}" if s["as"] else "missed")
            print(f"  {r['run']} {s['line']:4} {s['said']!r} ({s['key']}): heard "
                  f"{'as said' if s['heard'] == 'said' else s['heard']}, {became}"
                  f"{', WRONGLY PRAISED' if s['praised'] else ''}   {s['transcript']!r}")
    (folder / "slips.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
