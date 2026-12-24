"""Application settings from environment variables (never from committed files).

Database URLs are read per role by ``app.core.db.engine`` (ADR-024); this module holds the
other settings. ``LLM_PROVIDER`` defaults to ``mock`` and real providers stay off until the
owner approves them (CLAUDE.md, cost guardrails).
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
API_PREFIX = "/api/v1"
SUPPORTED_LOCALES = ("en", "ar")


class Settings(BaseSettings):
    # Empty values (for example `JWT_SECRET=` copied from .env.example) count as unset.
    model_config = SettingsConfigDict(extra="ignore", env_file=None, env_ignore_empty=True)

    environment: Literal["local", "ci", "staging", "production"] = "local"
    university_timezone: str = "Asia/Beirut"
    llm_provider: Literal["mock"] = Field(
        "mock", description="Only the mock provider exists until the owner approves a real one."
    )
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    idempotency_ttl_hours: int = Field(24, ge=1, le=168)
    # Signing key for access tokens. Required outside local development; locally a random key
    # is generated per process when it is unset (sessions then end when the API restarts).
    jwt_secret: SecretStr | None = None
    access_token_minutes: int = Field(15, ge=1, le=60)
    refresh_token_days: int = Field(7, ge=1, le=30)
    cookie_secure: bool = False
    # Accounts are created by the university, only with these email domains (JSON list).
    # An empty list allows any domain.
    university_email_domains: list[str] = Field(default_factory=lambda: ["example.edu"])
    # Lifetime of a staff-initiated password reset link.
    password_reset_hours: int = Field(24, ge=1, le=72)
    # Uploaded files (course materials). Stored on the API server's disk under this folder.
    storage_dir: Path = Field(default_factory=lambda: REPO_ROOT / "storage")
    max_upload_mb: int = Field(25, ge=1, le=500)
    # Optional ClamAV daemon for malware scanning (host:port). Without it, uploads still get the
    # built-in checks: allowed types, content matching the extension, no executables.
    clamav_address: str | None = None

    @model_validator(mode="after")
    def _secret_outside_local(self) -> Settings:
        if self.jwt_secret is None:
            if self.environment not in ("local", "ci"):
                raise ValueError("JWT_SECRET must be set outside local development")
            self.jwt_secret = SecretStr(secrets.token_urlsafe(48))
        elif len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return self

    @field_validator("university_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone: {value}") from exc
        return value

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.university_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
