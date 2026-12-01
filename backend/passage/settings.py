"""Environment-only runtime configuration."""

from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PASSAGE_", env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://passage:passage-local@127.0.0.1:5432/passage"
    )
    app_secret: SecretStr = SecretStr("")
    allow_local_project_access: bool = False
    artifact_root: Path = ROOT / "var" / "artifacts"
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    public_app_url: str = "http://localhost:3000"
    model_provider: Literal["disabled", "gemini"] = "disabled"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    mcp_allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Set a PostgreSQL URL using the postgresql+psycopg driver")
        return value

    @field_validator("artifact_root")
    @classmethod
    def resolve_artifact_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else ROOT / value
