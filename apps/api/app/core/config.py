from pathlib import Path

from pydantic import SecretStr, field_validator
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
    vindex_access_key: SecretStr | None = None
    rag_enable_ollama: bool = False
    rag_ollama_model: str = "qwen2.5:3b"

    @field_validator("vindex_access_key")
    @classmethod
    def validate_access_key(cls, value):
        if value is not None:
            key = value.get_secret_value()
            if key and (len(key) < 24 or len(key) > 512 or not key.isascii() or any(char.isspace() for char in key)):
                raise ValueError("VINDEX_ACCESS_KEY must be 24–512 ASCII characters without whitespace.")
        return value


    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
