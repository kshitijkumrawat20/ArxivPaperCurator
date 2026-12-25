from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from cryptography.hazmat.primitives.asymmetric import rsa

from src import dependencies
from src.dependencies import AuthenticatedUser
from src.models.billing import CreditTransaction
from src.models.user_profile import UserProfile


def _request(settings):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def _credentials(token="signed-token"):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_optional_user_allows_local_use_without_clerk_jwks_url():
    settings = SimpleNamespace(clerk_jwks_url="")

    assert dependencies.get_optional_user(_request(settings), _credentials()) is None


def test_optional_user_verifies_rs256_with_cached_jwks(monkeypatch):
    settings = SimpleNamespace(
        clerk_jwks_url="https://clerk.example.com/.well-known/jwks.json",
    )
    expected_payload = {
        "sub": "user_123",
        "email": "researcher@example.com",
        "iss": "https://clerk.example.com",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(expected_payload, signing_key, algorithm="RS256", headers={"kid": "test-key"})

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token):
            assert token == token_value
            return SimpleNamespace(key=signing_key.public_key())

    token_value = token
    def fake_jwks_client(url):
        assert url == "https://clerk.example.com/.well-known/jwks.json"
        return FakeJwksClient()

    monkeypatch.setattr(dependencies, "_jwks_client", fake_jwks_client)

    user = dependencies.get_optional_user(_request(settings), _credentials(token))

    assert user == AuthenticatedUser(user_id="user_123", email="researcher@example.com")


def test_optional_user_rejects_invalid_token():
    settings = SimpleNamespace(
        clerk_jwks_url="https://clerk.example.com/.well-known/jwks.json",
    )
    with pytest.raises(HTTPException) as error:
        dependencies.get_optional_user(_request(settings), _credentials("not-a-jwt"))

    assert error.value.status_code == 401


@pytest.fixture
def profile_session():
    engine = create_engine("sqlite:///:memory:")
    UserProfile.__table__.create(engine)
    CreditTransaction.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_signup_credits_do_not_reset_after_24_hours(profile_session):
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
    assert refreshed.daily_credits_remaining == 2
    assert refreshed.email == "updated@example.com"
    reset_at = refreshed.credits_reset_at
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)
    assert reset_at < datetime.now(timezone.utc)


def test_deduct_user_credit_returns_429_when_daily_balance_is_empty(profile_session):
    user = AuthenticatedUser(user_id="user-credits", email=None)
    profile = dependencies.ensure_user_profile(profile_session, user)
    profile.daily_credits_remaining = 0
    profile_session.commit()

    with pytest.raises(HTTPException) as error:
        dependencies.deduct_user_credit(profile_session, user)

    assert error.value.status_code == 429
    assert error.value.detail["code"] == "credits_exhausted"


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


def test_workspace_models_limit_user_ids_to_clerk_subject_length():
    from src.models.saved_paper import SavedPaper
    from src.models.saved_project import SavedProject

    assert UserProfile.__table__.c.user_id.type.length == 128
    assert SavedPaper.__table__.c.user_id.type.length == 128
    assert SavedProject.__table__.c.user_id.type.length == 128


def test_completed_copilot_sync_and_stream_persist_credits(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from src.routers.ask import ask_router, stream_router
    from src.schema.api.ask import AskResponse

    engine = create_engine(f"sqlite:///{tmp_path / 'credits.db'}")
    UserProfile.__table__.create(engine)
    CreditTransaction.__table__.create(engine)
    sessions = sessionmaker(engine)
    app = FastAPI()
    app.include_router(ask_router)
    app.include_router(stream_router)
    app.state.database = SimpleNamespace(get_session=sessions)
    app.state.settings = SimpleNamespace(rate_limit=SimpleNamespace(enabled=False), selected_llm_model="test-model")
    monkeypatch.setattr("src.routers.ask.get_settings", lambda: app.state.settings)
    app.dependency_overrides[dependencies.get_optional_user] = lambda: AuthenticatedUser(user_id="reader", email=None)
    for dep in (dependencies.get_embeddings_service, dependencies.get_opensearch_client,
                dependencies.get_langfuse_tracer, dependencies.get_ollama_client):
        app.dependency_overrides[dep] = lambda: MagicMock()
    cached = AskResponse(query="transformers", answer="A grounded answer", sources=[], chunks_used=1, search_mode="bm25")
    app.dependency_overrides[dependencies.get_cache_client] = lambda: SimpleNamespace(
        find_cached_response=AsyncMock(return_value=cached))
    with TestClient(app) as client:
        for path, balance in [("/ask", 9), ("/stream", 8)]:
            response = client.post(path, json={"query": "transformers"})
            assert response.status_code == 200 and cached.answer in response.text
            with sessions() as db:
                assert db.get(UserProfile, "reader").daily_credits_remaining == balance
    engine.dispose()
