"""Feature gating for the paid features.

The licence routes and :func:`counterthesis.api.deps.require_feature` talk to
``ctx.gate``. The community edition ships :class:`CommunityGate`, which allows
nothing; the commercial package replaces ``ctx.gate`` with its own gate.
"""

from __future__ import annotations

from typing import Any, Dict, Protocol, Tuple

from counterthesis.errors import validation_error

FEATURES: Tuple[str, ...] = (
    "watchlists",
    "schedules",
    "scorecard",
    "batch",
    "export_html",
    "api_tokens",
    "webhooks",
)

PRO_PACKAGE_NEEDED = (
    "This copy is the community edition: licence keys need the Counterthesis Pro package, "
    "which is not installed here. Install it, restart the server and enter the key again."
)


class FeatureGate(Protocol):
    def state(self) -> Dict[str, Any]:
        """The licence object of API.md (``meta.license``)."""
        ...

    def allows(self, feature: str) -> bool:
        """True when ``feature`` (one of :data:`FEATURES`) may be used now."""
        ...

    def activate(self, key: str) -> Dict[str, Any]:
        """Verify and store a licence key; return the new licence object."""
        ...

    def deactivate(self) -> None:
        """Remove the stored licence key from this install."""
        ...


class CommunityGate:
    """The free core: every paid feature is off and no licence can be stored."""

    def state(self) -> Dict[str, Any]:
        return {
            "tier": "community",
            "status": "none",
            "trial_days_left": 0,
            "holder": "",
            "expires_at": None,
            "features": {feature: False for feature in FEATURES},
        }

    def allows(self, feature: str) -> bool:
        return False

    def activate(self, key: str) -> Dict[str, Any]:
        raise validation_error(PRO_PACKAGE_NEEDED, "key")

    def deactivate(self) -> None:
        """Nothing is ever stored here, so there is nothing to remove."""
