"""Environment-only runtime configuration."""

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PASSAGE_", env_file=ROOT / ".env", env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True
    )

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://passage:passage-local@127.0.0.1:5432/passage"
    )
    app_secret: SecretStr = SecretStr("")
    principal_tokens: dict[str, SecretStr] = {}
    legacy_project_owner: str = ""
    mcp_stdio_token: SecretStr = SecretStr("")
    allow_local_project_access: bool = False
    artifact_root: Path = ROOT / "var" / "artifacts"
    artifact_max_bytes: int = Field(default=0, ge=0)
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    public_app_url: str = "http://localhost:3000"
    model_provider: Literal["disabled", "gemini"] = "disabled"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    requests_per_minute: int = Field(default=0, ge=0)
    mcp_allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="after")
    def validate_principals(self) -> "Settings":
        tokens = [token.get_secret_value() for token in self.principal_tokens.values()]
        legacy = self.app_secret.get_secret_value()
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name) or name == "legacy"
               for name in self.principal_tokens):
            raise ValueError("Invalid project principal name")
        if any(len(token) < 24 or any(char.isspace() for char in token) for token in tokens):
            raise ValueError("Project tokens must have at least 24 non-whitespace characters")
        if len(set(tokens)) != len(tokens) or (legacy and legacy in tokens):
            raise ValueError("Each project principal must have a distinct token")
        return self

    @field_validator("legacy_project_owner")
    @classmethod
    def validate_legacy_owner(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
            raise ValueError("Use a valid principal name for the legacy project owner")
        return value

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
