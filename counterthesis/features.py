"""Feature gating for the paid features.

The licence routes, :func:`counterthesis.api.deps.require_feature` and the
fallback for addresses no route claims talk to ``ctx.gate``. The community
edition ships :class:`CommunityGate`, which allows nothing; the commercial
package replaces ``ctx.gate`` with its own gate.
"""

from __future__ import annotations

from typing import Any, Protocol

from counterthesis.errors import validation_error

FEATURES: tuple[str, ...] = (
    "watchlists",
    "schedules",
    "scorecard",
    "batch",
    "export_html",
    "api_tokens",
    "webhooks",
)

# Where the endpoints of each paid feature live (API.md). ``export_html`` has
# no address of its own: it is a format of the export route.
FEATURE_PATHS: dict[str, str] = {
    "/api/scorecard": "scorecard",
    "/api/watchlists": "watchlists",
    "/api/schedules": "schedules",
    "/api/batches": "batch",
    "/api/tokens": "api_tokens",
    "/api/webhooks": "webhooks",
}

PRO_PACKAGE_NEEDED = (
    "This copy is the community edition: licence keys need the Counterthesis Pro package, "
    "which is not installed here. Install it, restart the server and enter the key again."
)


def feature_of_path(path: str) -> str | None:
    """The paid feature whose endpoints live at ``path``; ``None`` for any other address."""
    for prefix, feature in FEATURE_PATHS.items():
        if path == prefix or path.startswith(f"{prefix}/"):
            return feature
    return None


class FeatureGate(Protocol):
    def state(self) -> dict[str, Any]:
        """The licence object of API.md (``meta.license``)."""
        ...

    def allows(self, feature: str) -> bool:
        """True when ``feature`` (one of :data:`FEATURES`) may be used now."""
        ...

    def activate(self, key: str) -> dict[str, Any]:
        """Verify and store a licence key; return the new licence object."""
        ...

    def deactivate(self) -> None:
        """Remove the stored licence key from this install."""
        ...


class CommunityGate:
    """The free core: every paid feature is off and no licence can be stored."""

    def state(self) -> dict[str, Any]:
        return {
            "tier": "community",
            "status": "none",
            "trial_days_left": 0,
            "holder": "",
            "expires_at": None,
            "features": dict.fromkeys(FEATURES, False),
        }

    def allows(self, feature: str) -> bool:
        return False

    def activate(self, key: str) -> dict[str, Any]:
        raise validation_error(PRO_PACKAGE_NEEDED, "key")

    def deactivate(self) -> None:
        """Nothing is ever stored here, so there is nothing to remove."""
