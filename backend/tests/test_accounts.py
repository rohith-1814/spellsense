from fastapi.testclient import TestClient

from app import database
from app.main import app


PASSWORD = "correct horse battery staple"


def register(client, email="writer@example.com"):
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 201
    return response.json()


def auth_headers(session):
    return {"Authorization": f"Bearer {session['access_token']}"}


def test_accounts_have_isolated_settings_dictionaries_and_history(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "accounts.db"))
    database.init_db()

    with TestClient(app) as client:
        first = register(client, "first@example.com")
        second = register(client, "second@example.com")
        first_headers = auth_headers(first)
        second_headers = auth_headers(second)

        unauthenticated = client.get("/api/auth/me")
        assert unauthenticated.status_code == 401

        updated = client.put(
            "/api/auth/settings",
            headers=first_headers,
            json={
                "auto_correct_spelling": False,
                "auto_correct_punctuation": True,
                "confidence_threshold": 0.97,
                "save_history": True,
                "corrections_enabled": True,
            },
        )
        assert updated.status_code == 200
        assert updated.json()["auto_correct_punctuation"] is True

        created = client.post(
            "/api/custom-corrections",
            headers=first_headers,
            json={"original": "SpellSence", "corrected": "SpellSense"},
        )
        assert created.status_code == 200
        assert client.get("/api/custom-corrections", headers=first_headers).json()
        assert client.get("/api/custom-corrections", headers=second_headers).json() == []

        corrected = client.post(
            "/api/correct",
            headers=first_headers,
            json={"text": "SpellSence is ready.", "use_local_model": False},
        )
        assert corrected.status_code == 200
        assert corrected.json()["corrected"] == "SpellSense is ready."
        assert client.get("/api/analytics/me", headers=first_headers).json()["total_corrections"] == 1
        assert client.get("/api/analytics/me", headers=second_headers).json()["total_corrections"] == 0

        assert client.delete("/api/auth/history", headers=first_headers).status_code == 204
        assert client.get("/api/analytics/me", headers=first_headers).json()["total_corrections"] == 0
        assert client.get("/api/custom-corrections", headers=first_headers).json()


def test_password_validation_login_logout_and_account_deletion(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "auth.db"))
    database.init_db()

    with TestClient(app) as client:
        short_password = client.post(
            "/api/auth/register",
            json={"email": "short@example.com", "password": "weak"},
        )
        assert short_password.status_code == 422

        session = register(client)
        login = client.post(
            "/api/auth/login",
            json={"email": "WRITER@example.com", "password": PASSWORD},
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == session["user"]["id"]

        wrong_password = client.post(
            "/api/auth/login",
            json={"email": "writer@example.com", "password": "wrong password"},
        )
        assert wrong_password.status_code == 401

        headers = auth_headers(session)
        deleted = client.delete("/api/auth/account", headers=headers)
        assert deleted.status_code == 204
        assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_password_change_revokes_every_session_and_logout_revokes_current_session(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "session-revocation.db"))
    database.init_db()

    with TestClient(app) as client:
        first_session = register(client)
        second_login = client.post(
            "/api/auth/login",
            json={"email": "writer@example.com", "password": PASSWORD},
        ).json()
        first_headers = auth_headers(first_session)
        second_headers = auth_headers(second_login)

        changed = client.put(
            "/api/auth/me/password",
            headers=first_headers,
            json={"current_password": PASSWORD, "new_password": "a new safe password phrase"},
        )
        assert changed.status_code == 204
        assert client.get("/api/auth/me", headers=first_headers).status_code == 401
        assert client.get("/api/auth/me", headers=second_headers).status_code == 401

        new_session = client.post(
            "/api/auth/login",
            json={"email": "writer@example.com", "password": "a new safe password phrase"},
        ).json()
        new_headers = auth_headers(new_session)
        assert client.post("/api/auth/logout", headers=new_headers).status_code == 204
        assert client.get("/api/auth/me", headers=new_headers).status_code == 401


def test_history_is_opt_in_and_feedback_belongs_to_authenticated_account(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "privacy.db"))
    database.init_db()

    with TestClient(app) as client:
        first = register(client, "first@example.com")
        second = register(client, "second@example.com")
        first_headers = auth_headers(first)
        second_headers = auth_headers(second)

        analyzed = client.post(
            "/api/correct",
            headers=first_headers,
            json={"text": "I recieved this.", "user_id": "second-account"},
        )
        assert analyzed.status_code == 200
        assert client.get("/api/analytics/me", headers=first_headers).json()["total_corrections"] == 0
        assert client.get("/api/analytics/me", headers=second_headers).json()["total_corrections"] == 0

        client.put(
            "/api/auth/settings",
            headers=first_headers,
            json={
                "auto_correct_spelling": True,
                "auto_correct_punctuation": False,
                "confidence_threshold": 0.9,
                "save_history": True,
                "corrections_enabled": False,
            },
        )
        disabled = client.post(
            "/api/correct",
            headers=first_headers,
            json={"text": "I recieved this."},
        )
        assert disabled.status_code == 403

        client.put(
            "/api/auth/settings",
            headers=first_headers,
            json={
                "auto_correct_spelling": True,
                "auto_correct_punctuation": False,
                "confidence_threshold": 0.9,
                "save_history": True,
                "corrections_enabled": True,
            },
        )
        client.post(
            "/api/correct",
            headers=first_headers,
            json={"text": "I recieved this.", "use_local_model": False},
        )
        assert client.get("/api/analytics/me", headers=first_headers).json()["total_corrections"] > 0

        feedback = client.post(
            "/api/feedback/incorrect-suggestion",
            headers=first_headers,
            json={"original": "recieved", "suggested": "received", "category": "spelling"},
        )
        assert feedback.status_code == 201
        assert client.get("/api/auth/export", headers=first_headers).json()["feedback"]
        assert client.get("/api/auth/export", headers=second_headers).json()["feedback"] == []
