"""The test suite for the talk itself: the same learners, the same questions, the same
table, before every change to the tutor's instructions or the live model. Run from
german-tutor-backend/:

    uv run python scripts/suite.py --out ../suite/main              what it would cost
    uv run python scripts/suite.py --out ../suite/main --go         runs it: costs money
    uv run python scripts/suite.py --score ../suite/main ../suite/next   the table again,
                                                    side by side, for nothing

A full run is seven talks, about 20 minutes with the real GPT-Live, one after the other.
Each plays through the real route, instructions, relay and brain (scripts/suite_run.py);
what the learners say and the answer key are in scripts/suite_talks.py; what counts as
interrupted, caught or justified is written at the top of scripts/suite_score.py.

  --talks pauses,jobs    only these: one question, one talk
  --runs N               each talk N times (for a rate)
  --tutor emma           who speaks (default: nico)
  --model gpt-live-1.2   another live model than LIVE_MODEL
  --can help             what else the app can do (with FEATURES=help)
  --whispers on          the coach's silent notes (default off, whatever .env says)
  --voices DIR           real learners, recorded with their consent, too
  --most 1.00            begins no further talk once this many dollars are used up

Runs into a folder that has some already are added to them, and scored together. It
needs a Mac (the voices) and a real OPENAI_API_KEY. The results are kept outside of the
repo: OUT/<talk>_<n>/ with the timeline and both voices, OUT/suite.md with the table and
everything worth reading."""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain_probe  # noqa: E402
import suite_run  # noqa: E402
import suite_score  # noqa: E402
import suite_talks as talks  # noqa: E402

from app.brain.llm import text_model_for  # noqa: E402
from app.core.config import get_settings  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
# His answer, the wait before it and the quiet after it, for each line; his greeting.
PER_LINE_S, GREETING_S = 11.0, 8.0


def seconds_of(talk: talks.Talk, sounds: list[talks.Sound]) -> float:
    """How long a talk will take, about."""
    if talk.week_s is not None:
        return talk.week_s
    speaking = sum(len(s.chunks) for s in sounds) / 10
    gaps = sum(s.say.gap for s in sounds) * suite_run.GAP_S
    return GREETING_S + speaking + PER_LINE_S * len(sounds) + gaps


def _next_folder(out: Path, talk: str) -> Path:
    n = 1
    while (out / f"{talk}_{n}").exists():
        n += 1
    return out / f"{talk}_{n}"


async def main(args: argparse.Namespace) -> int:
    if args.score:
        print(suite_score.written([Path(x) for x in args.score]))
        return 0
    out = Path(args.out).resolve()
    if out.is_relative_to(REPO):
        raise SystemExit("--out belongs outside of the repo")
    there = dict(talks.TALKS)
    if args.voices:
        there |= talks.real_talks(Path(args.voices))
    wanted = args.talks.split(",") if args.talks else [
        x for x in there if x != talks.HELP.name or "help" in args.can.split(",")]
    if unknown := [x for x in wanted if x not in there]:
        raise SystemExit(f"no talk {', '.join(unknown)}; there are {', '.join(there)}")
    settings = get_settings()
    settings = settings.model_copy(update={
        "live_model": args.model or settings.live_model,
        "brain_whispers": args.whispers == "on"})
    plan = [(there[name], [talks.voiced(there[name], x, out.parent / "voice")
                           for x in there[name].lines]) for name in wanted] * args.runs
    minutes = sum(seconds_of(talk, s) for talk, s in plan) / 60
    print(f"{len(plan)} talks with {settings.live_model}, about {minutes:.0f} minutes, "
          f"about ${minutes * brain_probe.LIVE_PER_MIN:.2f}")
    for talk, sounds in plan:
        print(f"  {talk.name}: {len(sounds)} lines, about "
              f"{seconds_of(talk, sounds) / 60:.1f} min")
    if not args.go:
        print("Nothing has run. With --go it does, and costs that.")
        return 0

    model, used, broke = text_model_for(settings), 0.0, 0
    for talk, sounds in plan:
        ahead = seconds_of(talk, sounds) / 60 * brain_probe.LIVE_PER_MIN
        if args.most is not None and used + ahead > args.most:
            print(f"${used:.2f} are used up: {talk.name} isn't run (--most {args.most})")
            continue
        folder = _next_folder(out, talk.name)
        print(f"{folder.name} ...", flush=True)
        run = await suite_run.one_talk(
            talk, sounds, folder, settings, model=model, tutor=args.tutor, can=args.can,
            voice=lambda say, talk=talk: talks.voiced(talk, say, out.parent / "voice"))
        run["key"] = [_key(s.say) for s in sounds]
        (folder / "run.json").write_text(
            json.dumps(run, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        used += run["cost_live_usd"]
        broken = suite_score.broke_off(run)
        broke += broken is not None
        print(f"  {run['model']} {len(run['lines'])} lines, {run['billed_seconds']} s"
              f"{', BROKE OFF: ' + broken if broken else ''}",
              flush=True)
        if not run["billed_seconds"] and run["route_error"]:
            print("The first word never came: is the OPENAI_API_KEY a real one?")
            break
    print(f"\n{suite_score.written([out])}\n\nMore in {out / 'suite.md'}")
    return 1 if broke else 0


def _key(say: talks.Say) -> dict:
    return {k: v for k, v in asdict(say).items() if k in ("name", "text", "slips", "arguable")}


def arguments() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default="../suite/run")
    p.add_argument("--go", action="store_true")
    p.add_argument("--score", nargs="+", metavar="DIR")
    p.add_argument("--talks", default="")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--tutor", choices=["nico", "emma"], default="nico")
    p.add_argument("--model", default="")
    p.add_argument("--can", default="")
    p.add_argument("--whispers", choices=["on", "off"], default="off")
    p.add_argument("--voices", default="")
    p.add_argument("--most", type=float, default=None)
    return p


if __name__ == "__main__":
    sys.exit(asyncio.run(main(arguments().parse_args())))
