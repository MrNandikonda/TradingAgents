# Counterthesis HTTP API (v1)

Base path: `/api`. JSON in, JSON out (`Content-Type: application/json`).
All timestamps are UTC ISO-8601 with a `Z` suffix. Dates are `YYYY-MM-DD`.

## Conventions

**Errors** always use this envelope, with a matching HTTP status:

```json
{"error": {"code": "validation_error", "message": "Human readable.", "field": "ticker"}}
```

| Status | `code` | Meaning |
| --- | --- | --- |
| 400 | `validation_error` | Bad input; `field` names the offending input when known |
| 401 | `auth_required` | Not signed in / bad token |
| 402 | `pro_required` | Feature needs a Pro licence or trial; payload also has `feature` |
| 403 | `forbidden` | CSRF / origin / host check failed |
| 404 | `not_found` | Unknown id |
| 409 | `conflict` | e.g. cancelling a finished run |
| 429 | `rate_limited` | Too many attempts (login) or queue full |
| 500 | `internal_error` | Unexpected failure (details are logged, never returned) |

**Auth.** Three modes, reported by `GET /api/meta`:

1. *Open (loopback only).* No `CT_PASSWORD` set and the server is bound to
   `127.0.0.1`/`::1`. Every request is allowed, but the `Host` header must be a
   loopback name (DNS-rebinding protection).
2. *Password.* `CT_PASSWORD` set. `POST /api/auth/login` sets the `ct_session`
   cookie (HttpOnly, SameSite=Strict, signed, 14-day expiry).
3. *API token (Pro).* `Authorization: Bearer ct_<token>`. Works in either mode.

Cookie-authenticated requests that change state (`POST`, `PUT`, `PATCH`,
`DELETE`) must send `Content-Type: application/json` (or no body) and, when an
`Origin` header is present, it must match the request host. Token requests are
exempt from the origin check.

**Pro gating.** Endpoints marked *Pro* return `402 pro_required` unless
`meta.license.features[<feature>]` is true (active licence or trial).

## Meta and auth

### `GET /api/health`
`{"status": "ok", "version": "0.1.0"}`. Never requires auth.

### `GET /api/meta`
Never requires auth (but hides nothing sensitive). Response:

```json
{
  "brand": {"name": "Counterthesis", "tagline": "...", "version": "0.1.0"},
  "engine": {"name": "TradingAgents", "version": "0.7.1", "license": "Apache-2.0"},
  "auth": {"required": true, "authenticated": false},
  "disclaimer": "Research software, not investment advice. ...",
  "analysts": [{"id": "market", "agent": "Market Analyst", "section": "market_report"}],
  "teams": [{"name": "Analyst Team", "agents": ["Market Analyst", "..."]}],
  "sections": [{"key": "market_report", "title": "Market & Technicals", "agent": "Market Analyst"}],
  "ratings": ["BUY", "OVERWEIGHT", "HOLD", "UNDERWEIGHT", "SELL"],
  "depth_presets": {"quick": 1, "standard": 3, "deep": 5},
  "providers": [
    {"id": "openai", "label": "OpenAI", "key_env": "OPENAI_API_KEY",
     "key_configured": false, "key_source": null, "needs_key": true,
     "custom_models": false,
     "quick_models": [{"id": "<quick-model-id>", "label": "label"}],
     "deep_models":  [{"id": "<deep-model-id>", "label": "label"}]}
  ],
  "demo": {"available": true, "tickers": [{"ticker": "NWR.DEMO", "name": "Northwind Robotics (fictional)"}]},
  "license": {
    "tier": "trial",            // community | trial | pro | team
    "status": "trial",          // none | trial | active | expired | invalid
    "trial_days_left": 14,
    "holder": "",
    "expires_at": null,
    "features": {"watchlists": true, "schedules": true, "scorecard": true, "batch": true,
                 "export_html": true, "api_tokens": true, "webhooks": true}
  },
  "checkout": {"pro_url": null, "team_url": null, "pricing_url": "https://..."}
}
```

When `auth.required` is true and the caller is not authenticated, `providers`
key status and `license.holder` are omitted/blank.

### `POST /api/auth/login`
Body `{"password": "..."}`. `204` and a session cookie, or `401`. After 5
failures from one client within 5 minutes: `429`.

### `POST /api/auth/logout`
`204`, clears the cookie.

## Runs

A **run** is one analysis of one ticker for one date.

Run object (summary form, used in lists):

```json
{
  "id": "run_3f9a1c2b7d4e", "ticker": "NVDA", "trade_date": "2026-12-17",
  "status": "completed", "source": "manual", "is_demo": false, "backdated": false,
  "rating": "OVERWEIGHT", "error_code": null, "error": null,
  "params": {"analysts": ["market","social","news","fundamentals"], "depth": 1,
             "provider": "openai", "quick_model": "<quick-model-id>", "deep_model": "<deep-model-id>",
             "output_language": "English", "demo": false, "options": {}},
  "stats": {"llm_calls": 31, "tool_calls": 14, "tokens_in": 182340, "tokens_out": 21877,
            "est_cost_usd": 0.74, "elapsed_s": 312.4},
  "note": "", "pinned": false, "batch_id": null, "schedule_id": null,
  "created_at": "2026-12-18T05:01:10Z", "started_at": "...", "finished_at": "..."
}
```

Detail form adds:

```json
{
  "agents": [{"agent": "Market Analyst", "team": "Analyst Team", "status": "completed"}],
  "sections": [{"key": "market_report", "title": "Market & Technicals",
                "agent": "Market Analyst", "content": "## markdown...", "updated_at": "..."}],
  "last_seq": 148
}
```

`agents` lists only agents that take part in this run (unselected analysts are
absent), in pipeline order. `sections` lists only sections that have content.
The selected analysts work concurrently, so several agents can be
`in_progress` at once. `rating` is `null` while a run is unfinished and also
when the Portfolio Manager did not commit to one of the five ratings.

### `POST /api/runs`
Start an analysis. Body (all optional except `ticker`):

```json
{"ticker": "NVDA", "trade_date": "2026-12-17", "analysts": ["market","news"],
 "depth": "standard", "provider": "openai", "quick_model": "<quick-model-id>",
 "deep_model": "<deep-model-id>", "output_language": "English", "options": {}}
```

Missing fields fall back to saved defaults (`GET /api/settings`). A ticker
ending in `.DEMO` (or `"demo": true`) runs the bundled sample analysis: no API
key, no network, no cost. `201` with the run detail object. `400
validation_error` for bad input, including `missing_api_key` semantics
(`code: "missing_api_key"`, `field: "provider"`) when the chosen provider has
no key. `429 rate_limited` when more than 50 runs are already queued.
Crypto pairs (for example `BTC-USD`) are recognised automatically; the
Fundamentals Analyst does not apply to them and is dropped from the run.

### `GET /api/runs`
Query: `limit` (1-200, default 50), `offset`, `ticker`, `status`, `rating`,
`is_demo` (0/1), `q` (substring of ticker or note), `batch_id`.
Response `{"items": [run summary...], "total": 123}` ordered by `pinned DESC,
created_at DESC`.

### `GET /api/runs/{id}`
Run detail.

### `PATCH /api/runs/{id}`
Body `{"note": "...", "pinned": true}` (either). Returns the run detail.

### `POST /api/runs/{id}/cancel`
Requests cancellation. `202` with the run detail. The run reaches `cancelled`
when the current model call returns. `409` if already terminal.

### `DELETE /api/runs/{id}`
`204`. Deleting an active run cancels it first.

### `GET /api/runs/{id}/events` (Server-Sent Events)
Query `after=<seq>` (default 0) or header `Last-Event-ID`. Replays stored
events with `seq > after`, then streams live ones. Each event:

```
id: 17
event: section
data: {"seq":17,"ts":"2026-12-18T05:01:44Z","type":"section","data":{"key":"market_report","title":"Market & Technicals","agent":"Market Analyst","content":"..."}}
```

A comment line (`: keep-alive`) is sent every 15 seconds. The stream ends after
the `done` event. Event types and payloads are defined in
`counterthesis/contracts.py`.

### `GET /api/runs/{id}/export?format=md|json|html`
`md` and `json` are free. `html` (*Pro*, feature `export_html`) is a
self-contained, printable decision memo. Responds with
`Content-Disposition: attachment`.

### `POST /api/runs/estimate`
Body: same as `POST /api/runs`. Returns a rough pre-run cost estimate:
`{"est_cost_usd_low": 0.2, "est_cost_usd_high": 0.9, "basis": "your last 12 runs with this model pair" | "typical token usage" | null, "priced": true}`.
`priced` is false (and the numbers null) when no price is known for a model.

## Sample workspace

Sample data lets a new user explore every screen without an API key. It uses
fictional companies (tickers ending in `.DEMO`) and simulated prices, and every
sample run carries `is_demo: true`.

### `POST /api/demo/seed`
Idempotently inserts the bundled sample history (completed sample runs spread
over the last ~90 days). `200 {"seeded": 24, "total_demo_runs": 24}`.

### `DELETE /api/demo`
Removes every run with `is_demo: true` and the cached `.DEMO` prices.
`200 {"deleted": 24}`.

## Market data

### `GET /api/quotes/{ticker}?start=YYYY-MM-DD&end=YYYY-MM-DD`
Daily adjusted closes for charts: `{"ticker": "NVDA", "points": [{"date": "2026-12-17", "close": 181.2}], "source": "yfinance" | "demo"}`.
Defaults to the last 180 days. `404 not_found` when the vendor has no data.

## Settings

### `GET /api/settings`
```json
{
  "defaults": {"provider": "openai", "quick_model": "<quick-model-id>", "deep_model": "<deep-model-id>",
               "depth": 1, "analysts": ["market","social","news","fundamentals"],
               "output_language": "English", "backend_url": null, "options": {}},
  "budget": {"max_cost_per_run_usd": null},
  "runtime": {"max_concurrent_runs": 2, "memory_log": true, "sec_user_agent": null},
  "data_vendors": {"core_stock_apis": "yfinance", "technical_indicators": "yfinance",
                   "fundamental_data": "sec_edgar,yfinance", "news_data": "yfinance",
                   "macro_data": "fred", "prediction_markets": "polymarket"},
  "keys": [{"name": "openai", "env": "OPENAI_API_KEY", "configured": true,
            "source": "stored", "hint": "…a1B2"}],
  "prices": [{"provider": "openai", "model": "<deep-model-id>", "input_per_mtok": 0.0,
              "output_per_mtok": 0.0, "source": "builtin" | "custom"}]
}
```

### `PUT /api/settings`
Partial update of `defaults`, `budget`, `runtime`, `data_vendors`, `prices`
(custom entries). Returns the full settings object.

### `PUT /api/settings/keys/{name}`
Body `{"value": "sk-..."}`. Stores the key encrypted. `name` is a provider id
or a data-vendor key name (`alpha_vantage`, `fred`). The value is never
returned by any endpoint.

`runtime.memory_log` turns the engine's memory log on or off (past calls on
the ticker and the lessons from their graded outcomes are shown to the
Portfolio Manager). `runtime.sec_user_agent` is the contact string sent to SEC
EDGAR with filings requests ("Name name@example.com"); SEC asks automated
clients to identify themselves and it is sent nowhere else.

### `DELETE /api/settings/keys/{name}`
`204`. Removes a stored key (an environment variable, if any, still applies).

### `POST /api/settings/test-provider`
Body `{"provider": "openai", "model": "<quick-model-id>"}`. Makes one tiny model
call. `{"ok": true, "latency_ms": 640}` or `{"ok": false, "error": "..."}`.

## Licence

### `GET /api/license`
Same object as `meta.license`.

### `POST /api/license`
Body `{"key": "..."}`. Verifies and stores the key. Two kinds of key are
accepted: a signed offline key (`CT1.<payload>.<signature>`, verified locally
against the seller's public keys in `vendor.json`, no network) and a Gumroad
licence key (verified once against Gumroad's public licence endpoint, then
re-checked weekly with a 30-day grace period when the network is down).
Returns the licence object; `400 validation_error` (`field: "key"`) with a
clear reason when the key is not valid.

### `DELETE /api/license`
`204`. Removes the stored key from this install.

## Pro: track record (`scorecard`)

### `GET /api/scorecard`
Query: `horizon` (trading days, one of 1, 5, 20, 60; default 5), `benchmark`
(default `auto`), `include_backdated` (0/1, default 0), `include_demo` (0/1,
default 0 unless only demo runs exist), `ticker`.

```json
{
  "horizon": 5, "benchmark": "auto", "as_of": "2026-12-18",
  "summary": {"calls": 42, "scored": 31, "pending": 11,
              "hit_rate": 0.58, "hit_rate_ci95": [0.41, 0.74],
              "avg_return": 0.011, "avg_excess_return": 0.004,
              "directional_calls": 24, "small_sample": true},
  "by_rating": [{"rating": "BUY", "calls": 9, "scored": 7, "hit_rate": 0.57,
                 "avg_return": 0.021, "avg_excess_return": 0.009}],
  "calls": [{"run_id": "run_...", "ticker": "NVDA", "trade_date": "2026-12-01",
             "rating": "BUY", "backdated": false, "is_demo": false,
             "benchmark": "SPY",
             "entry_date": "2026-12-02", "entry_close": 170.1,
             "exit_date": "2026-12-09", "exit_close": 176.0,
             "return": 0.0347, "benchmark_return": 0.012, "excess_return": 0.0227,
             "outcome": "hit" | "miss" | "neutral" | "pending" | "no_data"}],
  "method": "Plain-language description of exactly how calls are scored."
}
```

Scoring rules (also returned in `method`). They follow the engine's own
settlement convention so the scorecard and the engine's memory log agree:

- Entry is the first close AFTER the trade date (a run dated D may have read
  news published after D's close). Exit is the close `horizon` trading
  sessions after the entry session. Today's still-trading session is never
  used. A call whose window has not fully traded is `pending`.
- The benchmark is valued at its last close on or before the entry and exit
  dates, so both returns span the same dates.
- `benchmark=auto` (the default) uses the benchmark of the ticker's market
  (`counterthesis.engine.benchmark_for(ticker)`: SPY for US tickers, the local
  index for suffixed tickers such as `.T` or `.L`, `MKT.DEMO` for sample
  tickers). Any other value is used for every call.
- BUY/OVERWEIGHT is a `hit` when the stock beat its benchmark over the window;
  SELL/UNDERWEIGHT is a `hit` when it lagged; HOLD is `neutral` and is left out
  of the hit rate; runs with no rating are left out entirely.
- `hit_rate_ci95` is a Wilson interval and `small_sample` is true below 30
  directional calls. Each call row carries the `benchmark` it was scored
  against.

## Pro: watchlists, schedules, batches

### `/api/watchlists`
`GET` list, `POST` create `{"name": "Core", "tickers": ["AAPL","MSFT"]}`,
`GET/PUT/DELETE /api/watchlists/{id}`. Up to 50 tickers per list.

### `/api/schedules`
`GET` list, `POST` create:

```json
{"watchlist_id": "wl_...", "name": "Pre-market", "enabled": true,
 "days": [0,1,2,3,4], "time_local": "08:30", "timezone": "America/New_York",
 "params": {"depth": 1, "analysts": ["market","news"]},
 "notify": {"webhook_ids": ["wh_..."]}}
```

`GET/PUT/DELETE /api/schedules/{id}`. `POST /api/schedules/{id}/run-now`
starts a batch immediately. Objects include `next_fire_at` and `last_fired_at`.

### `POST /api/batches`
Body `{"tickers": ["AAPL","MSFT"], "label": "Earnings week", ...run params}`.
Queues one run per ticker (max 50). `201 {"batch": {...}, "runs": [summary...]}`.

### `GET /api/batches`, `GET /api/batches/{id}`
Batch objects: `{"id", "source", "label", "status", "created_at",
"finished_at", "counts": {"total", "completed", "failed", "cancelled", "active"},
"ratings": {"BUY": 2, "HOLD": 1}}`; the detail form adds `runs`.

## Pro: API tokens and webhooks

### `/api/tokens`
`GET` list (never includes the secret), `POST {"name": "ci"}` returns
`{"token": "ct_...", ...}` once, `DELETE /api/tokens/{id}` revokes.

### `/api/webhooks`
`GET` list, `POST` create `{"name", "kind": "slack"|"discord"|"generic",
"url": "https://...", "events": ["run.completed","run.failed","batch.completed"],
"enabled": true}`, `PUT/DELETE /api/webhooks/{id}`,
`POST /api/webhooks/{id}/test` sends a sample payload and returns
`{"ok": true, "status": 200}`.

Webhook URLs must be `https://` (or `http://` to a loopback/private address
only when `CT_ALLOW_PRIVATE_WEBHOOKS=1`). The server refuses URLs that resolve
to loopback, link-local, private or metadata addresses by default.

Generic payload:

```json
{"event": "run.completed", "sent_at": "...", "run": {run summary},
 "summary": "NVDA 2026-12-17: OVERWEIGHT", "url": "https://<base>/#/runs/run_..."}
```

## Notices, acknowledgement and presentation rules

These rules apply to every layer (API, web client, exports, webhooks, the
commercial package). The texts live in `counterthesis/notices.py` and the
rating vocabulary in `counterthesis/contracts.py`; nothing may print its own
variant of them.

### Rating vocabulary
The engine's rating codes (`BUY`, `OVERWEIGHT`, `HOLD`, `UNDERWEIGHT`, `SELL`,
or `null`) are data and never change in any payload. How they are worded for
people is a display setting, `settings.display.rating_vocabulary`:

- `"verdict"` (default): which side of the debate prevailed. Short / long
  labels: Strong bull / Bull case prevails, Lean bull / Bull case leads,
  Even / Evenly balanced, Lean bear / Bear case leads, Strong bear / Bear case
  prevails, and No verdict for `null`. The scale is called "Debate verdict".
- `"analyst"`: the engine's own terms (Buy, Overweight, Hold, Underweight,
  Sell, No rating). The scale is called "Model rating".

Every payload that carries a `rating` also carries `rating_label` (short form
in the current vocabulary) so that clients, exports and webhooks agree. Use
`contracts.rating_label(code, vocabulary, form)`. No screen, export or
notification written by this product tells the reader to buy or sell: in the
default vocabulary the words Buy and Sell appear only in the memo text the
models wrote and in the explanation of the scale.

### `meta` additions
```json
{
  "notices": {"version": "2026-12-18", "footer": "<DISCLAIMER_FOOTER>",
              "disclaimer": "<DISCLAIMER_SHORT>",
              "not_affiliated": "<NOT_AFFILIATED>", "no_telemetry": "<NO_TELEMETRY>",
              "acknowledgement": {"required": true, "acknowledged_at": null,
                                  "points": ["...", "..."]}},
  "display": {"rating_vocabulary": "verdict", "scale_name": "Debate verdict",
              "rating_labels": {"BUY": {"short": "Strong bull", "long": "Bull case prevails"}, "...": {},
                                "none": {"short": "No verdict", "long": "No verdict: read the memo"}}},
  "symbols": {"blocked_suffixes": ["=F"]},
  "data_sources": [{"id": "yahoo", "name": "...", "used_for": "...", "when": "...",
                    "key": "...", "terms_note": "..."}]
}
```
The app's sticky footer shows `notices.footer` with a "Full disclaimer" link
that opens `notices.disclaimer`. `notices.acknowledgement.required` is true until this install has accepted the
current `notices.version`. `meta` stays public, but for an unauthenticated
caller of a password-protected install `acknowledged_at` is omitted.

### `POST /api/acknowledgement`
Body `{"version": "2026-12-18", "accepted": true}`. Records the time and the
version; `400 validation_error` if the version is not the current one or
`accepted` is not true. Returns `meta.notices.acknowledgement`.

Until it is recorded, `POST /api/runs`, `POST /api/batches`,
`POST /api/schedules` and `POST /api/schedules/{id}/run-now` answer
`409 acknowledgement_required` for anything that is not a sample (`.DEMO`)
ticker. Sample runs, the sample workspace, history, settings and licence
routes work without it. A schedule never fires on an install that has not
acknowledged.

### Symbols
A ticker whose normalised form ends with one of `vendor.json`
`symbols.blocked_suffixes` (default `["=F"]`, futures) is refused everywhere a
ticker is accepted: `400 validation_error`, field `ticker`, message "Futures
and other commodity-interest symbols are not supported." Watchlists and
batches report such tickers under `rejected` like any other invalid ticker.

### Defaults
The built-in default analysts are `["market", "news", "fundamentals"]`. The
sentiment analyst (`social`) reads public Reddit and StockTwits posts, so it is
opt-in per run or through the saved defaults, and the composer says so.

### AI-generated marker and disclaimer on output
- Run detail (`GET /api/runs/{id}`) and the JSON export carry
  `"ai": {"ai_generated": true, "generator": {...}, "models": [...], "generated_at": "..."}`
  (`notices.ai_marker`) and `"disclaimer": "<report disclaimer>"`
  (`notices.report_disclaimer`, filled with the run's finish time, its models
  and the names of the data sources its analysts used).
- The Markdown export starts with
  `<!-- ai-generated: true; generator: Counterthesis <version>; models: <...> -->`,
  states under the title that the memo was generated by AI, and ends with the
  report disclaimer.
- The HTML export (Pro) has `<meta name="ai-generated" content="true">` and
  `<meta name="generator" content="Counterthesis <version>">`, a visible "Generated
  by AI" line under the title and the report disclaimer at the end.
- Webhook payloads: the generic payload carries `"ai"` (the marker) and
  `"disclaimer"` (`DISCLAIMER_ONE_LINE`); Slack and Discord messages end with
  `DISCLAIMER_ONE_LINE` and say "AI-generated".
- `GET /api/scorecard` carries `"notice"` (`notices.hypothetical_notice`, filled
  with the number of scored calls and their first and last trade dates).

### Scorecard additions
```json
{
  "summary": {"hit_rate_withheld": false, "min_calls_for_rate": 10,
              "baseline": {"rate": 0.5, "verdict": "inside" | "above" | "below" | null}},
  "backdated": {"calls": 3, "scored": 3, "hit_rate": null, "note": "..."},
  "notice": "Hypothetical results. ..."
}
```
- Below `min_calls_for_rate` (10) directional scored calls, `hit_rate` and
  `hit_rate_ci95` are `null` and `hit_rate_withheld` is true: a rate over a
  handful of calls is noise and is not shown.
- `baseline.verdict` compares the Wilson interval with a coin flip (0.5):
  `inside` when the interval contains 0.5 (the record cannot be told apart
  from chance), `above` or `below` otherwise, `null` when the rate is withheld.
- Back-dated runs (analysis date well before the day the run was made) measure
  what the model already knew, not foresight. They are never part of `summary`
  or `by_rating`. With `include_backdated=1` they appear in `calls` (flagged)
  and are counted in the separate `backdated` object, whose `hit_rate` is
  always `null` and whose `note` says why.
- `GET /api/scorecard?format=csv` returns the `calls` rows as CSV (same query
  parameters, `Content-Disposition: attachment`), ending with comment lines
  that carry the method and the notice.

### Settings additions
`settings.display = {"rating_vocabulary": "verdict" | "analyst"}`, updatable
through `PUT /api/settings`.

### Run quality checks
A model can fail in ways that still produce a tidy memo: a small model may
repeat the previous speaker word for word instead of arguing its own side, or
write a report without looking anything up. The core checks every finished
run for the failures it can detect with certainty and says so.

- Run detail and the JSON export carry `"quality"`: a list, empty when nothing
  was found. The run summary (lists) carries `"quality_flags"`: its length.
  Sample (`.DEMO`) runs and unfinished runs always have an empty list.
- The checks are computed when the run is read, from its stored sections and
  counters, so they apply to runs made before a check existed. A check never
  changes a rating, never blocks anything and never calls a model.

```json
{"code": "duplicate_sections", "severity": "warning",
 "sections": ["bull_case", "bear_case"],
 "message": "The bull case and the bear case are word-for-word the same. ..."}
```

| `code` | Raised when | Message says |
| --- | --- | --- |
| `duplicate_sections` | two debate sections (`bull_case`/`bear_case`, or any two of the three `risk_*`) are identical or nearly identical after whitespace and case are normalised (similarity of 0.9 or more) | the two were the same; the model most likely repeated the previous speaker, which small models often do; treat the memo as unreliable and consider a stronger model |
| `no_data_lookups` | the run completed with at least one analyst and `stats.tool_calls` is 0 | the analysts' reports were written without fetching prices, news or filings, so figures in them may be invented |
| `no_verdict` | the run completed and `rating` is `null` | the decision did not end in one of the five ratings; the track record cannot score this run |
| `thin_section` | a filed section has fewer than 200 characters | which section, and that the model may have been cut off |

The run screen shows the list above the memo ("2 checks flagged this run"),
history rows show a small flag, the Markdown and HTML exports print the
messages under the title, and scorecard call rows carry `quality_flags` so a
flagged call can be told apart. Flagged calls are still scored: leaving them
out would flatter the record.
