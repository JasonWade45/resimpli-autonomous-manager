"""Centralized configuration service for the Settings Center.

All configuration access goes through this service. Values are validated,
versioned, audited and stored with secrets encrypted at rest. Runtime-safe
changes are applied immediately; others are marked restart-required.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from app.config import Settings
from app.integrations.providers import PROVIDERS, provider_catalog, test_connection
from app.logging_config import get_logger
from app.resimpli.registry import build_registry
from app.security.audit import AuditLogger
from app.security.permissions import PermissionGuard
from app.security.secrets import SecretVault

logger = get_logger("config.service")

CATEGORIES = [
    "General Settings", "API Keys & Secrets", "REsimpli Configuration",
    "AI Providers", "Database Configuration", "Integrations",
    "Automation Settings", "Background Jobs", "Notifications",
    "Security Settings", "Advanced Environment Variables", "System Configuration",
]


def _def(key, category, label, dtype, description, **extra):
    return {
        "key": key, "category": category, "label": label, "type": dtype,
        "description": description, "required": extra.get("required", False),
        "secret": extra.get("secret", False), "editable": extra.get("editable", True),
        "protected": extra.get("protected", False),
        "restart_required": extra.get("restart_required", False),
        "default": extra.get("default"), "min": extra.get("min"),
        "max": extra.get("max"), "options": extra.get("options"),
    }


SETTING_DEFINITIONS: list[dict[str, Any]] = [
    _def("app_name", "General Settings", "Application name", "str", "Display name of this application.", required=True, default="REsimpli Autonomous System Manager"),
    _def("environment", "General Settings", "Environment", "str", "development, staging or production.", default="development", options=["development", "staging", "production"]),
    _def("log_level", "General Settings", "Log level", "str", "Logging verbosity.", default="INFO", options=["DEBUG", "INFO", "WARNING", "ERROR"]),
    _def("dashboard_token", "API Keys & Secrets", "Dashboard token", "secret", "Bearer token protecting the local dashboard API.", secret=True, protected=True, restart_required=True),
    _def("resimpli_use_mock", "REsimpli Configuration", "Use isolated test data", "bool", "Keep enabled until verified API endpoints are configured.", default=True),
    _def("resimpli_api_base_url", "REsimpli Configuration", "REsimpli API base URL", "url", "Verified REsimpli API base URL."),
    _def("resimpli_api_token", "REsimpli Configuration", "REsimpli API token", "secret", "Credential for the verified REsimpli API.", secret=True),
    _def("ollama_enabled", "AI Providers", "Ollama enabled", "bool", "Allow local AI features; system works without it.", default=True),
    _def("ollama_base_url", "AI Providers", "Ollama base URL", "url", "Local Ollama runtime address.", default="http://127.0.0.1:11434"),
    _def("ollama_model", "AI Providers", "Ollama model", "str", "Model tag used for local generation.", default="llama3.2"),
    _def("ollama_timeout_seconds", "AI Providers", "Ollama timeout (seconds)", "int", "Generation timeout.", default=60, min=5, max=600),
    _def("database_filename", "Database Configuration", "Database filename", "str", "SQLite database file name.", protected=True, restart_required=True, default="resimpli_agent.db"),
    _def("backups_subdir", "Database Configuration", "Backup directory", "str", "Directory for automatic database backups.", protected=True, restart_required=True, default="backups"),
    _def("backup_retention_days", "Database Configuration", "Backup retention (days)", "int", "Automatic backup retention.", default=30, min=1, max=365),
    _def("audit_retention_days", "Database Configuration", "Audit retention (days)", "int", "Audit log retention.", default=365, min=1, max=3650),
    _def("rate_limit_per_minute", "Integrations", "API rate limit / minute", "int", "Outbound request ceiling.", default=60, min=1, max=600),
    _def("max_retries", "Integrations", "Max retries", "int", "Retry ceiling for failed requests.", default=3, min=0, max=10),
    _def("request_timeout_seconds", "Integrations", "Request timeout (seconds)", "int", "HTTP request timeout.", default=30, min=1, max=300),
    _def("approval_ttl_hours", "Automation Settings", "Approval TTL (hours)", "int", "Approvals expire after this period.", default=24, min=1, max=720),
    _def("daily_report_hour", "Automation Settings", "Daily report hour", "int", "Hour (UTC) for the daily report.", default=7, min=0, max=23),
    _def("sync_interval_minutes", "Background Jobs", "Sync interval (minutes)", "int", "Conservative synchronization interval.", default=15, min=1, max=1440, restart_required=True),
    _def("health_check_interval_minutes", "Background Jobs", "Health check interval (minutes)", "int", "System health check interval.", default=5, min=1, max=1440, restart_required=True),
    _def("notification_enabled", "Notifications", "Notifications enabled", "bool", "Enable dashboard notification flags.", default=False),
    _def("notification_email", "Notifications", "Notification email", "email", "Optional address for operator notifications.", default=""),
    _def("default_permission_level", "Security Settings", "Permission level", "int", "1 read only, 2 controlled, 3 sensitive.", default=1, min=1, max=3, protected=True, options=[1, 2, 3]),
    _def("require_approval_for_sensitive", "Security Settings", "Require approval for sensitive actions", "bool", "Keep enabled for controlled authorization.", default=True, protected=True),
    _def("host", "System Configuration", "Bind host", "str", "Local bind address.", default="127.0.0.1", protected=True, restart_required=True),
    _def("port", "System Configuration", "Bind port", "int", "Local dashboard port.", default=8765, min=1, max=65535, protected=True, restart_required=True),
    _def("root_dir", "System Configuration", "Project root", "str", "Absolute project directory.", protected=True, restart_required=True),
    _def("data_subdir", "System Configuration", "Data directory", "str", "Data subdirectory.", protected=True, restart_required=True, default="data"),
    _def("logs_subdir", "System Configuration", "Logs directory", "str", "Log subdirectory.", protected=True, restart_required=True, default="logs"),
    _def("_custom_environment_variables", "Advanced Environment Variables", "Custom environment variables",
         "str", "Add, edit and delete custom variables in the Advanced Environment Variables tab.",
         editable=False, default=""),
]

DEFINITIONS = {d["key"]: d for d in SETTING_DEFINITIONS}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class ConfigError(Exception):
    pass


class ConfigService:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.settings: Settings = runtime.settings
        self.audit: AuditLogger = runtime.audit
        self.guard: PermissionGuard = runtime.guard
        self.vault = SecretVault.for_root(self.settings.root_dir)

    # ---- helpers -------------------------------------------------------
    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _meta(self, key: str, default: Any = None) -> Any:
        row = self.db.fetchone("SELECT value_json FROM settings_meta WHERE key=?", (key,))
        return json.loads(row["value_json"]) if row else default

    def _set_meta(self, key: str, value: Any) -> None:
        self.db.execute(
            """INSERT INTO settings_meta(key, value_json) VALUES (?,?)
               ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
               updated_at=datetime('now')""",
            (key, json.dumps(value, default=str)),
        )

    @property
    def version(self) -> int:
        return int(self._meta("config_version", 0))

    def _next_version(self) -> int:
        version = self.version + 1
        self._set_meta("config_version", version)
        return version

    def _masked(self, value: str) -> str:
        return SecretVault.mask(value)

    # ---- validation ----------------------------------------------------
    def validate(self, definition: dict[str, Any], value: Any) -> Any:
        dtype = definition["type"]
        if value is None or value == "":
            if definition.get("required") and not definition.get("secret"):
                raise ConfigError(f"{definition['label']} is required")
            if dtype == "bool":
                return False
            if dtype == "int":
                return definition.get("default") or 0
            return ""
        if dtype == "bool":
            if isinstance(value, bool):
                return value
            if str(value).lower() in {"true", "1", "yes", "on"}:
                return True
            if str(value).lower() in {"false", "0", "no", "off"}:
                return False
            raise ConfigError(f"{definition['label']} must be true or false")
        if dtype == "int":
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise ConfigError(f"{definition['label']} must be an integer")
            if definition.get("min") is not None and number < definition["min"]:
                raise ConfigError(f"{definition['label']} must be >= {definition['min']}")
            if definition.get("max") is not None and number > definition["max"]:
                raise ConfigError(f"{definition['label']} must be <= {definition['max']}")
            return number
        if definition.get("options") and str(value) not in {str(o) for o in definition["options"]}:
            raise ConfigError(f"{definition['label']} must be one of {definition['options']}")
        if dtype == "url":
            if not str(value).startswith(("http://", "https://")):
                raise ConfigError(f"{definition['label']} must start with http:// or https://")
        if dtype == "email" and value and not _EMAIL.match(str(value)):
            raise ConfigError(f"{definition['label']} must be a valid email")
        return str(value)

    # ---- effective values ---------------------------------------------
    def _setting_value(self, key: str) -> Any:
        attr = getattr(self.settings, key, None)
        return attr.get_secret_value() if isinstance(attr, SecretStr) else attr

    def effective_value(self, key: str, decrypt_secrets: bool = False) -> Any:
        definition = DEFINITIONS.get(key)
        row = self.db.fetchone("SELECT * FROM env_variables WHERE key=?", (key,))
        if row:
            if decrypt_secrets:
                return self.vault.decrypt(row["encrypted_value"])
            return bool(row["value_present"]) if definition and definition["secret"] else (
                self.vault.decrypt(row["encrypted_value"]) if not definition or not definition["secret"] else ""
            )
        override = self._meta(f"setting:{key}", None)
        if override is not None:
            return override
        value = self._setting_value(key)
        return value if value is not None else (definition.get("default") if definition else "")

    def catalog(self, include_values: bool = True) -> list[dict[str, Any]]:
        items = []
        for definition in SETTING_DEFINITIONS:
            item = dict(definition)
            item["value_present"] = bool(self.effective_value(item["key"]))
            if include_values and not item["secret"]:
                item["value"] = self.effective_value(item["key"])
            elif include_values and item["secret"]:
                item["value"] = self._masked(
                    str(self.effective_value(item["key"], decrypt_secrets=True))
                ) if item["value_present"] else ""
            item["status"] = self._status_for(item)
            items.append(item)
        return items

    def _status_for(self, item: dict[str, Any]) -> str:
        if item.get("required") and not item.get("value_present"):
            return "MISSING"
        return "OK"

    def get_definition(self, key: str) -> dict[str, Any]:
        definition = DEFINITIONS.get(key)
        if not definition:
            raise ConfigError(f"Unsupported setting '{key}'")
        return definition

    # ---- writes --------------------------------------------------------
    def _authorize(self, definition: dict[str, Any], actor: str, approval_id: int | None) -> None:
        if definition["protected"]:
            self.guard.require(
                3, action="config.protected.change", approval_id=approval_id,
                resource_type="config", resource_id=definition["key"],
            )
        else:
            self.guard.require(
                2, action="settings.change", approval_id=approval_id,
                resource_type="config", resource_id=definition["key"],
            )

    def _record(self, scope: str, target_key: str, action: str, old: Any, new: Any,
                actor: str, reason: str, rollback_data: Any = None) -> None:
        version = self._next_version()
        self.db.execute(
            """INSERT INTO config_history
               (version, scope, target_key, action, old_value, new_value, actor, reason, rollback_data)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (version, scope, target_key, action,
             json.dumps(old, default=str), json.dumps(new, default=str), actor, reason,
             self.vault.encrypt(json.dumps(rollback_data, default=str)) if rollback_data is not None else ""),
        )
        self.audit.log(
            actor=actor, action=f"config.{action}", resource_type=scope,
            resource_id=target_key, permission_level=self.guard.level.value,
            before={"value": old}, after={"value": new}, details={"reason": reason, "version": version},
        )

    def set_value(self, key: str, value: Any, actor: str = "dashboard",
                  approval_id: int | None = None, reason: str = "",
                  _authorized: bool = False) -> dict[str, Any]:
        definition = self.get_definition(key)
        if not definition["editable"]:
            raise ConfigError(f"{definition['label']} is not editable")
        if not _authorized:
            self._authorize(definition, actor, approval_id)
        validated = self.validate(definition, value)
        old_visible = self.effective_value(key)
        rollback = {"scope": "setting", "key": key, "old": self.effective_value(key, decrypt_secrets=True)}

        if definition["secret"]:
            self.db.execute(
                """INSERT INTO env_variables
                   (key, encrypted_value, is_secret, description, category, required,
                    editable, protected, restart_required, value_present, updated_by)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET encrypted_value=excluded.encrypted_value,
                   value_present=excluded.value_present, updated_at=datetime('now'),
                   updated_by=excluded.updated_by""",
                (key, self.vault.encrypt(str(validated)), 1, definition["description"],
                 definition["category"], int(definition["required"]), int(definition["editable"]),
                 int(definition["protected"]), int(definition["restart_required"]),
                 int(bool(validated)), actor),
            )
        else:
            self._set_meta(f"setting:{key}", validated)
        new_visible = self.effective_value(key)
        self._record("setting", key, "update", old_visible, new_visible, actor, reason, rollback)
        self._apply_runtime(key, definition)
        return {
            "key": key, "changed": True,
            "restart_required": bool(definition["restart_required"]),
            "status": self._status_for({**definition, "value_present": bool(new_visible)}),
        }

    def reset_to_default(self, key: str, actor: str, approval_id: int | None) -> dict[str, Any]:
        definition = self.get_definition(key)
        if definition.get("default") is None:
            raise ConfigError("This setting has no default value")
        return self.set_value(key, definition["default"], actor, approval_id, "reset to default")

    def _apply_runtime(self, key: str, definition: dict[str, Any]) -> None:
        if definition["restart_required"]:
            self._set_meta("pending_restart", True)
            return
        if not hasattr(self.settings, key):
            return
        value = self.effective_value(key, decrypt_secrets=True)
        current = getattr(self.settings, key)
        if isinstance(current, SecretStr):
            setattr(self.settings, key, SecretStr(str(value)))
        elif isinstance(current, bool):
            setattr(self.settings, key, str(value).lower() in {"true", "1", "yes", "on"})
        else:
            try:
                setattr(self.settings, key, type(current)(value))
            except (TypeError, ValueError):
                logger.warning("Could not apply runtime setting %s", key)
        if key == "default_permission_level":
            self.rt.set_permission_level(int(value), actor="config-service")
        if key.startswith("ollama_"):
            from app.ai.config import AIConfig

            self.rt.ai_config = AIConfig.from_settings(self.settings)
        if key.startswith("resimpli_"):
            self.rt._client = None

    def pending_restart(self) -> bool:
        return bool(self._meta("pending_restart", False))

    def request_restart(self, actor: str, approval_id: int | None) -> dict[str, Any]:
        self.guard.require(3, action="config.restart", approval_id=approval_id,
                           resource_type="config", resource_id="restart")
        self._set_meta("pending_restart", True)
        self.audit.log(actor=actor, action="config.restart.requested", resource_type="config",
                       permission_level=3, details={"status": "pending"})
        return {"restart_required": True,
                "message": "Restart requested. On Windows: scripts\\stop_agent.bat then scripts\\start_agent.bat."}

    # ---- credentials ---------------------------------------------------
    def _credential_public(self, row: dict[str, Any]) -> dict[str, Any]:
        value = self.vault.decrypt(row["encrypted_value"]) if row["encrypted_value"] else ""
        extra = {}
        if row["encrypted_extra"]:
            try:
                extra = json.loads(self.vault.decrypt(row["encrypted_extra"]))
            except (ValueError, TypeError):
                extra = {}
        return {
            "id": row["id"], "provider": row["provider"], "name": row["name"],
            "masked_value": self._masked(value), "value_present": bool(value),
            "base_url": row["base_url"], "organization_id": row["organization_id"],
            "extra": extra, "enabled": bool(row["enabled"]), "protected": bool(row["protected"]),
            "status": row["status"], "last_tested_at": row["last_tested_at"],
            "last_test_message": row["last_test_message"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        }

    def list_credentials(self, provider: str | None = None) -> list[dict[str, Any]]:
        if provider:
            rows = self.db.fetchall("SELECT * FROM credentials WHERE provider=? ORDER BY id", (provider,))
        else:
            rows = self.db.fetchall("SELECT * FROM credentials ORDER BY id")
        return [self._credential_public(r) for r in rows]

    def _credential_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        provider = str(data.get("provider", "")).strip()
        name = str(data.get("name", "")).strip()
        if provider not in PROVIDERS:
            raise ConfigError(f"Unsupported provider '{provider}'")
        if not name:
            raise ConfigError("Credential name is required")
        base_url = str(data.get("base_url") or PROVIDERS[provider].get("base_url") or "")
        if base_url and not base_url.startswith(("http://", "https://")):
            raise ConfigError("base_url must start with http:// or https://")
        extra = data.get("extra") or {}
        if not isinstance(extra, dict):
            raise ConfigError("extra must be an object")
        return {
            "provider": provider, "name": name, "value": str(data.get("value") or ""),
            "base_url": base_url, "organization_id": str(data.get("organization_id") or ""),
            "extra": extra, "enabled": bool(data.get("enabled", True)),
            "protected": bool(data.get("protected", False)),
        }

    def create_credential(self, data: dict[str, Any], actor: str = "dashboard",
                          approval_id: int | None = None) -> dict[str, Any]:
        cred = self._credential_dict(data)
        self._authorize({"protected": cred["protected"], "key": f"credential:{cred['provider']}/{cred['name']}"}, actor, approval_id)
        existing = self.db.fetchone("SELECT id FROM credentials WHERE provider=? AND name=?",
                                    (cred["provider"], cred["name"]))
        if existing:
            raise ConfigError("A credential with this provider and name already exists")
        cur = self.db.execute(
            """INSERT INTO credentials
               (provider, name, encrypted_value, encrypted_extra, base_url, organization_id,
                enabled, protected, created_by)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (cred["provider"], cred["name"], self.vault.encrypt(cred["value"]),
             self.vault.encrypt(json.dumps(cred["extra"], default=str)), cred["base_url"],
             cred["organization_id"], int(cred["enabled"]), int(cred["protected"]), actor),
        )
        self._record("credential", f"{cred['provider']}/{cred['name']}", "create", None,
                     {"masked": self._masked(cred["value"])}, actor, "credential created",
                     {"scope": "credential", "id": cur.lastrowid, "restore": None})
        return self._credential_public(self.db.fetchone("SELECT * FROM credentials WHERE id=?", (cur.lastrowid,)))

    def update_credential(self, credential_id: int, data: dict[str, Any], actor: str = "dashboard",
                          approval_id: int | None = None) -> dict[str, Any]:
        row = self.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential_id,))
        if not row:
            raise ConfigError("Credential not found")
        cred = self._credential_dict({**row, **data, "extra": data.get("extra", json.loads(self.vault.decrypt(row["encrypted_extra"]) or "{}"))})
        self._authorize({"protected": row["protected"] or cred["protected"],
                         "key": f"credential:{row['provider']}/{row['name']}"}, actor, approval_id)
        old = self._credential_public(row)
        value = cred["value"] or self.vault.decrypt(row["encrypted_value"])
        self.db.execute(
            """UPDATE credentials SET provider=?, name=?, encrypted_value=?, encrypted_extra=?,
               base_url=?, organization_id=?, enabled=?, protected=?, status='UNTESTED',
               last_tested_at=NULL, last_test_message=NULL, updated_at=datetime('now') WHERE id=?""",
            (cred["provider"], cred["name"], self.vault.encrypt(value),
             self.vault.encrypt(json.dumps(cred["extra"], default=str)), cred["base_url"],
             cred["organization_id"], int(cred["enabled"]), int(cred["protected"]), credential_id),
        )
        self._record("credential", f"{row['provider']}/{row['name']}", "update",
                     {"masked": old["masked_value"]}, {"masked": self._masked(value)}, actor,
                     "credential updated", {
                         "scope": "credential", "id": credential_id, "restore": old,
                         "encrypted_value": row["encrypted_value"],
                         "encrypted_extra": row["encrypted_extra"],
                         "organization_id": row["organization_id"],
                     })
        return self._credential_public(self.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential_id,)))

    def delete_credential(self, credential_id: int, actor: str, approval_id: int | None) -> None:
        row = self.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential_id,))
        if not row:
            raise ConfigError("Credential not found")
        self.guard.require(3, action="credentials.delete", approval_id=approval_id,
                           resource_type="credential", resource_id=str(credential_id))
        old = self._credential_public(row)
        # Keep the encrypted blob + extra so rollback can fully restore the secret.
        restore_snapshot = {
            "scope": "credential", "id": credential_id, "restore": old,
            "encrypted_value": row["encrypted_value"],
            "encrypted_extra": row["encrypted_extra"],
            "organization_id": row["organization_id"],
        }
        self.db.execute("DELETE FROM credentials WHERE id=?", (credential_id,))
        self._record("credential", f"{row['provider']}/{row['name']}", "delete", old, None,
                     actor, "credential deleted", restore_snapshot)

    def reveal_credential(self, credential_id: int, actor: str, approval_id: int | None) -> str:
        row = self.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential_id,))
        if not row:
            raise ConfigError("Credential not found")
        self.guard.require(3, action="credentials.reveal", approval_id=approval_id,
                           resource_type="credential", resource_id=str(credential_id))
        self.audit.log(actor=actor, action="credential.revealed", resource_type="credential",
                       resource_id=str(credential_id), permission_level=3,
                       details={"value": "[not logged]"})
        return self.vault.decrypt(row["encrypted_value"])

    def test_credential(self, credential_id: int, actor: str = "dashboard") -> dict[str, Any]:
        row = self.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential_id,))
        if not row:
            raise ConfigError("Credential not found")
        public = self._credential_public(row)
        credential = {
            "base_url": public["base_url"], "extra": public["extra"],
            "organization_id": public["organization_id"],
        }
        if public["provider"] == "resimpli" and not credential["base_url"]:
            credential["base_url"] = self.settings.resimpli_api_base_url
        value = self.vault.decrypt(row["encrypted_value"])
        result = test_connection(public["provider"], credential, value, build_registry(self.settings).get)
        self.db.execute(
            "UPDATE credentials SET status=?, last_tested_at=?, last_test_message=?, updated_at=datetime('now') WHERE id=?",
            (result["status"], result["tested_at"], result["message"], credential_id),
        )
        self.audit.log(actor=actor, action="credential.tested", resource_type="credential",
                       resource_id=str(credential_id), permission_level=self.guard.level.value,
                       result=result["status"], details={"provider": public["provider"], "http_status": result.get("http_status")})
        return result

    # ---- environment variables ----------------------------------------
    def list_env(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall("SELECT * FROM env_variables ORDER BY key")
        return [{
            "id": r["id"], "key": r["key"], "description": r["description"],
            "category": r["category"], "required": bool(r["required"]),
            "editable": bool(r["editable"]), "protected": bool(r["protected"]),
            "is_secret": bool(r["is_secret"]), "restart_required": bool(r["restart_required"]),
            "value_present": bool(r["value_present"]),
            "value": self._masked(self.vault.decrypt(r["encrypted_value"])) if r["is_secret"] and r["value_present"]
                     else (self.vault.decrypt(r["encrypted_value"]) if r["value_present"] else ""),
            "updated_at": r["updated_at"], "updated_by": r["updated_by"],
        } for r in rows]

    def set_env(self, key: str, value: str, definition: dict[str, Any] | None = None,
                actor: str = "dashboard", approval_id: int | None = None) -> dict[str, Any]:
        # Security: the server is the sole authority on whether a variable is a
        # protected secret. A client-supplied `definition` is NEVER trusted for
        # security flags — otherwise a level-2 caller could relabel a protected
        # secret as ordinary and expose it through /env and /export.
        if key in DEFINITIONS:
            definition = DEFINITIONS[key]
        else:
            # Custom variables are always ordinary, non-protected and require a
            # restart. Only descriptive fields may come from the caller.
            definition = {
                "key": key, "label": str((definition or {}).get("label") or key),
                "type": "str", "secret": False, "required": False,
                "editable": True, "protected": False, "restart_required": True,
                "description": str((definition or {}).get("description") or "Custom environment variable"),
                "category": "Advanced Environment Variables",
            }
        if not definition.get("editable", True):
            raise ConfigError("This variable is not editable")
        self._authorize(definition, actor, approval_id)
        validated = self.validate(definition, value)
        existing = self.db.fetchone("SELECT * FROM env_variables WHERE key=?", (key,))
        old = self.vault.decrypt(existing["encrypted_value"]) if existing and not definition.get("secret") else (
            self._masked(self.vault.decrypt(existing["encrypted_value"])) if existing else "")
        self.db.execute(
            """INSERT INTO env_variables
               (key, encrypted_value, is_secret, description, category, required, editable,
                protected, restart_required, value_present, updated_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET encrypted_value=excluded.encrypted_value,
               value_present=excluded.value_present, updated_at=datetime('now'),
               updated_by=excluded.updated_by""",
            (key, self.vault.encrypt(str(validated)), int(bool(definition.get("secret"))),
             definition.get("description", ""), definition.get("category", "Advanced Environment Variables"),
             int(bool(definition.get("required"))), int(bool(definition.get("editable", True))),
             int(bool(definition.get("protected"))), int(bool(definition.get("restart_required", True))),
             int(bool(validated)), actor),
        )
        self._record("env", key, "update", old,
                     self._masked(str(validated)) if definition.get("secret") else validated,
                     actor, "environment variable updated",
                     {"scope": "env", "key": key, "old": old})
        if definition.get("restart_required"):
            self._set_meta("pending_restart", True)
        return {"key": key, "changed": True, "restart_required": bool(definition.get("restart_required", True))}

    def delete_env(self, key: str, actor: str, approval_id: int | None) -> None:
        row = self.db.fetchone("SELECT * FROM env_variables WHERE key=?", (key,))
        if not row:
            raise ConfigError("Variable not found")
        definition = DEFINITIONS.get(key, {"protected": row["protected"], "key": key})
        if row["required"] or row["protected"]:
            self.guard.require(3, action="config.protected.change", approval_id=approval_id,
                               resource_type="env", resource_id=key)
        elif not row["editable"]:
            raise ConfigError("This variable cannot be deleted")
        else:
            self.guard.require(2, action="settings.change", approval_id=approval_id,
                               resource_type="env", resource_id=key)
        self.db.execute("DELETE FROM env_variables WHERE key=?", (key,))
        self._record("env", key, "delete", {"key": key}, None, actor, "variable deleted",
                     {"scope": "env", "key": key, "old": self.vault.decrypt(row["encrypted_value"])})
        self._set_meta("pending_restart", True)

    # ---- history / rollback / transfer ---------------------------------
    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.db.fetchall("SELECT * FROM config_history ORDER BY id DESC LIMIT ?", (min(limit, 500),))

    def rollback(self, version: int, actor: str, approval_id: int | None) -> dict[str, Any]:
        self.guard.require(3, action="config.rollback", approval_id=approval_id,
                           resource_type="config", resource_id=str(version))
        row = self.db.fetchone("SELECT * FROM config_history WHERE version=?", (version,))
        if not row or not row["rollback_data"]:
            raise ConfigError("No rollback snapshot for this version")
        snapshot = json.loads(self.vault.decrypt(row["rollback_data"]))
        scope = snapshot.get("scope")
        if scope == "setting":
            # rollback itself was already authorized with config.rollback above;
            # do not re-authorize with an unrelated action that will always fail.
            definition = self.get_definition(snapshot["key"])
            return self.set_value(snapshot["key"], snapshot["old"], actor, None,
                                   f"rollback to version {version}", _authorized=True)
        if scope == "env":
            key = snapshot["key"]
            if snapshot.get("old") in (None, ""):
                self.db.execute("DELETE FROM env_variables WHERE key=?", (key,))
            elif self.db.fetchone("SELECT 1 FROM env_variables WHERE key=?", (key,)):
                self.db.execute(
                    "UPDATE env_variables SET encrypted_value=?, value_present=1, updated_by=? WHERE key=?",
                    (self.vault.encrypt(str(snapshot["old"])), actor, key),
                )
            else:
                self.db.execute(
                    """INSERT INTO env_variables
                       (key, encrypted_value, value_present, description, category, updated_by)
                       VALUES (?,?,?,?,?,?)""",
                    (key, self.vault.encrypt(str(snapshot["old"])), 1,
                     "Restored by rollback", "Advanced Environment Variables", actor),
                )
        elif scope == "credential":
            ident = snapshot.get("id")
            restore = snapshot.get("restore")
            if restore is None:
                self.db.execute("DELETE FROM credentials WHERE id=?", (ident,))
            elif not self.db.fetchone("SELECT 1 FROM credentials WHERE id=?", (ident,)):
                # Restore the full encrypted secret, not an empty placeholder.
                self.db.execute(
                    """INSERT INTO credentials
                       (id, provider, name, encrypted_value, encrypted_extra, base_url,
                        organization_id, enabled, protected, status)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (ident, restore["provider"], restore["name"],
                     snapshot.get("encrypted_value", ""), snapshot.get("encrypted_extra", ""),
                     restore.get("base_url", ""), snapshot.get("organization_id", ""),
                     int(restore.get("enabled", True)), int(restore.get("protected", False)),
                     restore.get("status", "UNTESTED")),
                )
        else:
            raise ConfigError("Unsupported rollback scope")
        self._set_meta("pending_restart", True)
        self._record("config", "rollback", "rollback", {"version": self.version}, {"target": version},
                     actor, f"rollback to version {version}")
        return {"rolled_back_to": version, "restart_required": True}

    @staticmethod
    def _json_safe(value: Any) -> Any:
        return str(value) if isinstance(value, Path) else value

    def export_config(self) -> dict[str, Any]:
        """Never exports secret values."""
        return {
            "exported_at": self._now(),
            "version": self.version,
            "settings": {d["key"]: self._json_safe(self.effective_value(d["key"]))
                         for d in SETTING_DEFINITIONS if not d["secret"]},
            "credentials": [{"provider": c["provider"], "name": c["name"],
                             "base_url": c["base_url"], "enabled": c["enabled"]}
                            for c in self.list_credentials()],
            "environment": [e for e in self.list_env() if not e["is_secret"]],
            "warning": "Secrets are intentionally excluded. Re-enter them after import.",
        }

    def import_config(self, payload: dict[str, Any], actor: str,
                      approval_id: int | None) -> dict[str, Any]:
        self.guard.require(2, action="config.import", approval_id=approval_id,
                           resource_type="config", resource_id="import")
        applied, skipped = [], []
        for key, value in (payload.get("settings") or {}).items():
            if key in DEFINITIONS and not DEFINITIONS[key]["secret"]:
                try:
                    # import_config was already authorized with config.import;
                    # bypass per-key re-authorization with a mismatched action.
                    self.set_value(key, value, actor, None, "configuration import", _authorized=True)
                    applied.append(key)
                except Exception as exc:
                    skipped.append({"key": key, "reason": type(exc).__name__})
            else:
                skipped.append({"key": key, "reason": "secret or unsupported"})
        return {"applied": applied, "skipped": skipped, "restart_required": self.pending_restart()}

    # ---- health --------------------------------------------------------
    def health_overview(self) -> dict[str, Any]:
        creds = self.list_credentials()
        configured = [c for c in creds if c["value_present"]]
        missing = [p for p, spec in PROVIDERS.items()
                   if spec.get("requires_key") and p == "resimpli"
                   and not any(c["provider"] == p and c["value_present"] for c in creds)]
        errors = []
        for key in ("app_name", "log_level"):
            definition = DEFINITIONS[key]
            if definition["required"] and not self.effective_value(key):
                errors.append(f"{definition['label']} is missing")
        return {
            "configured_integrations": len(configured),
            "total_credentials": len(creds),
            "missing_api_keys": missing,
            "invalid_credentials": [c for c in creds if c["status"] == "FAILED"],
            "disabled_integrations": [c for c in creds if not c["enabled"]],
            "connection_status": {c["provider"]: c["status"] for c in creds},
            "pending_restart": self.pending_restart(),
            "configuration_errors": errors,
            "config_version": self.version,
            "providers": provider_catalog(),
            "categories": CATEGORIES,
        }
