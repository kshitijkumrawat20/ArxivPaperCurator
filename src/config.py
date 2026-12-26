
#Central settings object first. Everything else depends on it.

import json
from typing import Annotated, List, Literal, Optional
import os 
from pathlib import Path 
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"
DEFAULT_CORS_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")


def get_cors_origins(configured_origins: str) -> list[str]:
    """Return default frontend origins plus configured comma-separated origins."""
    additional_origins = [
        origin.strip() for origin in configured_origins.split(",") if origin.strip()
    ]
    return list(dict.fromkeys([*DEFAULT_CORS_ORIGINS, *additional_origins]))

class BaseConfigSettings(BaseSettings):
    """Default settings for the application."""
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        extra="ignore",
        frozen=True, 
        env_nested_delimiter="__",
        case_sensitive=False,
    )
 # adding arxiv API client settings 

class ArxivSettings(BaseConfigSettings):
    """Arxiv API client settings."""

    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="ARXIV__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    
    base_url: str ="https://export.arxiv.org/api/query"
    pdf_cache_dir: str =".data/arxiv_pdfs"
    prefer_tex_source: bool = True
    tex_cache_dir: str = "./data/arxiv_sources"
    rate_limit_delay: float = 3.0 
    timeout_seconds: int = 30 
    max_results: int = 5 
    search_category: str= "cs.AI"  # Default search category for AI papers
    search_categories: Annotated[Optional[List[str]], NoDecode] = None  # Overrides search_category when configured
    process_pdfs: bool = True  # Preserve current scheduled behavior unless explicitly disabled
    api_max_retries: int = Field(default=5, ge=1)  # Total metadata request attempts
    download_max_retries: int = 3
    download_retry_delay: float = 5.0  # Delay between retries in seconds
    max_concurrent_downloads: int = 5  # Maximum number of concurrent downloads
    max_concurrent_parsing: int = 1  

    namespaces: dict = Field(
        default={
            "atom": "http://www.w3.org/2005/Atom",
            "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
            "arxiv": "http://arxiv.org/schemas/atom"
        }
    )

    @field_validator("search_categories", mode="before")
    @classmethod
    def parse_search_categories(cls, value: Optional[List[str] | str]) -> Optional[List[str]]:
        """Accept JSON-list settings and convenient comma-separated environment values."""
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                try:
                    value = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError("search_categories JSON value must be a valid list") from exc
            else:
                value = stripped.split(",")
        if not isinstance(value, list):
            raise ValueError("search_categories must be a list or comma-separated string")
        return [category.strip() for category in value if category.strip()]

    @field_validator("pdf_cache_dir")
    @classmethod 
    def validate_pdf_cache_dir(cls, v: str) -> str:
        """Ensure the PDF cache directory exists."""
        os.makedirs(v, exist_ok=True)
        return v
    

class IngestionSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(env_prefix="INGESTION__")
    curated_enabled: bool = True
    weekend_enabled: bool = True
    signal_refresh_enabled: bool = True
    signal_lookback_days: int = Field(7, ge=1, le=14)
    tier1_target: int = Field(18, ge=0, le=30)
    tier2_target: int = Field(12, ge=0, le=30)
    daily_cap: int = Field(30, ge=1, le=30)
    candidate_limit: int = Field(100, ge=1, le=250)
    weekend_insight_cap: int = Field(4, ge=0, le=15)
    weekend_repair_cap: int = Field(2, ge=0, le=5)


class PDFParserSettings(BaseConfigSettings):
    """PDF parser settings."""
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="PDF_PARSER__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    max_pages: int = 80
    max_file_size_mb : int =50 
    do_ocr: bool = False 
    do_tables_structure: bool = True 
    fallback_to_pdf: bool = True

class ChunkingSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file = [".env", str(ENV_FILE_PATH)],
        env_prefix = "CHUNKING__",
        extra = "ignore",
        frozen = True,
        case_sensitive = False,
    )
    chunk_size: int = 600
    overlap_size: int = 100
    min_chunk_size: int = 100
    section_based : bool = True # Use section based chunking when availables    


class DeepDiveSettings(BaseConfigSettings):
    """Server-side bounds for a single paper Deep Dive request."""
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="DEEP_DIVE__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    max_chunks: int = Field(default=10, ge=1, le=10)
    max_prompt_chars: int = Field(default=24000, ge=2000, le=100000)
    max_chunk_chars: int = Field(default=5000, ge=500, le=20000)
    generation_timeout_seconds: float = Field(default=75, gt=0, le=180)

class OpenSearchSettings(BaseConfigSettings):
    """OpenSearch settings."""
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="OPENSEARCH__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    host: str = "http://localhost:9200"
    index_name: str = "arxiv-papers"
    chunk_index_suffix : str = "chunks" # create single hybrid index: {index_name}-{chunk_index_suffix}
    metadata_index_suffix: str = "metadata"
    max_text_size: int = 1000000

    # Vector search settings 
    vector_dimension: int = 1024
    vector_space_type: str = "cosinesimil" 

    # Hybrid Search settings 
    rrf_pipeline_name : str = "hybrid-rrf-pipeline" # RRf here is the reciprocal rank fusion pipeline name in OpenSearch
    hybrid_search_size_multiplier: int = 3 # multiplier for the number of results to retrieve for hybrid search (e.g., if size=10 and multiplier=3, then 30 results will be retrieved)

class LangfuseSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],env_prefix="LANGFUSE__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,      
    )
    public_key: str = ""
    secret_key: str = ""
    host: str = "https://localhost:3000"
    enabled: bool = True
    flush_at: int = 15 # Number of events before flusing to Langfuse 
    flush_interval: float= 1.0 # seconds between flushes to Langfuse
    max_retries: int = 3 
    timeout : int = 30
    debug: bool = False

class RedisSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="REDIS__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    host: str = "localhost"
    port: int = 6379
    password: str = ""
    db: int = 0
    decode_responses: bool = True
    socket_timeout: int = 30
    socket_connect_timeout: int = 30

    # cache settings
    ttl_hours: int = 6 # cache TTL in hours


class RateLimitSettings(BaseConfigSettings):
    """Per-IP request limits for cost-intensive API operations."""

    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="RATE_LIMIT__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )
    enabled: bool = True
    window_seconds: int = Field(default=3600, ge=1)
    browse_max_requests: int = Field(default=360, ge=1)
    paper_max_requests: int = Field(default=15, ge=1)
    llm_max_requests: int = Field(default=60, ge=1)
    redis_timeout_seconds: float = Field(default=1.5, gt=0, le=30)


class TelegramSettings(BaseConfigSettings):
    """Telegram bot settings."""

    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="TELEGRAM__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    enabled: bool = False
    bot_token: str = ""


# Edit this block to change generation providers/models across API, Airflow and CLI.
ACTIVE_LLM_PROVIDER = "bedrock"
# (interactive RAG, structured paper insights)
GENERATION_MODELS = {
    "bedrock": ("us.amazon.nova-pro-v1:0", "us.amazon.nova-lite-v1:0"),
    "gemini": ("gemini-3.5-flash-lite", "gemini-3.5-flash-lite"),
    "ollama": ("qwen2.5-coder:1.5b", "qwen2.5-coder:1.5b"),
}


class Settings(BaseConfigSettings):
    """Application settings."""
    
    app_version: str = "0.1.0"  
    debug: bool = True 
    environment: Literal["development","staging","production"] = "development"
    service_name: str = "rag_api"

    dodo_payments_api_key: str = ""
    dodo_payments_environment: Literal["test_mode", "live_mode"] = "test_mode"
    dodo_payments_webhook_key: str = ""
    dodo_payments_return_url: str = "https://arxiv-paper-curator.vercel.app/pricing?checkout=success"
    dodo_product_starter_id: str = ""
    dodo_product_researcher_id: str = ""

    sentry_dsn: str = ""
    sentry_environment: str = "production"
    sentry_traces_sample_rate: float = Field(default=0.1, ge=0.0, le=1.0)

    # PostgreSQL database settings
    # postgres_database_url: str = "postgresql://rag_user:rag_passward@localhost:5432/rag_db"
    postgres_database_url: str 
    postgres_echo_sql: bool = False 
    postgres_pool_size: int = 20 
    postgres_max_overflow: int = 0

    # ollama configurations 
    @property
    def llm_provider(self):
        return ACTIVE_LLM_PROVIDER

    @property
    def llm_model(self):
        return GENERATION_MODELS[self.llm_provider][0]

    @property
    def insight_model(self):
        return GENERATION_MODELS[self.llm_provider][1]

    gemini_api_key: str = ""
    ollama_host: str = "http://localhost:11434"
    @property
    def ollama_model(self):
        return GENERATION_MODELS["ollama"][0]

    ollama_timeout : int = 300 # atleast 5 min 
    cors_origins: str = ""
    clerk_jwks_url: str = ""

    # Jina Ai embedding configurations 
    jina_api_key: str = ""
    JINA_FALLBACK_EMBED_URL: str = "https://kshitijk20-reddit-hack.hf.space/embed"
    JINA_FALLBACK_API_KEY: str = ""
    JINA_FALLBACK_TIMEOUT_SECONDS: float = 120.0

    # arXiv settings
    ingestion: IngestionSettings = Field(default_factory=IngestionSettings)
    arxiv: ArxivSettings = Field(default_factory=ArxivSettings)

    DOCLING_SERVICE_URL: str = "https://kshitijk20-reddit-hack.hf.space"
    DOCLING_API_KEY: str = ""
    DOCLING_MAX_PAGES: int = 80
    DOCLING_TIMEOUT_SECONDS: float = 90.0
    DOCLING_USE_REMOTE: bool = True

    # PDF parser settings
    pdf_parser: PDFParserSettings = Field(default_factory=PDFParserSettings) 

    chunking: ChunkingSettings = Field(default_factory=ChunkingSettings)

    deep_dive: DeepDiveSettings = Field(default_factory=DeepDiveSettings)

    # OpenSearch settings
    opensearch: OpenSearchSettings = Field(default_factory=OpenSearchSettings)

    # Langfuse settings
    langfuse: LangfuseSettings = Field(default_factory=LangfuseSettings)
    # Redis settings
    redis: RedisSettings = Field(default_factory=RedisSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    # Telegram bot settings
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)

    @property
    def selected_llm_model(self) -> str:
        """Return the model configured for the active provider."""
        return self.llm_model


    @field_validator("postgres_database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not (v.startswith("postgresql://") or v.startswith("postgresql+psycopg2://")):
            raise ValueError("Invalid PostgreSQL database URL. It must start with 'postgresql://' or 'postgresql+psycopg2://'.")
        return v

    # @field_validator("ollama_model")
    # @classmethod
    # def parse_ollama_model(cls, value):
    #     """Parse the ollama_model field to ensure it is a list of strings."""
    #     if isinstance(value, str):
    #         return [model.strip() for model in value.split(",") if model.strip()]
    #     return value 
    
def get_settings() -> Settings:
    """Get the application settings class instance."""
    return Settings()
