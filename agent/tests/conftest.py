import pytest
from fastapi.testclient import TestClient

from agent import main, tools
from backend.main import app
from backend.tests.conftest import client, database

__all__ = ["client", "database"]


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    """Send the agent's requests to the test backend."""
    monkeypatch.setattr(tools, "backend", lambda: TestClient(app))


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Don't wait between retries of a stub model that fails."""
    monkeypatch.setattr(main, "RETRY_DELAY", 0)
