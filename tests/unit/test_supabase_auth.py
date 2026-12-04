from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from cryptography.hazmat.primitives.asymmetric import ec

from src import dependencies
from src.dependencies import AuthenticatedUser
from src.models.user_profile import UserProfile


def _request(settings):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def _credentials(token="signed-token"):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_optional_user_allows_local_use_without_supabase_url():
    settings = SimpleNamespace(supabase_url="", supabase_jwt_secret="")

    assert dependencies.get_optional_user(_request(settings), _credentials()) is None


def test_optional_user_verifies_es256_with_cached_jwks(monkeypatch):
    settings = SimpleNamespace(
        supabase_url="https://project.supabase.co/",
        supabase_jwt_secret="",
    )
    expected_payload = {
        "sub": "user-123",
        "email": "researcher@example.com",
        "iss": "https://project.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    signing_key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(expected_payload, signing_key, algorithm="ES256", headers={"kid": "test-key"})

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token):
            assert token == token_value
            return SimpleNamespace(key=signing_key.public_key())

    token_value = token
    def fake_jwks_client(url):
        assert url == "https://project.supabase.co"
        return FakeJwksClient()

    monkeypatch.setattr(dependencies, "_jwks_client", fake_jwks_client)

    user = dependencies.get_optional_user(_request(settings), _credentials(token))

    assert user == AuthenticatedUser(user_id="user-123", email="researcher@example.com")


def test_optional_user_supports_configured_hs256_fallback():
    settings = SimpleNamespace(
        supabase_url="https://project.supabase.co",
        supabase_jwt_secret="legacy-secret-with-at-least-32-bytes",
    )
    payload = {
        "sub": "user-456",
        "aud": "authenticated",
        "iss": "https://project.supabase.co/auth/v1",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    token = jwt.encode(
        payload,
        "legacy-secret-with-at-least-32-bytes",
        algorithm="HS256",
    )

    user = dependencies.get_optional_user(_request(settings), _credentials(token))

    assert user == AuthenticatedUser(user_id="user-456", email=None)


def test_optional_user_rejects_invalid_token():
    settings = SimpleNamespace(
        supabase_url="https://project.supabase.co",
        supabase_jwt_secret="",
    )
    with pytest.raises(HTTPException) as error:
        dependencies.get_optional_user(_request(settings), _credentials("not-a-jwt"))

    assert error.value.status_code == 401


@pytest.fixture
def profile_session():
    engine = create_engine("sqlite:///:memory:")
    UserProfile.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_profile_is_created_and_credits_reset_after_24_hours(profile_session):
    user = AuthenticatedUser(user_id="user-789", email="first@example.com")

    profile = dependencies.ensure_user_profile(profile_session, user)
    assert profile.daily_credits_remaining == 10
    reset_at = profile.credits_reset_at
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)
    assert reset_at > datetime.now(timezone.utc)

    profile.daily_credits_remaining = 2
    profile.credits_reset_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    profile_session.commit()

    refreshed = dependencies.ensure_user_profile(
        profile_session,
        AuthenticatedUser(user_id="user-789", email="updated@example.com"),
    )
    assert refreshed.daily_credits_remaining == 10
    assert refreshed.email == "updated@example.com"
    reset_at = refreshed.credits_reset_at
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)
    assert reset_at > datetime.now(timezone.utc)


def test_deduct_user_credit_returns_429_when_daily_balance_is_empty(profile_session):
    user = AuthenticatedUser(user_id="user-credits", email=None)
    profile = dependencies.ensure_user_profile(profile_session, user)
    profile.daily_credits_remaining = 0
    profile_session.commit()

    with pytest.raises(HTTPException) as error:
        dependencies.deduct_user_credit(profile_session, user)

    assert error.value.status_code == 429
    assert int(error.value.headers["Retry-After"]) > 0


def test_deduct_user_credit_decrements_only_the_authenticated_profile(profile_session):
    first_user = AuthenticatedUser(user_id="user-a", email=None)
    second_user = AuthenticatedUser(user_id="user-b", email=None)
    dependencies.ensure_user_profile(profile_session, first_user)
    dependencies.ensure_user_profile(profile_session, second_user)

    updated = dependencies.deduct_user_credit(profile_session, first_user)

    assert updated.daily_credits_remaining == 9
    assert (
        profile_session.query(UserProfile)
        .filter(UserProfile.user_id == second_user.user_id)
        .one()
        .daily_credits_remaining
        == 10
    )
