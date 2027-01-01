"""Checking a piece, a topic or a grammar card: one implementation.

PURE: no database, no files, no network, none of the backend's models. Data
in, a report out, so the backend's periodic check, `scripts/pieces.py`, the
admin route, the tests and the content pipeline all run exactly this code.
What it needs from outside is passed in: a type's `schema` and `meta` (the
files of catalog/, read by app/pieces/catalog.py), and a `Context`.

Two layers, as catalog/README.md says:

- **structure**: the type's JSON Schema (draft-07), the same file the
  database's trigger gives to pg_jsonschema;
- **rules**: what a schema can't say. Each is named in the type's
  `meta.json` (a plain sentence and a severity: an `error` blocks, a
  `warning` only reports) and written here under the same name. Rules of
  scope `piece` look at one piece; rules of scope `composition` at a topic
  (or card) and its pieces together.

Rules run only on data whose structure is right: they may trust the shape.
"""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft7Validator, validators
from jsonschema.exceptions import ValidationError

SLOT = "___"  # a gap in a sentence
SCHEMA_RULE = "schema"  # the "rule" a structure error is reported under

Json = dict[str, Any]
Found = Iterable[tuple[str, str]]  # (where in the data, the detail)


# ---- Reports --------------------------------------------------------------------------

@dataclass(frozen=True)
class Issue:
    rule: str
    path: str  # where in the data ("words[2].article"); "" for the whole
    message: str  # plain words

    def as_dict(self) -> Json:
        return {"rule": self.rule, "path": self.path, "message": self.message}


@dataclass(frozen=True)
class Report:
    errors: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()

    @property
    def ok(self) -> bool:
        """Nothing that blocks (warnings may be there)."""
        return not self.errors

    def as_dict(self) -> Json:
        """As `check_report` holds it."""
        return {"ok": self.ok, "errors": [i.as_dict() for i in self.errors],
                "warnings": [i.as_dict() for i in self.warnings]}

    def __add__(self, other: "Report") -> "Report":
        return Report(self.errors + other.errors, self.warnings + other.warnings)

    def under(self, prefix: str) -> "Report":
        """The same, said about a part of something larger."""
        def moved(i: Issue) -> Issue:
            return Issue(i.rule, f"{prefix}{'.' if i.path else ''}{i.path}", i.message)
        return Report(tuple(map(moved, self.errors)), tuple(map(moved, self.warnings)))

    def rules(self) -> set[str]:
        """The rules that failed as errors."""
        return {i.rule for i in self.errors}


@dataclass(frozen=True)
class Context:
    """What a check may know beyond the data. Everything is optional: a rule
    that needs something absent doesn't run."""

    level: str | None = None  # the piece's or topic's level ("A1")
    # The brain's patterns: key -> the level it counts from (None: never).
    patterns: Mapping[str, str | None] | None = None
    # The patterns that have a live grammar card.
    cards: frozenset[str] | None = None
    # Nouns the catalog knows, each with the article(s) it takes.
    lexicon: Mapping[str, frozenset[str]] | None = None
    # Known German words, lower case (and names as written).
    spelling: frozenset[str] | None = None


# ---- Structure ------------------------------------------------------------------------

def _anchored(pattern: str) -> re.Pattern[str]:
    """Python's `$` also matches before a final newline; Postgres' and
    Dart's don't. `\\Z` makes all three agree."""
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + r"\Z"
    return re.compile(pattern)


def _pattern(validator, patrn, instance, schema):
    if validator.is_type(instance, "string") and not _anchored(patrn).search(instance):
        yield ValidationError(f"{instance!r} does not match {patrn!r}")


_Validator = validators.extend(Draft7Validator, {"pattern": _pattern})


def path_of(parts: Iterable[str | int]) -> str:
    out = ""
    for part in parts:
        out += f"[{part}]" if isinstance(part, int) else f"{'.' if out else ''}{part}"
    return out


def structure(schema: Json, data: Any) -> list[Issue]:
    """Where `data` leaves `schema`, in a stable order."""
    found = sorted(_Validator(schema).iter_errors(data),
                   key=lambda e: (path_of(e.absolute_path), e.message))
    return [Issue(SCHEMA_RULE, path_of(e.absolute_path), e.message) for e in found]


# ---- The rules' registry --------------------------------------------------------------

Rule = Callable[[Any, Context], Found]
PIECE_RULES: dict[tuple[str, int, str], Rule] = {}
COMMON_RULES: dict[str, Callable[[Any, Json, Context], Found]] = {}
TOPIC_RULES: dict[str, Callable[["Topic", Context], Found]] = {}


def rule(name: str, *types: str, v: int = 1):
    def register(fn: Rule) -> Rule:
        for t in types:
            PIECE_RULES[t, v, name] = fn
        return fn
    return register


def _common(name: str):
    def register(fn):
        COMMON_RULES[name] = fn
        return fn
    return register


def _topic(name: str):
    def register(fn):
        TOPIC_RULES[name] = fn
        return fn
    return register


def implemented(type_: str, v: int) -> set[str]:
    """The piece rules written for a type version."""
    return {name for (t, tv, name) in PIECE_RULES if (t, tv) == (type_, v)}


def _run(meta_rules: Sequence[Json], scope: str, find: Callable[[str], Found | None],
         ) -> Report:
    errors, warnings = [], []
    for spec in meta_rules:
        if spec.get("scope", "piece") != scope:
            continue
        found = find(spec["name"])
        if found is None:
            continue
        for path, detail in found:
            message = f"{spec['text']} ({detail})" if detail else spec["text"]
            (errors if spec["severity"] == "error" else warnings).append(
                Issue(spec["name"], path, message))
    return Report(tuple(errors), tuple(warnings))


def check_piece(type_: str, v: int, data: Any, *, schema: Json, meta: Json,
                common: Sequence[Json] = (), ctx: Context = Context()) -> Report:
    """One piece's data against its type: structure first; if that holds,
    the type's piece rules and the rules common to all types."""
    wrong = structure(schema, data)
    if wrong:
        return Report(tuple(wrong))

    def own(name: str) -> Found | None:
        fn = PIECE_RULES.get((type_, v, name))
        return fn(data, ctx) if fn is not None else None

    def shared(name: str) -> Found | None:
        fn = COMMON_RULES.get(name)
        return fn(data, meta, ctx) if fn is not None else None

    return _run(meta.get("rules", ()), "piece", own) + _run(common, "piece", shared)


# ---- Helpers --------------------------------------------------------------------------

def _twice(values: Iterable[Any]) -> list[Any]:
    """What is there more than once, in the order met."""
    seen, out = set(), []
    for value in values:
        if value in seen and value not in out:
            out.append(value)
        seen.add(value)
    return out


def built(sentence: str, tiles: Sequence[str]) -> str:
    """A build's sentence with its tiles in their slots."""
    for tile in tiles:
        sentence = sentence.replace(SLOT, tile, 1)
    return sentence


def said(line: Json) -> str:
    """What a dialogue line says: its text, or the right reply at a choice
    (what its recording says)."""
    return line["de"] if "de" in line else line["choices"][0]["de"]


def _bounds(name: str, value: int, bounds: Sequence[int] | None) -> Found:
    if bounds is not None and not bounds[0] <= value <= bounds[1]:
        wanted = str(bounds[0]) if bounds[0] == bounds[1] else f"{bounds[0]} to {bounds[1]}"
        yield "", f"{name}: {value}, the level asks for {wanted}"


# ---- Piece rules: words ---------------------------------------------------------------

@rule("every_word_once", "words")
def _words_once(data, ctx):
    for de in _twice(w["de"] for w in data["words"]):
        yield "words", f"„{de}“ is there twice"


@rule("word_ids_once", "words")
def _word_ids_once(data, ctx):
    for i in _twice(w["id"] for w in data["words"] if "id" in w):
        yield "words", f"id {i} is there twice"


@rule("article_fits", "words")
def _words_articles_fit(data, ctx):
    if ctx.lexicon is None:
        return
    for n, w in enumerate(data["words"]):
        known = ctx.lexicon.get(w["de"])
        if "article" in w and known and w["article"] not in known:
            yield (f"words[{n}].article",
                   f"{w['article']} {w['de']}: the catalog knows {' / '.join(sorted(known))}")


@rule("article_known", "words")
def _words_articles_known(data, ctx):
    if ctx.lexicon is None:
        return
    for n, w in enumerate(data["words"]):
        if "article" in w and not ctx.lexicon.get(w["de"]):
            yield f"words[{n}].de", f"{w['de']}: a noun the catalog hasn't met"


# ---- dialogue -------------------------------------------------------------------------

@rule("three_different_replies", "dialogue")
def _replies(data, ctx):
    for n, line in enumerate(data["lines"]):
        if "choices" in line and len({c["de"] for c in line["choices"]}) != 3:
            yield f"lines[{n}].choices", ""


@rule("one_to_five_choices", "dialogue")
def _choice_points(data, ctx):
    points = sum("choices" in line for line in data["lines"])
    if not 1 <= points <= 5:
        yield "lines", f"it asks {points} times"


@rule("partner_first", "dialogue")
def _partner_first(data, ctx):
    if data["lines"][0]["who"] != "partner":
        yield "lines[0].who", ""


@rule("line_ids_once", "dialogue")
def _line_ids_once(data, ctx):
    for i in _twice(line["id"] for line in data["lines"] if "id" in line):
        yield "lines", f"id {i} is there twice"


# ---- gap, build, hear_build -----------------------------------------------------------

@rule("one_gap", "gap")
def _one_gap(data, ctx):
    gaps = data["sentence"].count(SLOT)
    if gaps != 1:
        yield "sentence", f"it has {gaps}"


@rule("answer_not_given_away", "gap")
def _answer_not_given_away(data, ctx):
    rest = re.findall(r"[\wäöüÄÖÜß]+", data["sentence"].replace(SLOT, " "))
    if data["options"][0] in rest:
        yield "sentence", f"„{data['options'][0]}“ is also in the sentence"


@rule("a_tile_per_slot", "build", "hear_build")
def _tile_per_slot(data, ctx):
    slots, tiles = data["sentence"].count(SLOT), len(data["tiles"])
    if slots != tiles:
        yield "sentence", f"{slots} slots, {tiles} tiles"


# ---- article --------------------------------------------------------------------------

@rule("article_fits", "article")
def _article_fits(data, ctx):
    known = ctx.lexicon.get(data["noun"]) if ctx.lexicon is not None else None
    if known and data["article"] not in known:
        yield "article", (f"{data['article']} {data['noun']}: the catalog knows "
                          f"{' / '.join(sorted(known))}")


@rule("article_known", "article")
def _article_known(data, ctx):
    if ctx.lexicon is not None and not ctx.lexicon.get(data["noun"]):
        yield "noun", f"{data['noun']}: a noun the catalog hasn't met"


# ---- match ----------------------------------------------------------------------------

@rule("every_pair_once", "match")
def _pairs_once(data, ctx):
    for key in ("de", "en"):
        for value in _twice(p[key] for p in data["pairs"]):
            yield "pairs", f"„{value}“ is there twice"


@rule("a_drawing_for_every_pair", "match")
def _picture_pairs(data, ctx):
    if not data.get("pictures", False):
        return
    drawings = [p.get("drawing") for p in data["pairs"]]
    if None in drawings:
        yield "pairs", "a pair has no drawing"
    elif len(set(drawings)) != len(drawings):
        yield "pairs", f"the drawing {_twice(drawings)[0]} is there twice"


# ---- hear_word, grammar ---------------------------------------------------------------

@rule("the_heard_word_first", "hear_word")
def _heard_first(data, ctx):
    if data["options"][0] != data["word"]:
        yield "options[0]", f"{data['options'][0]}, not {data['word']}"


# A pattern that counts from one of these levels has a grammar card.
CARD_LEVELS = ("A0", "A1", "A2", "B1")


@rule("a_pattern_with_a_card", "grammar")
def _pattern_with_card(data, ctx):
    if ctx.patterns is None:
        return
    if ctx.patterns.get(data["pattern"]) not in CARD_LEVELS:
        yield "pattern", data["pattern"]


# ---- grammar.example ------------------------------------------------------------------

_EDGES = re.compile(r"^[„“\"'(]+|[.,!?;:…“\"')]+$")
_LIT = re.compile(r"\[([^\[\]]+)\]")


def words_of(sentence: str) -> list[str]:
    """A sentence's words as the app lays them out: split on spaces,
    without the punctuation around each."""
    return [_EDGES.sub("", w) for w in sentence.split()]


def _focus_words(data: Json) -> list[tuple[int, str]]:
    """Each focus item's word as it must stand in the sentence: an article
    item without its `=der`, a lit one without its brackets."""
    out = []
    for n, item in enumerate(data["focus"]):
        if data["motion"] == "article":
            item = item.partition("=")[0]
        elif data["motion"] == "light":
            if item.count("[") != item.count("]"):
                continue  # `brackets_closed` says it
            item = _LIT.sub(r"\1", item)
        out.append((n, item))
    return out


@rule("focus_in_the_sentence", "grammar.example")
def _focus_in_sentence(data, ctx):
    words = words_of(data["de"])
    for n, word in _focus_words(data):
        if word not in words:
            yield f"focus[{n}]", f"„{word}“ isn't a word of „{data['de']}“"


@rule("a_move_starts_at_another_word", "grammar.example")
def _move_from(data, ctx):
    if data["motion"] != "move":
        return
    words = words_of(data["de"])
    start = data["from"]
    if start >= len(words):
        yield "from", f"{start}: the sentence has {len(words)} words (counted from 0)"
    elif data["focus"][0] in words and start == words.index(data["focus"][0]):
        yield "from", f"{start} is where „{data['focus'][0]}“ already stands"


@rule("article_items", "grammar.example")
def _article_items(data, ctx):
    if data["motion"] != "article":
        return
    for n, item in enumerate(data["focus"]):
        if item.partition("=")[2] not in ("der", "die", "das"):
            yield f"focus[{n}]", item


@rule("brackets_closed", "grammar.example")
def _brackets_closed(data, ctx):
    if data["motion"] != "light":
        return
    for n, item in enumerate(data["focus"]):
        if item.count("[") != item.count("]"):
            yield f"focus[{n}]", item


# ---- What a rule does in a sentence: signs (`show`) and scenes ------------------------

def sign_findings(show: Json, sentence: str) -> Found:
    """Where a `show` doesn't fit the finished sentence it is about: each of
    its words is the word at that place (counted from 0, split at every
    space), its [brackets] are closed, and it has what its sign needs."""
    words = words_of(sentence)
    sign, shown = show["sign"], show["words"]
    seen: set[int] = set()
    for n, item in enumerate(shown):
        where, at, plain = f"words[{n}]", item["at"], _LIT.sub(r"\1", item["word"])
        if "[" in plain or "]" in plain:
            yield where, f"„{item['word']}“: a bracket isn't closed"
        elif at >= len(words):
            yield where, f"{at}: the sentence has {len(words)} words (counted from 0)"
        elif words[at] != plain:
            yield where, f"word {at} is „{words[at]}“, not „{plain}“"
        elif at in seen:
            yield where, f"word {at} is named twice"
        seen.add(at)
        for key, needs in (("article", "article"), ("tag", "place")):
            if (key in item) != (sign == needs):
                yield where, (f"a {needs} needs `{key}`" if sign == needs
                              else f"`{key}` is for the sign {needs}")
    if sign == "link" and len(shown) < 2:
        yield "words", "a link runs from a word to at least one other"
    if sign == "bracket" and (len(shown) != 2 or shown[0]["at"] >= shown[1]["at"]):
        yield "words", "a bracket opens at one word and closes at a later one"


def _under(prefix: str, found: Found) -> Found:
    for path, detail in found:
        yield f"{prefix}.{path}" if path else prefix, detail


def frame_text(frame: Json) -> str:
    """A frame's sentence, as it is read: a word that says `join` is written
    together with the next."""
    return "".join(w["t"] + ("" if w.get("join") else " ") for w in frame["words"]).strip()


def _frame_ids(frame: Json) -> list[str]:
    return [w["id"] for w in frame["words"]]


@rule("chips_once", "grammar.scene")
def _chips_once(data, ctx):
    for chip in _twice(f["chip"] for f in data["frames"]):
        yield "frames", f"„{chip}“ is there twice"


@rule("ids_once_in_a_frame", "grammar.scene")
def _scene_ids_once(data, ctx):
    for n, f in enumerate(data["frames"]):
        for i in _twice(_frame_ids(f)):
            yield f"frames[{n}].words", f"id {i} is there twice"


@rule("frames_share_a_word", "grammar.scene")
def _frames_share(data, ctx):
    ids = [set(_frame_ids(f)) for f in data["frames"]]
    for n in range(1, len(ids)):
        if not ids[n] & ids[n - 1]:
            yield f"frames[{n}]", ""


@rule("the_last_word_stands_alone", "grammar.scene")
def _last_word(data, ctx):
    for n, f in enumerate(data["frames"]):
        if f["words"][-1].get("join"):
            yield f"frames[{n}].words", ""


@rule("pin_in_every_frame", "grammar.scene")
def _pin(data, ctx):
    pin = data.get("pin")
    missing = [n for n, f in enumerate(data["frames"]) if pin not in _frame_ids(f)]
    if pin is not None and missing:
        yield "pin", f"{pin} isn't in frame {missing[0]}"


@rule("show_fits_the_sentence", "grammar.scene")
def _scene_shows(data, ctx):
    for n, f in enumerate(data["frames"]):
        if "show" in f:
            yield from _under(f"frames[{n}].show", sign_findings(f["show"], frame_text(f)))


def finished(type_: str, data: Json) -> str:
    """An exercise's sentence once it is answered right: the gap filled, the
    tiles in their slots, the right sentence of three, the changed one."""
    if type_ == "gap":
        return data["sentence"].replace(SLOT, data["options"][0], 1)
    if type_ == "build":
        return built(data["sentence"], data["tiles"])
    if type_ == "choice":
        return data["options"][0]
    return frame_text({"words": data["to"]})  # grammar.change


def _show_rule(type_: str) -> None:
    @rule("show_fits_the_sentence", type_)
    def _shown(data, ctx):
        if "show" in data:
            yield from _under("show", sign_findings(data["show"], finished(type_, data)))


for _type in ("gap", "build", "choice", "grammar.change"):
    _show_rule(_type)


# ---- A grammar card's own exercises: grammar.sort, grammar.endings, grammar.change ------
# (grammar.place has a part of its own, after them.)

@rule("columns_once", "grammar.sort")
def _columns_once(data, ctx):
    for name in _twice(c["de"] for c in data["columns"]):
        yield "columns", f"„{name}“ is there twice"


@rule("columns_alike", "grammar.sort")
def _columns_alike(data, ctx):
    with_article = sum("article" in c for c in data["columns"])
    if with_article not in (0, len(data["columns"])):
        yield "columns", f"{with_article} of {len(data['columns'])} have an article"


@rule("every_word_once", "grammar.sort")
def _items_once(data, ctx):
    for de in _twice(i["de"] for i in data["items"]):
        yield "items", f"„{de}“ is there twice"


@rule("a_word_for_every_column", "grammar.sort")
def _columns_filled(data, ctx):
    count = len(data["columns"])
    for n, item in enumerate(data["items"]):
        if item["column"] >= count:
            yield f"items[{n}].column", f"{item['column']}: there are {count} columns (from 0)"
    for n in sorted(set(range(count)) - {i["column"] for i in data["items"]}):
        yield f"columns[{n}]", f"no word for „{data['columns'][n]['de']}“"


def _sorted_nouns(data: Json) -> Iterator[tuple[int, str, str]]:
    """Each word of an article's column: its place, the word, the article."""
    for n, item in enumerate(data["items"]):
        if item["column"] < len(data["columns"]):
            article = data["columns"][item["column"]].get("article")
            if article is not None:
                yield n, item["de"], article


@rule("article_fits", "grammar.sort")
def _sorted_articles_fit(data, ctx):
    for n, noun, article in _sorted_nouns(data) if ctx.lexicon is not None else ():
        known = ctx.lexicon.get(noun)
        if known and article not in known:
            yield (f"items[{n}].column",
                   f"{article} {noun}: the catalog knows {' / '.join(sorted(known))}")


@rule("article_known", "grammar.sort")
def _sorted_articles_known(data, ctx):
    for n, noun, _ in _sorted_nouns(data) if ctx.lexicon is not None else ():
        if not ctx.lexicon.get(noun):
            yield f"items[{n}].de", f"{noun}: a noun the catalog hasn't met"


def _asked(form: str) -> str:
    """What a row asks for: the part of its form in brackets."""
    return form[form.index("[") + 1:form.index("]")]


@rule("rows_once", "grammar.endings")
def _rows_once(data, ctx):
    for who in _twice(r["who"] for r in data["rows"]):
        yield "rows", f"„{who}“ is there twice"


@rule("the_right_one_is_offered", "grammar.endings")
def _ending_offered(data, ctx):
    for n, row in enumerate(data["rows"]):
        if _asked(row["form"]) not in data["offer"]:
            yield f"rows[{n}].form", f"„{_asked(row['form'])}“ isn't offered"


@rule("more_than_one_ending", "grammar.endings")
def _endings_differ(data, ctx):
    if len({_asked(r["form"]) for r in data["rows"]}) == 1:
        yield "rows", ""


@rule("ids_once_in_a_frame", "grammar.change")
def _change_ids_once(data, ctx):
    for key in ("from", "to"):
        for i in _twice(w["id"] for w in data[key]):
            yield key, f"id {i} is there twice"


@rule("the_last_word_stands_alone", "grammar.change")
def _change_last_word(data, ctx):
    for key in ("from", "to"):
        if data[key][-1].get("join"):
            yield key, ""


@rule("the_tapped_word_is_in_both", "grammar.change")
def _tap_in_both(data, ctx):
    for key in ("from", "to"):
        if data["tap"] not in {w["id"] for w in data[key]}:
            yield "tap", f"no word {data['tap']} in `{key}`"


@rule("it_changes", "grammar.change")
def _it_changes(data, ctx):
    if frame_text({"words": data["from"]}) == frame_text({"words": data["to"]}):
        yield "to", ""


# ---- Wohin oder wo? (grammar.place) ---------------------------------------------------

# What the app's drawings show, and how the sentences name it; a place's article
# in the accusative and in the dative; and the parts of a place its drawing has.
PLACE_THINGS = {"ball": "Ball", "cat": "Katze", "child": "Kind", "mouse": "Maus",
                "bird": "Vogel"}
PLACE_PLACES = {"table": "Tisch", "garden": "Garten", "cupboard": "Schrank", "house": "Haus",
                "kitchen": "Küche"}
_PLACE_CASES = {"Tisch": ("den", "dem"), "Garten": ("den", "dem"), "Schrank": ("den", "dem"),
                "Haus": ("das", "dem"), "Küche": ("die", "der")}
PLACE_PARTS = {"table": {"auf", "unter", "über"},
               "garden": {"in", "über"},
               "cupboard": {"in", "auf", "hinter"},
               "house": {"in", "über", "hinter"},
               "kitchen": {"in"}}
# A preposition and its article as one word.
_FUSED = {"im": ("in", "dem"), "ins": ("in", "das"), "aufs": ("auf", "das")}


def _apart(sentence: str) -> list[tuple[int, str]]:
    """The sentence's words without their punctuation, "im" as "in dem": each
    with the place of the word it stands in (counted from 0)."""
    out = []
    for at, word in enumerate(words_of(sentence)):
        out += [(at, part) for part in _FUSED.get(word, (word,))]
    return out


def place_case(data: Json) -> tuple[int, int, int] | None:
    """Where the two sentences of a grammar.place differ: the one word, counted
    in the sentences taken apart (`_apart`), and the place of the word it
    stands in, in `into` and in `inside`. None: they differ in more than one
    word, or in none."""
    into, inside = _apart(data["into"]["de"]), _apart(data["inside"]["de"])
    if len(into) != len(inside):
        return None
    differ = [n for n, (a, b) in enumerate(zip(into, inside, strict=True)) if a[1] != b[1]]
    return (differ[0], into[differ[0]][0], inside[differ[0]][0]) if len(differ) == 1 else None


@rule("one_place_differs", "grammar.place")
def _one_place(data, ctx):
    if place_case(data) is None:
        yield "inside.de", f"„{data['into']['de']}“ and „{data['inside']['de']}“"


@rule("accusative_then_dative", "grammar.place")
def _accusative_then_dative(data, ctx):
    found = place_case(data)
    if found is None:
        return
    noun = PLACE_PLACES[data["place"]]
    accusative, dative = _PLACE_CASES[noun]
    for key, right, case in (("into", accusative, "accusative"), ("inside", dative, "dative")):
        word = _apart(data[key]["de"])[found[0]][1]
        if word != right:
            yield f"{key}.de", f"„{word}“: the {case} is {right} {noun}"


@rule("the_preposition_is_before_it", "grammar.place")
def _place_preposition(data, ctx):
    found = place_case(data)
    if found is None:
        return
    before = _apart(data["into"]["de"])[found[0] - 1][1] if found[0] else ""
    if before != data["relation"]:
        yield "relation", f"{data['relation']}: the sentences have „{before}“ there"


@rule("the_drawing_is_in_the_sentence", "grammar.place")
def _place_drawn(data, ctx):
    for key, nouns in (("thing", PLACE_THINGS), ("place", PLACE_PLACES)):
        noun = nouns[data[key]]
        for part in ("into", "inside"):
            if noun not in words_of(data[part]["de"]):
                yield key, f"{data[key]} is „{noun}“, which „{data[part]['de']}“ doesn't name"
                break


@rule("the_place_has_that_part", "grammar.place")
def _place_part(data, ctx):
    parts = PLACE_PARTS[data["place"]]
    if data["relation"] not in parts:
        yield "relation", (f"{data['relation']}: the drawing of {data['place']} shows "
                           f"{', '.join(sorted(parts))}")


@rule("show_fits_the_sentence", "grammar.place")
def _place_shows(data, ctx):
    for key in ("into", "inside"):
        yield from _under(f"{key}.show", sign_findings(data[key]["show"], data[key]["de"]))


@rule("the_sign_shows_the_case", "grammar.place")
def _place_sign(data, ctx):
    found = place_case(data)
    if found is None:
        return
    for key, at in (("into", found[1]), ("inside", found[2])):
        last = data[key]["show"]["words"][-1]["at"]
        if last != at:
            yield f"{key}.show.words", f"it ends on word {last}; the case shows in word {at}"


@rule("english_differs", "grammar.place")
def _place_english(data, ctx):
    if data["into"]["en"].strip().lower() == data["inside"]["en"].strip().lower():
        yield "inside.en", ""


# ---- expressions, argue (carried over) ------------------------------------------------

@rule("every_expression_once", "expressions")
def _expressions_once(data, ctx):
    for de in _twice(e["de"] for e in data["items"]):
        yield "items", f"„{de}“ is there twice"


def _same_words(text: str) -> list[str]:
    return sorted(re.findall(r"[\wäöüÄÖÜß-]+", text.lower()))


@rule("after_has_the_same_words", "argue")
def _argue_same_words(data, ctx):
    for n, p in enumerate(data["points"]):
        if _same_words(p["de"]) != _same_words(p["after"]):
            yield f"points[{n}].after", p["id"]


@rule("after_goes_on_a_sentence", "argue")
def _argue_after(data, ctx):
    for n, p in enumerate(data["points"]):
        if not p["after"][0].islower() or p["after"][-1] not in ".!":
            yield f"points[{n}].after", p["id"]


@rule("the_conclusion_is_a_point_of_its_side", "argue")
def _argue_conclusion(data, ctx):
    for n, side in enumerate(data["sides"]):
        if side["conclusion"] not in side["points"]:
            yield f"sides[{n}].conclusion", side["conclusion"]


@rule("six_points_three_a_side", "argue")
def _argue_sides(data, ctx):
    ids = [p["id"] for p in data["points"]]
    if len(set(ids)) != 6:
        yield "points", f"the id {_twice(ids)[0]} is there twice"
    elif sorted(i for side in data["sides"] for i in side["points"]) != sorted(ids):
        yield "sides", ""


@rule("two_different_views", "argue")
def _argue_views(data, ctx):
    if data["sides"][0]["view"] == data["sides"][1]["view"]:
        yield "sides", data["sides"][0]["view"]


# ---- Rules common to every type -------------------------------------------------------

def _strings(data: Any, path: tuple = ()) -> Iterator[tuple[tuple, str]]:
    if isinstance(data, str):
        yield path, data
    elif isinstance(data, list):
        for n, item in enumerate(data):
            yield from _strings(item, (*path, n))
    elif isinstance(data, dict):
        for key, item in data.items():
            yield from _strings(item, (*path, key))


def _field_path(path: tuple) -> str:
    """A path as a meta's `german` list names it: "words[].de"."""
    out = ""
    for part in path:
        out += "[]" if isinstance(part, int) else f"{'.' if out else ''}{part}"
    return out


@_common("no_space_around")
def _trimmed(data, meta, ctx):
    for path, text in _strings(data):
        if text != text.strip() or "  " in text:
            yield path_of(path), ""


_WORD = re.compile(r"[A-Za-zÄÖÜäöüß]+")
# An ending or a prefix written by itself, as a grammar rule names it: "-st", "ge-".
_AFFIX = re.compile(r"(?<![\w-])-\w+|\w+-(?!\w)")
# A foreign word in a reason stands in quotation marks: „become“ heißt werden.
_QUOTED = re.compile(r"„[^“]*“")


@_common("spelling")
def _spelling(data, meta, ctx):
    if ctx.spelling is None:
        return
    # A meta names its German fields by path: every item of a list
    # ("options[]", "words[].de") or one place in it ("options[0]": the right
    # answer; the wrong ones are wrong on purpose).
    german = set(meta.get("german", ()))
    for path, text in _strings(data):
        if _field_path(path) not in german and path_of(path) not in german:
            continue
        around = data
        for part in path[:-1]:
            around = around[part]
        if isinstance(around, dict) and around.get("join"):
            continue  # half a word of a scene: "ge" of "gemacht"
        if len(path) > 1 and path[-2] in ("show", "why"):
            text = _QUOTED.sub(" ", text)
        unknown = [w for w in _WORD.findall(_AFFIX.sub(" ", text.replace(SLOT, " ")))
                   if len(w) > 1 and w not in ctx.spelling and w.lower() not in ctx.spelling]
        if unknown:
            yield path_of(path), ", ".join(dict.fromkeys(unknown))


# ---- Where a piece came from ----------------------------------------------------------

SOURCE_RULES = ("licence_known", "licence_allowed", "attribution_given")


def licence_family(licence: str, families: Mapping[str, str]) -> str | None:
    """The family a licence name belongs to ("CC-BY-SA-4.0" -> "CC-BY-SA"):
    `families` maps each to the pattern its names match."""
    return next((family for family, pattern in families.items()
                 if re.search(pattern, licence)), None)


def check_source(origin: str | None, licence: str | None, attribution: str | None, *,
                 licences: Json, allowed: Iterable[str] | None = None,
                 rules: Sequence[Json] = ()) -> Report:
    """Whether a piece from outside may be published: its licence is one the
    catalog names, of an allowed family, and its attribution is there.

    `licences`: common.json's `licences` (names, families, allowed by
    default, where attribution is shown); `allowed`: the families allowed
    here (the server's setting), by default the catalog's. Only a `scraped`
    piece is held to it: our own work needs no licence."""
    if origin != "scraped":
        return Report()
    allowed = set(licences["allowed_by_default"] if allowed is None else allowed)
    found: dict[str, list[tuple[str, str]]] = {name: [] for name in SOURCE_RULES}
    if not licence:
        found["licence_known"].append(("licence", "none is given"))
    elif licence not in licences["names"]:
        found["licence_known"].append(("licence", licence))
    else:
        family = licence_family(licence, licences["families"])
        if family not in allowed:
            found["licence_allowed"].append(("licence", f"{licence}: {family}"))
    if not (attribution or "").strip():
        found["attribution_given"].append(("attribution", ""))
    return _run(rules, "source", lambda name: found.get(name))


# ---- Compositions: a topic and its pieces ---------------------------------------------

@dataclass(frozen=True)
class Piece:
    """A piece as a composition holds it."""

    type: str
    data: Json
    v: int = 1
    id: str | None = None
    optional: bool = False
    topic_id: str | None = None  # the topic a bound piece belongs to
    role: str | None = None  # in a grammar card: "scene", "example" or "exercise"

    @property
    def name(self) -> str:
        return self.id or self.type


@dataclass(frozen=True)
class Topic:
    fields: Json
    pieces: tuple[Piece, ...]
    # meta.json of each type version in it (for stations and binding).
    metas: Mapping[tuple[str, int], Json]

    @property
    def kinds(self) -> list[str]:
        return [p.type for p in self.pieces]

    def of(self, type_: str) -> list[tuple[int, Piece]]:
        return [(n, p) for n, p in enumerate(self.pieces) if p.type == type_]

    @property
    def words(self) -> list[Json]:
        return [w for _, p in self.of("words") for w in p.data["words"]]

    @property
    def lines(self) -> list[Json]:
        return [line for _, p in self.of("dialogue") for line in p.data["lines"]]


TRAINING_EXERCISES = frozenset({"gap", "build", "article", "match"})
PREPARE_EXERCISES = frozenset({"gap", "build", "choice"})
LISTENING_EXERCISES = frozenset({"hear_pick", "hear_build", "hear_word"})


def format_of(kinds: Sequence[str]) -> str:
    """A topic's format, from its pieces: a text to read first is the
    preparation for a conversation."""
    return "prepare" if kinds and kinds[0] == "reading" else "training"


@_topic("four_to_sixteen_pieces")
def _piece_count(t, ctx):
    if not 4 <= len(t.pieces) <= 16:
        yield "pieces", f"it has {len(t.pieces)}"


@_topic("pieces_of_its_format")
def _its_format(t, ctx):
    kinds = t.kinds
    # A topic's format is its pieces' (the database has no column for it);
    # where it is given (a content file), it must be that one.
    wanted = t.fields.get("format") or format_of(kinds)
    if format_of(kinds) != wanted:
        yield "pieces", f"a {wanted} topic"
        return
    if wanted == "training":
        rest = kinds[1:]
        if rest[:1] == ["listen"]:
            rest = rest[1:]
        if kinds[:1] != ["words"] or rest[:1] != ["dialogue"]:
            yield "pieces", "a training starts with its words, then its dialogue (heard first, as a unit)"
            return
        exercises = rest[1:-1] if rest[-1:] == ["grammar"] else rest[1:]
        if not exercises or not set(exercises) <= TRAINING_EXERCISES | LISTENING_EXERCISES:
            yield "pieces", "after the dialogue: exercises only, then at most the grammar card"
    else:
        if kinds[:2] != ["reading", "expressions"] or kinds[-1] != "argue":
            yield "pieces", "a preparation: reading, expressions, exercises, then the arguments"
            return
        middle = kinds[2:-1]
        if not middle or not set(middle) <= PREPARE_EXERCISES:
            yield "pieces", "between the expressions and the arguments: exercises only"


@_topic("only_a_training_is_a_unit")
def _unit_is_training(t, ctx):
    if t.fields.get("course") is not None and format_of(t.kinds) == "prepare":
        yield "course", ""


@_topic("item_ids_once")
def _item_ids_once(t, ctx):
    for i in _twice(w["id"] for w in t.words if "id" in w):
        yield "pieces", f"word id {i} is there twice"
    for i in _twice(line["id"] for line in t.lines if "id" in line):
        yield "pieces", f"line id {i} is there twice"


@_topic("a_unit_has_all_its_ids")
def _unit_ids(t, ctx):
    if t.fields.get("course") is None:
        return
    if any("id" not in w for w in t.words):
        yield "pieces", "a word has no id"
    if any("id" not in line for line in t.lines):
        yield "pieces", "a line has no id"


@_topic("hear_pick_names_a_line")
def _hear_pick(t, ctx):
    lines = {line["id"]: line for line in t.lines if "id" in line}
    for n, p in t.of("hear_pick"):
        line = lines.get(p.data["line"])
        if line is None:
            yield f"pieces[{n}].line", f"no line {p.data['line']} in the topic"
        elif p.data["options"][0] != said(line):
            yield f"pieces[{n}].options[0]", f"the line {p.data['line']} says „{said(line)}“"


@_topic("hear_build_builds_a_line")
def _hear_build(t, ctx):
    lines = {line["id"]: line for line in t.lines if "id" in line}
    for n, p in t.of("hear_build"):
        line = lines.get(p.data["line"])
        if line is None:
            yield f"pieces[{n}].line", f"no line {p.data['line']} in the topic"
        elif built(p.data["sentence"], p.data["tiles"]) != said(line):
            yield f"pieces[{n}].sentence", f"the line {p.data['line']} says „{said(line)}“"


@_topic("hear_word_names_drawn_words")
def _hear_word(t, ctx):
    words = {w["id"]: w for w in t.words if "id" in w}
    for n, p in t.of("hear_word"):
        heard = [words.get(i) for i in p.data["options"]]
        if any(w is None for w in heard):
            missing = [i for i, w in zip(p.data["options"], heard) if w is None]
            yield f"pieces[{n}].options", f"no word {', '.join(missing)} in the topic"
        elif any("drawing" not in w for w in heard) or len(
                {w["drawing"] for w in heard}) != 3:
            yield f"pieces[{n}].options", "each needs a drawing of its own"


@_topic("listen_needs_line_ids")
def _listen(t, ctx):
    for n, _ in t.of("listen"):
        if not t.of("dialogue"):
            yield f"pieces[{n}]", "the topic has no dialogue"
        elif any("id" not in line for line in t.lines):
            yield f"pieces[{n}]", "a line of the dialogue has no id"


@_topic("grammar_needs_a_live_card")
def _grammar_card(t, ctx):
    if ctx.cards is None:
        return
    for n, p in t.of("grammar"):
        if p.data["pattern"] not in ctx.cards:
            yield f"pieces[{n}].pattern", p.data["pattern"]


@_topic("bound_pieces_are_its_own")
def _bound(t, ctx):
    mine = t.fields.get("id")
    for n, p in enumerate(t.pieces):
        bound = t.metas.get((p.type, p.v), {}).get("binding") == "bound"
        if bound and p.topic_id is not None and p.topic_id != mine:
            yield f"pieces[{n}]", f"{p.name} belongs to {p.topic_id}"


@_topic("stations_together")
def _stations(t, ctx):
    stations = [t.metas.get((p.type, p.v), {}).get("station") for p in t.pieces]
    seen: list[str] = []
    for n, station in enumerate(stations):
        if station is None:
            yield f"pieces[{n}]", f"{t.pieces[n].type} has no station"
        elif station in seen and seen[-1] != station:
            yield f"pieces[{n}]", f"{station} comes twice"
        elif station not in seen:
            seen.append(station)


@_topic("optional_pieces_only_of_the_course")
def _optional(t, ctx):
    for n, p in enumerate(t.pieces):
        if p.optional and p.type in ("words", "dialogue", "reading", "expressions",
                                     "argue"):
            yield f"pieces[{n}]", f"{p.type} can't be left out"


def _spec(t: Topic, ctx: Context, meta: Json) -> Json | None:
    """The numbers a topic is held to: its level's, and a unit's after A2 its own."""
    level = t.fields.get("level") or ctx.level
    units = meta.get("unit_spec", {}) if t.fields.get("course") is not None else {}
    return (units.get(level) or meta.get("level_spec", {}).get(level)) if level else None


def level_findings(t: Topic, spec: Json) -> Found:
    """Where a topic leaves its level's numbers (catalog/topic/v1/meta.json
    `level_spec` and `unit_spec`, the same numbers as app/topics/spec.py)."""
    kinds = t.kinds
    training = spec["format"] == "training"
    if (t.fields.get("format") or format_of(kinds)) != spec["format"]:
        yield "format", f"the level's topics are {spec['format']}s"
    if t.fields.get("minutes") != spec["minutes"]:
        yield "minutes", f"{t.fields.get('minutes')}, the level asks for {spec['minutes']}"
    count = len(t.words) + sum(len(p.data["items"]) for _, p in t.of("expressions"))
    yield from _bounds("words" if training else "expressions", count, spec["words"])
    exercises = TRAINING_EXERCISES if training else PREPARE_EXERCISES
    yield from _bounds("exercises", sum(k in exercises for k in kinds), spec["exercises"])
    yield from _bounds("listening exercises",
                       sum(k in LISTENING_EXERCISES for k in kinds), spec.get("listening"))
    if training:
        yield from _bounds("dialogue lines", len(t.lines), spec.get("lines"))
        for _, p in t.of("dialogue"):
            yield from _bounds("replies to pick",
                               sum("choices" in line for line in p.data["lines"]),
                               spec.get("choice_points"))
    else:
        length = sum(len(p.data["text"].split()) for _, p in t.of("reading"))
        yield from _bounds("the text's words", length, spec.get("text_words"))
        for _, p in t.of("reading"):
            if len(p.data["questions"]) != spec.get("reading_questions"):
                yield "pieces", (f"{len(p.data['questions'])} questions on the text, "
                                 f"the level asks for {spec.get('reading_questions')}")
        skills = {p.data["skill"] for p in t.pieces if "skill" in p.data}
        if missing := set(spec.get("skills", ())) - skills:
            yield "pieces", f"no exercise for {', '.join(sorted(missing))}"
        if "choice" not in kinds:
            yield "pieces", "no choice of sentences"


def check_topic(fields: Json, pieces: Sequence[Piece], *, schema: Json, meta: Json,
                types: Mapping[tuple[str, int], Json], common: Sequence[Json] = (),
                ctx: Context = Context()) -> Report:
    """A topic: its own fields (structure and rules), each piece (under
    `pieces[n]`), then the composition rules, which run only when the fields
    and every piece are right in themselves.

    `types`: {(type, v): {"schema", "meta"}} for every type version in it; a
    piece of a type the catalog doesn't have is an error."""
    ctx = Context(level=fields.get("level") if isinstance(fields, dict) else ctx.level,
                  patterns=ctx.patterns, cards=ctx.cards, lexicon=ctx.lexicon,
                  spelling=ctx.spelling)
    report = Report(tuple(structure(schema, fields)))
    if report.ok:
        report += _run(meta.get("rules", ()), "piece",
                       lambda name: _FIELD_RULES[name](fields, ctx)
                       if name in _FIELD_RULES else None)
    for n, piece in enumerate(pieces):
        known = types.get((piece.type, piece.v))
        if known is None:
            report += Report((Issue("a_type_of_the_catalog", f"pieces[{n}]",
                                    f"{piece.type}@{piece.v} is not in the catalog"),))
            continue
        report += check_piece(piece.type, piece.v, piece.data, schema=known["schema"],
                              meta=known["meta"], common=common, ctx=ctx).under(f"pieces[{n}]")
    if not report.ok:
        return report
    topic = Topic(fields, tuple(pieces), {key: t["meta"] for key, t in types.items()})

    def composed(name: str) -> Found | None:
        if name == "level_numbers":
            spec = _spec(topic, ctx, meta)
            return level_findings(topic, spec) if spec is not None else None
        fn = TOPIC_RULES.get(name)
        return fn(topic, ctx) if fn is not None else None

    return report + _run(meta.get("rules", ()), "composition", composed)


# The composition rules about what a piece points at: enough to check one
# bound piece beside the pieces it names (an example's `context`).
POINTER_RULES = ("hear_pick_names_a_line", "hear_build_builds_a_line",
                 "hear_word_names_drawn_words", "listen_needs_line_ids",
                 "grammar_needs_a_live_card", "item_ids_once")


def check_pointers(piece: Piece, beside: Sequence[Piece], *, topic_meta: Json,
                   ctx: Context = Context()) -> Report:
    """One piece with the pieces of its topic it points at (`beside`): only
    the rules about pointers. Each of them must be right in itself."""
    topic = Topic({}, (*beside, piece), {})
    n = len(beside)

    def find(name: str) -> Found | None:
        if name not in POINTER_RULES:
            return None
        return [(path.replace(f"pieces[{n}].", "").replace(f"pieces[{n}]", ""), detail)
                for path, detail in TOPIC_RULES[name](topic, ctx)]

    return _run(topic_meta.get("rules", ()), "composition", find)


def _three_phrases(fields, ctx):
    course = fields.get("course")
    if course is not None and len({p["de"] for p in course["mission"]["phrases"]}) != 3:
        yield "course.mission.phrases", ""


# Rules on a topic's own fields (scope `piece` in catalog/topic/v1/meta.json).
_FIELD_RULES: dict[str, Callable[[Json, Context], Found]] = {
    "three_different_phrases": _three_phrases,
}


# ---- Compositions: a grammar card and its pieces --------------------------------------

CARD_RULES: dict[str, Callable[[Json, Sequence[Piece], Json, Context], Found]] = {}
# The roles of a card's pieces, in their order.
CARD_ROLES = ("scene", "example", "exercise")


def _card(name: str):
    def register(fn):
        CARD_RULES[name] = fn
        return fn
    return register


@_card("a_pattern_with_a_card")
def _card_pattern(fields, pieces, meta, ctx):
    if ctx.patterns is not None and ctx.patterns.get(fields["pattern_key"]) not in (
            CARD_LEVELS):
        yield "pattern_key", fields["pattern_key"]


@_card("examples_then_exercises")
def _card_order(fields, pieces, meta, ctx):
    furthest = 0
    for n, piece in enumerate(pieces):
        if piece.role not in CARD_ROLES:
            yield f"pieces[{n}]", f"its role is {piece.role!r}, not {', '.join(CARD_ROLES)}"
            continue
        at = CARD_ROLES.index(piece.role)
        if at < furthest:
            article = "an" if piece.role[0] in "aeiou" else "a"
            yield f"pieces[{n}]", f"{article} {piece.role} after an {CARD_ROLES[furthest]}"
        furthest = max(furthest, at)


def _card_count(role: str, key: str):
    def count(fields, pieces, meta, ctx):
        yield from _bounds(key, sum(p.role == role for p in pieces),
                           meta.get("pieces", {}).get(key))
    return count


CARD_RULES["at_most_one_scene"] = lambda f, p, m, c: [
    ("pieces", d.replace("the level asks for", "a card has"))
    for _, d in _card_count("scene", "scenes")(f, p, m, c)]
CARD_RULES["two_examples"] = lambda f, p, m, c: [
    ("pieces", d.replace("the level asks for", "a card has"))
    for _, d in _card_count("example", "examples")(f, p, m, c)]
CARD_RULES["three_or_four_exercises"] = lambda f, p, m, c: [
    ("pieces", d.replace("the level asks for", "a card has"))
    for _, d in _card_count("exercise", "exercises")(f, p, m, c)]


@_card("pieces_of_their_role")
def _card_types(fields, pieces, meta, ctx):
    allowed = meta.get("pieces", {})
    for n, piece in enumerate(pieces):
        if piece.role in CARD_ROLES and piece.type not in allowed.get(piece.role, ()):
            yield f"pieces[{n}]", (f"{piece.type} as {piece.role}: "
                                   f"{', '.join(allowed.get(piece.role, ()))}")


@_card("free_pieces_only")
def _card_free(fields, pieces, meta, ctx):
    for n, piece in enumerate(pieces):
        if piece.topic_id is not None:
            yield f"pieces[{n}]", f"{piece.name} belongs to the topic {piece.topic_id}"


def check_card(fields: Json, pieces: Sequence[Piece], *, schema: Json, meta: Json,
               types: Mapping[tuple[str, int], Json], common: Sequence[Json] = (),
               ctx: Context = Context()) -> Report:
    """A grammar card: its own fields, each piece (under `pieces[n]`), then
    the composition's rules, which run only when the fields and every piece
    are right in themselves. `pieces` carry their `role`; the card's level
    (for its pieces' checks) is its pattern's in `ctx.patterns`."""
    level = ctx.level
    if isinstance(fields, dict) and ctx.patterns is not None:
        level = ctx.patterns.get(fields.get("pattern_key")) or level
    ctx = Context(level=level, patterns=ctx.patterns, cards=ctx.cards, lexicon=ctx.lexicon,
                  spelling=ctx.spelling)
    report = Report(tuple(structure(schema, fields)))
    for n, piece in enumerate(pieces):
        known = types.get((piece.type, piece.v))
        if known is None:
            report += Report((Issue("a_type_of_the_catalog", f"pieces[{n}]",
                                    f"{piece.type}@{piece.v} is not in the catalog"),))
            continue
        report += check_piece(piece.type, piece.v, piece.data, schema=known["schema"],
                              meta=known["meta"], common=common, ctx=ctx).under(f"pieces[{n}]")
    if not report.ok:
        return report
    return report + _run(meta.get("rules", ()), "composition",
                         lambda name: CARD_RULES[name](fields, pieces, meta, ctx)
                         if name in CARD_RULES else None)


def card_rules_implemented() -> set[str]:
    return set(CARD_RULES)


def topic_rules_implemented() -> set[str]:
    return set(TOPIC_RULES) | set(_FIELD_RULES) | {"level_numbers"}
