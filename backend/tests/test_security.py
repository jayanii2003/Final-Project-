"""
Security regression tests.

Each test here pins a specific hole that existed in the original codebase. They
are regression tests in the strict sense: every one of them failed before.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

PROTECTED_GET = [
    "/api/admin/users",
    "/api/admin/stats",
    "/api/admin/approvals",
    "/api/questions/",
    "/api/exams/",
    "/api/modules/",
    "/api/analytics/admin/overview",
    "/api/analytics/lecturer/overview",
    "/api/analytics/student/stu-001",
    "/api/exam-session/attempts/stu-001",
    "/api/reports/students.csv",
    "/api/corpus/stats",
    "/api/auth/me",
]


@pytest.mark.parametrize("path", PROTECTED_GET)
def test_protected_endpoints_reject_anonymous(
    anon_client: TestClient, path: str
) -> None:
    """No protected route may serve an unauthenticated caller."""
    assert anon_client.get(path).status_code == 401, path


def test_forged_demo_token_is_rejected(anon_client: TestClient) -> None:
    """The old client-side fallback minted 'demo_token_<ts>' cookies on any
    login failure, and route guards only checked cookie *presence*."""
    for token in ("demo_token_1700000000", "not.a.jwt", "Bearer", "null", "undefined"):
        response = anon_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401, token

    for cookie in ("auth_token", "lecturer_token", "admin_token"):
        fresh = TestClient(anon_client.app)
        fresh.cookies.set(cookie, "demo_token_1700000000")
        assert fresh.get("/api/auth/me").status_code == 401, cookie


def test_mfa_pending_token_cannot_access_resources(anon_client: TestClient) -> None:
    """A token issued between the password and biometric factors must be inert."""
    from auth.security import create_mfa_pending_token

    token = create_mfa_pending_token({"sub": "stu-001", "role": "Student"})
    response = anon_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_login_does_not_enumerate_accounts(client: TestClient) -> None:
    """An unknown email and a wrong password must be indistinguishable."""
    unknown = client.post(
        "/api/auth/login",
        json={"email": "nobody@student.edu", "password": "x", "role": "Student"},
    )
    wrong = client.post(
        "/api/auth/login",
        json={
            "email": "jane.smith@student.edu",
            "password": "definitely-wrong",
            "role": "Student",
        },
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]


def test_pending_account_cannot_sign_in(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={
            "email": "alan.turing@university.edu",
            "password": "password123",
            "role": "Lecturer",
        },
    )
    assert response.status_code == 403
    assert "approval" in response.json()["detail"].lower()


def test_student_cannot_reach_staff_routes(
    client: TestClient, student_headers: dict
) -> None:
    assert client.get("/api/admin/users", headers=student_headers).status_code == 403
    assert (
        client.get("/api/analytics/lecturer/overview", headers=student_headers).status_code
        == 403
    )
    assert (
        client.post(
            "/api/questions/",
            headers=student_headers,
            json={
                "module_code": "CS303",
                "topic": "Injection",
                "difficulty": "Beginner",
                "text": "A question a student should not be able to create.",
                "options": ["a", "b"],
                "correct_answer": "a",
            },
        ).status_code
        == 403
    )


def test_student_cannot_read_another_students_records(
    client: TestClient, student_headers: dict
) -> None:
    """``/attempts/{student_id}`` originally returned any student's results."""
    assert (
        client.get("/api/analytics/student/stu-002", headers=student_headers).status_code
        == 403
    )
    assert (
        client.get(
            "/api/exam-session/attempts/stu-002", headers=student_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/reports/student/stu-002/transcript", headers=student_headers
        ).status_code
        == 403
    )


def test_answer_key_is_not_exposed_to_students(
    client: TestClient, student_headers: dict, lecturer_headers: dict
) -> None:
    """A student listing the bank must not receive correct answers."""
    student_view = client.get(
        "/api/questions/?module_code=CS303", headers=student_headers
    ).json()
    assert student_view["includesAnswers"] is False
    for question in student_view["questions"]:
        assert "correctAnswer" not in question
        assert "explanation" not in question

    staff_view = client.get(
        "/api/questions/?module_code=CS303", headers=lecturer_headers
    ).json()
    assert staff_view["includesAnswers"] is True
    assert any(q.get("correctAnswer") for q in staff_view["questions"])


def test_exam_start_does_not_leak_answers(
    client: TestClient, student_headers: dict
) -> None:
    response = client.get("/api/exam-session/exam-001/start", headers=student_headers)
    assert response.status_code == 200
    for question in response.json()["questions"]:
        assert "correctAnswer" not in question
        assert "correct_answer" not in question
        assert "explanation" not in question


def test_admin_cannot_delete_own_account(
    client: TestClient, admin_headers: dict
) -> None:
    me = client.get("/api/auth/me", headers=admin_headers).json()
    response = client.delete(f"/api/admin/users/{me['id']}", headers=admin_headers)
    assert response.status_code == 409


def test_biometric_data_is_encrypted_at_rest(db_session) -> None:
    """Raw keystroke telemetry must be unreadable in the physical column."""
    import uuid

    from sqlalchemy import text

    from models.domain import BiometricSampleDB, timestamp_str

    marker = f"unique-plaintext-{uuid.uuid4().hex}"
    sample = BiometricSampleDB(
        id=f"bio-test-{uuid.uuid4().hex[:8]}",
        user_id="stu-001",
        context="test",
        typing_pattern=marker,
        keystroke_events=[{"key": marker, "dwell_ms": 100}],
        captured_at=timestamp_str(),
    )
    db_session.add(sample)
    db_session.commit()

    raw = db_session.execute(
        text(
            "SELECT typing_pattern, keystroke_events FROM biometric_samples WHERE id = :i"
        ),
        {"i": sample.id},
    ).one()

    # The stored bytes must be an AES-GCM token, not the plaintext.
    assert marker not in (raw[0] or "")
    assert marker not in (raw[1] or "")
    assert raw[0].startswith("aeg1.")
    assert raw[1].startswith("aeg1.")

    # ...but the ORM must round-trip it transparently.
    db_session.expunge_all()
    reloaded = (
        db_session.query(BiometricSampleDB)
        .filter(BiometricSampleDB.id == sample.id)
        .one()
    )
    assert reloaded.typing_pattern == marker
    assert reloaded.keystroke_events[0]["key"] == marker


def test_upload_filenames_cannot_traverse(tmp_path) -> None:
    """A crafted filename must not influence the stored path."""
    import asyncio

    from services.storage import UPLOAD_DIR, save_upload

    result = asyncio.run(
        save_upload(b"payload", "../../../../database/aeg_database.db", "application/pdf")
    )
    assert ".." not in result["url"]
    assert result["url"].startswith("/uploads/pdfs/")
    assert result["storedName"].endswith(".pdf")
    # The display name is sanitised but retains no path component.
    assert "/" not in result["filename"] and "\\" not in result["filename"]
    stored = (UPLOAD_DIR / "pdfs" / result["storedName"]).resolve()
    assert stored.is_relative_to(UPLOAD_DIR.resolve())
    stored.unlink(missing_ok=True)


def test_legacy_passlib_hashes_still_verify_and_are_upgraded() -> None:
    """Accounts created by the original implementation must still sign in.

    The original stored passlib ``sha256_crypt`` digests. Rejecting those would
    lock every pre-existing user out of the upgraded system; instead they verify
    once and are reported as needing a rehash, so the login path silently
    migrates them to PBKDF2.
    """
    passlib = pytest.importorskip(
        "passlib.hash", reason="passlib is only needed for legacy-hash migration"
    )
    legacy = passlib.sha256_crypt.using(rounds=535_000).hash("password123")
    assert legacy.startswith("$5$"), legacy

    from auth.passwords import (
        hash_password,
        is_native_hash,
        needs_rehash,
        verify_password,
    )

    assert not is_native_hash(legacy)
    assert verify_password("password123", legacy)
    assert not verify_password("wrong-password", legacy)
    # Reported as stale, which is what triggers the transparent upgrade.
    assert needs_rehash(legacy)

    upgraded = hash_password("password123")
    assert is_native_hash(upgraded)
    assert verify_password("password123", upgraded)
    assert not needs_rehash(upgraded)


def test_unknown_hash_scheme_is_refused_not_crashed() -> None:
    from auth.passwords import needs_rehash, verify_password

    for junk in ("$9$unknown$scheme", "plaintext-password", "$2b$notreallybcrypt"):
        assert verify_password("password123", junk) is False, junk
        assert needs_rehash(junk) is True, junk


def test_password_hashing_is_not_reversible() -> None:
    from auth.passwords import hash_password, needs_rehash, verify_password

    hashed = hash_password("correct horse battery staple")
    assert "correct horse" not in hashed
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("Correct horse battery staple", hashed)
    assert not verify_password("", hashed)
    assert not verify_password("anything", "malformed$hash")
    assert not needs_rehash(hashed)
    # Two hashes of the same password must differ (random per-password salt).
    assert hash_password("same") != hash_password("same")
