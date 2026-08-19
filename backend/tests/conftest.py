"""
Shared pytest fixtures.

Each test module gets a fresh SQLite database in a temp directory. The
``DATABASE_URL`` override must happen *before* ``database.session`` is imported,
because the engine is built at import time — hence the environment mutation at
module scope rather than inside a fixture.
"""

from __future__ import annotations

import os
import tempfile
from typing import Dict, Iterator

_TMP = tempfile.mkdtemp(prefix="aeg-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db".replace("\\", "/")
os.environ["ENVIRONMENT"] = "test"
os.environ["SEED_ON_STARTUP"] = "true"
os.environ.setdefault(
    "BIOMETRIC_ENCRYPTION_KEY", "dGVzdC1vbmx5LWtleS0zMi1ieXRlcy1sb25nLXh4eHg="
)
os.environ.setdefault("JWT_SECRET_KEY", "test-only-signing-key-not-for-production")
# Pin the deterministic encoder. Left on "auto" the suite would download model
# weights on first run — making tests slow, non-hermetic, and dependent on
# network access. The sentence-transformers path is exercised separately.
os.environ["RAG_EMBEDDING_BACKEND"] = "hashing"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    """Application client with startup (schema + seed) executed."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def anon_client(client: TestClient) -> Iterator[TestClient]:
    """A client that carries no cookies.

    ``TestClient`` persists cookies across requests, and logging in sets an
    httponly session cookie — so the shared ``client`` stops being anonymous the
    moment any auth fixture runs. Tests asserting a 401 must use this instead,
    or they silently assert nothing.
    """
    fresh = TestClient(client.app)
    fresh.cookies.clear()
    yield fresh


def _login(client: TestClient, email: str, password: str, role: str) -> Dict[str, str]:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password, "role": role}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["mfaRequired"] is False
    return {"Authorization": f"Bearer {payload['access_token']}"}


@pytest.fixture(scope="session")
def admin_headers(client: TestClient) -> Dict[str, str]:
    return _login(client, "admin@university.edu", "admin123", "Admin")


@pytest.fixture(scope="session")
def lecturer_headers(client: TestClient) -> Dict[str, str]:
    return _login(client, "john.smith@university.edu", "password123", "Lecturer")


@pytest.fixture(scope="session")
def student_headers(client: TestClient) -> Dict[str, str]:
    return _login(client, "jane.smith@student.edu", "password123", "Student")


@pytest.fixture
def db_session():
    """A raw database session for unit tests that bypass the API."""
    from database.session import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def fluent_keystrokes(count: int = 45) -> list[dict]:
    """Rhythmic, low-hesitation typing — reads as confident."""
    events, clock = [], 0.0
    for index in range(count):
        events.append(
            {"key": "a", "down_ms": clock, "up_ms": clock + 88 + (index % 3) * 4}
        )
        clock += 150 + (index % 4) * 6
    return events


def hesitant_keystrokes(count: int = 45) -> list[dict]:
    """Erratic timing with long pauses and corrections — reads as uncertain."""
    events, clock = [], 0.0
    for index in range(count):
        key = "Backspace" if index % 5 == 0 else "a"
        dwell = 60 + (index * 37) % 190
        events.append({"key": key, "down_ms": clock, "up_ms": clock + dwell})
        clock += dwell + (90 if index % 4 else 1900)
    return events
