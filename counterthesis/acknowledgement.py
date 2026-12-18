"""The first-run acknowledgement of the notices (``counterthesis.notices``).

An install accepts the current notices once, through
``POST /api/acknowledgement``. Until then only sample tickers (``.DEMO``) may
be analysed: :meth:`Acknowledgement.require` is the check every path that
starts an analysis of anything else goes through (``RunManager.create_run``
calls it; the commercial package calls it before it accepts a batch or a
schedule).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from counterthesis.contracts import ValidationError, iso_now
from counterthesis.db import Database
from counterthesis.errors import ApiError
from counterthesis.notices import ACKNOWLEDGEMENT_POINTS, NOTICES_VERSION

logger = logging.getLogger(__name__)

SETTINGS_KEY = "acknowledgement"
REQUIRED_CODE = "acknowledgement_required"
REQUIRED_MESSAGE = (
    "Read and accept the notices before the first real analysis. "
    "Sample tickers (ending in .DEMO) work without it."
)


class Acknowledgement:
    def __init__(self, db: Database) -> None:
        self._db = db

    def acknowledged_at(self) -> str | None:
        """When this install accepted the current notices; ``None`` if it has not."""
        stored = self._db.scalar("SELECT value FROM settings WHERE key = ?", (SETTINGS_KEY,))
        record = json.loads(stored) if stored else {}
        return record.get("acknowledged_at") if record.get("version") == NOTICES_VERSION else None

    @property
    def required(self) -> bool:
        return self.acknowledged_at() is None

    def state(self) -> dict[str, Any]:
        """``meta.notices.acknowledgement``."""
        acknowledged_at = self.acknowledged_at()
        return {
            "required": acknowledged_at is None,
            "acknowledged_at": acknowledged_at,
            "points": list(ACKNOWLEDGEMENT_POINTS),
        }

    def accept(self, version: Any, accepted: Any) -> dict[str, Any]:
        """Record that the notices of ``version`` were accepted; return the new state.

        Accepting the same version again keeps the time of the first acceptance.
        """
        if accepted is not True:
            raise ValidationError("accepted", "Accept the notices to continue.")
        if version != NOTICES_VERSION:
            raise ValidationError(
                "version", "The notices have changed. Reload the page, read the current notices and accept them."
            )
        with self._db.transaction():
            if self.acknowledged_at() is None:
                now = iso_now()
                self._db.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (SETTINGS_KEY, json.dumps({"version": NOTICES_VERSION, "acknowledged_at": now}), now),
                )
                logger.info("The notices (version %s) were accepted", NOTICES_VERSION)
        return self.state()

    def require(self) -> None:
        """409 ``acknowledgement_required`` until the current notices have been accepted."""
        if self.required:
            raise ApiError(409, REQUIRED_CODE, REQUIRED_MESSAGE)
