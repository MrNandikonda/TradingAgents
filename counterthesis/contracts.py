"""Shared contracts: constants, request/result types and the engine interface.

This module is the single source of truth that the engine, the server, the
commercial (``ee``) features and the web client agree on. It imports nothing
from FastAPI or from the trading engine, so every layer can depend on it.

Engine <-> server protocol
--------------------------
An :class:`Engine` runs one analysis. It reports progress by calling the
``emit(event_type, data)`` callback and polls ``should_cancel()`` between
steps. The server persists every event, mirrors it into the run's rows and
streams it to browsers over SSE. Event types and their ``data`` payloads:

``run.status``    ``{"status": <RUN_STATUSES>, "error": str | None}``
``agent.status``  ``{"agent": <AGENTS>, "team": str, "status": <AGENT_STATUSES>}``
``section``       ``{"key": <SECTION key>, "title": str, "agent": str,
                    "content": str}``  (full markdown so far, not a delta)
``message``       ``{"kind": "agent" | "tool_result" | "system",
                    "agent": str | None, "content": str}``  (content truncated)
``tool.call``     ``{"name": str, "args": dict}``
``stats``         ``{"llm_calls": int, "tool_calls": int, "tokens_in": int,
                    "tokens_out": int, "est_cost_usd": float | None,
                    "elapsed_s": float}``
``decision``      ``{"rating": <RATINGS> | None}``
``done``          ``{"status": <terminal status>}``  (always the last event)

Engines emit ``agent.status``, ``section``, ``message``, ``tool.call``,
``stats`` and ``decision``. The server owns ``run.status`` and ``done``.

Pipeline shape (TradingAgents v0.7.1, the engine this product is built on)
--------------------------------------------------------------------------
* The selected analysts work AT THE SAME TIME: all of them are ``in_progress``
  from the start and each turns ``completed`` when its own report is filed.
  Several agents can therefore be ``in_progress`` at once; nothing may assume
  a single active agent.
* After the analysts: Bull and Bear alternate for ``depth`` rounds, the
  Research Manager rules, the Trader plans, the three risk analysts speak in
  turn (Aggressive, Conservative, Neutral) for ``depth`` rounds, and the
  Portfolio Manager decides.
* A rating of ``None`` is a legitimate outcome: the Portfolio Manager did not
  commit to one of the five ratings (the engine calls this REVIEW). Clients
  show it as "No rating: read the memo" and scorecards leave it out.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple

# --------------------------------------------------------------------------
# Ratings, analysts, agents, teams
# --------------------------------------------------------------------------

RATINGS: Tuple[str, ...] = ("BUY", "OVERWEIGHT", "HOLD", "UNDERWEIGHT", "SELL")
BULLISH_RATINGS = ("BUY", "OVERWEIGHT")
BEARISH_RATINGS = ("SELL", "UNDERWEIGHT")

# How a rating is worded on screen, in exports and in notifications. The
# engine's codes above are data and never change. "verdict" (the default)
# reports which side of the debate prevailed; "analyst" prints the engine's
# own Buy-to-Sell terms. Each entry is (short label, long label).
RATING_VOCABULARIES: Tuple[str, ...] = ("verdict", "analyst")
DEFAULT_RATING_VOCABULARY = "verdict"
RATING_LABELS: Dict[str, Dict[Optional[str], Tuple[str, str]]] = {
    "verdict": {
        "BUY": ("Strong bull", "Bull case prevails"),
        "OVERWEIGHT": ("Lean bull", "Bull case leads"),
        "HOLD": ("Even", "Evenly balanced"),
        "UNDERWEIGHT": ("Lean bear", "Bear case leads"),
        "SELL": ("Strong bear", "Bear case prevails"),
        None: ("No verdict", "No verdict: read the memo"),
    },
    "analyst": {
        "BUY": ("Buy", "Buy"),
        "OVERWEIGHT": ("Overweight", "Overweight"),
        "HOLD": ("Hold", "Hold"),
        "UNDERWEIGHT": ("Underweight", "Underweight"),
        "SELL": ("Sell", "Sell"),
        None: ("No rating", "No rating: read the memo"),
    },
}
RATING_SCALE_NAME: Dict[str, str] = {"verdict": "Debate verdict", "analyst": "Model rating"}


def rating_label(
    rating: Optional[str],
    vocabulary: str = DEFAULT_RATING_VOCABULARY,
    form: str = "short",
) -> str:
    """Word a rating code for people. Unknown codes and None read as no verdict."""
    labels = RATING_LABELS.get(vocabulary) or RATING_LABELS[DEFAULT_RATING_VOCABULARY]
    code = rating.upper() if isinstance(rating, str) else None
    short, long_ = labels.get(code) or labels[None]
    return long_ if form == "long" else short


# Canonical analyst order (display order; the engine runs them concurrently).
# "social" is the stable API key of the Sentiment Analyst.
ANALYSTS: Tuple[str, ...] = ("market", "social", "news", "fundamentals")

ANALYST_AGENT: Dict[str, str] = {
    "market": "Market Analyst",
    "social": "Sentiment Analyst",
    "news": "News Analyst",
    "fundamentals": "Fundamentals Analyst",
}

ANALYST_SECTION: Dict[str, str] = {
    "market": "market_report",
    "social": "sentiment_report",
    "news": "news_report",
    "fundamentals": "fundamentals_report",
}

TEAMS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("Analyst Team", ("Market Analyst", "Sentiment Analyst", "News Analyst", "Fundamentals Analyst")),
    ("Research Team", ("Bull Researcher", "Bear Researcher", "Research Manager")),
    ("Trading Team", ("Trader",)),
    ("Risk Management", ("Aggressive Analyst", "Conservative Analyst", "Neutral Analyst")),
    ("Portfolio Management", ("Portfolio Manager",)),
)

AGENTS: Tuple[str, ...] = tuple(agent for _, agents in TEAMS for agent in agents)
AGENT_TEAM: Dict[str, str] = {agent: team for team, agents in TEAMS for agent in agents}


@dataclass(frozen=True)
class SectionDef:
    key: str
    title: str
    agent: str


# Report sections in reading order. ``key`` is stable API surface.
SECTIONS: Tuple[SectionDef, ...] = (
    SectionDef("market_report", "Market & Technicals", "Market Analyst"),
    SectionDef("sentiment_report", "Sentiment", "Sentiment Analyst"),
    SectionDef("news_report", "News & Macro", "News Analyst"),
    SectionDef("fundamentals_report", "Fundamentals", "Fundamentals Analyst"),
    SectionDef("bull_case", "Bull Case", "Bull Researcher"),
    SectionDef("bear_case", "Bear Case", "Bear Researcher"),
    SectionDef("research_decision", "Research Manager Verdict", "Research Manager"),
    SectionDef("trader_plan", "Trader Plan", "Trader"),
    SectionDef("risk_aggressive", "Risk Desk: Aggressive", "Aggressive Analyst"),
    SectionDef("risk_conservative", "Risk Desk: Conservative", "Conservative Analyst"),
    SectionDef("risk_neutral", "Risk Desk: Neutral", "Neutral Analyst"),
    SectionDef("final_decision", "Portfolio Manager Decision", "Portfolio Manager"),
)
SECTION_BY_KEY: Dict[str, SectionDef] = {s.key: s for s in SECTIONS}

# --------------------------------------------------------------------------
# Statuses and events
# --------------------------------------------------------------------------

RUN_STATUSES = ("queued", "running", "completed", "failed", "cancelled")
TERMINAL_STATUSES = ("completed", "failed", "cancelled")
AGENT_STATUSES = ("pending", "in_progress", "completed")
RUN_SOURCES = ("manual", "schedule", "api", "batch", "demo")

EV_RUN_STATUS = "run.status"
EV_AGENT_STATUS = "agent.status"
EV_SECTION = "section"
EV_MESSAGE = "message"
EV_TOOL_CALL = "tool.call"
EV_STATS = "stats"
EV_DECISION = "decision"
EV_DONE = "done"
EVENT_TYPES = (
    EV_RUN_STATUS,
    EV_AGENT_STATUS,
    EV_SECTION,
    EV_MESSAGE,
    EV_TOOL_CALL,
    EV_STATS,
    EV_DECISION,
    EV_DONE,
)

MESSAGE_MAX_CHARS = 2000
TOOL_RESULT_MAX_CHARS = 600

# Research depth = debate rounds for both the bull/bear and the risk debate.
DEPTH_PRESETS: Dict[str, int] = {"quick": 1, "standard": 3, "deep": 5}
MIN_DEPTH, MAX_DEPTH = 1, 5

# Tickers carrying this suffix are fictional sample instruments used by demo
# mode. They never hit a market-data vendor or an LLM.
DEMO_TICKER_SUFFIX = ".DEMO"
DEMO_BENCHMARK = "MKT.DEMO"

# Optional market-data keys (name -> environment variable the engine reads).
# Stored and resolved exactly like provider keys; none is required.
DATA_KEY_ENV: Dict[str, str] = {
    "alpha_vantage": "ALPHA_VANTAGE_API_KEY",
    "fred": "FRED_API_KEY",
}

# Outcome measurement, shared by the engine's memory log and the scorecard.
# A call dated D is entered at the first close AFTER D (a run dated D may have
# read news published after D's close) and measured N trading days later,
# against the benchmark of the ticker's market.
HOLDING_PERIOD_DAYS = 5
SCORECARD_HORIZONS: Tuple[int, ...] = (1, 5, 20, 60)

# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------

_TICKER_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,19}$")
MIN_TRADE_DATE = date(2000, 1, 1)


class ValidationError(ValueError):
    """Raised for user-correctable input problems. ``field`` names the input."""

    def __init__(self, field_name: str, message: str):
        super().__init__(message)
        self.field = field_name
        self.message = message


def normalize_ticker(value: str) -> str:
    """Upper-case and validate a ticker, preserving exchange suffixes (``.TO``, ``.HK``)."""
    ticker = (value or "").strip().upper()
    if not _TICKER_RE.match(ticker):
        raise ValidationError(
            "ticker",
            "Enter a ticker symbol such as AAPL, 7203.T or CNC.TO "
            "(letters, digits, dot, dash; up to 20 characters).",
        )
    return ticker


def is_demo_ticker(ticker: str) -> bool:
    return ticker.upper().endswith(DEMO_TICKER_SUFFIX)


def validate_trade_date(value: Optional[str], today: Optional[date] = None) -> str:
    """Return an ISO date string. Defaults to today; rejects future dates."""
    today = today or utc_today()
    if value is None or str(value).strip() == "":
        return today.isoformat()
    try:
        parsed = date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError("trade_date", "Use the date format YYYY-MM-DD.") from None
    if parsed > today:
        raise ValidationError("trade_date", "The analysis date cannot be in the future.")
    if parsed < MIN_TRADE_DATE:
        raise ValidationError("trade_date", "The analysis date must be on or after 2000-01-01.")
    return parsed.isoformat()


def normalize_analysts(values: Optional[List[str]]) -> Tuple[str, ...]:
    """Return the selected analysts in canonical order; defaults to all four."""
    if not values:
        return ANALYSTS
    chosen = {str(v).strip().lower() for v in values}
    unknown = chosen - set(ANALYSTS)
    if unknown:
        raise ValidationError("analysts", f"Unknown analyst(s): {', '.join(sorted(unknown))}.")
    return tuple(a for a in ANALYSTS if a in chosen)


def normalize_depth(value: Any) -> int:
    """Accept a preset name (quick/standard/deep) or an integer 1-5."""
    if value is None or value == "":
        return DEPTH_PRESETS["quick"]
    if isinstance(value, str) and value.strip().lower() in DEPTH_PRESETS:
        return DEPTH_PRESETS[value.strip().lower()]
    try:
        depth = int(value)
    except (TypeError, ValueError):
        raise ValidationError("depth", "Depth must be quick, standard, deep or a number from 1 to 5.") from None
    if not MIN_DEPTH <= depth <= MAX_DEPTH:
        raise ValidationError("depth", "Depth must be between 1 and 5.")
    return depth


def normalize_rating(value: Optional[str]) -> Optional[str]:
    """Map free text such as ``'**Buy**'`` to a canonical rating, else ``None``."""
    if not value:
        return None
    word = re.sub(r"[^A-Za-z]", "", str(value)).upper()
    return word if word in RATINGS else None


# --------------------------------------------------------------------------
# Time and ids
# --------------------------------------------------------------------------


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_today() -> date:
    return utc_now().date()


def iso_now() -> str:
    """UTC timestamp, second precision, ``Z`` suffix. Used for every stored time."""
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id(prefix: str) -> str:
    """Opaque id such as ``run_3f9a1c2b7d4e``. Not sortable; sort by created_at."""
    return f"{prefix}_{secrets.token_hex(6)}"


# --------------------------------------------------------------------------
# Engine interface
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RunRequest:
    """Everything an engine needs to run one analysis."""

    ticker: str
    trade_date: str
    analysts: Tuple[str, ...] = ANALYSTS
    depth: int = 1
    provider: str = "openai"
    quick_model: str = ""
    deep_model: str = ""
    backend_url: Optional[str] = None
    output_language: str = "English"
    # Provider extras: openai_reasoning_effort, anthropic_effort,
    # google_thinking_level. Server extras: max_cost_usd (float budget cap).
    options: Dict[str, Any] = field(default_factory=dict)
    demo: bool = False

    def to_params(self) -> Dict[str, Any]:
        """JSON-safe dict stored in ``runs.params_json`` and returned by the API."""
        data = asdict(self)
        data["analysts"] = list(self.analysts)
        return data

    @classmethod
    def from_params(cls, params: Dict[str, Any]) -> "RunRequest":
        known = {k: params[k] for k in cls.__dataclass_fields__ if k in params}
        if "analysts" in known:
            known["analysts"] = tuple(known["analysts"])
        return cls(**known)


@dataclass
class RunResult:
    rating: Optional[str]
    sections: Dict[str, str]
    stats: Dict[str, Any]


@dataclass
class EngineContext:
    """Per-run environment the server hands to an engine.

    ``api_keys`` maps a key name to an already-resolved secret (stored key
    first, then the environment variable). Key names are the provider ids
    returned by ``counterthesis.engine.list_providers()`` (``openai``,
    ``anthropic``, ``google``, ...) plus the data-vendor names in
    :data:`DATA_KEY_ENV` (``alpha_vantage``, ``fred``). ``prices`` maps
    ``(provider, model)`` to ``(input_usd_per_mtok, output_usd_per_mtok)``
    after user overrides. ``data_dir`` is a writable directory the engine may
    use for caches, logs and its memory log. ``demo_speed`` scales the pauses
    of the demo replay (0 = no pauses). ``memory_enabled`` turns the engine's
    memory log on (past calls on the ticker and the lessons drawn from their
    graded outcomes are shown to the Portfolio Manager). ``sec_user_agent`` is
    the contact string sent to SEC EDGAR, when the user has set one.
    """

    data_dir: str
    api_keys: Dict[str, str] = field(default_factory=dict)
    data_vendors: Dict[str, str] = field(default_factory=dict)
    prices: Dict[Tuple[str, str], Tuple[float, float]] = field(default_factory=dict)
    demo_speed: float = 1.0
    memory_enabled: bool = True
    sec_user_agent: Optional[str] = None


Emitter = Callable[[str, Dict[str, Any]], None]
CancelCheck = Callable[[], bool]


class RunCancelled(Exception):
    """Raised by an engine when ``should_cancel()`` turned true."""


class EngineError(Exception):
    """A failure with a message that is safe and useful to show to the user.

    ``code`` is a stable machine-readable slug, for example ``missing_api_key``,
    ``provider_auth``, ``provider_rate_limit``, ``data_unavailable``,
    ``budget_exceeded`` or ``engine_failure``.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Engine(Protocol):
    name: str

    def run(self, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
        """Run to completion, emitting events. Raises RunCancelled or EngineError."""
        ...
