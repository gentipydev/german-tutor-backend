"""Working with pieces: the content in Supabase (catalog/AUTHORING.md,
catalog/IMPORT.md).

Commands that only read files:

    template TYPE [--v N]        print the type's template, ready to edit
    seed --name NAME             content/ changed: write the migration that puts the
                                 change into the database (only what changed, only the
                                 repo's rows, never one edited by hand)
    seed --check                 exit 1 if content/ and the snapshot differ (a seed is owed)
    app-data APP [--check]       write the app's test fixtures from the snapshot (APP: the
                                 app repo's folder): test/topics/topics.json and
                                 test/grammar/grammar.json (the sets as an app without
                                 X-Pieces gets them), test/pieces/topics.json and
                                 test/pieces/grammar.json (with each piece named), and
                                 test/pieces/grammar_v2.json (the scenes, and the sample
                                 delivery to practise with), and test/grammar/path.json
                                 (the grammar path)

Commands that talk to a database: say which with --db local (the local
Supabase, `supabase db start`) or --db hosted (DATABASE_URL of .env):

    check [--id ID … | --batch B | --all]
                                 run the checks and write the reports: one piece, a
                                 batch, everything, or (plain) what is new or changed
    import FILE.jsonl --batch NAME [--dry-run]
                                 the door for the content pipeline: validates, finds
                                 duplicates, inserts drafts. Never publishes.
    deliver FOLDER [--dry-run] [--publish] [--update]
                                 a whole delivery of the content pipeline (its manifest.json
                                 and files): imports and checks every file; --publish also
                                 publishes what passed; --update takes the new content of
                                 pieces delivered before
    publish --batch B | --id ID …
                                 publish the drafts that pass their check
    retire --id ID [--force]     take a piece off the air for good
    export                       write every piece, topic and grammar card (all owners) into
                                 content/snapshot/, to back up and to read changes in git
    usage                        which type versions are used, by how many pieces
    conflicts [--take-repo ID | --keep-mine ID]
                                 repo rows edited by hand, which the seed skipped (ID: a
                                 piece's id; for --take-repo also topic:ID or card:PATTERN)

The backend checks what is new or changed by itself every minute; `check`
is for not waiting, and for reading the reports in a terminal."""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.pieces import tools  # noqa: E402
from app.pieces.catalog import catalog  # noqa: E402

LOCAL = "postgresql+asyncpg://postgres:postgres@127.0.0.1:54322/postgres"
NEEDS_DB = {"check", "import", "deliver", "publish", "retire", "export", "usage", "conflicts"}


def store_for(db: str):
    """The piece store on the database named: `local` or `hosted`."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.pieces.store import SqlPieceStore

    if db == "local":
        url, args = LOCAL, {}
    else:
        from app.core.config import get_settings

        url = get_settings().async_database_url
        # Supabase's pooler: no prepared statements kept between statements.
        args = {"statement_cache_size": 0}
    engine = create_async_engine(url, poolclass=NullPool, connect_args=args)
    return SqlPieceStore(async_sessionmaker(
        engine.execution_options(isolation_level="READ COMMITTED"), expire_on_commit=False))


async def checker_of(store):
    """The checker for a script: the catalog, the brain's patterns, the
    grammar cards, the nouns known; the licences of the server's settings
    when they can be read, else the catalog's default."""
    from app.brain.catalog import CATALOG
    from app.pieces.content import repo_cards
    from app.pieces.service import Checker, lexicon_of

    try:
        from app.core.config import get_settings

        allowed = tuple(get_settings().allowed_licences) or None
    except Exception:
        allowed = None
    known = catalog()
    lexicon = await lexicon_of(known, store) if store is not None else {
        noun: articles for noun, articles in known.nouns().items()}
    return Checker(catalog=known,
                   patterns={k: (p.min_level.value if p.min_level else None)
                             for k, p in CATALOG.items()},
                   # The cards that are live there; without a database (the
                   # seed), the repo's own.
                   cards=frozenset(await store.live_cards() if store is not None
                                   else (c.pattern_key for c in repo_cards())),
                   lexicon=lexicon, allowed_licences=allowed, spelling=known.words())


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["template", "check", "import", "deliver", "export",
                                       "usage", "publish", "retire", "conflicts", "seed", "app-data"])
    p.add_argument("target", nargs="?", help="template: the type; import: the file; deliver: "
                                             "the folder; app-data: the app repo's folder")
    p.add_argument("--db", choices=["local", "hosted"],
                   help="which database (needed by every command that talks to one)")
    p.add_argument("--v", type=int, help="template: the version (default: the newest)")
    p.add_argument("--id", action="append", help="a piece's id (may be given several times)")
    p.add_argument("--batch", help="a batch's name")
    p.add_argument("--all", action="store_true", help="check: everything")
    p.add_argument("--dry-run", action="store_true", help="import, deliver: write nothing")
    p.add_argument("--publish", action="store_true",
                   help="deliver: publish what passed its check")
    p.add_argument("--update", action="store_true",
                   help="deliver: take the new content of pieces delivered before")
    p.add_argument("--force", action="store_true",
                   help="retire: even if a topic needs the piece")
    p.add_argument("--name", help="seed: the migration's name (content_<name>)")
    p.add_argument("--check", action="store_true",
                   help="seed, app-data: change nothing; exit 1 if something is owed")
    p.add_argument("--take-repo", metavar="ID", help="conflicts: the repo's version wins")
    p.add_argument("--keep-mine", metavar="ID",
                   help="conflicts: the database's version goes into content/")
    return p


async def run(args) -> int:
    known = catalog()
    if args.command == "template":
        if not args.target:
            print("template: which type? " + ", ".join(sorted(t.type for t in known.types())))
            return 2
        print("\n".join(tools.template(known, args.target, args.v)))
        return 0
    if args.command == "seed":
        code, said = tools.seed_migration(await checker_of(None), args.name or "",
                                          check_only=args.check)
        print("\n".join(said))
        return code
    if args.command == "app-data":
        if not args.target:
            print("app-data: give the app repo's folder")
            return 2
        files = {
            Path(args.target) / "test" / "topics" / "topics.json": tools.app_topics(),
            Path(args.target) / "test" / "pieces" / "topics.json": tools.app_pieces(known),
            Path(args.target) / "test" / "grammar" / "grammar.json": tools.app_grammar(),
            Path(args.target) / "test" / "pieces" / "grammar.json":
                tools.app_grammar_pieces(known),
            Path(args.target) / "test" / "pieces" / "grammar_v2.json":
                tools.app_grammar_v2(known),
            Path(args.target) / "test" / "grammar" / "path.json": tools.app_path(),
        }
        if args.check:
            stale = [p for p, text in files.items()
                     if not p.exists() or p.read_text(encoding="utf-8") != text]
            print("the app's test topics match the snapshot" if not stale else
                  "out of date: " + ", ".join(map(str, stale))
                  + ": run scripts/pieces.py app-data")
            return 1 if stale else 0
        for path, text in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path}")
        return 0
    if args.db is None:
        print(f"{args.command}: say which database: --db local or --db hosted")
        return 2
    store = store_for(args.db)
    if args.command == "usage":
        said = await tools.usage(store, known)
    elif args.command == "export":
        said = await tools.export(store)
    elif args.command == "retire":
        if not args.id or len(args.id) != 1:
            print("retire: one --id")
            return 2
        said = await tools.retire(store, args.id[0], args.force)
    elif args.command == "conflicts":
        said = await tools.conflicts(store, known, take_repo=args.take_repo,
                                     keep_mine=args.keep_mine)
    else:
        checker = await checker_of(store)
        if args.command == "check":
            said = await tools.check(store, checker, ids=args.id, batch=args.batch,
                                     everything=args.all)
        elif args.command == "publish":
            said = await tools.publish(store, checker, batch=args.batch, ids=args.id)
        elif args.command == "deliver":
            if not args.target:
                print("deliver: which folder?")
                return 2
            code, said = await tools.deliver(store, checker, Path(args.target),
                                             publish_too=args.publish, update=args.update,
                                             dry_run=args.dry_run)
            print("\n".join(said))
            return code
        else:  # import
            if not args.target or not args.batch:
                print("import: FILE.jsonl --batch NAME")
                return 2
            lines = Path(args.target).read_text(encoding="utf-8").splitlines()
            said = await tools.import_file(store, checker, lines, args.batch,
                                           dry_run=args.dry_run)
    print("\n".join(said))
    return 0


def main() -> int:
    return asyncio.run(run(parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
