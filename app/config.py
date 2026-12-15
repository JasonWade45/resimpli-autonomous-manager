"""Configuration management: defaults -> YAML -> .env -> environment overrides.

Secrets are held as pydantic SecretStr so they never appear in repr/logs.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, SecretStr, model_validator

ENV_PREFIX = "RESIMPLI_AGENT_"


class Settings(BaseModel):
    app_name: str = "REsimpli Autonomous System Manager"
    environment: str = "development"
    log_level: str = "INFO"

    root_dir: Path = Field(default_factory=lambda: Path(__file__).resolve().parents[1])
    data_subdir: str = "data"
    database_filename: str = "resimpli_agent.db"
    logs_subdir: str = "logs"
    backups_subdir: str = "backups"

    host: str = "127.0.0.1"
    port: int = 8765
    dashboard_token: SecretStr = SecretStr("")

    default_permission_level: int = 1
    sync_interval_minutes: int = 15
    data_freshness_max_minutes: int = 60
    health_check_interval_minutes: int = 5
    daily_report_hour: int = 7
    approval_ttl_hours: int = 24
    rate_limit_per_minute: int = 500  # REsimpli Open API verified limit: 500 req/min per key
    max_retries: int = 3
    request_timeout_seconds: int = 30
    audit_retention_days: int = 365
    backup_retention_days: int = 30

    resimpli_use_mock: bool = True
    resimpli_api_base_url: str = "https://api.resimpli.com/api/v6/openapi"
    resimpli_api_token: SecretStr = SecretStr("")

    # ---- read-only browser capture (fills API gaps, never writes) ------
    browser_read_enabled: bool = False
    browser_headless: bool = True
    browser_capture_profile: str = ""
    browser_nav_timeout_seconds: int = 45
    browser_read_interval_minutes: int = 30
    resimpli_ui_email: str = ""
    resimpli_ui_password: SecretStr = SecretStr("")

    ollama_enabled: bool = True
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2"
    ollama_timeout_seconds: int = 60

    # ---- derived paths -------------------------------------------------
    @property
    def data_dir(self) -> Path:
        return self.root_dir / self.data_subdir

    @property
    def database_path(self) -> Path:
        return self.data_dir / self.database_filename

    @property
    def logs_dir(self) -> Path:
        return self.root_dir / self.logs_subdir

    @property
    def backups_dir(self) -> Path:
        return self.root_dir / self.backups_subdir

    @property
    def browser_dir(self) -> Path:
        return self.data_dir / "browser"

    @property
    def browser_snapshots_dir(self) -> Path:
        return self.browser_dir / "snapshots"

    @property
    def browser_storage_state_path(self) -> Path:
        return self.browser_dir / "storage_state.json"

    @property
    def migrations_dir(self) -> Path:
        return Path(__file__).resolve().parent / "database" / "migrations"

    # ---- loading -------------------------------------------------------
    @classmethod
    def load(
        cls,
        root_dir: Path | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> "Settings":
        root = (root_dir or Path(os.environ.get(f"{ENV_PREFIX}ROOT_DIR", Path(__file__).resolve().parents[1]))).expanduser().resolve()
        data: dict[str, Any] = {}

        yaml_path = root / "config" / "settings.yaml"
        if not yaml_path.exists():
            yaml_path = root / "config" / "settings.example.yaml"
        if yaml_path.exists():
            loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                data.update(loaded)

        # .env is loaded by python-dotenv if available, then read via os.environ.
        try:
            from dotenv import load_dotenv

            load_dotenv(root / ".env", override=False)
        except ImportError:  # pragma: no cover
            pass

        for name in cls.model_fields:
            env_key = f"{ENV_PREFIX}{name.upper()}"
            if env_key in os.environ:
                data[name] = os.environ[env_key]

        if overrides:
            data.update(overrides)

        data["root_dir"] = str(root)
        return cls(**data)

    @model_validator(mode="after")
    def _normalize(self) -> "Settings":
        self.root_dir = Path(self.root_dir).expanduser().resolve()
        for directory in (self.data_dir, self.logs_dir, self.backups_dir, self.root_dir / "config"):
            directory.mkdir(parents=True, exist_ok=True)
        if self.default_permission_level not in (1, 2, 3):
            raise ValueError("default_permission_level must be 1, 2 or 3")
        return self

    def public_dict(self) -> dict[str, Any]:
        """Safe for API responses: no secret values."""
        return {
            "app_name": self.app_name,
            "environment": self.environment,
            "permission_level": self.default_permission_level,
            "sync_interval_minutes": self.sync_interval_minutes,
            "data_freshness_max_minutes": self.data_freshness_max_minutes,
            "resimpli_use_mock": self.resimpli_use_mock,
            "resimpli_configured": bool(self.resimpli_api_token.get_secret_value()),
            "browser_read_enabled": self.browser_read_enabled,
            "browser_credentials_configured": bool(
                self.resimpli_ui_email and self.resimpli_ui_password.get_secret_value()
            ),
            "ollama_enabled": self.ollama_enabled,
            "ollama_model": self.ollama_model,
            "dashboard_auth_enabled": bool(self.dashboard_token.get_secret_value()),
        }
