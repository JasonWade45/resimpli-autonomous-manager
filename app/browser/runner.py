"""Headless browser runner for read-only capture.

Responsibilities:
  * `discover()` — open the configured UI pages and record every JSON response
    the application itself fetches (observation only, no guessing).
  * `refresh()` — re-open the pages and write per-entity JSON snapshots that the
    snapshot client feeds into the normal sync pipeline.

All network traffic passes through `ReadOnlyGuard`; mutating requests are
aborted before they leave the browser.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.browser.guard import ReadOnlyGuard
from app.browser.profile import CaptureProfile, apply_field_map, extract_records
from app.logging_config import get_logger

logger = get_logger("browser.runner")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BrowserRunner:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.settings = runtime.settings
        self.profile = CaptureProfile.load(self.profile_path)

    # ---- paths / availability -----------------------------------------
    @property
    def profile_path(self) -> Path:
        configured = getattr(self.settings, "browser_capture_profile", "") or ""
        if configured:
            path = Path(configured)
            return path if path.is_absolute() else self.settings.root_dir / path
        return self.settings.root_dir / "config" / "browser_capture.yaml"

    @property
    def discovery_path(self) -> Path:
        return self.settings.browser_dir / "discovery.json"

    def storage_state_path(self) -> Path:
        return self.settings.browser_storage_state_path

    def availability(self) -> dict[str, Any]:
        """Explain, without side effects, whether a capture can run right now."""
        if not getattr(self.settings, "browser_read_enabled", False):
            return {"available": False, "reason": "browser_read_enabled is false"}
        try:
            import playwright.sync_api  # noqa: F401
        except Exception:
            return {"available": False, "reason": "playwright is not installed"}
        if not self.profile.configured:
            return {
                "available": False,
                "reason": f"capture profile not configured ({self.profile_path})",
            }
        has_state = self.storage_state_path().exists()
        has_creds = bool(
            getattr(self.settings, "resimpli_ui_email", "")
            and getattr(self.settings, "resimpli_ui_password", None)
            and self.settings.resimpli_ui_password.get_secret_value()
        )
        if not has_state and not has_creds:
            return {
                "available": False,
                "reason": "no browser session: run `python -m app.browser.cli login` "
                          "or set RESIMPLI_AGENT_RESIMPLI_UI_EMAIL/PASSWORD",
            }
        return {"available": True, "reason": "ready", "headless": bool(self.settings.browser_headless)}

    def status(self) -> dict[str, Any]:
        info = self.availability()
        return {
            "enabled": bool(getattr(self.settings, "browser_read_enabled", False)),
            "read_only": True,
            "available": info["available"],
            "reason": info["reason"],
            "profile": self.profile.as_dict(),
            "session_state": self.storage_state_path().exists(),
            "last_discovery_at": self._last_discovery_at(),
            "snapshots": [
                {
                    "entity": entity,
                    "path": str(self.settings.browser_snapshots_dir / f"{entity}.json"),
                    "exists": (self.settings.browser_snapshots_dir / f"{entity}.json").exists(),
                }
                for entity in ("transactions", "automations")
            ],
        }

    def _last_discovery_at(self) -> str | None:
        path = self.discovery_path
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("captured_at")
        except (OSError, ValueError):
            return None

    # ---- public operations --------------------------------------------
    def discover(self) -> dict[str, Any]:
        info = self.availability()
        if not info["available"]:
            return {"status": "UNAVAILABLE", "reason": info["reason"]}
        captured, guard = self._capture_network(self.profile.start_urls)
        summary = [self._summarise_response(item) for item in captured]
        payload = {
            "captured_at": _now(),
            "start_urls": self.profile.start_urls,
            "guard": guard.summary(),
            "responses": summary,
        }
        self.discovery_path.parent.mkdir(parents=True, exist_ok=True)
        self.discovery_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return {
            "status": "OK",
            "responses": len(summary),
            "blocked_requests": guard.blocked_count,
            "discovery_file": str(self.discovery_path),
        }

    def refresh(self, entities: list[str] | None = None) -> dict[str, Any]:
        info = self.availability()
        if not info["available"]:
            return {"status": "UNAVAILABLE", "reason": info["reason"]}
        targets = entities or sorted(self.profile.entities)
        captured, guard = self._capture_network(self.profile.start_urls)
        results: dict[str, Any] = {}
        for entity in targets:
            spec = self.profile.entities.get(entity)
            if spec is None:
                results[entity] = {"status": "NO_PROFILE", "records": 0}
                continue
            candidates = [c for c in captured if spec.url_pattern in str(c.get("url", ""))]
            best = self._pick_best(candidates, spec.records_path)
            if best is None:
                results[entity] = {"status": "NO_MATCH", "records": 0}
                continue
            records = apply_field_map(
                extract_records(best.get("body"), spec.records_path), spec.field_map
            )
            path = self._write_snapshot(entity, records, best.get("url", ""))
            results[entity] = {"status": "OK", "records": len(records), "snapshot": str(path)}
        self._log_event(results, guard)
        return {"status": "OK", "results": results, "blocked_requests": guard.blocked_count}

    # ---- pure helpers (unit-tested without a browser) -----------------
    @staticmethod
    def _pick_best(candidates: list[dict[str, Any]], records_path: str | None) -> dict[str, Any] | None:
        best: dict[str, Any] | None = None
        best_size = -1
        for item in candidates:
            records = extract_records(item.get("body"), records_path)
            if len(records) > best_size:
                best, best_size = item, len(records)
        return best

    @staticmethod
    def _summarise_response(item: dict[str, Any]) -> dict[str, Any]:
        body = item.get("body")
        keys: list[str] = []
        record_count = 0
        if isinstance(body, dict):
            keys = sorted(body.keys())[:20]
            for value in body.values():
                if isinstance(value, list) and value and isinstance(value[0], dict):
                    record_count = max(record_count, len(value))
        elif isinstance(body, list):
            record_count = len(body)
            if body and isinstance(body[0], dict):
                keys = sorted(body[0].keys())[:20]
        return {
            "url": item.get("url"),
            "method": item.get("method"),
            "status": item.get("status"),
            "top_level_keys": keys,
            "record_count": record_count,
        }

    def _write_snapshot(self, entity: str, records: list[dict[str, Any]], source_url: str) -> Path:
        directory = self.settings.browser_snapshots_dir
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{entity}.json"
        payload = {
            "entity": entity,
            "captured_at": _now(),
            "source_url": source_url,
            "read_only": True,
            "records": records,
        }
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return path

    def _log_event(self, results: dict[str, Any], guard: ReadOnlyGuard) -> None:
        self.rt.db.execute(
            "INSERT INTO system_events(level, component, message, details_json) VALUES (?,?,?,?)",
            ("INFO", "browser.capture", "Read-only browser capture finished",
             json.dumps({"results": results, "guard": guard.summary()}, default=str)),
        )

    # ---- playwright plumbing ------------------------------------------
    def _capture_network(self, urls: list[str]) -> tuple[list[dict[str, Any]], ReadOnlyGuard]:
        guard = ReadOnlyGuard(allowed_post_patterns=list(self.profile.allowed_post_patterns))
        captured: list[dict[str, Any]] = []
        timeout_ms = int(getattr(self.settings, "browser_nav_timeout_seconds", 45)) * 1000

        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=bool(self.settings.browser_headless))
            context_kwargs: dict[str, Any] = {}
            state = self.storage_state_path()
            if state.exists():
                context_kwargs["storage_state"] = str(state)
            context = browser.new_context(**context_kwargs)
            page = context.new_page()

            def _route(route) -> None:
                decision = guard.check(route.request.method, route.request.url)
                if decision.allowed:
                    route.continue_()
                else:
                    logger.warning("Blocked %s %s (%s)", route.request.method,
                                   route.request.url, decision.reason)
                    route.abort()

            page.route("**/*", _route)

            def _on_response(response) -> None:
                content_type = (response.headers or {}).get("content-type", "")
                if "json" not in content_type.lower():
                    return
                try:
                    body = response.json()
                except Exception:
                    return
                captured.append({
                    "url": response.url,
                    "method": response.request.method,
                    "status": response.status,
                    "body": body,
                })

            page.on("response", _on_response)
            self._maybe_login(page, timeout_ms)
            for url in urls:
                try:
                    page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                except Exception as exc:  # pragma: no cover - browser dependent
                    logger.warning("Navigation to %s failed: %s", url, exc)
                    continue
                page.wait_for_timeout(2500)
            context.close()
            browser.close()
        return captured, guard

    def _maybe_login(self, page, timeout_ms: int) -> None:  # pragma: no cover - browser dependent
        email = getattr(self.settings, "resimpli_ui_email", "") or ""
        password = getattr(self.settings, "resimpli_ui_password", None)
        secret = password.get_secret_value() if password else ""
        if not (email and secret and self.profile.login_url):
            return
        if self.storage_state_path().exists():
            return
        if not (self.profile.login_email_selector and self.profile.login_password_selector):
            return
        page.goto(self.profile.login_url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.fill(self.profile.login_email_selector, email)
        page.fill(self.profile.login_password_selector, secret)
        if self.profile.login_submit_selector:
            page.click(self.profile.login_submit_selector)
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
        self.storage_state_path().parent.mkdir(parents=True, exist_ok=True)
        page.context.storage_state(path=str(self.storage_state_path()))
