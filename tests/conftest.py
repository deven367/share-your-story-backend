"""Shared fixtures for backend tests."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import storyteller.db as db
from server import app


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    """Redirect all DB operations to a fresh temporary database."""
    db_path = tmp_path / "test_stories.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.init_db()
    return db_path


@pytest.fixture()
def client():
    """FastAPI test client wired to the temporary DB."""
    with TestClient(app) as c:
        yield c
