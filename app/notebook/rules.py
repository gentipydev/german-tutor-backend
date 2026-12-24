"""What a learner sees of what Nico's Brain wrote (NOTEBOOK_HANDOFF.md, Part 2).
Pure functions over the plain rows repository.py reads, so every rule here is
tested without a database.

- Only patterns worth pointing out at the learner's level, never `other.misc`.
- Only corrections the analyzer was sure of (confidence >= SURE) and the
  review kept, and only once the review is done.
- A conversation's review is `done`, still to come (`reviewing`), or not
  coming (`none`): the brain was off, it was too short, or it gave up.
- "Mastered" takes speaking (the stricter rule of app/brain/mastery.py) and
  practice (app/grammar/practice.py) at A0 to A2, for an app that follows the
  grammar path: it passes `practised`, what the learner has practised of each
  rule. An app from before, and every learner above A2, sees the old count:
  three clean conversations (`practised` None)."""

import base64
import binascii
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from app.brain.catalog import CATALOG, OTHER, worth_pointing_out
from app.brain.mastery import GRAMMAR_LEVELS, OVER_DAYS, holds, mastered, standing
from app.brain.memory import CLEAN_TO_RESOLVE, _weight
from app.brain.repository import MAX_ATTEMPTS, STUCK_AFTER, SURE
from app.grammar.practice import NONE, RulePractice
from app.learners.schemas import CefrLevel
from app.notebook.marks import locate, utf16
from app.notebook.repository import (
    JUST_ENDED,
    REVIEWING_WINDOW,
    Conversation,
    Conversations,
    FindingRow,
    MistakeRow,
    Overview,
    SavedWordRow,
    SessionRow,
    TurnRow,
    Words,
)
from app.notebook.schemas import (
    ConversationDetail,
    ConversationItem,
    ConversationPage,
    ConversationWord,
    Example,
    Latest,
    Mark,
    Mastery,
    NotebookOverview,
    Pattern,
    PatternRef,
    Practice,
    Stats,
    Status,
    Turn,
    WordItem,
    WordPage,
)
from app.tutor.registry import NICO, TutorId

HELP_LEVELS = frozenset({CefrLevel.A0, CefrLevel.A1})
MAX_EXAMPLES = 5


# ---- Conversations ----------------------------------------------------------------

def status_of(s: SessionRow, now: datetime) -> Status:
    """`none` while they still write (its review comes once it is over);
    `reviewing` while the review is under way or will be tried again (the
    sweep retries up to MAX_ATTEMPTS, app/brain/repository.py)."""
    if s.status == "done":
        return "done"
    if s.written and s.ended_at is None:
        return "none"
    if s.status == "pending":  # left pending by a review cut off on its last try
        return "reviewing" if s.attempts < MAX_ATTEMPTS else "none"
    if s.status == "running":
        alive = s.analysis_at is not None and s.analysis_at > now - STUCK_AFTER
        return "reviewing" if alive or s.attempts < MAX_ATTEMPTS else "none"
    if s.status == "failed" and s.attempts < MAX_ATTEMPTS:
        return "reviewing"
    return "none"  # the brain was off (NULL), too short (skipped), or given up


def reviewing_now(recent: Iterable[SessionRow], now: datetime) -> bool:
    """Whether the app should look again soon: a conversation that ended
    minutes ago is being reviewed. One with no end yet counts only while its
    last turn is fresh (the call has just ended and its end isn't written
    yet); a session whose server died never does, so the app never keeps
    asking for hours."""
    def open_review(s: SessionRow) -> bool:
        if s.status not in ("pending", "running") or status_of(s, now) != "reviewing":
            return False
        if s.ended_at is not None:
            return s.ended_at >= now - REVIEWING_WINDOW
        return s.last_turn_at is not None and s.last_turn_at >= now - JUST_ENDED
    return any(open_review(s) for s in recent)


def minutes_of(s: SessionRow) -> int:
    if s.billed_seconds is not None:
        return round(s.billed_seconds / 60)
    if s.ended_at is not None:
        return max(0, round((s.ended_at - s.started_at).total_seconds() / 60))
    return 0


def recap_of(s: SessionRow, status: Status) -> tuple[str | None, str | None]:
    """The learner's recap shows once the review is done."""
    if status != "done":
        return None, None
    return s.recap_de or None, s.recap_en or None


# ---- Patterns ---------------------------------------------------------------------

def shown(key: str | None, level: CefrLevel) -> bool:
    return bool(key) and key != OTHER and worth_pointing_out(key, level)


def english(description: str) -> str:
    return description[:1].upper() + description[1:]


Practised = Mapping[str, RulePractice] | None


def strict(level: CefrLevel, practised: Practised) -> bool:
    """Whether the stricter "mastered" is shown: at A0 to A2, to an app that
    follows the grammar path. Everyone else sees the row as it stands."""
    return practised is not None and level in GRAMMAR_LEVELS


def as_shown(m: MistakeRow, level: CefrLevel, practised: Practised) -> MistakeRow:
    """The row with the status it is shown with. The stricter one goes by the
    evidence, and takes practice as well: mastered in speaking and not practised
    enough, it is still getting better. (What was mastered before evidence was
    kept keeps its mark.)"""
    if not strict(level, practised):
        return m
    status = standing(m)
    if status == "resolved" and m.resolved_at is not None \
            and not practised.get(m.key, NONE).enough:
        status = "improving"
    return replace(m, status=status)


def mastery_of(m: MistakeRow, practice: RulePractice) -> Mastery:
    """How far it is, at A0 to A2."""
    rule, spoken = OVER_DAYS, mastered(m)
    days, uses = ((min(m.clean_days, rule.days), min(m.clean_uses, rule.uses))
                  if holds(m) else (0, 0))
    if not spoken and (days, uses) == (rule.days, rule.uses):
        days -= 1  # enough of both, but within a week: one more day
    return Mastery(days=days, days_needed=rule.days, uses=uses, uses_needed=rule.uses,
                   spoken=spoken, practised=practice.enough)


def pattern_of(m: MistakeRow, mastery: Mastery | None = None) -> Pattern:
    p = CATALOG[m.key]
    examples = [Example(said=e["said"], correct=e["correct"])
                for e in reversed(m.examples)
                if isinstance(e, dict) and e.get("said") and e.get("correct")]
    return Pattern(
        key=m.key, label_de=p.label_de, description_de=p.description_de,
        description_en=english(p.description), status=m.status,
        occurrences=m.occurrences, sessions_seen=m.sessions_seen,
        correct_uses=m.correct_uses, clean_sessions=m.clean_sessions,
        last_seen_at=m.last_seen_at, examples=examples[:MAX_EXAMPLES], mastery=mastery,
    )


def practice_of(mistakes: Iterable[MistakeRow], level: CefrLevel, now: datetime,
                practised: Practised = None) -> Practice:
    """Three groups: being practised, most important first (how often,
    halved every two weeks since last seen, as Nico's own memory ranks
    them); getting better, last seen first; mastered, last change first."""
    rows = {m.key: m for m in mistakes if shown(m.key, level)}
    mine = [as_shown(m, level, practised) for m in rows.values()]

    def pattern(m: MistakeRow) -> Pattern:
        if not strict(level, practised):
            return pattern_of(m)
        return pattern_of(m, mastery_of(rows[m.key], practised.get(m.key, NONE)))

    practising = sorted((m for m in mine if m.status == "active"),
                        key=lambda m: (-_weight(m, now), m.key))
    improving = sorted((m for m in mine if m.status == "improving"),
                       key=lambda m: (m.last_seen_at, m.key), reverse=True)
    done = sorted((m for m in mine if m.status == "resolved"),
                  key=lambda m: (since(m, level, practised), m.key), reverse=True)
    return Practice(
        practising=[pattern(m) for m in practising],
        improving=[pattern(m) for m in improving],
        mastered=[pattern(m) for m in done],
    )


def since(m: MistakeRow, level: CefrLevel, practised: Practised) -> datetime:
    """When a mastered pattern last changed, for whoever sees it: by the
    evidence when it was mastered, by the old count its last clean conversation.
    (`updated_at` moves with either.)"""
    at = m.resolved_at if strict(level, practised) else m.counted_at
    return at or m.updated_at


def ref(key: str) -> PatternRef:
    return PatternRef(key=key, label_de=CATALOG[key].label_de)


def just_mastered(mistakes: Iterable[MistakeRow], level: CefrLevel,
                  latest: SessionRow | None, practised: Practised = None) -> list[PatternRef]:
    """Patterns the latest finished review resolved (`latest`: the newest
    reviewed conversation). A pattern resolved earlier is written again by
    every later clean session (its clean_sessions keeps counting): only the
    third clean session resolves it. By the evidence the row says when it
    was."""
    if latest is None:
        return []

    def now(m: MistakeRow) -> bool:
        if since(m, level, practised) < latest.started_at:
            return False
        return (m.resolved_at is not None if strict(level, practised)
                else m.clean_sessions == CLEAN_TO_RESOLVE)

    done = [m for m in (as_shown(m, level, practised) for m in mistakes)
            if shown(m.key, level) and m.status == "resolved" and now(m)]
    return [ref(m.key) for m in sorted(done, key=lambda m: m.key)]


def whose(tutor: TutorId) -> TutorId | None:
    """The tutor the app names beside a conversation or a word; None for Nico
    (schemas.Whose)."""
    return None if tutor == NICO.id else tutor


# ---- Overview ---------------------------------------------------------------------

def overview_of(data: Overview, level: CefrLevel, now: datetime,
                name: str | None = None, practised: Practised = None) -> NotebookOverview:
    practice = practice_of(data.mistakes, level, now, practised)
    latest = None
    if data.latest is not None:
        s = data.latest
        status = status_of(s, now)
        recap_de, recap_en = recap_of(s, status)
        latest = Latest(id=s.id, started_at=s.started_at, minutes=minutes_of(s),
                        status=status, recap_de=recap_de, recap_en=recap_en,
                        tutor=whose(s.tutor), written=s.written)
    return NotebookOverview(
        name=name,
        level=level,
        help=level in HELP_LEVELS,
        stats=Stats(
            conversations=data.conversations, minutes=round(data.seconds / 60),
            words=data.words, saved=data.saved,
            practising=len(practice.practising), improving=len(practice.improving),
            mastered=len(practice.mastered),
        ),
        latest=latest,
        just_mastered=just_mastered(data.mistakes, level, data.latest_done, practised),
        up_next=ref(practice.practising[0].key) if practice.practising else None,
        reviewing=reviewing_now(data.recent, now),
    )


# ---- Words ------------------------------------------------------------------------

def words_page(data: Words, limit: int,
               topics: Mapping[str, str] | None = None) -> WordPage:
    """`topics`: each topic's German title by its id, for a word that
    belongs to one."""
    topics = topics or {}
    rows = data.rows[:limit]
    items = [
        WordItem(
            id=w.id, lemma=w.lemma, article=w.article, pos=w.pos, gloss=w.gloss,
            source=w.source if w.source in ("taught", "asked", "saved", "topic")
            else "taught",
            topic_id=w.topic_id if w.topic_id in topics else None,
            topic_title=topics.get(w.topic_id) if w.topic_id else None,
            saved=w.saved_at is not None, saved_at=w.saved_at, times_seen=w.times_seen,
            first_seen_at=w.first_seen_at, last_seen_at=w.last_seen_at,
            new=data.latest_id is not None and w.first_session_id == data.latest_id,
            tutor=whose(w.tutor),
        )
        for w in rows
    ]
    more = len(data.rows) > limit
    return WordPage(items=items,
                    next=encode_cursor(rows[-1].last_seen_at, rows[-1].id) if more else None)


# ---- What a conversation shows ----------------------------------------------------

def shown_mistakes(findings: Iterable[FindingRow], level: CefrLevel,
                   status: Status) -> list[FindingRow]:
    """The corrections a learner sees: sure, kept by the review, at their
    level. Before the review is done `rejected` means nothing yet."""
    if status != "done":
        return []
    return [f for f in findings
            if f.kind == "mistake" and not f.rejected
            and (f.confidence or 0) >= SURE and shown(f.pattern_key, level)
            and f.payload.get("said") and f.payload.get("correct")]


def conversation_words(findings: Iterable[FindingRow], saved: Iterable[SavedWordRow],
                       status: Status) -> list[ConversationWord]:
    """The words Nico taught or was asked about (once the review kept them),
    then those saved during the conversation; each once."""
    words: dict[tuple[str, str], ConversationWord] = {}
    if status == "done":
        for f in sorted(findings, key=lambda f: (f.turn_seq, f.ord)):
            lemma = str(f.payload.get("lemma") or "").strip()
            if f.kind != "word" or f.rejected or not lemma:
                continue
            pos = str(f.payload.get("pos") or "other")
            source = f.payload.get("source")
            words.setdefault((lemma.lower(), pos), ConversationWord(
                lemma=lemma, article=f.payload.get("article") or None,
                gloss=f.payload.get("gloss") or None,
                source=source if source in ("taught", "asked") else "taught",
                turn_seq=f.turn_seq))
    for w in saved:
        key = (w.lemma.lower(), w.pos)
        if key in words:
            words[key] = words[key].model_copy(update={"source": "saved"})
        else:
            words[key] = ConversationWord(lemma=w.lemma, article=w.article,
                                          gloss=w.gloss, source="saved", turn_seq=None)
    return list(words.values())


def conversations_page(data: Conversations, level: CefrLevel, limit: int,
                       now: datetime) -> ConversationPage:
    rows = data.rows[:limit]
    items = []
    for s in rows:
        status = status_of(s, now)
        recap_de, recap_en = recap_of(s, status)
        mine = [f for f in data.findings if f.session_id == s.id]
        saved = [w for w in data.saved if w.session_id == s.id]
        items.append(ConversationItem(
            id=s.id, started_at=s.started_at, minutes=minutes_of(s), status=status,
            recap_de=recap_de, recap_en=recap_en,
            corrections=len(shown_mistakes(mine, level, status)),
            words=len(conversation_words(mine, saved, status)),
            tutor=whose(s.tutor), written=s.written,
        ))
    more = len(data.rows) > limit
    return ConversationPage(
        items=items,
        next=encode_cursor(rows[-1].started_at, rows[-1].id) if more else None)


def marks_of(turns: Iterable[TurnRow], findings: Collection[FindingRow],
             mistakes: Iterable[FindingRow]) -> list[Mark]:
    """The corrections (`mistakes`, of one conversation), each where its words were
    said, or under the exchange's first line, if the words aren't found there apart
    from marks already placed. Offsets are UTF-16 code units, as the app's strings
    count them."""
    said = {t.seq: t for t in turns if t.speaker == "learner"}
    exchanges = {f.turn_seq: f.payload.get("seqs") for f in findings
                 if f.kind == "exchange"}
    placed: dict[int, list[tuple[int, int]]] = {}
    marks = []
    for f in sorted(mistakes, key=lambda f: (f.turn_seq, f.ord)):
        seqs = exchanges.get(f.turn_seq)
        if not isinstance(seqs, list) or not seqs:
            seqs = [f.turn_seq]
        hit = locate(str(f.payload["said"]), [said[q] for q in seqs if q in said], placed)
        turn_seq, start, end = f.turn_seq, None, None
        if hit is not None:
            seq, a, b = hit
            placed.setdefault(seq, []).append((a, b))
            text = said[seq].text
            turn_seq, start, end = seq, utf16(text, a), utf16(text, b)
        p = CATALOG[f.pattern_key]
        marks.append(Mark(
            turn_seq=turn_seq, start=start, end=end,
            said=str(f.payload["said"]), correct=str(f.payload["correct"]),
            key=p.key, label_de=p.label_de, description_de=p.description_de,
            description_en=english(p.description),
            tutor_corrected=bool(f.payload.get("tutor_corrected")),
        ))
    return marks


def conversation_of(data: Conversation, level: CefrLevel, now: datetime) -> ConversationDetail:
    """One conversation: what was said, the corrections marked where they
    were said, and its words."""
    s = data.session
    status = status_of(s, now)
    recap_de, recap_en = recap_of(s, status)
    return ConversationDetail(
        id=s.id, started_at=s.started_at, minutes=minutes_of(s), status=status,
        recap_de=recap_de, recap_en=recap_en,
        turns=[Turn(seq=t.seq, speaker=t.speaker, text=t.text) for t in data.turns
               if t.speaker in ("tutor", "learner")],
        marks=marks_of(data.turns, data.findings,
                       shown_mistakes(data.findings, level, status)),
        words=conversation_words(data.findings, data.saved, status),
        tutor=whose(s.tutor), written=s.written,
    )


# ---- Cursors ----------------------------------------------------------------------

class BadCursor(ValueError):
    pass


def encode_cursor(at: datetime, id_: int | UUID) -> str:
    """Opaque to the app: base64url of "{iso}|{id}", without padding."""
    raw = f"{at.isoformat()}|{id_}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, id_type: type[int] | type[UUID]) -> tuple[datetime, int | UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        at_text, id_text = raw.rsplit("|", 1)
        at = datetime.fromisoformat(at_text)
        if at.tzinfo is None:
            raise ValueError("no offset")
        return at, id_type(id_text)
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError) as e:
        raise BadCursor(cursor) from e
