"""Read-only browser capture layer.

The official REsimpli Open API has no endpoints for Transactions or Automations.
This package observes the REsimpli web UI with a headless browser in strictly
READ-ONLY mode: it navigates, records JSON responses the UI already fetches, and
writes local snapshots. It never submits forms and never performs mutating
requests.
"""
from app.browser.guard import GuardDecision, ReadOnlyGuard  # noqa: F401
