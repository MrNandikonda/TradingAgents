"""Counterthesis: a self-hosted web desk for multi-agent stock research.

Built on the open-source TradingAgents framework (Apache-2.0) by Tauric
Research. Counterthesis is an independent project and is not affiliated with
or endorsed by Tauric Research.
"""

__version__ = "0.1.0"
# The day this version was released. A perpetual licence covers every version
# released on or before its ``updates_until`` date.
__release_date__ = "2026-12-18"

BRAND_NAME = "Counterthesis"
BRAND_TAGLINE = "Every thesis deserves a counterthesis."
BRAND_DESCRIPTION = (
    "A committee of AI analysts researches a stock, argues the bull case "
    "against the bear case, stress-tests the plan with a risk team and files "
    "a memo that says which case survived. Then it keeps score of its own "
    "past verdicts against what the market did next, misses included."
)

# The notices live in counterthesis.notices; DISCLAIMER_SHORT is re-exported
# here because the footer, the exports and the webhooks all import it.
from counterthesis.notices import DISCLAIMER_SHORT  # noqa: E402,F401
