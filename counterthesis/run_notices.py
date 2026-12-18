"""What a run discloses about itself: the AI marker, the report disclaimer and
the outside data sources its analysts read.

The words come from ``counterthesis.notices``; this module only fills them in
with the facts of one run. The data sources are worked out when the run is
created and kept with its parameters, so a later change of settings does not
rewrite what an old memo says about itself.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from counterthesis import __version__
from counterthesis.contracts import RunRequest
from counterthesis.notices import DATA_SOURCES, ai_marker, report_disclaimer

# The vendor categories each analyst reads (TradingAgents v0.7.1: the tools
# bound to the analyst, grouped as in its data router).
ANALYST_CATEGORIES: Dict[str, Tuple[str, ...]] = {
    "market": ("core_stock_apis", "technical_indicators"),
    "social": ("news_data",),
    "news": ("news_data", "macro_data", "prediction_markets"),
    "fundamentals": ("fundamental_data", "news_data"),
}
# Vendor names as they appear in ``settings.data_vendors`` -> ids in ``notices.DATA_SOURCES``.
VENDOR_SOURCE: Dict[str, str] = {
    "yfinance": "yahoo",
    "alpha_vantage": "alpha_vantage",
    "sec_edgar": "sec_edgar",
    "fred": "fred",
    "polymarket": "polymarket",
}
# Vendors the engine can only reach with the user's own key.
KEYED_SOURCES = ("alpha_vantage", "fred")
# The engine looks up every instrument's identity on Yahoo, whichever vendors are selected.
ALWAYS_USED = ("yahoo",)
ANALYST_SOURCES: Dict[str, Tuple[str, ...]] = {"social": ("reddit", "stocktwits")}

SAMPLE_DATA_NAME = "simulated sample data"
SOURCE_NAMES: Dict[str, str] = {str(source["id"]): str(source["name"]) for source in DATA_SOURCES}


def data_sources_for(
    request: RunRequest, data_vendors: Mapping[str, str], configured_keys: Iterable[str]
) -> List[str]:
    """Ids (``notices.DATA_SOURCES``) of the outside data sources a run's analysts read.

    A sample run reads none.
    """
    if request.demo:
        return []
    with_key = set(configured_keys)
    used: Set[str] = set(ALWAYS_USED)
    for analyst in request.analysts:
        used.update(ANALYST_SOURCES.get(analyst, ()))
        for category in ANALYST_CATEGORIES.get(analyst, ()):
            for vendor in str(data_vendors.get(category, "")).split(","):
                source = VENDOR_SOURCE.get(vendor.strip())
                if source is not None and (source not in KEYED_SOURCES or source in with_key):
                    used.add(source)
    return [str(source["id"]) for source in DATA_SOURCES if source["id"] in used]


def run_models(run: Mapping[str, Any]) -> List[str]:
    """The models that wrote a run's report; none for a sample run, which calls no model."""
    if run.get("is_demo"):
        return []
    params: Mapping[str, Any] = run.get("params") or {}
    models = [params.get("quick_model"), params.get("deep_model")]
    return list(dict.fromkeys(str(model) for model in models if model))


def run_notices(run: Mapping[str, Any], vendor_name: Optional[str]) -> Dict[str, Any]:
    """The ``ai`` and ``disclaimer`` fields of a run in detail form."""
    models = run_models(run)
    params: Mapping[str, Any] = run.get("params") or {}
    if run.get("is_demo"):
        sources = [SAMPLE_DATA_NAME]
    else:
        sources = [SOURCE_NAMES[source] for source in params.get("data_sources") or () if source in SOURCE_NAMES]
    written_at = run.get("finished_at") or run.get("started_at") or run["created_at"]
    return {
        "ai": ai_marker(version=__version__, models=models, generated_at=run.get("finished_at")),
        "disclaimer": report_disclaimer(
            generated_at=readable_time(written_at),
            models=models,
            data_sources=sources,
            vendor_name=vendor_name,
        ),
    }


def readable_time(timestamp: str) -> str:
    """``2026-12-18T05:01:10Z`` as ``2026-12-18 05:01 UTC``."""
    return f"{timestamp[:10]} {timestamp[11:16]} UTC"
