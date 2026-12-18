"""Built-in model prices and the pre-run cost estimate.

Prices
------
Every row of :data:`_PRICE_ROWS` was read from the provider's own pricing page
on the ``verified_on`` date; a model that could not be confirmed there has no
row, and a run on it reports an unknown cost until the user enters a price.
Conventions, chosen so an estimate errs on the high side:

* the standard (not batch, not priority) pay-as-you-go rate;
* base input price: cached-input discounts are ignored;
* the short-prompt tier where a provider charges more past a prompt length
  (OpenAI's long context, Gemini and xAI above 200k tokens): one model call
  of this pipeline stays far below those thresholds;
* DeepSeek's peak-hour rate (its off-peak rate is half);
* Ollama's listed models run on the user's own hardware and are free.

A row may carry ``effective_from`` when the provider has announced a dated
price change; :func:`builtin_prices` returns the row in force on the day.

Estimate
--------
:func:`estimate_run_cost` prefers the user's own recent runs with the same
models and depth. Without any, it prices the typical token usage below.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from counterthesis.contracts import ANALYSTS, RunRequest, is_demo_ticker, utc_today

Prices = Mapping[Tuple[str, str], Tuple[float, float]]

_VERIFIED_ON = "2026-12-18"
_OPENAI = "https://developers.openai.com/api/docs/pricing"
_ANTHROPIC = "https://platform.claude.com/docs/en/about-claude/pricing"
_GOOGLE = "https://aistudio.google.com/docs/pricing"
_XAI = "https://docs.grok.com/docs/models"
_DEEPSEEK = "https://api-docs.deepseek.com/quick_start/pricing"
_OLLAMA = "https://ollama.com/pricing"

# (provider, model, input USD per million tokens, output USD per million
# tokens, source page, first day the row applies or None)
_PRICE_ROWS: Tuple[Tuple[str, str, float, float, str, Optional[str]], ...] = (
    ("openai", "gpt-6-luna", 0.10, 0.50, _OPENAI, None),
    ("openai", "gpt-5.6-luna", 0.20, 1.20, _OPENAI, None),
    ("openai", "gpt-5.6-terra", 2.00, 12.00, _OPENAI, None),
    ("openai", "gpt-6-sol", 2.00, 10.00, _OPENAI, None),
    ("openai", "gpt-6-astra", 10.00, 50.00, _OPENAI, None),
    ("openai", "gpt-5.5", 5.00, 30.00, _OPENAI, None),
    ("anthropic", "claude-sonnet-5", 2.00, 10.00, _ANTHROPIC, None),
    ("anthropic", "claude-haiku-4-5", 1.00, 5.00, _ANTHROPIC, None),
    ("anthropic", "claude-opus-5-5", 4.00, 20.00, _ANTHROPIC, None),
    ("anthropic", "claude-fable-5-1", 10.00, 50.00, _ANTHROPIC, None),
    # Google lists both prices: an introductory one through 2026-12-31 and the
    # regular one from 2027-01-01.
    ("google", "gemini-3.8-flash", 0.75, 3.75, _GOOGLE, None),
    ("google", "gemini-3.8-flash", 1.50, 7.50, _GOOGLE, "2027-01-01"),
    ("google", "gemini-3.5-flash-lite", 0.30, 2.50, _GOOGLE, None),
    ("google", "gemini-3.1-flash-lite", 0.25, 1.50, _GOOGLE, None),
    ("google", "gemini-3.1-pro-preview", 2.00, 12.00, _GOOGLE, None),
    ("xai", "grok-4.6", 2.00, 6.00, _XAI, None),
    ("xai", "grok-4.5", 2.00, 6.00, _XAI, None),
    ("xai", "grok-4.3", 1.25, 2.50, _XAI, None),
    ("deepseek", "deepseek-flash", 0.30, 1.20, _DEEPSEEK, None),
    ("deepseek", "deepseek-v4-pro", 1.32, 3.96, _DEEPSEEK, None),
    ("ollama", "qwen3:latest", 0.0, 0.0, _OLLAMA, None),
    ("ollama", "gpt-oss:latest", 0.0, 0.0, _OLLAMA, None),
    ("ollama", "glm-4.7-flash:latest", 0.0, 0.0, _OLLAMA, None),
)


def builtin_prices(today: Optional[date] = None) -> List[Dict[str, Any]]:
    """The verified price of every model that has one, as of ``today`` (UTC by default)."""
    day = (today or utc_today()).isoformat()
    current: Dict[Tuple[str, str], Tuple[str, Dict[str, Any]]] = {}
    for provider, model, input_price, output_price, source, effective_from in _PRICE_ROWS:
        since = effective_from or ""
        if since > day:
            continue
        held = current.get((provider, model))
        if held is not None and held[0] > since:
            continue
        current[(provider, model)] = (since, {
            "provider": provider,
            "model": model,
            "input_per_mtok": input_price,
            "output_per_mtok": output_price,
            "source_url": source,
            "verified_on": _VERIFIED_ON,
        })
    return [row for _, row in current.values()]


# -- typical token usage ----------------------------------------------------
#
# Measured in tokens per run; a planning figure, not a promise. The four
# analysts, both researchers, the trader and the three risk analysts use the
# quick model; the Research Manager and the Portfolio Manager use the deep one.

# An analyst's own work: every model call of its tool loop, tool results
# included (input), and its tool requests plus the report (output).
ANALYST_TOKENS: Dict[str, Tuple[int, int]] = {
    "market": (25_000, 2_500),
    "social": (7_000, 1_200),
    "news": (20_000, 2_500),
    "fundamentals": (30_000, 2_500),
}
REPORT_TOKENS = 2_000        # a filed report, re-read by every later agent
PROMPT_TOKENS = 1_500        # instructions of one debate or decision call
TURN_TOKENS = 1_000          # one debate turn, written once and re-read after
RESEARCH_VERDICT_TOKENS = 1_200
TRADER_PLAN_TOKENS = 800
FINAL_DECISION_TOKENS = 1_500
INVESTMENT_TURNS_PER_ROUND = 2   # Bull, Bear
RISK_TURNS_PER_ROUND = 3         # Aggressive, Conservative, Neutral

# The band around the typical figure. Tool results, report length and the
# hidden reasoning of thinking models (billed as output) vary widely.
TYPICAL_LOW_FACTOR = 0.5
TYPICAL_HIGH_FACTOR = 2.5

HISTORY_RUNS = 12
BASIS_TYPICAL = "typical token usage"


def typical_tokens(analysts: Sequence[str], depth: int) -> Dict[str, Tuple[int, int]]:
    """Typical ``(input, output)`` tokens of a run per model tier (``quick``, ``deep``)."""
    chosen = [a for a in ANALYSTS if a in set(analysts)]
    rounds = max(1, int(depth))
    reports = REPORT_TOKENS * len(chosen)

    quick_in = sum(ANALYST_TOKENS[a][0] for a in chosen)
    quick_out = sum(ANALYST_TOKENS[a][1] for a in chosen)

    investment_turns = INVESTMENT_TURNS_PER_ROUND * rounds
    quick_in += _debate_input(investment_turns, PROMPT_TOKENS + reports)
    quick_out += investment_turns * TURN_TOKENS

    deep_in = PROMPT_TOKENS + reports + investment_turns * TURN_TOKENS
    deep_out = RESEARCH_VERDICT_TOKENS

    quick_in += PROMPT_TOKENS + reports + RESEARCH_VERDICT_TOKENS
    quick_out += TRADER_PLAN_TOKENS

    risk_turns = RISK_TURNS_PER_ROUND * rounds
    quick_in += _debate_input(risk_turns, PROMPT_TOKENS + reports + TRADER_PLAN_TOKENS)
    quick_out += risk_turns * TURN_TOKENS

    deep_in += (PROMPT_TOKENS + reports + RESEARCH_VERDICT_TOKENS + TRADER_PLAN_TOKENS
                + risk_turns * TURN_TOKENS)
    deep_out += FINAL_DECISION_TOKENS
    return {"quick": (quick_in, quick_out), "deep": (deep_in, deep_out)}


def _debate_input(turns: int, fixed: int) -> int:
    """Input tokens of a debate: each turn re-reads the fixed context and every earlier turn."""
    return sum(fixed + TURN_TOKENS * earlier for earlier in range(turns))


def _typical_cost(req: RunRequest, prices: Prices) -> Optional[float]:
    quick_price = prices.get((req.provider, req.quick_model))
    deep_price = prices.get((req.provider, req.deep_model))
    if quick_price is None or deep_price is None:
        return None
    usage = typical_tokens(req.analysts, req.depth)
    total = 0.0
    for tier, price in (("quick", quick_price), ("deep", deep_price)):
        tokens_in, tokens_out = usage[tier]
        total += (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000
    return total


def _money(value: float) -> float:
    return round(value, 2) if value >= 1 else round(value, 4)


def _weight(analysts: Sequence[str], depth: int) -> int:
    """Relative size of a run, used to compare runs with different analysts."""
    usage = typical_tokens(analysts, depth)
    return sum(tokens_in + 4 * tokens_out for tokens_in, tokens_out in usage.values())


def _history_costs(req: RunRequest, history: Sequence[Mapping[str, Any]]) -> List[float]:
    """Costs of the user's latest comparable runs, scaled to this run's analysts."""
    target = _weight(req.analysts, req.depth)
    costs: List[float] = []
    for run in history:
        if (
            run.get("provider") != req.provider
            or run.get("quick_model") != req.quick_model
            or run.get("deep_model") != req.deep_model
            or run.get("depth") != req.depth
        ):
            continue
        cost = run.get("est_cost_usd")
        analysts = [a for a in (run.get("analysts") or ()) if a in ANALYSTS]
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or cost <= 0 or not analysts:
            continue
        costs.append(float(cost) * target / _weight(analysts, req.depth))
        if len(costs) == HISTORY_RUNS:
            break
    return costs


def _history_margin(runs: int) -> float:
    """How far past the observed range the band reaches: wider with fewer runs."""
    if runs >= 5:
        return 0.15
    if runs >= 2:
        return 0.30
    return 0.50


def estimate_run_cost(
    req: RunRequest,
    prices: Prices,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """A rough cost band for ``req`` before it runs.

    ``prices`` maps ``(provider, model)`` to ``(input, output)`` USD per
    million tokens. ``history`` lists the user's finished runs, newest first.
    """
    if req.demo or is_demo_ticker(req.ticker):
        return {"est_cost_usd_low": 0.0, "est_cost_usd_high": 0.0, "basis": None, "priced": True}
    typical = _typical_cost(req, prices)
    if typical is None:
        return {"est_cost_usd_low": None, "est_cost_usd_high": None, "basis": None, "priced": False}

    costs = _history_costs(req, history or [])
    if costs:
        margin = _history_margin(len(costs))
        runs = "run" if len(costs) == 1 else f"{len(costs)} runs"
        return {
            "est_cost_usd_low": _money(min(costs) * (1 - margin)),
            "est_cost_usd_high": _money(max(costs) * (1 + margin)),
            "basis": f"your last {runs} with this model pair",
            "priced": True,
        }
    return {
        "est_cost_usd_low": _money(typical * TYPICAL_LOW_FACTOR),
        "est_cost_usd_high": _money(typical * TYPICAL_HIGH_FACTOR),
        "basis": BASIS_TYPICAL,
        "priced": True,
    }
