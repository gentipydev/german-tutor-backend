"""What `scripts/pieces.py` does, command by command. Each takes the store
(a database), the catalog and the folders it reads or writes, and returns
the lines it says: the script only parses arguments and prints.

Nothing here publishes by itself except `publish`, and nothing touches a
row of another owner's than it says (catalog/AUTHORING.md, IMPORT.md)."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.pieces import importer, seed, snapshot
from app.pieces.catalog import Catalog
from app.pieces.content import ROOT as CONTENT
from app.pieces.content import RepoCard, RepoTopic, load, load_cards
from app.pieces.service import Checker, check_rows
from app.pieces.store import SqlPieceStore

Json = dict[str, Any]
SNAPSHOT = CONTENT / "snapshot"
MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


# ---- template, usage ------------------------------------------------------------------

def template(catalog: Catalog, type_: str, v: int | None = None) -> list[str]:
    versions = sorted(key[1] for key in catalog.versions if key[0] == type_)
    if not versions:
        names = ", ".join(sorted({t.type for t in catalog.versions.values()}))
        return [f"no type {type_}: the catalog has {names}"]
    found = catalog.get(type_, v or versions[-1])
    if found is None:
        return [f"{type_} has the versions {versions}"]
    return [json.dumps(found.template, ensure_ascii=False, indent=2)]


async def usage(store: SqlPieceStore, catalog: Catalog) -> list[str]:
    """Which type versions are used, by how many pieces, live or not."""
    rows = await store.rows(
        "select t.type, t.v, t.status, count(p.id) as pieces, "
        "count(p.id) filter (where p.status = 'published') as published, "
        "count(l.id) as live, count(p.id) filter (where p.status = 'draft') as drafts, "
        "count(distinct c.topic_id) as topics "
        "from public.piece_types t "
        "left join public.pieces p on p.type = t.type and p.v = t.v "
        "left join public.pieces_live l on l.id = p.id "
        "left join public.topic_pieces c on c.piece_id = p.id "
        "where t.category <> 'composition' group by t.type, t.v, t.status "
        "order by t.type, t.v")
    out = [f"{'type':<22}{'status':<12}{'pieces':>7}{'published':>10}{'live':>6}"
           f"{'drafts':>7}{'topics':>7}"]
    for r in rows:
        out.append(f"{r['type'] + '@' + str(r['v']):<22}{r['status']:<12}{r['pieces']:>7}"
                   f"{r['published']:>10}{r['live']:>6}{r['drafts']:>7}{r['topics']:>7}")
    unused = [f"{r['type']}@{r['v']}" for r in rows if r["pieces"] == 0]
    if unused:
        out.append(f"used by no piece: {', '.join(unused)}")
    out.append("A version may be retired only when no piece uses it AND no app in use can "
               "only draw it (the apps' X-Pieces; the database doesn't know them).")
    missing = sorted(set(t.name for t in catalog.types())
                     - {f"{r['type']}@{r['v']}" for r in rows})
    if missing:
        out.append(f"in catalog/ but not in piece_types (push its migration): "
                   f"{', '.join(missing)}")
    return out


# ---- check, publish, retire -----------------------------------------------------------

async def _problems(store: SqlPieceStore, where: str = "", **params) -> list[str]:
    rows = await store.rows(
        "select id, type, status, why, errors, warnings from public.pieces_problems "
        f"where status <> 'retired' {where} order by id", **params)
    out, ready = [], 0
    for r in rows:
        if r["why"].startswith("A draft with no errors"):
            ready += 1  # said once, below
            continue
        out.append(f"  {r['id']} ({r['type']}, {r['status']}): {r['why']}")
        for e in (r["errors"] or [])[1:]:
            out.append(f"      also: {e['message']}")
    if ready:
        out.append(f"  {ready} drafts have no errors: ready to publish")
    return out


async def check(store: SqlPieceStore, checker: Checker, *, ids: list[str] | None = None,
                batch: str | None = None, everything: bool = False) -> list[str]:
    """Runs the checks and writes the reports: one piece, a batch,
    everything, or (none of these) what is new or changed."""
    async def work(db):
        if ids is None and batch is None and not everything:
            from app.pieces.service import check_all
            return await check_all(db, checker)
        pieces = await db.pieces(ids, batch)
        within = None if everything else [p["id"] for p in pieces]
        return await check_rows(db, checker, pieces, await db.topics(within),
                                await db.cards(within))

    done = await store.checking(work)
    if done is None:
        return ["another instance is checking right now; try again in a moment"]
    out = [f"checked {done.pieces} pieces ({done.pieces_refused} with errors), "
           f"{done.cards} grammar cards ({done.cards_refused}) and "
           f"{done.topics} topics ({done.topics_refused})"]
    if ids is not None:
        out += await _problems(store, "and id = any(:ids)", ids=ids)
    elif batch is not None:
        out += await _problems(store, "and batch = :batch", batch=batch)
    else:
        out += await _problems(store, "and status = 'published'")
        topics = await store.rows("select id, why from public.topics_problems "
                                  "where status = 'published' order by id")
        out += [f"  topic {t['id']}: {t['why']}" for t in topics]
        cards = await store.rows("select pattern_key, why from public.grammar_cards_problems "
                                 "where status = 'published' order by pattern_key")
        out += [f"  grammar card {c['pattern_key']}: {c['why']}" for c in cards]
    return out


async def publish(store: SqlPieceStore, checker: Checker, *, batch: str | None = None,
                  ids: list[str] | None = None) -> list[str]:
    """Publishes the drafts of a batch (or the pieces named) that pass their
    check; says which don't, and why."""
    if batch is None and not ids:
        return ["publish: name --batch or --id"]
    out = await check(store, checker, ids=ids, batch=batch)
    where, params = ("batch = :batch", {"batch": batch}) if batch is not None else (
        "id = any(:ids)", {"ids": ids})
    # (A bound piece without its topic can't be published: the database
    # would refuse the whole statement, so it is left out and stays a draft.)
    done = await store.write([(
        f"update public.pieces p set status = 'published' where {where} "
        "and status = 'draft' and checked_checksum = checksum "
        "and (check_report ->> 'ok')::boolean and (topic_id is not null or not exists ("
        "select 1 from public.piece_types t where t.type = p.type and t.v = p.v "
        "and t.meta ->> 'binding' = 'bound'))", params)])
    left = await store.rows(
        f"select id from public.pieces where {where} and status = 'draft' order by id",
        **params)
    out.append(f"published {done[0]}; left as drafts: {len(left)}")
    return out


async def retire(store: SqlPieceStore, piece_id: str, force: bool = False) -> list[str]:
    needed = await store.rows(
        "select c.topic_id from public.topic_pieces c where c.piece_id = :id "
        "and not c.optional", id=piece_id)
    if needed and not force:
        topics = ", ".join(r["topic_id"] for r in needed)
        return [f"{piece_id} is needed by {topics}: retiring it takes the topic off the air. "
                "Take it out of the topic first (topic_pieces), or say --force."]
    done = await store.write([("update public.pieces set status = 'retired' where id = :id",
                               {"id": piece_id})])
    return [f"retired {piece_id}" if done[0] else f"no piece {piece_id}"]


# ---- export, seed, conflicts ----------------------------------------------------------

async def snapshot_of(store: SqlPieceStore) -> snapshot.Snapshot:
    topics = await store.rows(
        "select id, position, level::text as level, title_de, title_en, blurb_de, blurb_en, "
        "drawing, minutes, course, status, owner, hand_edited, notes "
        "from public.topics order by id")
    composition = await store.rows(
        "select topic_id, position, piece_id, optional from public.topic_pieces "
        "order by topic_id, position")
    pieces = await store.rows(
        "select id, type, v, data, topic_id, level::text as level, tags, pattern_key, lemmas, "
        "status, owner, origin, source_url, source_title, licence, attribution, sources, "
        "external_id, batch, hand_edited, notes from public.pieces order by id")
    cards = await store.rows(
        "select pattern_key, position, rule_de, rule_en, status, owner, hand_edited, notes "
        "from public.grammar_cards order by pattern_key")
    card_composition = await store.rows(
        "select pattern_key, position, piece_id, role from public.grammar_card_pieces "
        "order by pattern_key, position")
    return snapshot.of_rows(topics, composition, pieces, cards, card_composition)


async def export(store: SqlPieceStore, root: Path = SNAPSHOT) -> list[str]:
    """Writes every piece, topic and grammar card (all owners) into
    content/snapshot/."""
    found = await snapshot_of(store)
    files = snapshot.write(root, found)
    return [f"wrote {len(found.topics)} topics, {len(found.cards)} grammar cards and "
            f"{len(found.pieces())} pieces ({len(found.loose)} in no topic or card) into "
            f"{files} files under {root}"]


def validated(topics: tuple[RepoTopic, ...], checker: Checker,
              cards: tuple[RepoCard, ...] = ()) -> list[str]:
    """What is wrong with the repo's content, by the same checks the
    database's rows get (errors; warnings are told too). A unit's grammar
    piece is held to the repo's own cards."""
    from dataclasses import replace

    out = []
    checker = replace(checker, cards=checker.cards | {c.pattern_key for c in cards})
    for card in cards:
        composition = [{"id": p.id, "type": p.type, "v": p.v, "data": p.data,
                        "role": p.role, "home": p.topic_id} for p in card.pieces]
        report = checker.card(card.fields, composition)
        out += [f"grammar {card.pattern_key}: {e['path']}: {e['message']}"
                for e in report["errors"]]
        out += [f"grammar {card.pattern_key}: warning: {w['path']}: {w['message']}"
                for w in report["warnings"]]
    for topic in topics:
        composition = [{"id": p.id, "type": p.type, "v": p.v, "data": p.data,
                        "optional": p.optional, "home": p.topic_id} for p in topic.pieces]
        report = checker.topic(topic.fields, composition)
        out += [f"{topic.id}: {e['path']}: {e['message']}" for e in report["errors"]]
        out += [f"{topic.id}: warning: {w['path']}: {w['message']}"
                for w in report["warnings"]]
    return out


def seed_migration(checker: Checker, name: str, *, content: Path = CONTENT,
                   snapshot_root: Path = SNAPSHOT, migrations: Path = MIGRATIONS,
                   check_only: bool = False, stamp: str | None = None) -> tuple[int, list[str]]:
    """Compares content/ with the snapshot and writes what changed as a new
    migration; then notes it in the snapshot. (exit code, what to say.)"""
    topics = load(content, checker.catalog)
    cards = load_cards(content)
    said = validated(topics, checker, cards)
    if any(": warning: " not in line for line in said):
        return 1, ["content/ has errors; nothing written:", *said]
    known = snapshot.read(snapshot_root)
    try:
        found = seed.changes(topics, known, cards)
    except ValueError as e:
        return 1, [str(e)]
    out = [] if check_only else list(said)  # the warnings, when a seed is written
    out += [f"conflict: the {c} was edited by hand in the database; the seed leaves it "
            "(scripts/pieces.py conflicts)" for c in found.conflicts]
    if not found.any:
        return 0, [*out, "content/ and the snapshot say the same: nothing to seed"]
    if check_only:
        return 1, [*out, f"a seed is owed: {found.summary()} "
                         "(scripts/pieces.py seed --name …)"]
    if not NAME.match(name):
        return 1, ["--name: lower case letters, digits and _ (it names the migration)"]
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    path = migrations / f"{stamp}_content_{name}.sql"
    changed = sorted({p["id"] for p in found.pieces} | set(found.retired)
                     | {t["id"] for t in found.topics} | {i for i, _ in found.composed}
                     | {c["pattern_key"] for c in found.cards}
                     | {k for k, _ in found.card_composed} | set(found.retired_cards))
    header = (
        f"-- Content: {name} ({datetime.now(UTC).date().isoformat()}).\n"
        f"-- {found.summary()}.\n"
        "--\n"
        "-- Written by scripts/pieces.py seed from content/: only what changed since the\n"
        "-- last seed, only rows whose owner is `repo`, never a row edited by hand (those\n"
        "-- are named in a warning as this runs). The rows are live at once: they were\n"
        "-- checked when this was written.\n"
        "--\n"
        "-- Changed: " + ", ".join(changed)[:1500] + "\n"
        "--\n"
        "-- Way back: check out content/ as it was before this change and run\n"
        "--   uv run python scripts/pieces.py seed --name undo_" + name + "\n"
        "-- which writes the migration that puts these rows back (a piece that was new\n"
        "-- is then retired, never deleted). Then\n"
        f"--   delete from supabase_migrations.schema_migrations where version = '{stamp}';\n"
        "-- is NOT needed: the undo is a migration of its own.\n\n")
    path.write_text(header + seed.sql(found, checker.stamp),
                    encoding="utf-8")
    snapshot.write(snapshot_root, seed.noted(known, topics, found, cards))
    return 0, [*out, f"wrote {path.name}: {found.summary()}",
               "content/snapshot/ now says what the database will hold once it is pushed"]


async def conflicts(store: SqlPieceStore, catalog: Catalog, *, content: Path = CONTENT,
                    take_repo: str | None = None,
                    keep_mine: str | None = None) -> list[str]:
    """The repo's rows that were edited by hand in the database (the seed
    skips them), with what differs from content/. `take_repo`: put a piece
    back to what content/ says. `keep_mine`: write the database's version
    of a piece into content/ (commit that). Either clears the mark."""
    topics = load(content, catalog)
    cards = load_cards(content)
    # Each piece of content/ with the file it is written in.
    wanted = {p.id: (f"topics/{t.id}.json", p) for t in topics for p in t.pieces} | {
        p.id: (f"grammar/{c.pattern_key}.json", p) for c in cards for p in c.pieces}
    whole = take_repo or keep_mine or ""
    if whole.startswith(("topic:", "card:")):
        # A topic's or a card's own fields and its pieces' order.
        if keep_mine:
            return ["--keep-mine takes a piece. For a topic or a card, write the change "
                    "into its file in content/ yourself, or take the repo's with --take-repo."]
        kind, _, key = whole.partition(":")
        found = seed.Changes()
        if kind == "topic":
            topic = next((t for t in topics if t.id == key), None)
            if topic is None:
                return [f"{key} isn't a topic of content/"]
            found.topics.append({k: topic.fields.get(k) for k in snapshot.TOPIC_FIELDS}
                                | {"position": topic.position})
            found.composed.append((topic.id, topic.composition()))
            clear = ("update public.topics set hand_edited = false where id = :key "
                     "and owner = 'repo'")
        else:
            card = next((c for c in cards if c.pattern_key == key), None)
            if card is None:
                return [f"{key} isn't a grammar card of content/"]
            found.cards.append({k: card.fields.get(k) for k in snapshot.CARD_FIELDS}
                               | {"position": card.position})
            found.card_composed.append((card.pattern_key, card.composition()))
            clear = ("update public.grammar_cards set hand_edited = false "
                     "where pattern_key = :key and owner = 'repo'")
        # The mark first (as the seed, told to take the row back), then the
        # seed's own statements for exactly this row.
        done = await store.write([(clear, {"key": key})], as_seed=True)
        if not done[0]:
            return [f"no repo {kind} {key} in the database"]
        statements = [(part, {}) for part in _statements(seed.sql(found))]
        await store.write(statements, as_seed=True)
        return [f"{kind} {key}: its fields and its pieces' order are back to what content/ "
                "says (pieces of yours that were in it are still there, outside it)"]
    if take_repo or keep_mine:
        piece_id = take_repo or keep_mine
        if piece_id not in wanted:
            return [f"{piece_id} isn't a piece of content/"]
        file, piece = wanted[piece_id]
        if take_repo:
            row = piece.row()
            done = await store.write([(
                "update public.pieces set v = :v, data = cast(:data as jsonb), level = :level, "
                "pattern_key = :pattern_key, lemmas = :lemmas, tags = :tags, "
                "status = 'published', hand_edited = false where id = :id and owner = 'repo'",
                row | {"data": json.dumps(row["data"], ensure_ascii=False)})], as_seed=True)
            return [f"{piece_id}: back to what content/ says" if done[0]
                    else f"no repo piece {piece_id} in the database"]
        mine = await store.rows("select data, v from public.pieces where id = :id",
                                id=piece_id)
        if not mine:
            return [f"no piece {piece_id} in the database"]
        path = content / file
        raw = json.loads(path.read_text(encoding="utf-8"))
        for entry in raw["pieces"]:
            if entry["id"] == piece_id:
                entry["data"], entry["v"] = mine[0]["data"], mine[0]["v"]
        path.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        await store.write([("update public.pieces set hand_edited = false where id = :id "
                            "and owner = 'repo'", {"id": piece_id})], as_seed=True)
        return [f"{piece_id}: content/{file} now holds the database's "
                "version (commit it); the mark is cleared"]
    pieces = await store.rows(
        "select id, type, v, data, status from public.pieces where owner = 'repo' "
        "and hand_edited order by id")
    edited_topics = await store.rows(
        "select id from public.topics where owner = 'repo' and hand_edited order by id")
    edited_cards = await store.rows(
        "select pattern_key from public.grammar_cards where owner = 'repo' and hand_edited "
        "order by pattern_key")
    if not pieces and not edited_topics and not edited_cards:
        return ["no conflicts: no repo row was edited by hand"]
    out = []
    for row in pieces:
        if row["id"] not in wanted:
            out.append(f"piece {row['id']}: edited by hand; content/ no longer has it")
            continue
        repo = wanted[row["id"]][1]
        keys = sorted(k for k in set(repo.data) | set(row["data"])
                      if repo.data.get(k) != row["data"].get(k))
        what = (f"differs in: {', '.join(keys)}" if keys else
                "its data is the same as content/" + (
                    f" (status {row['status']})" if row["status"] != "published" else ""))
        out.append(f"piece {row['id']}: edited by hand; {what}")
    out += [f"topic {t['id']}: its fields or its pieces' order were edited by hand"
            for t in edited_topics]
    out += [f"grammar card {c['pattern_key']}: its rule or its pieces' order were edited "
            "by hand" for c in edited_cards]
    out.append("for a piece: --take-repo ID (the repo's version wins) or --keep-mine ID "
               "(the database's version goes into content/)")
    if edited_topics or edited_cards:
        out.append("for a topic or a card: --take-repo topic:ID or --take-repo card:PATTERN "
                   "(its fields and its pieces' order as content/ says); to keep yours, "
                   "leave it: the seed doesn't touch it")
    return out


def _statements(block: str) -> list[str]:
    """A seed's SQL as single statements (the store runs them one by one):
    split at the semicolons that end a line, the `do $$ … $$;` block whole;
    the session settings are left out (the store says it is the seed)."""
    out, current, inside = [], [], False
    for line in block.splitlines():
        if line.startswith("--") or not line.strip():
            continue
        current.append(line)
        if line.startswith("do $$"):
            inside = True
        if inside:
            if line.startswith("end $$;"):
                inside = False
                out.append("\n".join(current))
                current = []
        elif line.rstrip().endswith(";"):
            out.append("\n".join(current))
            current = []
    return [s.rstrip().rstrip(";") for s in out if "set_config(" not in s]


# ---- import ---------------------------------------------------------------------------

def _slug(batch: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", batch.lower()).strip("-")[:30] or "batch"


# What an import writes of a row, and how each column is read from JSON.
_IMPORTED = (("type", "text"), ("v", "int"), ("data", "jsonb"), ("level", "public.cefr_level"),
             ("tags", "text[]"), ("lemmas", "text[]"), ("pattern_key", "text"),
             ("external_id", "text"), ("origin", "text"), ("licence", "text"),
             ("attribution", "text"), ("source_url", "text"), ("source_title", "text"),
             ("sources", "jsonb"), ("notes", "text"), ("batch", "text"))
_AT_ONCE = 200  # rows in one statement: a delivery of a thousand in a few round trips


def _imported_id(row: Json, batch: str) -> str:
    return f"i.{_slug(batch)}.{row['type']}.{importer.fingerprint(row['type'], row['data'])[:10]}"


def _insert_drafts(rows: list[Json], batch: str) -> list[tuple[str, Json]]:
    """The drafts of an import, as few statements as they fit in."""
    def column(name: str, kind: str) -> str:
        if kind == "text[]":
            return f"array(select jsonb_array_elements_text(r.row -> '{name}'))"
        if kind == "jsonb":
            # (JSON's null is no value.)
            return f"nullif(r.row -> '{name}', 'null'::jsonb)"
        return f"(r.row ->> '{name}')::{kind}"

    names = ", ".join(name for name, _ in _IMPORTED)
    values = ", ".join(column(name, kind) for name, kind in _IMPORTED)
    sql = (f"insert into public.pieces (id, {names}, owner, status) "
           f"select r.row ->> 'id', {values}, 'import', 'draft' "
           "from jsonb_array_elements(cast(:rows as jsonb)) as r (row) "
           "on conflict (id) do nothing")
    out = []
    for n in range(0, len(rows), _AT_ONCE):
        some = [{"id": _imported_id(row, batch)}
                | {name: row.get(name) for name, _ in _IMPORTED}
                for row in rows[n:n + _AT_ONCE]]
        out.append((sql, {"rows": json.dumps(some, ensure_ascii=False)}))
    return out


async def import_file(store: SqlPieceStore, checker: Checker, lines: list[str], batch: str,
                      *, dry_run: bool = False) -> list[str]:
    """Reads a file of pieces (catalog/IMPORT.md), and inserts those that
    pass as drafts (owner `import`). Never publishes."""
    existing = await store.rows("select id, type, data, external_id from public.pieces")
    found = importer.read(lines, batch, checker.catalog, existing, checker.context())
    out = [found.report()]
    if dry_run:
        return [*out, "dry run: nothing written"]
    done = await store.write(_insert_drafts(found.rows, batch)) if found.rows else []
    out.append(f"inserted {sum(done)} drafts (batch {batch}). Next: "
               f"scripts/pieces.py check --batch {batch}, look at them, then "
               f"scripts/pieces.py publish --batch {batch}")
    return out


# ---- a whole delivery -----------------------------------------------------------------

@dataclass(frozen=True)
class Delivery:
    """A folder the content pipeline wrote: `manifest.json` and the files it
    names, each one batch (catalog/IMPORT.md, "A delivery")."""

    name: str
    files: tuple[tuple[str, tuple[str, ...]], ...]  # (batch, its lines)
    retire: tuple[str, ...] = ()  # external ids to take off the air


def read_delivery(folder: Path) -> Delivery:
    """The delivery in `folder`; ValueError when it isn't whole: a file that
    is missing, or not the one the manifest was written for."""
    path = folder / "manifest.json"
    if not path.is_file():
        raise ValueError(f"no manifest.json in {folder}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    files = []
    for entry in raw["files"]:
        file = folder / entry["file"]
        if not file.is_file():
            raise ValueError(f"{entry['file']} is missing")
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"{entry['file']} isn't the file the manifest names (its sha256)")
        lines = tuple(line for line in data.decode("utf-8").splitlines() if line.strip())
        if len(lines) != entry["lines"]:
            raise ValueError(f"{entry['file']} has {len(lines)} lines, not {entry['lines']}")
        files.append((entry["batch"], lines))
    return Delivery(raw["name"], tuple(files), tuple(raw.get("retire", ())))


def changed_since(rows: list[Json], existing: list[Json]) -> list[tuple[str, Json]]:
    """Of a delivery's lines, those delivered before whose content is another
    now: (the piece's id, the new row). The same `external_id` is the same
    piece."""
    by_external = {p["external_id"]: p for p in existing if p.get("external_id")}
    out = []
    for row in rows:
        old = by_external.get(row.get("external_id"))
        if old is not None and old["owner"] == "import" and any(
                old.get(k) != row.get(k) for k in ("data", "level", "pattern_key")):
            out.append((old["id"], row))
    return out


async def deliver(store: SqlPieceStore, checker: Checker, folder: Path, *,
                  publish_too: bool = False, update: bool = False,
                  dry_run: bool = False) -> tuple[int, list[str]]:
    """A whole delivery, from its folder into the database: each file
    imported as drafts and checked; with `publish_too` those that passed go
    live. A piece delivered before is left as it is, unless `update` says to
    take its new content. (exit code, what to say.)"""
    try:
        found = read_delivery(folder)
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        return 1, [f"the delivery isn't whole: {e}; nothing written"]
    out, refused = [f"delivery {found.name}: {len(found.files)} files"], 0
    for batch, lines in found.files:
        existing = await store.rows(
            "select id, type, data, external_id, owner, level::text as level, pattern_key "
            "from public.pieces")
        read = importer.read(lines, batch, checker.catalog, existing, checker.context())
        refused += sum(bool(line.errors) for line in read.lines)
        changed = changed_since([line.row for line in read.lines
                                 if line.row is not None and not line.errors], existing)
        same = sum(line.duplicate_of is not None for line in read.lines) - len(changed)
        out.append(f"  {batch}: {len(read.lines)} lines: {len(read.rows)} new, {same} there "
                   f"already, {len(changed)} changed since, "
                   f"{sum(bool(line.errors) for line in read.lines)} refused")
        out += [f"    line {line.number}: refused: " + "; ".join(line.errors)
                for line in read.lines if line.errors]
        if changed and not update:
            out.append("    the changed ones stay as they are (--update takes the new content)")
        if dry_run:
            continue
        await store.write(_insert_drafts(read.rows, batch))
        if changed and update:
            await store.write([(
                "update public.pieces set data = cast(:data as jsonb), "
                "level = cast(:level as public.cefr_level), pattern_key = :pattern_key, "
                "tags = :tags, lemmas = :lemmas, licence = :licence, "
                "attribution = :attribution, sources = cast(:sources as jsonb) where id = :id",
                {"id": piece_id, "level": row["level"], "pattern_key": row["pattern_key"],
                 "tags": row["tags"], "lemmas": row["lemmas"], "licence": row["licence"],
                 "attribution": row["attribution"],
                 "data": json.dumps(row["data"], ensure_ascii=False),
                 "sources": json.dumps(row["sources"], ensure_ascii=False)
                 if row["sources"] is not None else None}) for piece_id, row in changed])
            # (A published piece is off the air until it is checked again.)
            out += ["    " + line for line in await check(store, checker,
                                                          ids=[i for i, _ in changed])][:1]
        said = await (publish if publish_too else check)(store, checker, batch=batch)
        out += ["    " + line.strip() for line in said]
    if found.retire and not dry_run:
        done = await store.write([(
            "update public.pieces set status = 'retired' where external_id = any(:ids) "
            "and owner = 'import' and status <> 'retired'", {"ids": list(found.retire)})])
        out.append(f"  retired {done[0]} that were rejected since")
    if dry_run:
        return int(refused > 0), [*out, "dry run: nothing written"]
    live = await store.rows(
        "select level::text as level, count(*) as n, count(distinct pattern_key) as rules "
        "from public.grammar_practice_live group by level order by level")
    out.append("live to practise: " + (", ".join(
        f"{r['level']} {r['n']} under {r['rules']} rules" for r in live) or "nothing yet"))
    if not publish_too:
        out.append("drafts only: look at them, then the same command with --publish")
    return int(refused > 0), out


# ---- the app's fixtures ---------------------------------------------------------------

def _repo_live(snapshot_root: Path):
    """The repo's published topics of the snapshot, as served: each step
    knowing its piece (its rev isn't in the snapshot: 1)."""
    from app.pieces.live import LiveTopic, PieceRef, shown_source
    from app.topics.schemas import TopicContent, format_of

    known = snapshot.read(snapshot_root)
    topics = sorted((t for t in known.topics.values()
                     if t["row"].get("owner") == "repo" and t["row"].get("status") == "published"),
                    key=lambda t: t["row"]["position"])
    out = []
    for topic in topics:
        pieces = [p for p in topic["pieces"] if p["row"].get("status") == "published"]
        fields = {k: v for k, v in topic.items() if k not in ("row", "pieces")}
        content = TopicContent.model_validate(fields | {
            "format": format_of([p["type"] for p in pieces]),
            "steps": [{**p["data"], "kind": p["type"]} for p in pieces]})
        out.append(LiveTopic(content, 1, tuple(
            PieceRef(p["id"], p["type"], p["v"], 1, p.get("optional", False),
                     shown_source(p["row"].get("licence"), p["row"].get("attribution")))
            for p in pieces)))
    return out


def app_topics(snapshot_root: Path = SNAPSHOT) -> str:
    """The app's test fixture test/topics/topics.json: the body of
    GET /v1/content/topics?v=3 for the repo's published topics, from the
    snapshot, as an app that sends no `X-Pieces` gets it."""
    from app.content.topics import course_body_of

    body = course_body_of([t.topic for t in _repo_live(snapshot_root)])
    return json.dumps(body.model_dump(mode="json"), ensure_ascii=False, indent=1) + "\n"


def app_pieces(catalog: Catalog, snapshot_root: Path = SNAPSHOT) -> str:
    """The app's test fixture test/pieces/topics.json: the same set as an
    app that draws every active type version of the catalog gets it, each
    step with its piece."""
    from app.content.topics import served_for

    can = frozenset(t.key for t in catalog.types()
                    if catalog.status(*t.key) != "retired")
    body = served_for(_repo_live(snapshot_root), can)
    return json.dumps(body, ensure_ascii=False, indent=1) + "\n"


def _practice_of(catalog: Catalog, folder: Path) -> dict[str, list[Json]]:
    """A delivery's exercises by the card they are offered under, as the rows
    they would be in the database."""
    out: dict[str, list[Json]] = {}
    for batch, lines in read_delivery(folder).files:
        for row in importer.read(lines, batch, catalog).rows:
            if "practice" in row["tags"] and row["pattern_key"]:
                out.setdefault(row["pattern_key"], []).append(
                    row | {"id": _imported_id(row, batch), "rev": 1})
    return out


def _repo_cards(snapshot_root: Path, practice: dict[str, list[Json]] | None = None):
    """The repo's published grammar cards of the snapshot, as served
    (`practice`: what there is to practise, by card)."""
    from app.grammar.cards import build_card

    known = snapshot.read(snapshot_root)
    cards = sorted((c for c in known.cards.values()
                    if c["row"].get("owner") == "repo" and c["row"].get("status") == "published"),
                   key=lambda c: c["row"]["position"])
    out = []
    for card in cards:
        built = build_card(
            {"pattern_key": card["pattern_key"], "rule_de": card["rule_de"],
             "rule_en": card["rule_en"], "rev": 1},
            [{"id": p["id"], "type": p["type"], "v": p["v"], "rev": 1, "data": p["data"],
              "role": p["role"], "licence": p["row"].get("licence"),
              "attribution": p["row"].get("attribution")}
             for p in card["pieces"] if p["row"].get("status") == "published"],
            (practice or {}).get(card["pattern_key"], ()))
        if built is not None:
            out.append(built)
    return out


def app_grammar(snapshot_root: Path = SNAPSHOT) -> str:
    """The app's test fixture test/grammar/grammar.json: the body of
    GET /v1/content/grammar for the repo's published cards, from the
    snapshot, as an app that sends no `X-Pieces` gets it."""
    from app.grammar.cards import content_of

    body = content_of([c.card for c in _repo_cards(snapshot_root)])
    return json.dumps(body.model_dump(mode="json", by_alias=True), ensure_ascii=False,
                      indent=1) + "\n"


def app_grammar_pieces(catalog: Catalog, snapshot_root: Path = SNAPSHOT) -> str:
    """test/pieces/grammar.json: the same set as an app that draws every
    active type version gets it, each example and exercise with its piece."""
    from app.grammar.cards import served_for

    can = frozenset(t.key for t in catalog.types() if catalog.status(*t.key) != "retired")
    return json.dumps(served_for(_repo_cards(snapshot_root), can), ensure_ascii=False,
                      indent=1) + "\n"


def app_grammar_v2(catalog: Catalog, delivery: Path | None = None,
                   snapshot_root: Path = SNAPSHOT) -> str:
    """test/pieces/grammar_v2.json: the set `grammar.v2` (GET
    /v1/content/grammar?v=2) as an app that draws every active type version
    gets it: with the scenes, the signs, and the exercises of a delivery to
    practise with (the sample in catalog/import/practice/)."""
    from app.grammar.cards import served_for

    can = frozenset(t.key for t in catalog.types() if catalog.status(*t.key) != "retired")
    practice = _practice_of(catalog, delivery or catalog.root / "import" / "practice")
    return json.dumps(served_for(_repo_cards(snapshot_root, practice), can, 2),
                      ensure_ascii=False, indent=1) + "\n"


def app_path() -> str:
    """test/grammar/path.json: the set `grammar.path` of the repo's own content,
    every card of it live."""
    from app.grammar.path import path_of
    from app.pieces.content import repo_cards, repo_topics

    body = path_of([t.live() for t in repo_topics()], {c.pattern_key for c in repo_cards()})
    return json.dumps(body, ensure_ascii=False, indent=1) + "\n"
