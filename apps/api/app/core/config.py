from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    app_name: str = "Vindex"
    app_version: str = "0.1.0"
    database_url: str
    redis_url: str = "redis://127.0.0.1:6380/0"
    scan_queue_name: str = "vindex-scans"
    ml_model_path: Path = Path("data/ml/model.json")
    ml_allow_demo_model: bool = False

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
