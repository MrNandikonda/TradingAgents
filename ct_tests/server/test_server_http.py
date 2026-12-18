"""HTTP behaviour shared by every route: the error envelope, size limits, the browser app, headers, meta."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import BASE_URL, DEMO_TICKERS, PROVIDERS
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from counterthesis import BRAND_NAME, BRAND_TAGLINE, DISCLAIMER_SHORT, __version__
from counterthesis.api import create_app
from counterthesis.api.fallback import Fallback
from counterthesis.api.middleware import MAX_BODY_BYTES
from counterthesis.api.static import PLACEHOLDER_PAGE, WEB_DIR, WebApp
from counterthesis.app_context import load_vendor
from counterthesis.config import Config
from counterthesis.contracts import AGENTS, RATINGS, SECTIONS, EngineError
from counterthesis.security import SECURITY_HEADERS

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
JSON_HEADERS = {"Content-Type": "application/json"}


def _error(response: Any) -> dict[str, Any]:
    body = response.json()
    assert list(body) == ["error"], body
    return body["error"]


def _assert_secured(response: Any) -> None:
    for name, value in SECURITY_HEADERS:
        assert response.headers[name] == value, name


# -- the error envelope -------------------------------------------------------


@pytest.mark.parametrize("body", ['{"ticker": "NWR.DEMO"', "{ticker: NWR.DEMO}", "not json at all", '{"a": 1}{"b": 2}', "\xff"])
def test_malformed_json_gets_the_envelope(client: TestClient, body: str) -> None:
    response = client.post("/api/runs", content=body.encode("latin-1"), headers=JSON_HEADERS)
    assert response.status_code == 400
    assert _error(response) == {"code": "validation_error", "message": "The request body is not valid JSON."}
    assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize("body", ["[1, 2, 3]", '"NWR.DEMO"', "42", "null", "true", ""])
def test_a_body_that_is_not_a_json_object_gets_the_envelope(client: TestClient, body: str) -> None:
    for method, path in (("POST", "/api/runs"), ("PUT", "/api/settings"), ("POST", "/api/license")):
        response = client.request(method, path, content=body, headers=JSON_HEADERS)
        assert response.status_code == 400, (path, response.text)
        error = _error(response)
        assert error["code"] == "validation_error" and "JSON object" in error["message"]
        assert "field" not in error


def test_validation_messages_do_not_echo_what_was_sent(client: TestClient) -> None:
    response = client.post("/api/runs", content='["sk-secret-looking-value-123456"]', headers=JSON_HEADERS)
    assert response.status_code == 400 and "sk-secret" not in response.text
    listing = client.get("/api/runs", params={"limit": "sk-secret-looking-value-123456"})
    assert listing.status_code == 400 and "sk-secret" not in listing.text


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/nothing-here"), ("POST", "/api/nothing-here"), ("DELETE", "/api/runs"), ("GET", "/api"),
     ("GET", "/api/"), ("GET", "/api/runs/run_1/sections/extra"), ("PUT", "/api/v2/runs"), ("GET", "/api/docs"),
     ("GET", "/api/openapi.json")],
)
def test_unknown_api_routes_get_the_envelope(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path)
    if (method, path) == ("DELETE", "/api/runs"):
        assert response.status_code == 405
        return
    assert response.status_code == 404
    assert _error(response) == {"code": "not_found", "message": "There is nothing at this address."}
    assert response.headers["cache-control"] == "no-store"


def test_interactive_api_docs_are_not_served(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        response = client.get(path)
        assert "swagger" not in response.text.lower() and "openapi" not in response.text.lower()


@pytest.mark.parametrize(
    ("method", "path", "allow"),
    [("DELETE", "/api/health", "GET"), ("GET", "/api/auth/login", "POST"), ("PUT", "/api/runs", "GET, POST"),
     ("POST", "/api/settings", "GET, PUT"), ("GET", "/api/demo/seed", "POST"), ("PATCH", "/api/license", "DELETE, GET, POST")],
)
def test_a_wrong_method_is_405_with_allow(client: TestClient, method: str, path: str, allow: str) -> None:
    response = client.request(method, path)
    assert response.status_code == 405
    assert sorted(response.headers["allow"].split(", ")) == sorted(allow.split(", "))
    assert _error(response) == {
        "code": "method_not_allowed", "message": f"This address does not accept {method} requests.",
    }


def test_query_parameters_are_validated_with_their_name(client: TestClient) -> None:
    for query, field in (({"limit": "ten"}, "limit"), ({"offset": "1.5"}, "offset"), ({"is_demo": "maybe"}, "is_demo")):
        response = client.get("/api/runs", params=query)
        assert response.status_code == 400
        error = _error(response)
        assert (error["code"], error["field"]) == ("validation_error", field)
        assert error["message"].startswith(f"{field} should be ")


@pytest.fixture
def faulty(app: FastAPI, client: TestClient) -> TestClient:
    """The app with a few routes that fail in the ways a route can fail."""

    @app.get("/api/test/gone")
    def gone() -> None:
        raise HTTPException(status_code=410, detail="This export link has expired.")

    @app.get("/api/test/conflict")
    def conflict() -> None:
        raise HTTPException(status_code=409)

    @app.get("/api/test/teapot")
    def teapot() -> None:
        raise HTTPException(status_code=418, headers={"X-Kettle": "on"})

    @app.get("/api/test/down")
    def down() -> None:
        raise HTTPException(status_code=503, detail="postgres://admin:hunter2@db.internal is unreachable")

    @app.get("/api/test/crash")
    def crash() -> None:
        raise RuntimeError("secret detail: hunter2")

    @app.get("/api/test/engine/{code}")
    def engine(code: str) -> None:
        raise EngineError(code, "OpenAI rejected the API key. Check it in Settings.")

    return client


def test_http_exceptions_become_the_envelope(faulty: TestClient) -> None:
    gone = faulty.get("/api/test/gone")
    assert gone.status_code == 410
    assert _error(gone) == {"code": "gone", "message": "This export link has expired."}
    conflict = faulty.get("/api/test/conflict")
    assert conflict.status_code == 409 and _error(conflict)["code"] == "conflict"
    assert _error(conflict)["message"] == "That is no longer possible because the state has changed."
    teapot = faulty.get("/api/test/teapot")
    assert teapot.status_code == 418 and teapot.headers["x-kettle"] == "on"
    assert _error(teapot)["code"] == "i'm_a_teapot"


def test_server_side_failures_never_leak_details(faulty: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    generic = {"code": "internal_error", "message": "The server hit an unexpected problem. The details are in its log."}
    down = faulty.get("/api/test/down")
    assert down.status_code == 503 and _error(down) == generic
    with caplog.at_level(logging.ERROR, logger="counterthesis.api.middleware"):
        crash = faulty.get("/api/test/crash")
    assert crash.status_code == 500 and _error(crash) == generic
    assert "hunter2" not in crash.text + down.text
    _assert_secured(crash)
    assert crash.headers["cache-control"] == "no-store"
    records = [record for record in caplog.records if record.name == "counterthesis.api.middleware"]
    assert len(records) == 1 and records[0].getMessage() == "Unhandled error while answering GET /api/test/crash"
    assert "RuntimeError: secret detail: hunter2" in caplog.text
    # The server keeps answering afterwards.
    assert faulty.get("/api/health").status_code == 200


def test_engine_errors_in_a_request_keep_their_code(faulty: TestClient) -> None:
    rejected = faulty.get("/api/test/engine/provider_auth")
    assert rejected.status_code == 400
    assert _error(rejected) == {"code": "provider_auth", "message": "OpenAI rejected the API key. Check it in Settings."}
    assert faulty.get("/api/test/engine/engine_failure").status_code == 500


def test_a_failure_inside_the_security_layer_is_a_500(app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(headers: Any) -> Any:
        raise RuntimeError("session store unreadable")

    monkeypatch.setattr(app.state.authenticator, "identify", broken)
    response = client.get("/api/health")
    assert response.status_code == 500 and _error(response)["code"] == "internal_error"
    _assert_secured(response)


# -- request size -------------------------------------------------------------


def test_a_body_at_the_limit_is_accepted_and_one_byte_more_is_not(client: TestClient) -> None:
    frame = '{"ticker": "NWR.DEMO", "ignored": ""}'
    at_limit = frame.replace('""', '"' + "x" * (MAX_BODY_BYTES - len(frame)) + '"')
    assert len(at_limit) == MAX_BODY_BYTES == 1024 * 1024
    assert client.post("/api/runs", content=at_limit, headers=JSON_HEADERS).status_code == 201
    too_big = client.post("/api/runs", content=at_limit.replace("x", "xx", 1), headers=JSON_HEADERS)
    assert too_big.status_code == 413
    assert _error(too_big) == {"code": "payload_too_large", "message": "The request is too large. The limit is 1 MB."}
    assert client.get("/api/runs").json()["total"] == 1


def test_a_streamed_body_is_cut_off_at_the_limit(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"ticker": "NWR.DEMO", "ignored": "'
        for _ in range(40):
            yield b"x" * 32 * 1024
        yield b'"}'

    response = client.post("/api/runs", content=chunks(), headers=JSON_HEADERS)
    assert "content-length" not in response.request.headers
    assert response.status_code == 413
    assert _error(response) == {"code": "payload_too_large", "message": "The request is too large. The limit is 1 MB."}
    assert client.get("/api/runs").json()["total"] == 0


def test_a_content_length_that_is_not_a_number_is_rejected(client: TestClient) -> None:
    response = client.post("/api/runs", content=b"{}", headers={**JSON_HEADERS, "Content-Length": "lots"})
    assert response.status_code == 400 and _error(response)["code"] == "validation_error"


# -- the browser app ----------------------------------------------------------


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    root = tmp_path / "web"
    (root / "js").mkdir(parents=True)
    (root / "css").mkdir()
    (root / "fonts").mkdir()
    (root / "demo-data").mkdir()
    (root / "index.html").write_text("<!doctype html><title>App shell</title>", encoding="utf-8")
    (root / "js" / "main.js").write_text("export const ready = true;\n", encoding="utf-8")
    (root / "js" / "worker.mjs").write_text("export {};\n", encoding="utf-8")
    (root / "css" / "app.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (root / "fonts" / "plex.woff2").write_bytes(b"wOF2 not really a font")
    (root / "fonts" / "plex.ttf").write_bytes(b"\x00\x01\x00\x00 not really a font")
    (root / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    (root / "demo-data" / "meta.json").write_text('{"ok": true}', encoding="utf-8")
    (root / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the web directory", encoding="utf-8")
    return root


@pytest.fixture
def site(app: FastAPI, client: TestClient, web_dir: Path) -> TestClient:
    app.router.default = Fallback(app.state.ctx, WebApp(web_dir))
    return client


@pytest.mark.parametrize(
    ("path", "media_type", "cache"),
    [
        ("/", "text/html; charset=utf-8", "no-cache"),
        ("/index.html", "text/html; charset=utf-8", "no-cache"),
        ("/js/main.js", "text/javascript; charset=utf-8", "no-cache"),
        ("/js/worker.mjs", "text/javascript; charset=utf-8", "no-cache"),
        ("/css/app.css", "text/css; charset=utf-8", "no-cache"),
        ("/logo.svg", "image/svg+xml", "no-cache"),
        ("/demo-data/meta.json", "application/json", "no-cache"),
        ("/robots.txt", "text/plain; charset=utf-8", "no-cache"),
        ("/fonts/plex.woff2", "font/woff2", "public, max-age=31536000, immutable"),
        ("/fonts/plex.ttf", "font/ttf", "public, max-age=31536000, immutable"),
    ],
)
def test_files_are_served_with_a_type_and_a_caching_policy(site: TestClient, path: str, media_type: str, cache: str) -> None:
    response = site.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    assert response.headers["cache-control"] == cache
    _assert_secured(response)


@pytest.mark.parametrize("path", ["/history", "/runs/run_3f9a1c2b7d4e", "/settings/", "/a/b/c/d", "/apiary", "/api-docs"])
def test_paths_that_are_not_files_get_the_app_shell(site: TestClient, path: str) -> None:
    response = site.get(path)
    assert response.status_code == 200 and response.text == "<!doctype html><title>App shell</title>"
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/js/missing.js", "/favicon.ico", "/css/old.css", "/fonts/gone.woff2", "/.env"])
def test_a_missing_file_is_a_404_not_the_app_shell(site: TestClient, path: str) -> None:
    response = site.get(path)
    assert response.status_code == 404
    assert _error(response) == {"code": "not_found", "message": "There is nothing at this address."}
    _assert_secured(response)


def test_the_api_never_falls_through_to_the_app_shell(site: TestClient) -> None:
    for path in ("/api/unknown", "/api", "/api/index.html", "/api/js/main.js"):
        response = site.get(path)
        assert response.status_code == 404 and _error(response)["code"] == "not_found"
    assert site.get("/api/health").json()["status"] == "ok"


def _raw_get(app: FastAPI, path: str) -> tuple[int, bytes]:
    """GET exactly this path, as a server hands it over: no client tidies the URL first."""
    sent: list[dict[str, Any]] = []
    waiting = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive() -> dict[str, Any]:
        if waiting:
            return waiting.pop()
        await asyncio.Event().wait()  # the client stays connected and sends nothing more
        raise AssertionError("unreachable")

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
        "path": path, "raw_path": path.encode("utf-8"), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"localhost")], "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8000),
    }
    asyncio.run(app(scope, receive, send))
    return sent[0]["status"], b"".join(message.get("body", b"") for message in sent[1:])


@pytest.mark.parametrize(
    "path",
    ["/../secret.txt", "/js/../../secret.txt", "/./../secret.txt", "/js/../../../../../../../../etc/passwd",
     "/..\\secret.txt", "/js/..\\..\\secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/\x00/../secret.txt",
     "/" + "a" * 5000 + ".txt"],
)
def test_files_outside_the_web_directory_are_never_served(app: FastAPI, site: TestClient, path: str) -> None:
    status, body = _raw_get(app, path)
    assert status == 404, path
    assert b"outside the web directory" not in body and b"root:" not in body
    assert json.loads(body)["error"]["code"] == "not_found"


def test_paths_are_resolved_inside_the_web_directory(app: FastAPI, site: TestClient, web_dir: Path) -> None:
    assert _raw_get(app, "/js/main.js") == (200, b"export const ready = true;\n")
    assert _raw_get(app, "/js/../css/app.css") == (200, b"body { margin: 0; }\n")
    assert _raw_get(app, "//robots.txt")[0] == 200
    # A name that only exists outside the directory is not found, however it is spelled.
    assert _raw_get(app, "//secret.txt")[0] == 404
    try:
        (web_dir / "link.txt").symlink_to(web_dir.parent / "secret.txt")
    except OSError:
        pytest.skip("this platform does not allow creating symbolic links")
    status, body = _raw_get(app, "/link.txt")
    assert status == 404 and b"outside the web directory" not in body


def test_hidden_files_are_never_served(app: FastAPI, site: TestClient, web_dir: Path) -> None:
    (web_dir / ".env").write_text("CT_PASSWORD=hunter2", encoding="utf-8")
    (web_dir / ".git").mkdir()
    (web_dir / ".git" / "config").write_text("[remote]", encoding="utf-8")
    for path in ("/.env", "/.git/config", "/.git", "/js/.hidden", "/.well-known/anything"):
        response = site.get(path)
        assert response.status_code == 404 and "hunter2" not in response.text, path


def test_the_app_shell_only_answers_reads(site: TestClient) -> None:
    head = site.head("/")
    assert head.status_code == 200 and head.content == b"" and head.headers["cache-control"] == "no-cache"
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        response = site.request(method, "/")
        assert response.status_code == 405 and response.headers["allow"] == "GET, HEAD"
        assert _error(response)["code"] == "method_not_allowed"


def test_an_unchanged_file_is_answered_with_304(site: TestClient) -> None:
    first = site.get("/js/main.js")
    again = site.get("/js/main.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["cache-control"] == "no-cache"
    _assert_secured(again)


def test_without_the_browser_app_a_plain_page_explains(app: FastAPI, client: TestClient, tmp_path: Path) -> None:
    for directory in (tmp_path / "empty", tmp_path / "does-not-exist"):
        if directory.name == "empty":
            directory.mkdir()
        app.router.default = Fallback(app.state.ctx, WebApp(directory))
        for path in ("/", "/history"):
            response = client.get(path)
            assert response.status_code == 200 and response.text == PLACEHOLDER_PAGE
            assert response.headers["content-type"] == "text/html; charset=utf-8"
            assert response.headers["cache-control"] == "no-cache"
        assert client.get("/js/main.js").status_code == 404
        assert client.get("/api/health").status_code == 200
    assert BRAND_NAME in PLACEHOLDER_PAGE and DISCLAIMER_SHORT in PLACEHOLDER_PAGE
    # The page must render under the Content-Security-Policy: nothing inline.
    assert "<script" not in PLACEHOLDER_PAGE and "<style" not in PLACEHOLDER_PAGE and "style=" not in PLACEHOLDER_PAGE


def test_the_shipped_app_directory_is_inside_the_package(client: TestClient) -> None:
    import counterthesis

    assert Path(counterthesis.__file__).resolve().parent / "web" == WEB_DIR
    response = client.get("/")
    assert response.status_code == 200 and response.headers["content-type"] == "text/html; charset=utf-8"


# -- headers ------------------------------------------------------------------


def test_the_security_headers_are_what_the_app_needs() -> None:
    assert dict(SECURITY_HEADERS) == {
        "Content-Security-Policy": CONTENT_SECURITY_POLICY,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }


def test_every_kind_of_response_carries_the_security_headers(
    site: TestClient, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    run_id = site.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_for_run(site, run_id)
    responses = {
        "json": site.get("/api/health"),
        "created": site.post("/api/runs", json={"ticker": "NWR.DEMO"}),
        "no content": site.delete("/api/settings/keys/openai"),
        "event stream": site.get(f"/api/runs/{run_id}/events"),
        "download": site.get(f"/api/runs/{run_id}/export"),
        "validation error": site.post("/api/runs", json={}),
        "not found": site.get("/api/runs/run_missing"),
        "payment required": site.get(f"/api/runs/{run_id}/export", params={"format": "html"}),
        "wrong method": site.put("/api/health"),
        "refused host": site.get("/api/health", headers={"Host": "evil.example"}),
        "page": site.get("/"),
        "asset": site.get("/js/main.js"),
        "font": site.get("/fonts/plex.woff2"),
    }
    assert [r.status_code for r in responses.values()] == [200, 201, 204, 200, 200, 400, 404, 402, 405, 403, 200, 200, 200]
    for kind, response in responses.items():
        for name, value in SECURITY_HEADERS:
            assert response.headers.get_list(name) == [value], (kind, name)
        expected_cache = {"page": "no-cache", "asset": "no-cache", "font": "public, max-age=31536000, immutable"}
        assert response.headers.get_list("cache-control") == [expected_cache.get(kind, "no-store")], kind


# -- health and meta ----------------------------------------------------------


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200 and response.json() == {"status": "ok", "version": __version__}


def test_meta_describes_the_product_and_this_install(client: TestClient) -> None:
    client.put("/api/settings/keys/openai", json={"value": "sk-test-0123456789abcdef"})
    response = client.get("/api/meta")
    assert response.status_code == 200
    meta = response.json()
    assert list(meta) == [
        "brand", "engine", "auth", "disclaimer", "analysts", "teams", "sections", "ratings", "depth_presets",
        "providers", "demo", "license", "checkout", "notices", "display", "symbols", "data_sources",
    ]
    assert meta["brand"] == {"name": BRAND_NAME, "tagline": BRAND_TAGLINE, "version": __version__}
    assert meta["engine"] == {"name": "TradingAgents", "version": "0.7.1", "license": "Apache-2.0"}
    assert meta["auth"] == {"required": False, "authenticated": True}
    assert meta["disclaimer"] == DISCLAIMER_SHORT
    assert meta["analysts"] == [
        {"id": "market", "agent": "Market Analyst", "section": "market_report"},
        {"id": "social", "agent": "Sentiment Analyst", "section": "sentiment_report"},
        {"id": "news", "agent": "News Analyst", "section": "news_report"},
        {"id": "fundamentals", "agent": "Fundamentals Analyst", "section": "fundamentals_report"},
    ]
    assert [team["name"] for team in meta["teams"]] == [
        "Analyst Team", "Research Team", "Trading Team", "Risk Management", "Portfolio Management",
    ]
    assert [agent for team in meta["teams"] for agent in team["agents"]] == list(AGENTS)
    assert meta["sections"] == [{"key": s.key, "title": s.title, "agent": s.agent} for s in SECTIONS]
    assert meta["ratings"] == list(RATINGS) == ["BUY", "OVERWEIGHT", "HOLD", "UNDERWEIGHT", "SELL"]
    assert meta["depth_presets"] == {"quick": 1, "standard": 3, "deep": 5}
    assert meta["demo"] == {"available": True, "tickers": DEMO_TICKERS}
    assert meta["checkout"] == {"pro_url": None, "team_url": None, "pricing_url": None, "support_url": None}
    assert meta["license"]["tier"] == "community"

    assert [provider["id"] for provider in meta["providers"]] == ["openai", "anthropic", "ollama", "azure"]
    openai, anthropic, ollama, _ = meta["providers"]
    assert openai == {**PROVIDERS[0], "key_configured": True, "key_source": "stored"}
    assert (anthropic["key_configured"], anthropic["key_source"]) == (False, None)
    assert (ollama["key_env"], ollama["needs_key"], ollama["key_configured"], ollama["key_source"]) == (None, False, False, None)
    assert "sk-test" not in response.text


def test_meta_for_a_visitor_who_has_not_signed_in(make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-key-000000009999")
    with TestClient(make_app(password="correct horse battery"), base_url=BASE_URL) as client:
        meta = client.get("/api/meta").json()
        assert meta["auth"] == {"required": True, "authenticated": False}
        assert meta["providers"] == PROVIDERS
        assert all("key_configured" not in provider and "key_source" not in provider for provider in meta["providers"])
        assert meta["license"]["holder"] == ""
        assert client.post("/api/auth/login", json={"password": "correct horse battery"}).status_code == 204
        signed_in = client.get("/api/meta").json()
        assert signed_in["auth"] == {"required": True, "authenticated": True}
        assert (signed_in["providers"][0]["key_configured"], signed_in["providers"][0]["key_source"]) == (True, "env")


def test_seller_links_come_from_the_environment_or_vendor_json(make_app: Callable[..., FastAPI], data_dir: Path) -> None:
    app = make_app(
        pricing_url="https://counterthesis.example/pricing", checkout_pro_url="https://store.example/buy/pro",
        checkout_team_url="javascript:alert(1)", support_url="mailto:help@example.com",
    )
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/meta").json()["checkout"] == {
            "pro_url": "https://store.example/buy/pro", "team_url": None,
            "pricing_url": "https://counterthesis.example/pricing", "support_url": None,
        }
    vendor = load_vendor(Config(data_dir=data_dir))
    assert "_comment" not in vendor and vendor["license"]["trial_days"] == 14
    assert vendor["checkout"] == {"pro_url": None, "team_url": None}


def test_the_app_opens_even_when_the_engine_cannot_be_loaded(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("counterthesis.engine_port.ENGINE_MODULE", "counterthesis.ct_engine_that_is_not_there")
    with (
        caplog.at_level(logging.ERROR, logger="counterthesis.engine_port"),
        TestClient(create_app(Config(data_dir=data_dir)), base_url=BASE_URL) as client,
    ):
        assert client.get("/api/health").status_code == 200
        meta = client.get("/api/meta").json()
        assert meta["engine"] == {"name": "TradingAgents", "version": None, "license": "Apache-2.0"}
        assert meta["providers"] == [] and meta["demo"] == {"available": False, "tickers": []}
        assert client.get("/").status_code == 200
        settings = client.get("/api/settings")
        failed = client.post("/api/runs", json={"ticker": "NWR.DEMO"})
        for response in (settings, failed):
            assert response.status_code == 500
            assert _error(response) == {
                "code": "internal_error",
                "message": "The analysis engine could not be loaded. "
                           "Run 'python -m counterthesis doctor' on the server for details.",
            }
        assert client.get("/api/runs").json() == {"items": [], "total": 0}
    failures = [record for record in caplog.records if record.getMessage() == "The analysis engine failed to import"]
    assert len(failures) == 1, "a broken engine is reported once, not on every request"


def test_json_responses_are_utf8(client: TestClient, wait_for_run: Callable[..., dict[str, Any]]) -> None:
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO", "output_language": "日本語"}).json()["id"]
    wait_for_run(client, run_id)
    client.patch(f"/api/runs/{run_id}", json={"note": "Überprüfen: 利益 ≥ 20 %"})
    response = client.get(f"/api/runs/{run_id}")
    assert json.loads(response.content.decode("utf-8"))["note"] == "Überprüfen: 利益 ≥ 20 %"
    assert response.json()["params"]["output_language"] == "日本語"
