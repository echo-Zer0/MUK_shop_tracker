"""Shared pytest fixtures for Shop Visit Tracker backend tests."""

from __future__ import annotations

import re

import pytest

from shoptracker import create_app
from shoptracker.extensions import db


def extract_csrf_token(html: str) -> str:
    """Extract the CSRF token value from a rendered HTML form."""
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "CSRF token not found in HTML response"
    return match.group(1)


@pytest.fixture()
def app(tmp_path):
    """Create a Flask application configured with an isolated temporary SQLite DB."""
    storage_dir = tmp_path / "storage"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-for-pytest-32chars!",
            "STORAGE_DIR": storage_dir,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{storage_dir / 'db' / 'test.db'}",
            "RATELIMIT_ENABLED": False,
            "WTF_CSRF_ENABLED": True,
        }
    )
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Return a Flask test client for the isolated app."""
    return app.test_client()
