"""The application context: every long-lived service, created once per app.

``create_app`` stores it on ``app.state.ctx``. The commercial package receives
the same object in ``register(app, ctx)`` and extends the app by replacing
``gate`` and ``token_verifier``, adding to ``exporters`` and the hook lists,
and registering run listeners.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from importlib import resources
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit

from counterthesis.config import Config
from counterthesis.db import Database
from counterthesis.engine_port import EnginePort
from counterthesis.exports import Exporter, default_exporters
from counterthesis.features import CommunityGate, FeatureGate
from counterthesis.quotes import QuoteService
from counterthesis.runs import RunManager
from counterthesis.security import SecretStore, secure_mkdir
from counterthesis.settings_store import SettingsStore

logger = logging.getLogger(__name__)

# Called with no arguments during the app lifespan; may be plain or async.
Hook = Callable[[], Any]
TokenVerifier = Callable[[str], bool]


@dataclass
class AppContext:
    config: Config
    db: Database
    secrets: SecretStore
    settings: SettingsStore
    runs: RunManager
    quotes: QuoteService
    gate: FeatureGate
    exporters: Dict[str, Exporter]
    vendor: Dict[str, Any]
    engine: EnginePort
    # Set by the commercial package: returns True for a valid API token.
    token_verifier: Optional[TokenVerifier] = None
    startup_hooks: List[Hook] = field(default_factory=list)
    shutdown_hooks: List[Hook] = field(default_factory=list)


def create_context(config: Config, engine: Optional[EnginePort] = None) -> AppContext:
    """Open the data directory and wire the services together."""
    secure_mkdir(config.data_dir)
    db = Database(config.db_path)
    db.initialize()
    port = engine or EnginePort()
    secrets = SecretStore.open(db, config.data_dir)
    settings = SettingsStore(db, secrets, port, default_max_concurrent_runs=config.max_concurrent_runs)
    return AppContext(
        config=config,
        db=db,
        secrets=secrets,
        settings=settings,
        runs=RunManager(db, settings, port, config),
        quotes=QuoteService(db, port),
        gate=CommunityGate(),
        exporters=default_exporters(),
        vendor=load_vendor(config),
        engine=port,
    )


def load_vendor(config: Config) -> Dict[str, Any]:
    """The seller configuration from ``vendor.json`` with ``CT_*`` overrides applied."""
    raw = json.loads(resources.files("counterthesis").joinpath("vendor.json").read_text(encoding="utf-8"))
    vendor = {key: value for key, value in raw.items() if not key.startswith("_")}
    checkout = dict(vendor.get("checkout") or {})
    vendor["pricing_url"] = _public_url(config.pricing_url or vendor.get("pricing_url"), "pricing_url")
    vendor["support_url"] = _public_url(config.support_url or vendor.get("support_url"), "support_url")
    vendor["checkout"] = {
        "pro_url": _public_url(config.checkout_pro_url or checkout.get("pro_url"), "checkout.pro_url"),
        "team_url": _public_url(config.checkout_team_url or checkout.get("team_url"), "checkout.team_url"),
    }
    vendor.setdefault("license", {})
    return vendor


def _public_url(value: Any, name: str) -> Optional[str]:
    """Only http(s) links reach the client; anything else in vendor.json is ignored."""
    if not value:
        return None
    if isinstance(value, str) and urlsplit(value).scheme in ("http", "https") and urlsplit(value).hostname:
        return value
    logger.warning("Ignoring %s in vendor.json: it is not an http(s) URL", name)
    return None
