import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from auth.store import UserStore
from history.store import RoutineStore


@pytest.fixture(autouse=True)
def openrouter_environment(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "provider/generator-test")
    monkeypatch.setenv("JUDGE_MODEL", "provider/judge-test")


@pytest.fixture(autouse=True)
def routine_store(tmp_path):
    """Every test gets its own empty database, never the real one."""
    store = RoutineStore(tmp_path / "history.sqlite3")
    api_main.app.dependency_overrides[api_main.get_store] = lambda: store
    yield store
    api_main.app.dependency_overrides.pop(api_main.get_store, None)


@pytest.fixture(autouse=True)
def user_store(tmp_path):
    store = UserStore(tmp_path / "history.sqlite3")
    api_main.app.dependency_overrides[api_main.get_users] = lambda: store
    yield store
    api_main.app.dependency_overrides.pop(api_main.get_users, None)


@pytest.fixture
def user(user_store):
    return user_store.create_user("ana@example.com", "contraseña-segura")


@pytest.fixture
def user_client(user_store, user):
    token = user_store.start_session(user)
    return TestClient(api_main.app, headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def admin_client(user_store):
    admin = user_store.create_user("admin@example.com", "contraseña-admin", role="admin")
    token = user_store.start_session(admin)
    return TestClient(api_main.app, headers={"Authorization": f"Bearer {token}"})
