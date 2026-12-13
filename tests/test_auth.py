import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_history import MADRID, OWNER, add

import api.main as api_main
from auth import cli
from auth.store import SESSION_DAYS, AuthError
from history.store import RoutineStore

ANON = TestClient(api_main.app)


def register(email="eva@example.com", password="contraseña-segura", **extra):
    return ANON.post("/api/auth/register", json={"email": email, "password": password, **extra})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_logs_in_as_a_normal_user():
    body = register().json()
    assert body["user"]["role"] == "user"
    assert ANON.get("/api/auth/me", headers=bearer(body["token"])).json()["email"] == (
        "eva@example.com"
    )


def test_register_cannot_create_an_admin():
    assert register(role="admin").json()["user"]["role"] == "user"


@pytest.mark.parametrize(
    "email, password, message",
    [
        ("no-es-un-email", "contraseña-segura", "email"),
        ("eva@example.com", "corta", "8 caracteres"),
    ],
)
def test_register_rejects_invalid_data(email, password, message):
    response = register(email, password)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_email_is_unique_regardless_of_case():
    register("Eva@Example.com")
    assert register("eva@example.com ").status_code == 400


def test_login_and_logout():
    register()
    token = ANON.post(
        "/api/auth/login", json={"email": "EVA@example.com", "password": "contraseña-segura"}
    ).json()["token"]
    assert ANON.get("/api/auth/me", headers=bearer(token)).status_code == 200
    assert ANON.post("/api/auth/logout", headers=bearer(token)).status_code == 204
    assert ANON.get("/api/auth/me", headers=bearer(token)).status_code == 401


@pytest.mark.parametrize("email", ["eva@example.com", "nadie@example.com"])
def test_wrong_credentials_give_the_same_answer(email):
    register()
    response = ANON.post("/api/auth/login", json={"email": email, "password": "otra-clave-123"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Email o contraseña incorrectos."


def test_sessions_expire(user_store, user):
    started = datetime.now(UTC) - timedelta(days=SESSION_DAYS + 1)
    token = user_store.start_session(user, now=started)
    assert user_store.user_for_token(token) is None


def test_secrets_are_not_stored_in_clear(user_store, tmp_path):
    token = register("x@example.com", "clave-en-claro-123").json()["token"]
    dump = "\n".join(sqlite3.connect(tmp_path / "history.sqlite3").iterdump())
    assert "clave-en-claro-123" not in dump
    assert token not in dump


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/api/sessions"),
        ("get", "/api/routines?month=2026-12"),
        ("get", "/api/routines/x"),
        ("put", "/api/routines/x/completion"),
        ("post", "/api/judge"),
        ("get", "/api/evaluation/runs"),
    ],
)
def test_private_endpoints_need_login(method, path):
    assert getattr(ANON, method)(path, headers=bearer("token-inventado")).status_code == 401
    assert getattr(ANON, method)(path).status_code == 401


@pytest.mark.parametrize("method, path", [("post", "/api/judge"), ("get", "/api/evaluation/runs")])
def test_admin_tools_reject_normal_users(user_client, method, path):
    assert getattr(user_client, method)(path).status_code == 403


def test_public_endpoints_need_no_login():
    assert ANON.get("/api/options").status_code == 200


def test_users_only_see_their_own_routines(routine_store, user, user_client):
    other = add(routine_store, datetime(2026, 12, 4, 20, tzinfo=MADRID), owner=OWNER)
    assert user_client.get("/api/routines", params={"month": "2026-12"}).json() == []
    assert user_client.get(f"/api/routines/{other.id}").status_code == 404
    response = user_client.put(f"/api/routines/{other.id}/completion", json={"completed": True})
    assert response.status_code == 404
    assert routine_store.get(OWNER, other.id).completed_at is None


def test_routines_from_before_accounts_get_no_owner(tmp_path):
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE routines (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, "
            "day TEXT NOT NULL, model TEXT NOT NULL, session_input TEXT NOT NULL, "
            "plan TEXT NOT NULL, completed_at TEXT)"
        )
        connection.execute(
            "INSERT INTO routines VALUES ('old', '2026-12-01T10:00:00+01:00', '2026-12-01', "
            "'m', '{}', '{}', NULL)"
        )
    store = RoutineStore(path)
    added = add(store, datetime(2026, 12, 4, 20, tzinfo=MADRID))
    assert store.get(OWNER, added.id) is not None
    assert store.get(OWNER, "old") is None


def test_cli_creates_and_promotes_admins(user_store, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HISTORY_DB_PATH", str(tmp_path / "history.sqlite3"))
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "clave-admin-123")
    assert cli.main(["create-admin", "jefa@example.com"]) == 0
    assert user_store.by_email("jefa@example.com").role == "admin"
    user_store.create_user("eva@example.com", "contraseña-segura")
    assert cli.main(["promote", "eva@example.com"]) == 0
    assert cli.main(["demote", "eva@example.com"]) == 0
    assert user_store.by_email("eva@example.com").role == "user"
    assert cli.main(["promote", "nadie@example.com"]) == 1


def test_create_user_rejects_duplicates(user_store, user):
    with pytest.raises(AuthError):
        user_store.create_user(user.email, "otra-contraseña")
