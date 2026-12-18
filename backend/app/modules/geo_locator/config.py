from pathlib import Path

from pydantic import NonNegativeInt, PositiveInt, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import ROOT_DIR


class GeoSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEO_", env_file=ROOT_DIR / ".env", extra="ignore")
    geolite_path: Path | None = None
    dbip_path: Path | None = None
    ipinfo_enabled: bool = False
    ipinfo_token: SecretStr | None = None
    keep_raw: bool = False
    retention_days: PositiveInt = 7
    background_threshold: PositiveInt = 500
    max_bytes: PositiveInt = 10 * 1024**2
    max_expanded_bytes: PositiveInt = 64 * 1024**2
    max_rows: PositiveInt = 50_000
    max_pasted: PositiveInt = 5_000
    max_columns: PositiveInt = 64
    max_cell: PositiveInt = 8192
    max_sheets: PositiveInt = 10
    traffic_enabled: bool = True
    crawler_feeds: bool = True
    visit_minutes: PositiveInt = 30
    high_km: PositiveInt = 50
    medium_km: PositiveInt = 150
    min_page_bytes: NonNegativeInt = 1
    bot_patterns: tuple[str, ...] = ("bot", "crawler", "spider", "headless", "slurp", "bingpreview")
    asset_extensions: tuple[str, ...] = (
        "js",
        "css",
        "png",
        "gif",
        "jpg",
        "jpeg",
        "webp",
        "svg",
        "ico",
        "woff",
        "woff2",
        "ttf",
        "mp4",
        "webm",
        "map",
        "avif",
        "mp3",
        "eot",
        "otf",
    )
    geolite_max_age_days: PositiveInt = 14
    dbip_max_age_days: PositiveInt = 45

    @model_validator(mode="after")
    def thresholds(self):
        if self.high_km > self.medium_km:
            raise ValueError("GEO_HIGH_KM must not exceed GEO_MEDIUM_KM")
        return self
