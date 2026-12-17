"""Settings loaded from environment variables and `.env`.

Secrets are `SecretStr` so they never appear in reprs or logs by accident.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Field names map to upper-case env vars (e.g. `POSTGRES_HOST`)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # NASA FIRMS
    firms_map_key: SecretStr = SecretStr("")
    firms_bbox: str = "94.7,-11.2,141.1,6.3"
    firms_sources: str = "VIIRS_SNPP_NRT,VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT,MODIS_NRT"
    firms_max_requests_per_minute: int = 10

    # BMKG
    bmkg_url_template: str = "https://www.bmkg.go.id/publik/cuaca/{adm4}"
    bmkg_villages_seed: Path = Path("transform/seeds/seed_villages.csv")
    bmkg_max_requests_per_minute: int = 50

    # Postgres
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "bara"
    postgres_user: str = "bara"
    postgres_password: SecretStr = SecretStr("")

    # Storage
    bronze_dir: Path = Path("data/bronze")

    # Alerts
    alert_webhook_url: SecretStr = SecretStr("")

    def postgres_conninfo(self) -> str:
        """libpq connection string. Contains the password: never log it."""
        return (
            f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
            f"user={self.postgres_user} password={self.postgres_password.get_secret_value()}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings for the current process."""
    return Settings()
