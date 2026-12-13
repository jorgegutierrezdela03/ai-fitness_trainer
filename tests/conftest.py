import pytest

import api.main as api_main
from history.store import RoutineStore


@pytest.fixture(autouse=True)
def routine_store(tmp_path):
    """Every test gets its own empty history, never the real database."""
    store = RoutineStore(tmp_path / "history.sqlite3")
    api_main.app.dependency_overrides[api_main.get_store] = lambda: store
    yield store
    api_main.app.dependency_overrides.pop(api_main.get_store, None)
