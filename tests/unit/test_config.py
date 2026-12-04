import os 
import pytest
from src.config import Settings, get_cors_origins


def test_cors_origins_include_defaults_and_configured_origins():
    assert get_cors_origins(
        " https://research.example, http://localhost:3000, ,http://localhost:4173 "
    ) == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://research.example",
        "http://localhost:4173",
    ]

def test_settings_initialization():
    """Test settings can be initialized correctly."""
    settings = Settings()

    assert settings.app_version == "0.1.0"
    assert settings.debug is True
    assert settings.environment =="development"
    assert settings.service_name == "rag-api"

def test_settings_postgres_defaults():
    """Test PostgreSQL default config"""
    settings = Settings()

    assert "postgresql://" in settings.postgres_database_url
    assert settings.postgres_echo_sql is False
    assert settings.postgres_pool_size == 20
    assert settings.postgres_max_overflow == 0

def test_settings_opensearch_defaults():
    """Test OpenSearch default config"""
    settings = Settings()

    assert settings.opensearch.host == "http://localhost:9200"
    assert settings.opensearch.index_name == "arxiv-papers"

def test_settings_ollama_defaults():
    """Test Ollama default configuration"""
    settings = Settings()
    expected_host = "http://ollama:11434" if "OLLAMA_HOST" not in os.environ else settings.ollama_host
    assert settings.ollama_host in ["http://localhost:11434","http://ollama:11434"]


def test_settings_parse_comma_separated_arxiv_categories(monkeypatch):
    monkeypatch.setenv("ARXIV__SEARCH_CATEGORIES", "cs.AI, cs.LG,stat.ML")

    settings = Settings()

    assert settings.arxiv.search_categories == ["cs.AI", "cs.LG", "stat.ML"]


def test_rate_limit_settings_read_nested_environment_values(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT__PAPER_MAX_REQUESTS", "22")
    monkeypatch.setenv("RATE_LIMIT__WINDOW_SECONDS", "1800")

    settings = Settings()

    assert settings.rate_limit.paper_max_requests == 22
    assert settings.rate_limit.window_seconds == 1800