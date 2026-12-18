"""A small topic of the "Gespräch vorbereiten" format (B1–C2) for tests
that need one whatever the repo's content holds: every step kind of the format,
each at its least."""

from app.topics.schemas import TopicContent


def prepared(**changes) -> dict:
    """The topic as the repo's content would hold it, with `changes` on top."""
    topic = {
        "id": "probe_debate", "level": "B1", "format": "prepare",
        "title_de": "Homeoffice oder Büro?", "title_en": "Home or office?",
        "blurb_de": "Zwei Seiten einer Frage.", "blurb_en": "Two sides of a question.",
        "drawing": "probe", "minutes": 6,
        "steps": [
            {"kind": "reading", "title": "Zu Hause arbeiten",
             "text": " ".join(["Viele Menschen arbeiten heute zu Hause."] * 8),
             "questions": [{"question": "Wo arbeiten viele?",
                            "options": ["Zu Hause.", "Im Park.", "Im Zug."]},
                           {"question": "Wann?", "options": ["Heute.", "Nie.", "Gestern."]}]},
            {"kind": "expressions", "items": [
                {"de": "eine Entscheidung treffen", "en": "to make a decision",
                 "example": "Wir müssen bald eine Entscheidung treffen."},
                *({"de": f"Ausdruck {i}", "en": f"expression {i}", "example": f"Satz {i}."}
                  for i in range(5))]},
            {"kind": "gap", "sentence": "Ich arbeite gern zu Hause, ___ es ruhig ist.",
             "options": ["weil", "deshalb", "aber"]},
            {"kind": "choice", "prompt": "Welcher Satz ist formell?",
             "sentence": "Kannst du mir helfen?",
             "options": ["Könnten Sie mir bitte helfen?", "Hilf mir mal!",
                         "Kannst du mir mal helfen?"],
             "note": "Formell: Sie und der Konjunktiv."},
            {"kind": "argue", "question": "Homeoffice oder Büro?",
             "points": [{"id": i, "de": f"Man hat {i}.", "after": f"hat man {i}."}
                        for i in ("a", "b", "c", "d", "e", "f")],
             "sides": [{"view": "Für das Homeoffice", "points": ["a", "b", "c"],
                        "conclusion": "c", "connectors": ["Erstens", "Außerdem", "Deshalb"]},
                       {"view": "Für das Büro", "points": ["d", "e", "f"],
                        "conclusion": "f", "connectors": ["Erstens", "Außerdem", "Deshalb"]}]},
        ],
    }
    return topic | changes


PREPARED = TopicContent.model_validate(prepared())
