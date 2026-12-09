from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # Variabel salah tulis di .env jadi error saat startup,
        # bukan diam-diam diabaikan lalu jatuh ke nilai default.
        extra="forbid",
    )

    APP_NAME: str = "order-system"
    ENV: Literal["dev", "test", "prod"] = "dev"
    DEBUG: bool = False

    # database — nama field diselaraskan dengan konvensi POSTGRES_* (sama dengan compose.yaml)
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    ORDER_PAYMENT_TIMEOUT_MINUTES: int = 15
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


@lru_cache
def get_settings() -> Settings:
    """
    Dipanggil saat lifespan / dependency — TIDAK saat import.

    lru_cache membuatnya tetap dibaca sekali, tapi pembacaannya terjadi saat
    fungsi ini pertama kali DIPANGGIL, bukan saat modul di-import.
    """
    return Settings()
