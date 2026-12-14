"""Three-level permission model with approval gates for sensitive operations."""
from __future__ import annotations

from enum import IntEnum
from functools import wraps
from typing import Any, Callable


class PermissionLevel(IntEnum):
    READ_ONLY = 1
    CONTROLLED_EXECUTION = 2
    SENSITIVE_OPERATIONS = 3


class PermissionDenied(Exception):
    pass


class ApprovalRequired(PermissionDenied):
    pass


SENSITIVE_ACTIONS = frozenset(
    {
        "automation.activate",
        "automation.deactivate",
        "automation.edit",
        "automation.delete",
        "automation.publish",
        "record.delete",
        "message.send",
        "contract.change",
        "transaction.cancel",
        "financial.modify",
        "bulk.update",
        "settings.change",
        "campaign.publish",
        "credentials.reveal",
        "credentials.delete",
        "config.import",
        "config.restart",
        "config.rollback",
        "config.protected.change",
    }
)


ApprovalChecker = Callable[[int, str | None, str | None, str | None], bool]


class PermissionGuard:
    """Central policy enforcement point.

    Every write path passes through here. Sensitive actions additionally require
    an approved, unexpired, unconsumed approval entry.
    """

    def __init__(
        self,
        level: int | PermissionLevel,
        approval_checker: ApprovalChecker | None = None,
        approval_consumer: Callable[[int], None] | None = None,
    ) -> None:
        self.level = PermissionLevel(int(level))
        self.approval_checker = approval_checker
        self.approval_consumer = approval_consumer

    def can(self, level: int | PermissionLevel) -> bool:
        return self.level >= PermissionLevel(int(level))

    def is_sensitive(self, action: str) -> bool:
        return action in SENSITIVE_ACTIONS

    def require(
        self,
        level: int | PermissionLevel,
        action: str | None = None,
        approval_id: int | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> None:
        required = PermissionLevel(int(level))
        if not self.can(required):
            raise PermissionDenied(
                f"Action requires {required.name} ({required.value}); "
                f"current level is {self.level.name} ({self.level.value})"
            )
        if action and self.is_sensitive(action):
            if (
                approval_id is None
                or self.approval_checker is None
                or not self.approval_checker(approval_id, action, resource_type, resource_id)
            ):
                raise ApprovalRequired(
                    f"Sensitive action '{action}' requires an approved, unexpired approval"
                )
            # Single-use: mark consumed so the same approval cannot be replayed.
            # Consumption happens at authorization time (the only atomic choke
            # point shared by every write path), so it is fail-closed.
            if self.approval_consumer is not None:
                self.approval_consumer(approval_id)

    def __call__(self, level: int | PermissionLevel, action: str | None = None):
        """Decorator form: @guard(PermissionLevel.CONTROLLED_EXECUTION, 'lead.update')"""

        def decorator(func: Callable) -> Callable:
            @wraps(func)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                self.require(level, action=action)
                return func(*args, **kwargs)

            return wrapper

        return decorator
