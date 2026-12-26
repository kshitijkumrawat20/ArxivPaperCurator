from functools import lru_cache
from dataclasses import dataclass
from typing import Annotated, Any, Generator, Optional
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import jwt
import sentry_sdk
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SQLAlchemySession

from src.config import Settings
from src.db.interfaces.base import BaseDatabase
from src.services.arxiv.client import ArxivClient
from src.services.cache.client import CacheClient
from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.langfuse.client import LangfuseTracer
from src.services.opensearch.client import OpenSearchClient
from src.services.pdf_parser.parser import PDFParserService
from src.services.telegram.bot import TelegramBot
from src.services.agents.agentic_rag import AgenticRAGService
from src.services.agents.factory import make_agentic_rag_service
from src.models.user_profile import UserProfile
from src.models.billing import CreditTransaction
from src.services.billing.ledger import lock_profile, record_change


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str | None


bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=8)
def _jwks_client(clerk_jwks_url: str) -> PyJWKClient:
    return PyJWKClient(clerk_jwks_url, cache_keys=True, lifespan=3600, timeout=5)


def _clerk_issuer(clerk_jwks_url: str) -> str:
    parsed_url = urlsplit(clerk_jwks_url)
    if (
        parsed_url.scheme != "https"
        or not parsed_url.netloc
        or parsed_url.path != "/.well-known/jwks.json"
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ValueError("CLERK_JWKS_URL must be an HTTPS Clerk JWKS URL")
    return f"{parsed_url.scheme}://{parsed_url.netloc}"


def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> AuthenticatedUser | None:
    """Verify a Clerk session token, while allowing local unauthenticated use."""
    if credentials is None:
        return None

    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        settings = get_settings()
    clerk_jwks_url = settings.clerk_jwks_url.strip()
    if not clerk_jwks_url:
        return None

    token = credentials.credentials
    try:
        issuer = _clerk_issuer(clerk_jwks_url)
        signing_key = _jwks_client(clerk_jwks_url).get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"require": ["exp", "sub", "iss"]},
        )
    except PyJWKClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk signing keys are temporarily unavailable",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk JWKS URL is not configured correctly",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id or len(user_id) > 128:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token does not contain a valid user subject",
            headers={"WWW-Authenticate": "Bearer"},
        )
    email = payload.get("email")
    if sentry_sdk.is_initialized():
        sentry_sdk.set_user({"id": user_id})
    return AuthenticatedUser(user_id=user_id, email=email if isinstance(email, str) else None)


def get_current_user(user: Annotated[AuthenticatedUser | None, Depends(get_optional_user)]) -> AuthenticatedUser:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def ensure_user_profile(db: SQLAlchemySession, user: AuthenticatedUser) -> UserProfile:
    """Grant signup credits once, or record the unchanged opening balance of a legacy account."""
    profile = lock_profile(db, user.user_id)
    if profile is None:
        try:
            with db.begin_nested():
                profile = UserProfile(user_id=user.user_id, email=user.email, daily_credits_remaining=0)
                db.add(profile)
                db.flush()
                record_change(db, profile, 10, "signup_grant")
        except IntegrityError:
            profile = lock_profile(db, user.user_id)
            if profile is None:
                raise
    elif not db.query(CreditTransaction.id).filter_by(user_id=user.user_id).first():
        opening = profile.daily_credits_remaining
        profile.daily_credits_remaining = 0
        record_change(db, profile, opening, "adjustment", details={"reason": "opening_balance"})
    if user.email:
        profile.email = user.email
    db.commit()
    return profile


def _available_credit(db: SQLAlchemySession, user: AuthenticatedUser) -> UserProfile:
    ensure_user_profile(db, user)
    profile = lock_profile(db, user.user_id)
    if profile.daily_credits_remaining <= 0:
        raise HTTPException(status_code=429, detail={
            "code": "credits_exhausted", "message": "Your research credits are exhausted. Add credits to continue."
        })
    return profile


def deduct_user_credit(db: SQLAlchemySession, user: AuthenticatedUser) -> UserProfile:
    profile = _available_credit(db, user)
    record_change(db, profile, -1, "usage_debit")
    db.commit()
    return profile


def credit_on_success(request: Request, user: Annotated[AuthenticatedUser, Depends(get_current_user)]):
    """Check admission now and debit in a fresh session before delivering success."""
    database = get_database(request)
    with database.get_session() as db:
        _available_credit(db, user)

    def debit():
        with database.get_session() as db:
            deduct_user_credit(db, user)

    return debit


def consume_user_credit(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> Generator[None, None, None]:
    """Check admission, then debit only after a valid, successful handler response."""
    debit = credit_on_success(request, user)
    yield
    debit()



@lru_cache
def get_settings() -> Settings:
    """Get application settings."""
    return Settings()


def get_request_settings(request: Request) -> Settings:
    """Get settings from the request state."""
    return request.app.state.settings


def get_database(request: Request) -> BaseDatabase:
    """Get database from the request state."""
    return request.app.state.database


def get_db_session(database: Annotated[BaseDatabase, Depends(get_database)]) -> Generator[Session, None, None]:
    """Get database session dependency."""
    with database.get_session() as session:
        yield session


def get_opensearch_client(request: Request) -> OpenSearchClient:
    """Get OpenSearch client from the request state."""
    return request.app.state.opensearch_client


def get_arxiv_client(request: Request) -> ArxivClient:
    """Get arXiv client from the request state."""
    return request.app.state.arxiv_client


def get_pdf_parser(request: Request) -> PDFParserService:
    """Get PDF parser service from the request state."""
    return request.app.state.pdf_parser


def get_embeddings_service(request: Request) -> JinaEmbeddingsClient:
    """Get embeddings service from the request state."""
    return request.app.state.embeddings_service


def get_ollama_client(request: Request) -> Any:
    """Backward-compatible name for the configured LLM provider client."""
    return request.app.state.llm_client


def get_langfuse_tracer(request: Request) -> LangfuseTracer:
    """Get Langfuse tracer from the request state."""
    return request.app.state.langfuse_tracer


def get_cache_client(request: Request) -> CacheClient | None:
    """Get cache client from the request state."""
    return getattr(request.app.state, "cache_client", None)


def get_telegram_service(request: Request) -> Optional[TelegramBot]:
    """Get Telegram service from the request state."""
    return getattr(request.app.state, "telegram_service", None)


# Dependency annotations
SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[BaseDatabase, Depends(get_database)]
SessionDep = Annotated[Session, Depends(get_db_session)]
OpenSearchDep = Annotated[OpenSearchClient, Depends(get_opensearch_client)]
ArxivDep = Annotated[ArxivClient, Depends(get_arxiv_client)]
PDFParserDep = Annotated[PDFParserService, Depends(get_pdf_parser)]
EmbeddingsDep = Annotated[JinaEmbeddingsClient, Depends(get_embeddings_service)]
OllamaDep = Annotated[Any, Depends(get_ollama_client)]
LangfuseDep = Annotated[LangfuseTracer, Depends(get_langfuse_tracer)]
CacheDep = Annotated[CacheClient | None, Depends(get_cache_client)]
TelegramDep = Annotated[Optional[TelegramBot], Depends(get_telegram_service)]
OptionalUserDep = Annotated[AuthenticatedUser | None, Depends(get_optional_user)]
CurrentUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]


def get_user_profile(db: SessionDep, user: CurrentUserDep) -> UserProfile:
    return ensure_user_profile(db, user)


UserProfileDep = Annotated[UserProfile, Depends(get_user_profile)]


def get_agentic_rag_service(
    opensearch: OpenSearchDep,
    ollama: OllamaDep,
    embeddings: EmbeddingsDep,
    langfuse: LangfuseDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AgenticRAGService:
    """Get agentic RAG service."""
    return make_agentic_rag_service(
        opensearch_client=opensearch,
        ollama_client=ollama,
        embeddings_client=embeddings,
        langfuse_tracer=langfuse,
        model=settings.selected_llm_model,
    )


AgenticRAGDep = Annotated[AgenticRAGService, Depends(get_agentic_rag_service)]
