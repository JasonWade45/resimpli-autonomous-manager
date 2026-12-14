"""Application composition root. Wires configuration, persistence and security."""
from __future__ import annotations

import threading
from typing import Any

from app.ai.config import AIConfig
from app.config import Settings
from app.database.database import Database
from app.logging_config import setup_logging
from app.security.approvals import ApprovalQueue
from app.security.audit import AuditLogger
from app.security.permissions import PermissionGuard


class Runtime:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.load()
        self.logger = setup_logging(self.settings)
        self.db = Database(self.settings.database_path, self.settings.migrations_dir)
        self.audit = AuditLogger(self.db)
        self.approvals = ApprovalQueue(self.db, self.audit, self.settings.approval_ttl_hours)
        self.guard = PermissionGuard(
            self.settings.default_permission_level,
            self.approvals.is_approved,
            self.approvals.consume,
        )
        self.ai_config = AIConfig.from_settings(self.settings)
        self._initialized = False
        self._init_lock = threading.Lock()
        self._client: Any = None
        self._config_service: Any = None

    @property
    def config(self):
        """Centralized configuration service for the Settings Center."""
        if self._config_service is None:
            from app.config_service import ConfigService

            self._config_service = ConfigService(self)
        return self._config_service

    @property
    def client(self):
        """One shared integration client for all modules."""
        if self._client is None:
            from app.resimpli.factory import build_client

            self._client = build_client(self.settings)
        return self._client

    def initialize(self) -> None:
        with self._init_lock:
            if self._initialized:
                return
            applied = self.db.initialize()
            self.logger.info(
                "Runtime initialized (db=%s migrations=%s level=%s)",
                self.settings.database_path,
                applied or "already-current",
                self.guard.level.name,
            )
            self.audit.log(
                actor="system",
                action="system.startup",
                resource_type="system",
                permission_level=self.guard.level.value,
                details={"version": "0.1.0", "mock_source": self.settings.resimpli_use_mock},
            )
            self._initialized = True

    def set_permission_level(self, level: int, actor: str = "dashboard") -> None:
        from app.security.permissions import PermissionLevel

        self.guard.level = PermissionLevel(int(level))
        self.audit.log(
            actor=actor,
            action="security.level_changed",
            resource_type="security",
            permission_level=level,
            after={"level": self.guard.level.name},
        )

    def shutdown(self) -> None:
        self.db.close()
        self.logger.info("Runtime shut down")


_runtime: Runtime | None = None
_runtime_lock = threading.Lock()


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                _runtime = Runtime()
                _runtime.initialize()
    return _runtime


def set_runtime(runtime: Runtime) -> None:
    global _runtime
    _runtime = runtime
