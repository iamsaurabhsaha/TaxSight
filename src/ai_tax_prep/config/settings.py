"""Application settings with privacy-safe local defaults."""

import ipaddress
import logging
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path.home() / ".taxsight"
logger = logging.getLogger(__name__)

DEFAULT_MODELS = {
    "anthropic": "anthropic/claude-sonnet-4-20250514",
    "openai": "openai/gpt-4o",
    "gemini": "gemini/gemini-2.0-flash",
    "ollama": "ollama/llama3.1",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TAX_PREP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM Provider
    llm_provider: Literal["anthropic", "openai", "gemini", "ollama"] = Field(
        default="ollama",
        description="LLM provider to use. Cloud providers require explicit external-service consent.",
    )
    model: str | None = Field(default=None, description="Model override")
    allow_external_services: bool = Field(
        default=False,
        description="Explicit consent to send return data to configured external services.",
    )
    llm_timeout_seconds: float = Field(default=45.0, ge=5.0, le=300.0)

    # API Keys (read from standard env vars, no prefix)
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")

    # Ollama
    auto_start_ollama: bool = True
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")

    # Database
    db_path: Path = Field(default=APP_DIR / "tax_prep.db")

    # PolicyEngine. Local is the safe default; API mode additionally requires
    # allow_external_services=true.
    pe_mode: Literal["local", "api", "disabled"] = Field(default="local")

    # Local UI
    ui_host: str = Field(default="127.0.0.1")
    ui_port: int = Field(default=8765, ge=1024, le=65535)
    ui_open_browser: bool = Field(default=True)

    # Sensitive document persistence. Raw OCR text and full source paths are
    # unnecessary for normal operation and are disabled by default.
    store_raw_ocr_text: bool = Field(default=False)
    store_document_paths: bool = Field(default=False)
    max_document_size_mb: int = Field(default=20, ge=1, le=100)
    max_pdf_pages: int = Field(default=25, ge=1, le=100)

    supported_tax_years: tuple[int, ...] = (2025,)

    # Context management
    max_context_tokens: int = Field(default=100_000)
    context_summarize_threshold: float = Field(default=0.8, description="Summarize when context reaches this % of max")

    @property
    def resolved_model(self) -> str:
        if self.model:
            return self.model
        return DEFAULT_MODELS.get(self.llm_provider, DEFAULT_MODELS["anthropic"])

    @property
    def api_key(self) -> str | None:
        key_map = {
            "anthropic": self.anthropic_api_key,
            "openai": self.openai_api_key,
            "gemini": self.gemini_api_key,
        }
        return key_map.get(self.llm_provider)

    @property
    def llm_is_local(self) -> bool:
        """Whether the configured LLM endpoint resolves to a loopback host."""
        if self.llm_provider != "ollama":
            return False
        host = urlparse(self.ollama_base_url).hostname
        if host in {"localhost", None}:
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    @property
    def external_llm_enabled(self) -> bool:
        return not self.llm_is_local and self.allow_external_services

    @property
    def external_policyengine_enabled(self) -> bool:
        return self.pe_mode == "api" and self.allow_external_services

    @field_validator("ui_host")
    @classmethod
    def require_loopback_ui_host(cls, value: str) -> str:
        """Never expose the unauthenticated local UI to a LAN interface."""
        try:
            if not ipaddress.ip_address(value).is_loopback:
                raise ValueError("TaxSight UI must bind to a loopback address")
        except ValueError as exc:
            if value != "localhost":
                raise ValueError("TAX_PREP_UI_HOST must be localhost or a loopback IP") from exc
        return value

    @model_validator(mode="after")
    def validate_external_modes(self):
        if self.pe_mode == "api" and not self.allow_external_services:
            raise ValueError("PolicyEngine API mode requires TAX_PREP_ALLOW_EXTERNAL_SERVICES=true")
        if not self.llm_is_local and not self.allow_external_services:
            raise ValueError(
                "Cloud or remote LLM use requires explicit external-service consent "
                "with TAX_PREP_ALLOW_EXTERNAL_SERVICES=true"
            )
        return self

    def ensure_app_dir(self) -> None:
        data_directory = self.db_path.parent
        directory_was_created = not data_directory.exists()
        data_directory.mkdir(parents=True, exist_ok=True)

        # Tighten TaxSight's own data directory and directories TaxSight just
        # created. Never chmod a pre-existing custom parent such as /tmp, a
        # mounted volume, or another user-managed data directory.
        if os.name == "posix" and (directory_was_created or data_directory.expanduser() == APP_DIR):
            restrict_permissions(data_directory, 0o700)


def restrict_permissions(path: Path, mode: int) -> bool:
    """Best-effort owner-only permissions for TaxSight's own files.

    Some launchers (sandboxed terminals, AI coding agents, network or synced
    folders) allow reading and writing but refuse ``chmod``. A refused
    tightening must never stop the app from opening an otherwise usable store.
    Returns True when the path already has, or now has, the requested mode.
    """
    try:
        if (path.stat().st_mode & 0o777) == mode:
            return True
        path.chmod(mode)
        return True
    except OSError as exc:
        logger.warning(
            "TaxSight could not restrict permissions on %s (%s). Continuing; "
            "check that only your account can read this folder.",
            path,
            exc.strerror or exc,
        )
        return False


def get_settings() -> Settings:
    return Settings()
