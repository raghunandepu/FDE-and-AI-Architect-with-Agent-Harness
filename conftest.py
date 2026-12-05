import pytest

from backend import db


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Give every test its own freshly seeded database file."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
