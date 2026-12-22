import re
from pathlib import Path
from uuid import uuid4

import pytest

from tests.conftest import bearer, make_token

MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"


def test_first_get_creates_profile_named_after_google_account(client, learners):
    sub = uuid4()
    r = client.get("/v1/me", headers=bearer(make_token(sub)))
    assert r.status_code == 200
    me = r.json()
    assert me["id"] == str(sub)
    assert me["display_name"] == "Mia"
    assert me["email"] == "mia@example.com"
    assert me["level"] == "A1"
    assert me["level_source"] == "default"
    assert me["onboarded"] is False
    assert sub in learners.rows


def test_no_name_in_google_account(client):
    token = make_token(user_metadata={})
    assert client.get("/v1/me", headers=bearer(token)).json()["display_name"] is None


def test_patch_saves_onboarding_answers(client):
    h = bearer()
    r = client.patch("/v1/me", headers=h, json={
        "display_name": "  Mimi ",
        "native_language": "sq",
        "other_languages": ["en", "it", "en"],
        "timezone": "Europe/Berlin",
        "level": "A2",
        "target_level": "B1",
        "target_date": "2027-03-01",
        "goals": ["work", "travel"],
        "exam": "telc",
        "goal_note": "Moving to Munich as a nurse.",
        "topics": ["Football", "cooking"],
        "daily_goal_minutes": 15,
        "onboarded": True,
    })
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["display_name"] == "Mimi"
    assert me["other_languages"] == ["en", "it"]
    assert me["level"] == "A2"
    assert me["level_source"] == "self_reported"
    assert me["topics"] == ["football", "cooking"]
    assert me["onboarded"] is True and me["onboarded_at"]
    # A later GET sees the same thing.
    assert client.get("/v1/me", headers=h).json() == me


def test_patch_merges_preferences_and_null_resets_one(client):
    h = bearer()
    client.patch("/v1/me", headers=h, json={"preferences": {"speaking_pace": "slow"}})
    r = client.patch("/v1/me", headers=h, json={"preferences": {"address": "sie", "voice": "marin"}})
    assert r.json()["preferences"] == {
        "voice": "marin", "speaking_pace": "slow", "explanations_in": None,
        "explanation_amount": None, "corrections": None, "address": "sie",
        "learning_styles": None, "placement": None,
    }
    r = client.patch("/v1/me", headers=h, json={"preferences": {"speaking_pace": None}})
    assert r.json()["preferences"]["speaking_pace"] is None
    assert r.json()["preferences"]["address"] == "sie"


def test_patch_leaves_unsent_fields_alone(client):
    h = bearer()
    client.patch("/v1/me", headers=h, json={"native_language": "sq", "exam": "goethe"})
    me = client.patch("/v1/me", headers=h, json={"exam": None}).json()
    assert me["native_language"] == "sq"
    assert me["exam"] is None


def test_patch_saves_the_onboarding_screen_answers(client):
    """What the app's onboarding sends (LearnerProfile.toPatch)."""
    h = bearer()
    r = client.patch("/v1/me", headers=h, json={
        "level": "A0",
        "goals": ["daily_life", "curiosity", "daily_life"],
        "preferences": {"learning_styles": [
            "vocab_in_context", "free_speaking", "vocab_in_context",
        ]},
        "onboarded": True,
    })
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["level"] == "A0"
    assert me["level_source"] == "self_reported"
    assert me["goals"] == ["daily_life", "curiosity"]
    assert me["preferences"]["learning_styles"] == ["vocab_in_context", "free_speaking"]
    assert me["onboarded"] is True
    assert client.get("/v1/me", headers=h).json() == me
    # Another preference leaves the styles alone; null resets them.
    r = client.patch("/v1/me", headers=h, json={"preferences": {"address": "sie"}})
    assert r.json()["preferences"]["learning_styles"] == ["vocab_in_context", "free_speaking"]
    r = client.patch("/v1/me", headers=h, json={"preferences": {"learning_styles": None}})
    assert r.json()["preferences"]["learning_styles"] is None


def test_patch_saves_the_placement_check(client):
    """What the app's placement page sends (PlacementRecord.toPatch): only
    the check, never the level, which it doesn't change."""
    h = bearer()
    client.patch("/v1/me", headers=h, json={"level": "A1", "onboarded": True})
    check = {
        "status": "done",
        "estimate": "A2",
        "self_level": "A1",
        "answers": [
            {"item": "p_kaffee", "outcome": "right", "ms": 3200},
            {"item": "g_bin", "outcome": "unsure", "ms": 5100},
        ],
        "version": 1,
        "at": "2000-01-01T00:00:00Z",  # the server says when
    }
    r = client.patch("/v1/me", headers=h, json={"preferences": {"placement": check}})
    assert r.status_code == 200, r.text
    me = r.json()
    saved = me["preferences"]["placement"]
    assert saved["status"] == "done" and saved["estimate"] == "A2"
    assert saved["self_level"] == "A1"
    assert saved["answers"][1] == {"item": "g_bin", "outcome": "unsure", "ms": 5100}
    assert saved["at"] and not saved["at"].startswith("2000")
    assert me["level"] == "A1" and me["level_source"] == "self_reported"
    assert client.get("/v1/me", headers=h).json() == me
    # Another preference leaves it alone; a declined one replaces it.
    r = client.patch("/v1/me", headers=h, json={"preferences": {"address": "sie"}})
    assert r.json()["preferences"]["placement"] == saved
    r = client.patch("/v1/me", headers=h, json={
        "preferences": {"placement": {"status": "declined", "self_level": "A1"}},
    })
    declined = r.json()["preferences"]["placement"]
    assert declined["status"] == "declined" and declined["estimate"] is None
    assert declined["answers"] == [] and declined["at"]


def test_patch_saves_whether_their_voice_may_go_to_openai(client):
    """The app asks before the first conversation (App Store guideline
    5.1.2(i)), and the settings can take it back."""
    h = bearer()
    assert "voice_consent" not in client.get("/v1/me", headers=h).json()["preferences"]

    def says(given: bool) -> dict:
        r = client.patch("/v1/me", headers=h, json={"preferences": {"voice_consent": {
            "given": given, "version": 1, "at": "2000-01-01T00:00:00Z",  # the server says when
        }}})
        assert r.status_code == 200, r.text
        return r.json()["preferences"]["voice_consent"]

    yes = says(True)
    assert yes["given"] is True and yes["version"] == 1
    assert yes["at"] and not yes["at"].startswith("2000")
    me = client.patch("/v1/me", headers=h, json={"preferences": {"address": "sie"}}).json()
    assert me["preferences"]["voice_consent"] == yes  # another preference leaves it alone
    assert client.get("/v1/me", headers=h).json() == me
    no = says(False)
    assert no["given"] is False and no["at"] >= yes["at"]


def test_onboarded_false_resets(client):
    h = bearer()
    client.patch("/v1/me", headers=h, json={"onboarded": True})
    assert client.patch("/v1/me", headers=h, json={"onboarded": False}).json()["onboarded"] is False


@pytest.mark.parametrize(
    "body",
    [
        {"level": "A3"},
        {"level": None},
        {"goals": ["fun"]},
        {"goals": None},
        {"timezone": "Mars/Olympus"},
        {"native_language": "English"},
        {"display_name": ""},
        {"display_name": "x" * 61},
        {"goal_note": "x" * 501},
        {"topics": [f"t{i}" for i in range(16)]},
        {"daily_goal_minutes": 0},
        {"preferences": {"speaking_pace": "fast"}},
        {"preferences": {"unknown": 1}},
        {"preferences": {"voice": "not-offered"}},
        {"preferences": {"learning_styles": ["quizzes"]}},
        {"preferences": {"learning_styles": "free_speaking"}},
        {"email": "x@example.com"},
        {"preferences": {"voice_consent": True}},
        {"preferences": {"voice_consent": {"version": 1}}},  # yes or no?
        {"preferences": {"voice_consent": {"given": True}}},  # to which wording?
        {"preferences": {"voice_consent": {"given": True, "version": 0}}},
        {"preferences": {"voice_consent": {"given": True, "version": 1, "to": "all"}}},
        {"level_source": "tutor"},
        {"preferences": {"placement": {"status": "done"}}},  # no estimate
        {"preferences": {"placement": {"status": "maybe"}}},
        {"preferences": {"placement": {"status": "declined", "level": "B1"}}},
        {"preferences": {"placement": {"status": "stopped", "answers": [
            {"item": "P Kaffee", "outcome": "right", "ms": 1},
        ]}}},
        {"preferences": {"placement": {"status": "stopped", "answers": [
            {"item": "p_kaffee", "outcome": "right", "ms": -1},
        ]}}},
        {"preferences": {"placement": {"status": "stopped", "answers": [
            {"item": "p_kaffee", "outcome": "right", "ms": 1, "card": 2},
        ]}}},
        {"preferences": {"placement": {"status": "stopped", "answers": [
            {"item": f"i{n}", "outcome": "wrong", "ms": 1} for n in range(11)
        ]}}},
    ],
)
def test_patch_rejects_invalid_values(client, body):
    assert client.patch("/v1/me", headers=bearer(), json=body).status_code == 422


@pytest.mark.parametrize(
    ("level", "styles", "automatic"),
    [
        ("A0", None, ("slow", "often", "light")),
        ("A1", None, ("slow", "often", "light")),
        ("A2", None, ("normal", "often", "normal")),
        ("B1", None, ("normal", "when_stuck", "normal")),
        ("B2", None, ("natural", "when_stuck", "thorough")),
        # The advanced who asked to speak freely are corrected more gently.
        ("B2", ["free_speaking"], ("natural", "when_stuck", "normal")),
        ("C1", ["gentle_corrections"], ("natural", "german_only", "normal")),
        ("C2", ["clear_explanations"], ("natural", "german_only", "thorough")),
    ],
)
def test_me_says_what_automatic_means_for_them(client, level, styles, automatic):
    """For the app's settings: "Automatisch · langsam". Their level's
    defaults, as the tutor's prompt resolves them."""
    h = bearer()
    body = {"level": level}
    if styles:
        body["preferences"] = {"learning_styles": styles}
    r = client.patch("/v1/me", headers=h, json=body)
    assert r.status_code == 200, r.text
    pace, amount, corrections = automatic
    expected = {
        "speaking_pace": pace,
        "explanations_in": "en",
        "explanation_amount": amount,
        "corrections": corrections,
        "address": "du",
    }
    assert r.json()["automatic"] == expected
    assert client.get("/v1/me", headers=h).json()["automatic"] == expected


def test_automatic_sets_their_own_choices_aside(client):
    """What they chose shows in `preferences`; `automatic` still says what
    the automatic choice would be, for each one."""
    h = bearer()
    me = client.patch("/v1/me", headers=h, json={
        "level": "A1",
        "preferences": {
            "speaking_pace": "natural",
            "explanation_amount": "german_only",
            "corrections": "thorough",
            "address": "sie",
            "explanations_in": "es",
        },
    }).json()
    assert me["preferences"]["speaking_pace"] == "natural"
    assert me["automatic"] == {
        "speaking_pace": "slow",
        "explanations_in": "en",
        "explanation_amount": "often",
        "corrections": "light",
        "address": "du",
    }
    # A reset to automatic changes nothing in `automatic` either.
    me = client.patch("/v1/me", headers=h, json={
        "preferences": {"speaking_pace": None},
    }).json()
    assert me["preferences"]["speaking_pace"] is None
    assert me["automatic"]["speaking_pace"] == "slow"


@pytest.mark.parametrize(
    ("native", "explained_in"), [(None, "en"), ("sq", "sq"), ("de", "en")],
)
def test_automatic_explains_in_their_own_language(client, native, explained_in):
    h = bearer()
    body = {"native_language": native} if native else {"level": "A2"}
    me = client.patch("/v1/me", headers=h, json=body).json()
    assert me["automatic"]["explanations_in"] == explained_in


def test_automatic_follows_the_level():
    """The same rules as the prompt: a learner with no preferences reads the
    same through `automatic_preferences` as through the properties the prompt uses."""
    from app.learners.schemas import CefrLevel, Learner, Preferences

    for level in CefrLevel:
        for styles in (None, ["free_speaking"], ["clear_explanations"]):
            learner = Learner(
                id=uuid4(),
                level=level,
                native_language="tr",
                preferences=Preferences(learning_styles=styles),
            )
            auto = learner.automatic_preferences
            assert auto.speaking_pace == learner.pace
            assert auto.explanations_in == learner.explanation_language == "tr"
            assert auto.explanation_amount == learner.explanation_amount
            assert auto.corrections == learner.corrections
            assert auto.address == learner.address


def test_me_needs_a_token(client):
    assert client.get("/v1/me").status_code == 401
    assert client.patch("/v1/me", json={}).status_code == 401


# ---- Deleting the account --------------------------------------------------------

def test_delete_removes_the_account(client, learners):
    """App Store guideline 5.1.1(v): who can sign up in the app can leave in it."""
    sub, someone_else = uuid4(), uuid4()
    h = bearer(make_token(sub))
    for who in (h, bearer(make_token(someone_else))):
        assert client.get("/v1/me", headers=who).status_code == 200
    r = client.delete("/v1/me", headers=h)
    assert r.status_code == 204 and r.content == b""
    assert set(learners.rows) == {someone_else}
    # The app asks again when the answer got lost.
    assert client.delete("/v1/me", headers=h).status_code == 204
    # Their token is good for an hour more; the account doesn't come back with it.
    assert client.get("/v1/me", headers=h).status_code == 401
    assert client.patch("/v1/me", headers=h, json={"level": "A2"}).status_code == 401
    assert set(learners.rows) == {someone_else}


def test_only_who_is_signed_in_can_delete_an_account(client):
    assert client.delete("/v1/me").status_code == 401


def test_everything_about_a_learner_goes_with_the_account():
    """The database takes it along ("on delete cascade"), so a new table that
    forgets it would keep what belongs to someone who has left, or refuse to
    let them go."""
    sql = "\n".join(re.sub(r"--[^\n]*", "", f.read_text()) for f in sorted(MIGRATIONS.glob("*.sql")))
    refer = re.findall(r"references\s+(?:public\.learners|auth\.users)\s*\(id\)([^,;)]*)", sql, re.I)
    assert len(refer) >= 10
    assert all("on delete cascade" in " ".join(how.lower().split()) for how in refer), refer
    columns = re.findall(r"^\s*(?:learner_id|user_id)\s+uuid([^,]*)", sql, re.I | re.M)
    assert len(columns) == len(refer) - 1  # all but learners.id itself
    assert all("references public.learners" in c for c in columns), columns
