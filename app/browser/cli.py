"""Operator CLI for the read-only browser capture layer.

Usage:
    python -m app.browser.cli status
    python -m app.browser.cli login     # interactive, needs a desktop session
    python -m app.browser.cli discover
    python -m app.browser.cli refresh [entity ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from app.browser.runner import BrowserRunner
from app.runtime import Runtime


def _runtime() -> Runtime:
    runtime = Runtime()
    runtime.initialize()
    return runtime


def cmd_status(runtime: Runtime) -> int:
    print(json.dumps(BrowserRunner(runtime).status(), indent=2, default=str))
    return 0


def cmd_login(runtime: Runtime) -> int:
    """Open a headed browser so a human can sign in; save the session state.

    The browser is never driven by automation here: the operator types the
    credentials, presses Enter in the terminal once signed in, and only the
    resulting cookie/localStorage state is persisted for later read-only runs.
    """
    runner = BrowserRunner(runtime)
    profile = runner.profile
    if not profile.login_url:
        print("Set login_url in config/browser_capture.yaml first.", file=sys.stderr)
        return 2
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(profile.login_url, wait_until="domcontentloaded")
        print("Sign in to REsimpli in the opened window, then press Enter here...")
        try:
            input()
        except EOFError:
            pass
        state_path: Path = runner.storage_state_path()
        state_path.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(state_path))
        browser.close()
    print(f"Session state saved to {state_path}")
    return 0


def cmd_discover(runtime: Runtime) -> int:
    print(json.dumps(BrowserRunner(runtime).discover(), indent=2, default=str))
    return 0


def cmd_refresh(runtime: Runtime, entities: list[str]) -> int:
    print(json.dumps(BrowserRunner(runtime).refresh(entities or None), indent=2, default=str))
    return 0


def main(argv: list[str]) -> int:
    runtime = _runtime()
    command = argv[1] if len(argv) > 1 else "status"
    if command == "status":
        return cmd_status(runtime)
    if command == "login":
        return cmd_login(runtime)
    if command == "discover":
        return cmd_discover(runtime)
    if command == "refresh":
        return cmd_refresh(runtime, argv[2:])
    print(f"Unknown command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
