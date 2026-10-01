from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.schemas import CorrectionResponse
from app.services.custom_dictionary import apply_custom_corrections
from app.routes import correction as correction_route


def create_account(client, email="person@example.com"):
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct horse battery staple"},
    )
    assert response.status_code == 201
    return response.json()


def test_custom_dictionary_replaces_longest_phrases_and_tracks_source_positions():
    source = "SpellSense AI spell senses."
    rules = [
        {"original": "spell", "corrected": "word"},
        {"original": "spell senses", "corrected": "SpellSense"},
    ]

    transformed, positions, matches = apply_custom_corrections(source, rules)

    assert transformed == "SpellSense AI SpellSense."
    assert positions[:10] == list(range(10))
    assert matches[0]["original"] == "spell senses"
    assert source[matches[0]["start"]:matches[0]["end"]] == "spell senses"


def test_custom_dictionary_preserves_uppercase_and_applies_word_boundaries():
    transformed, _, matches = apply_custom_corrections(
        "SPEL SCOPE",
        [{"original": "spel", "corrected": "SpellSense"}],
    )

    assert transformed == "SPELLSENSE SCOPE"
    assert len(matches) == 1


def test_custom_correction_api_saves_lists_and_deletes_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_db()

    with TestClient(app) as client:
        account = create_account(client)
        headers = {"Authorization": f"Bearer {account['access_token']}"}
        created = client.post(
            "/api/custom-corrections",
            json={"original": "  SpellSence ", "corrected": " SpellSense "},
            headers=headers,
        )
        assert created.status_code == 200
        assert created.json()["original"] == "SpellSence"
        assert created.json()["corrected"] == "SpellSense"

        duplicate = client.post(
            "/api/custom-corrections",
            json={"original": "spellsence", "corrected": "SpellSense AI"},
            headers=headers,
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["id"] == created.json()["id"]

        rules = client.get("/api/custom-corrections", headers=headers)
        assert rules.status_code == 200
        assert rules.json()[0]["corrected"] == "SpellSense AI"

        deleted = client.delete(
            f"/api/custom-corrections/{created.json()['id']}", headers=headers
        )
        assert deleted.status_code == 200
        assert client.get("/api/custom-corrections", headers=headers).json() == []


def test_custom_corrections_are_applied_before_analysis(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_db()
    async def analyze(text, mode, language, known, use_local_model):
        return CorrectionResponse(
            original=text,
            corrected=text,
            errors=[],
            total_errors=0,
        )

    monkeypatch.setattr(correction_route, "correct_text", analyze)

    with TestClient(app) as client:
        account = create_account(client)
        database.save_custom_correction(account["user"]["id"], "SpellSence", "SpellSense")
        response = client.post(
            "/api/correct",
            json={
                "text": "SpellSence is ready.",
                "mode": "general",
                "use_local_model": False,
            },
            headers={"Authorization": f"Bearer {account['access_token']}"},
        )

    assert response.status_code == 200
    result = response.json()
    assert result["original"] == "SpellSence is ready."
    assert result["corrected"] == "SpellSense is ready."
    assert result["errors"][0]["original"] == "SpellSence"
    assert result["errors"][0]["corrected"] == "SpellSense"
    assert result["errors"][0]["start"] == 0
    assert result["errors"][0]["end"] == len("SpellSence")
