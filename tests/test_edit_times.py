"""The latest edit wins (LearnerPatch.apply, `Edited-At` on PATCH /v1/me): a
change made earlier than the newest edit of a field, arriving later (an
offline phone, a second device), leaves the newer value."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.learners.schemas import Learner, LearnerPatch
from tests.conftest import bearer

T0 = datetime(2026, 12, 16, 10, tzinfo=UTC)


def at(minutes: int) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def test_an_older_edit_arriving_later_leaves_the_newer_value(client):
    h = bearer()
    newer = client.patch("/v1/me", headers=h | {"Edited-At": at(5)},
                         json={"preferences": {"speaking_pace": "natural"}})
    assert newer.json()["preferences"]["speaking_pace"] == "natural"
    late = client.patch("/v1/me", headers=h | {"Edited-At": at(1)},
                        json={"preferences": {"speaking_pace": "slow"}})
    assert late.status_code == 200
    # The answer is the learner as kept: the app takes it, newer value and all.
    assert late.json()["preferences"]["speaking_pace"] == "natural"


def test_only_the_fields_edited_later_are_kept(client):
    h = bearer()
    client.patch("/v1/me", headers=h | {"Edited-At": at(5)},
                 json={"preferences": {"speaking_pace": "natural"}})
    r = client.patch("/v1/me", headers=h | {"Edited-At": at(1)},
                     json={"level": "B1", "preferences": {"speaking_pace": "slow",
                                                          "address": "sie"}})
    me = r.json()
    assert me["level"] == "B1"  # never edited later
    assert me["preferences"]["address"] == "sie"
    assert me["preferences"]["speaking_pace"] == "natural"  # edited later


def test_a_newer_edit_wins(client):
    h = bearer()
    client.patch("/v1/me", headers=h | {"Edited-At": at(1)},
                 json={"preferences": {"corrections": "light"}})
    r = client.patch("/v1/me", headers=h | {"Edited-At": at(2)},
                     json={"preferences": {"corrections": "thorough"}})
    assert r.json()["preferences"]["corrections"] == "thorough"


def test_without_edited_at_a_change_is_made_now(client):
    h = bearer()
    client.patch("/v1/me", headers=h | {"Edited-At": at(1)}, json={"level": "A2"})
    r = client.patch("/v1/me", headers=h, json={"level": "B2"})  # now: later than T0+1
    assert r.json()["level"] == "B2"


def test_a_time_in_the_future_counts_as_now(client):
    h = bearer()
    future = (datetime.now(UTC) + timedelta(days=365)).isoformat()
    client.patch("/v1/me", headers=h | {"Edited-At": future}, json={"level": "C1"})
    # A real edit made a moment later still wins over the "future" one.
    r = client.patch("/v1/me", headers=h, json={"level": "A2"})
    assert r.json()["level"] == "A2"


def test_an_unreadable_time_counts_as_now_and_the_change_is_kept(client):
    r = client.patch("/v1/me", headers=bearer() | {"Edited-At": "yesterday-ish"},
                     json={"display_name": "Mimi"})
    assert r.status_code == 200 and r.json()["display_name"] == "Mimi"


def test_edit_times_are_never_sent(client):
    h = bearer()
    me = client.patch("/v1/me", headers=h, json={"level": "B1"}).json()
    assert "edited_at" not in me
    assert "edited_at" not in client.get("/v1/bootstrap", headers=h).json()["me"]


def test_apply_stamps_what_it_applied():
    learner = Learner(id=uuid4())
    patch = LearnerPatch.model_validate({"level": "A2", "preferences": {"address": "sie"}})
    out = patch.apply(learner, T0 + timedelta(hours=1), T0)
    assert out.edited_at == {"level": T0, "preferences.address": T0}
    older = LearnerPatch.model_validate({"level": "C1", "preferences": {"address": "du"}})
    kept = older.apply(out, T0 + timedelta(hours=1), T0 - timedelta(minutes=1))
    assert kept.level == out.level and kept.preferences.address == out.preferences.address
    assert kept.edited_at == out.edited_at


def test_a_null_reset_counts_as_an_edit_too():
    learner = LearnerPatch.model_validate({"preferences": {"speaking_pace": "slow"}}).apply(
        Learner(id=uuid4()), T0, T0)
    back = LearnerPatch.model_validate({"preferences": {"speaking_pace": None}})
    assert back.apply(learner, T0, T0 - timedelta(minutes=1)).preferences.speaking_pace == "slow"
    assert back.apply(learner, T0 + timedelta(minutes=1),
                      T0 + timedelta(minutes=1)).preferences.speaking_pace is None
