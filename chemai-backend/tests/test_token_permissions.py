"""Token contracts and explicit business permission expectations.

Tests use python-jose to inspect/sign tokens; no handwritten JWT implementation.
Time moves deterministically without sleeping or replacing cryptographic checks.
"""

import secrets
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from jose import jwt

from app import auth
from app.auth import AuthSettings, Permission, Principal
from app.models import Role


@pytest.fixture
def token_settings():
    return AuthSettings(secrets.token_hex(32), expire_minutes=5)


def test_token_generation_claims_signature_and_roundtrip(monkeypatch, token_settings):
    now = int(time.time())
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now))
    token = auth.create_access_token(123, token_settings)
    claims = jwt.decode(token, token_settings.secret_key, algorithms=["HS256"])
    assert jwt.get_unverified_header(token)["alg"] == "HS256"
    assert claims == {"sub": "123", "iat": now, "exp": now + 300, "ver": 0}
    assert auth.decode_access_token(token, token_settings) == 123
    # The exact claim set excludes role, credentials and student personal data.
    assert token_settings.secret_key not in repr(token_settings)


def test_expiry_boundary_without_sleep(monkeypatch, token_settings):
    now = int(time.time())
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now))
    token = auth.create_access_token(123, token_settings)
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now + 299))
    assert auth.decode_access_token(token, token_settings) == 123
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now + 300))
    with pytest.raises(HTTPException) as exc:
        auth.decode_access_token(token, token_settings)
    assert exc.value.status_code == 401
    assert exc.value.headers["WWW-Authenticate"] == "Bearer"


def test_token_signed_by_other_secret_rejected(token_settings):
    token = auth.create_access_token(123, token_settings)
    with pytest.raises(HTTPException) as exc:
        auth.decode_access_token(token, AuthSettings(secrets.token_hex(32)))
    assert exc.value.status_code == 401


@pytest.mark.parametrize("subject", ["", "0", "-1", "01", "1.0", "1e3", str(2**63), None, [], True, 123])
def test_invalid_subjects_rejected(token_settings, subject):
    now = int(time.time())
    token = jwt.encode({"sub": subject, "iat": now, "exp": now + 300}, token_settings.secret_key, algorithm="HS256")
    with pytest.raises(HTTPException) as exc:
        auth.decode_access_token(token, token_settings)
    assert exc.value.status_code == 401


# Expectations come from the requested business rules, independent of the
# implementation's ROLE_PERMISSIONS mapping, to detect accidental grants.
EXPECTED_PERMISSIONS = {
    Role.TEACHER: {Permission.BANK_MANAGE, Permission.EXAM_MANAGE, Permission.CLASS_READ, Permission.REPORT_READ},
    Role.STUDENT: {Permission.ANSWER_SUBMIT, Permission.REPORT_READ},
    Role.PARENT: {Permission.REPORT_READ},
}


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("permission", list(Permission))
def test_complete_role_permission_matrix(role, permission):
    principal = Principal(1, "test-user", role, 1)
    expected = permission in EXPECTED_PERMISSIONS[role]
    assert principal.allows(permission) is expected
    check = auth.require_permission(permission)
    if expected:
        assert check(principal) is principal
    else:
        with pytest.raises(HTTPException) as exc:
            check(principal)
        assert exc.value.status_code == 403


def test_password_hashes_use_independent_salt():
    password = "A test password 12345"
    first, second = auth.hash_password(password), auth.hash_password(password)
    assert first != second and first != password and second != password
    assert auth.verify_password(password, first) and auth.verify_password(password, second)
    assert not auth.verify_password(password + "wrong", first)
