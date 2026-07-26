from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    environment: str = "local"
    broker_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+psycopg://commerce_ai:commerce_ai@localhost:5432/commerce_ai"
    database_application_name: str = "commerce-ai-worker"
    database_pool_size: int = 1
    database_max_overflow: int = 0
    database_pool_timeout_seconds: float = 5
    concurrency: int = Field(default=2, ge=1, le=16)
    result_backend: str = "redis://localhost:6379/1"
    task_always_eager: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="COMMERCE_AI_WORKER_",
        extra="ignore",
    )


@lru_cache
def get_worker_settings() -> WorkerSettings:
    return WorkerSettings()
