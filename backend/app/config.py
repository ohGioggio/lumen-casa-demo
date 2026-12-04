from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_database_url: str = "postgresql://app:app@localhost:5433/app"
    kb_database_url: str = "postgresql://kb:kb@localhost:5434/kb"

    jwt_secret: str = "dev-secret-change-me"
    jwt_ttl_minutes: int = 480
    encryption_key: str = ""

    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""

    kb_adapter: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    kb_embedder: Literal["fastembed", "hashing", "openai"] = "fastembed"
    kb_embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    kb_embedding_dim: int = 384
    kb_embedding_base_url: str = ""
    kb_embedding_api_key: str = ""
    kb_min_confidence: float = 0.35

    voice_enabled: bool = True
    voice_stt_model: str = "small"
    # "cpu" funziona ovunque. "cuda" richiede CUDA 12 + cuBLAS/cuDNN installati (vedi README)
    voice_stt_device: str = "cpu"
    voice_stt_compute_type: str = "int8"
    voice_tts_voice: str = "if_sara"

    cors_origins: str = "http://localhost:5173"

    company_name: str = "Lumen Casa"
    company_site: str = "https://www.lumencasa.example"

    @property
    def app_db_async_url(self) -> str:
        return self.app_database_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    @property
    def kb_db_async_url(self) -> str:
        return self.kb_database_url.replace("postgresql://", "postgresql+asyncpg://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
