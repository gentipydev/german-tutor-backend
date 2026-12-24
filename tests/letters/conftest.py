"""The app with the exam letter on, letters in memory, and models that find what they are
told to."""

from uuid import UUID, uuid4

import pytest

from app.api.routes.letters import get_letter_model
from app.brain.analyzer import ExchangeAnalysis, MistakeOut
from app.brain.llm import Parsed, Usage
from app.core.config import get_settings
from app.learners.schemas import CefrLevel, Learner
from app.letters.marking import Judged, LetterReview, PointSeen
from app.letters.repository import InMemoryLetters, get_letters
from app.main import app
from tests.conftest import bearer, make_token, settings

LETTER = """Sehr geehrte Frau Berger,

ich schreibe Ihnen, weil ich nächste Woche nicht kommen kann. Am Montag und Dienstag \
muss ich mit mein Sohn zum Arzt gehen. Können Sie mir bitte die Hausaufgaben schicken? \
Am Mittwoch ich bin wieder da.

Mit freundlichen Grüßen
Mia"""


def judged(band="B1", words="Am Mittwoch ich bin wieder da.",
           better="Am Mittwoch bin ich wieder da.") -> Judged:
    return Judged(band=band, words=words, better=better)


def review(*done: str, fits=True, wrong=(), **bands) -> LetterReview:
    done = done or ("clear", "clear", "clear", "helped")
    words = ("ich schreibe Ihnen, weil ich nächste Woche nicht kommen kann.",
             "Am Montag und Dienstag muss ich mit mein Sohn zum Arzt gehen.",
             "Können Sie mir bitte die Hausaufgaben schicken?", "Am Mittwoch ich bin wieder da.")
    return LetterReview(
        fits_the_task=fits, wrong_findings=list(wrong),
        points=[PointSeen(number=i, done=d, words="" if d == "missing" else words[i - 1],
                          better="" if d == "clear" else "Ab Mittwoch komme ich wieder.")
                for i, d in enumerate(done, 1)],
        communication=bands.get("communication", judged("B1_well", words[2], "")),
        correctness=bands.get("correctness", judged("A2_well")),
        vocabulary=bands.get("vocabulary", judged("B1", words[0], "")))


def slip(said="mit mein Sohn", correct="mit meinem Sohn", key="case.dative_preposition",
         confidence=0.95) -> MistakeOut:
    return MistakeOut(said=said, correct=correct, pattern_key=key, detail=None,
                      confidence=confidence, tutor_corrected=False, blocks_meaning=False)


ORDER = slip("Am Mittwoch ich bin", "Am Mittwoch bin ich", "word_order.verb_second")


class Marker:
    """Both models: finds the slips whose words are in the piece, and reviews as told
    (an exception: raises it)."""

    def __init__(self) -> None:
        self.slips = [slip(), ORDER]
        self.reviews: list[LetterReview | Exception] = []
        self.calls: list[dict] = []

    async def parse(self, schema, **asked):
        self.calls.append({"schema": schema, **asked})
        usage = Usage(asked["model"], 1000, 0, 100)
        if schema is ExchangeAnalysis:
            line = next(x for x in asked["input"].splitlines() if x.startswith("LEARNER:"))
            return Parsed(ExchangeAnalysis(
                mistakes=[s for s in self.slips if s.said in line], got_right=[], words=[],
                level="at", asr_doubt=False), usage, 0.1)
        value = self.reviews.pop(0) if self.reviews else review()
        if isinstance(value, Exception):
            raise value
        return Parsed(value, usage, 0.1)

    @property
    def read(self) -> list[dict]:
        return [c for c in self.calls if c["schema"] is LetterReview]


class Phone:
    def __init__(self, client, who: UUID) -> None:
        self.client, self.id, self.headers = client, who, bearer(make_token(who))

    def page(self) -> dict:
        r = self.client.get("/v1/me/letters", headers=self.headers)
        assert r.status_code == 200, r.text
        return r.json()

    def hand_in(self, text=LETTER, task="kurs", key: str | None = None, seconds=900):
        return self.client.post(
            "/v1/me/letters", json={"task": task, "text": text, "seconds": seconds},
            headers={**self.headers, "Idempotency-Key": key or f"key-{uuid4()}"})

    def letter(self, letter_id: str):
        return self.client.get(f"/v1/me/letters/{letter_id}", headers=self.headers)

    def again(self, letter_id: str):
        return self.client.post(f"/v1/me/letters/{letter_id}/again", headers=self.headers)


@pytest.fixture
def model() -> Marker:
    return Marker()


@pytest.fixture
def letters(keys) -> InMemoryLetters:
    return InMemoryLetters(keys=keys)


@pytest.fixture
def config() -> dict:
    return {"features": "letters"}


@pytest.fixture
def api(client, letters, model, config):
    app.dependency_overrides[get_settings] = lambda: settings(**config)
    app.dependency_overrides[get_letters] = lambda: letters
    app.dependency_overrides[get_letter_model] = lambda: model
    with client:  # (one loop for all requests, so the marking goes on between them)
        yield client


@pytest.fixture
def phone_of(api, learners):
    def phone(level=CefrLevel.A2, **profile) -> Phone:
        who = uuid4()
        learners.rows[who] = Learner(id=who, display_name="Mia", level=level, **profile)
        return Phone(api, who)
    return phone


@pytest.fixture
def mia(phone_of) -> Phone:
    return phone_of()
