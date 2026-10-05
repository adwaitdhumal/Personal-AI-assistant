"""Permission models and tiers."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class PermissionTier(str, Enum):
    """Classification of tool operation safety.

    SAFE:
        Read-only operations, system metrics, file search/metadata,
        opening approved applications. Allowed immediately.

    CONFIRMATION_REQUIRED:
        Potentially mutating or high-impact actions (e.g., creating files,
        closing applications). Requires explicit user consent before execution.

    BLOCKED:
        Arbitrary command execution, shell injection, registry modification,
        unapproved binaries, and unsafe/unbounded operations. Always rejected.
    """

    SAFE = "safe"
    CONFIRMATION_REQUIRED = "confirmation_required"
    BLOCKED = "blocked"


class PermissionDecision(BaseModel):
    """The result of evaluating a tool request against the security policy."""

    allowed: bool
    tier: PermissionTier
    reason: str
    requires_confirmation: bool = False
