"""What a learner sees of what Nico's Brain wrote (NOTEBOOK_HANDOFF.md, Part 2).
Pure functions over the plain rows repository.py reads, so every rule here is
tested without a database.

- Only patterns worth pointing out at the learner's level. `other.misc`, a
  mistake without a rule of its own, is shown where it was said and nowhere else.
- Only corrections the analyzer was sure of (confidence >= SURE) or the review
  confirmed, none that the review rejected, and only once the review is done.
- A conversation's review is `done`, still to come (`reviewing`), or not
  coming (`none`): the brain was off, it was too short, or it gave up.
- "Mastered" takes speaking (the stricter rule of app/brain/mastery.py) and
  practice (app/grammar/practice.py) where the rules are learnt, at A0 to A2 and at
  B1 with the course, for an app that follows the grammar path (`Learning`). An app
  from before, and every learner above A2 without the course, sees the old count:
  three clean conversations (no `Learning`)."""

import base64
import binascii
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

from app.brain.catalog import CATALOG, OTHER, worth_pointing_out
from app.brain.mastery import MasteryRule, holds, mastered, old_mark, standing
from app.brain.memory import CLEAN_TO_RESOLVE, WordMemory, _weight
from app.brain.repository import MAX_ATTEMPTS, STUCK_AFTER, SURE
from app.core.course import BEGINNERS
from app.grammar.practice import NONE, RulePractice
from app.learners.schemas import CefrLevel
from app.notebook.clean import Line, clean, line_with
from app.notebook.example import place_of, sentence_with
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
    WordRow,
    Words,
    WordTalk,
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
from app.sessions.length import lasted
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
    return round((lasted(s.started_at, s.ended_at, s.billed_seconds) or 0) / 60)


def recap_of(s: SessionRow, status: Status) -> tuple[str | None, str | None]:
    """The learner's recap shows once the review is done."""
    if status != "done":
        return None, None
    return s.recap_de or None, s.recap_en or None


def titles_of(s: SessionRow, status: Status) -> dict[str, str | None]:
    """Its title comes with the recap. For the answers' `title_de` and `title_en`."""
    done = status == "done"
    return {"title_de": s.title_de if done else None, "title_en": s.title_en if done else None}


# ---- Patterns ---------------------------------------------------------------------

def shown(key: str | None, level: CefrLevel) -> bool:
    return bool(key) and key != OTHER and worth_pointing_out(key, level)


def english(description: str) -> str:
    return description[:1].upper() + description[1:]


@dataclass(frozen=True)
class Learning:
    """What the stricter "mastered" goes by: the evidence it takes in speaking, and what
    the learner has practised of each rule. None instead of one of these: everyone sees
    the row as it stands."""

    rule: MasteryRule
    practised: Mapping[str, RulePractice] = field(default_factory=dict)
    # The rules with a page; asked only of those that aren't learnt at A0 to A2.
    pages: Collection[str] = ()

    def enough(self, key: str) -> bool:
        """Whether they have practised a rule enough. One without a page can't be
        practised, so nothing is asked of it."""
        if CATALOG[key].min_level not in BEGINNERS and key not in self.pages:
            return True
        return self.practised.get(key, NONE).enough


def as_shown(m: MistakeRow, learning: Learning | None) -> MistakeRow:
    """The row with the status it is shown with. The stricter one goes by the
    evidence, and takes practice as well: mastered in speaking and not practised
    enough, it is still getting better. (What the old count mastered while no
    evidence was kept keeps its mark.)"""
    if learning is None:
        return m
    status = standing(m, learning.rule.came)
    if status == "resolved" and not old_mark(m, learning.rule.came) \
            and not learning.enough(m.key):
        status = "improving"
    return replace(m, status=status)


def mastery_of(m: MistakeRow, learning: Learning) -> Mastery:
    """How far it is, where the rules are learnt."""
    rule, spoken = learning.rule, mastered(m, learning.rule.came)
    days, uses = ((min(m.clean_days, rule.days), min(m.clean_uses, rule.uses))
                  if holds(m) else (0, 0))
    if not spoken and (days, uses) == (rule.days, rule.uses):
        days -= 1  # enough of both, but within a week: one more day
    return Mastery(days=days, days_needed=rule.days, uses=uses, uses_needed=rule.uses,
                   spoken=spoken, practised=learning.enough(m.key))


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
                learning: Learning | None = None) -> Practice:
    """Three groups: being practised, most important first (how often,
    halved every two weeks since last seen, as Nico's own memory ranks
    them); getting better, last seen first; mastered, last change first."""
    rows = {m.key: m for m in mistakes if shown(m.key, level)}
    mine = [as_shown(m, learning) for m in rows.values()]

    def pattern(m: MistakeRow) -> Pattern:
        return pattern_of(m, learning and mastery_of(rows[m.key], learning))

    practising = sorted((m for m in mine if m.status == "active"),
                        key=lambda m: (-_weight(m, now), m.key))
    improving = sorted((m for m in mine if m.status == "improving"),
                       key=lambda m: (m.last_seen_at, m.key), reverse=True)
    done = sorted((m for m in mine if m.status == "resolved"),
                  key=lambda m: (since(m, learning), m.key), reverse=True)
    return Practice(
        practising=[pattern(m) for m in practising],
        improving=[pattern(m) for m in improving],
        mastered=[pattern(m) for m in done],
    )


def since(m: MistakeRow, learning: Learning | None) -> datetime:
    """When a mastered pattern last changed, for whoever sees it: by the
    evidence when it was mastered, by the old count its last clean conversation.
    (`updated_at` moves with either.)"""
    at = m.resolved_at if learning is not None else m.counted_at
    return at or m.updated_at


def ref(key: str) -> PatternRef:
    return PatternRef(key=key, label_de=CATALOG[key].label_de)


def just_mastered(mistakes: Iterable[MistakeRow], level: CefrLevel,
                  latest: SessionRow | None,
                  learning: Learning | None = None) -> list[PatternRef]:
    """Patterns the latest finished review resolved (`latest`: the newest
    reviewed conversation). A pattern resolved earlier is written again by
    every later clean session (its clean_sessions keeps counting): only the
    third clean session resolves it. By the evidence the row says when it
    was."""
    if latest is None:
        return []

    def now(m: MistakeRow) -> bool:
        if since(m, learning) < latest.started_at:
            return False
        return (m.resolved_at is not None if learning is not None
                else m.clean_sessions == CLEAN_TO_RESOLVE)

    done = [m for m in (as_shown(m, learning) for m in mistakes)
            if shown(m.key, level) and m.status == "resolved" and now(m)]
    return [ref(m.key) for m in sorted(done, key=lambda m: m.key)]


def whose(tutor: TutorId) -> TutorId | None:
    """The tutor the app names beside a conversation or a word; None for Nico
    (schemas.Whose)."""
    return None if tutor == NICO.id else tutor


# ---- Overview ---------------------------------------------------------------------

def overview_of(data: Overview, level: CefrLevel, now: datetime,
                name: str | None = None,
                learning: Learning | None = None) -> NotebookOverview:
    practice = practice_of(data.mistakes, level, now, learning)
    latest = None
    if data.latest is not None:
        s = data.latest
        status = status_of(s, now)
        recap_de, recap_en = recap_of(s, status)
        latest = Latest(id=s.id, started_at=s.started_at, minutes=minutes_of(s),
                        status=status, **titles_of(s, status),
                        recap_de=recap_de, recap_en=recap_en,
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
        just_mastered=just_mastered(data.mistakes, level, data.latest_done, learning),
        up_next=ref(practice.practising[0].key) if practice.practising else None,
        reviewing=reviewing_now(data.recent, now),
    )


# ---- Words ------------------------------------------------------------------------

def _sentence(w: WordRow, talk: WordTalk | None) -> str | None:
    """A sentence to remember it by, from the conversation it came with."""
    if talk is None or not talk.clean_lines:
        return None
    word = WordMemory(w.lemma, w.pos, w.article, w.gloss)
    came_up = next((f.turn_seq for f in talk.findings if f.kind == "word"
                    and str(f.payload.get("lemma") or "").lower() == w.lemma.lower()), None)
    return sentence_with(word, [Line.of(x) for x in talk.clean_lines], came_up,
                         [str(f.payload.get("said") or "") for f in talk.findings
                          if f.kind == "mistake" and not f.rejected])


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
            talk_id=w.first_session_id if talk else None,
            talk_title=talk.title if talk else None, sentence=_sentence(w, talk),
        )
        for w in rows for talk in [data.talks.get(w.first_session_id)]
    ]
    more = len(data.rows) > limit
    return WordPage(items=items,
                    next=encode_cursor(rows[-1].last_seen_at, rows[-1].id) if more else None)


# ---- What a conversation shows ----------------------------------------------------

def shown_mistakes(findings: Iterable[FindingRow], level: CefrLevel,
                   status: Status) -> list[FindingRow]:
    """The corrections a learner sees: sure or confirmed by the review
    (`confirmed`, app/brain/review.py), kept by it, at their level. Before the
    review is done `rejected` means nothing yet."""
    if status != "done":
        return []
    return [f for f in findings
            if f.kind == "mistake" and not f.rejected
            and ((f.confidence or 0) >= SURE or f.payload.get("confirmed") is True)
            and (f.pattern_key == OTHER or shown(f.pattern_key, level))
            and f.payload.get("said") and f.payload.get("correct")]


def conversation_words(findings: Iterable[FindingRow], saved: Iterable[SavedWordRow],
                       status: Status) -> dict[tuple[str, str], ConversationWord]:
    """The words Nico taught or was asked about (once the review kept them),
    then those saved during the conversation; each once, by its lemma and its kind."""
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
    return words


def _with_place(kind: str, word: ConversationWord, lines: Sequence[Line]) -> ConversationWord:
    """With the line to go to for it: where it is said, or else where it came up."""
    seq = place_of(WordMemory(word.lemma, kind, word.article, word.gloss), lines, word.turn_seq)
    if seq is None and word.turn_seq is not None:
        seq = line_with(word.turn_seq, lines)
    return word.model_copy(update={"turn_seq": seq})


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
            **titles_of(s, status), recap_de=recap_de, recap_en=recap_en,
            corrections=len(shown_mistakes(mine, level, status)),
            words=len(conversation_words(mine, saved, status)),
            tutor=whose(s.tutor), written=s.written,
        ))
    more = len(data.rows) > limit
    return ConversationPage(
        items=items,
        next=encode_cursor(rows[-1].started_at, rows[-1].id) if more else None)


# In English, of a correction without a rule of its own: the catalogue's own words
# for it ("another mistake") are for the analyzer.
_OTHER_EN = "This is how German says it"


def lines_of(data: Conversation, mistakes: Iterable[FindingRow]) -> list[Line]:
    """What the page shows of what was said. A call reads like a dialogue: the
    version written after it (app/brain/clean_copy.py), or the one the rules make
    (app/notebook/clean.py). What was typed stands as it is."""
    if data.session.written:
        return [Line(t.seqs, t.speaker, t.text) for t in data.turns
                if t.speaker in ("tutor", "learner")]
    if data.clean_lines and data.turns:
        return [Line.of(x) for x in data.clean_lines]
    return clean(data.turns, [str(f.payload["said"]) for f in mistakes])


def marks_of(lines: Sequence[Line | TurnRow], findings: Collection[FindingRow],
             mistakes: Iterable[FindingRow]) -> list[Mark]:
    """The corrections (`mistakes`, of one conversation), each where its words were
    said, or under the exchange's first line, if the words aren't found there apart
    from marks already placed. Offsets are UTF-16 code units, as the app's strings
    count them."""
    said = {q: x for x in lines if x.speaker == "learner" for q in x.seqs}
    exchanges = {f.turn_seq: f.payload.get("seqs") for f in findings
                 if f.kind == "exchange"}
    placed: dict[int, list[tuple[int, int]]] = {}
    marks = []
    for f in sorted(mistakes, key=lambda f: (f.turn_seq, f.ord)):
        seqs = exchanges.get(f.turn_seq)
        if not isinstance(seqs, list) or not seqs:
            seqs = [f.turn_seq]
        theirs = list(dict.fromkeys(said[q] for q in seqs if q in said))
        hit = locate(str(f.payload["said"]), theirs, placed)
        turn_seq = theirs[0].seq if theirs else line_with(f.turn_seq, lines)
        start, end = None, None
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
            description_en=_OTHER_EN if p.key == OTHER else english(p.description),
            tutor_corrected=bool(f.payload.get("tutor_corrected")),
        ))
    return marks


def conversation_of(data: Conversation, level: CefrLevel, now: datetime) -> ConversationDetail:
    """One conversation: what was said, the corrections marked where they
    were said, and its words."""
    s = data.session
    status = status_of(s, now)
    recap_de, recap_en = recap_of(s, status)
    mistakes = shown_mistakes(data.findings, level, status)
    lines = lines_of(data, mistakes)
    return ConversationDetail(
        id=s.id, started_at=s.started_at, minutes=minutes_of(s), status=status,
        **titles_of(s, status), recap_de=recap_de, recap_en=recap_en,
        turns=[Turn(seq=x.seq, speaker=x.speaker, text=x.text) for x in lines],
        marks=marks_of(lines, data.findings, mistakes),
        words=[_with_place(kind, w, lines) for (_, kind), w in
               conversation_words(data.findings, data.saved, status).items()],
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
