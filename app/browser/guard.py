"""Network-level read-only guard for browser capture.

Every request the capture browser attempts passes through this guard. The
default posture is deny: only read methods (GET/HEAD/OPTIONS) and a small set
of explicitly allowlisted or clearly read-shaped POST calls are permitted.
DELETE/PUT/PATCH are never permitted, under any configuration.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Any URL containing one of these fragments is treated as a mutation and is
# blocked even if the method is POST and a read hint also matches.
WRITE_HINTS = (
    "create", "update", "delete", "remove", "save", "send", "publish",
    "activate", "deactivate", "import", "bulk", "assign", "archive",
    "cancel", "execute", "trigger", "approve", "reject", "clone",
    "duplicate", "convert", "upsert", "destroy", "reset", "pause",
    "resume", "enable", "disable", "invite", "upload", "apply",
)

# Auth handshakes legitimately use POST.
AUTH_HINTS = ("/login", "/signin", "/sign-in", "/auth", "/token", "/session", "/oauth")

# POST calls that clearly only read data.
READ_HINTS = ("/list", "/search", "/filter", "/query", "/fetch", "/load", "/view", "/all", "/get")


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason: str


@dataclass
class ReadOnlyGuard:
    """Decides whether a browser request may proceed."""

    allowed_post_patterns: list[str] = field(default_factory=list)
    violations: list[dict[str, Any]] = field(default_factory=list)
    allowed_count: int = 0
    blocked_count: int = 0

    def check(self, method: str | None, url: str) -> GuardDecision:
        verb = (method or "GET").upper()
        target = (url or "").lower()

        if verb in READ_METHODS:
            self.allowed_count += 1
            return GuardDecision(True, "read method")

        if verb == "POST":
            if any(hint in target for hint in WRITE_HINTS):
                return self._deny(verb, url, "POST targets a mutation-shaped URL")
            if self._matches_allowlist(target):
                self.allowed_count += 1
                return GuardDecision(True, "POST matches explicit allowlist")
            if any(hint in target for hint in AUTH_HINTS):
                self.allowed_count += 1
                return GuardDecision(True, "POST is an auth handshake")
            if any(hint in target for hint in READ_HINTS):
                self.allowed_count += 1
                return GuardDecision(True, "POST is read-shaped")
            return self._deny(verb, url, "POST not allowlisted in read-only mode")

        return self._deny(verb, url, f"{verb} is never allowed in read-only mode")

    def _matches_allowlist(self, target: str) -> bool:
        return any(pattern.lower() in target for pattern in self.allowed_post_patterns if pattern)

    def _deny(self, verb: str, url: str, reason: str) -> GuardDecision:
        self.blocked_count += 1
        if len(self.violations) < 200:
            self.violations.append({"method": verb, "url": url, "reason": reason})
        return GuardDecision(False, reason)

    def summary(self) -> dict[str, Any]:
        return {
            "allowed_requests": self.allowed_count,
            "blocked_requests": self.blocked_count,
            "violations": list(self.violations),
        }
