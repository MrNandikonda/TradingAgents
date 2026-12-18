"""The three ways in: open on loopback, password with a session cookie, API token."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from counterthesis.security import SESSION_COOKIE, SESSION_TTL_SECONDS

PASSWORD = "correct horse battery staple"
REMOTE = ("203.0.113.9", 50000)
FORBIDDEN = "forbidden"
AUTH_REQUIRED = "auth_required"


def _error(response: Any) -> dict[str, Any]:
    body = response.json()
    assert set(body) == {"error"}, body
    return body["error"]


@pytest.fixture
def password_app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app(password=PASSWORD)


@pytest.fixture
def anonymous(password_app: FastAPI):
    with TestClient(password_app, base_url="http://localhost") as test_client:
        yield test_client


@pytest.fixture
def signed_in(anonymous: TestClient) -> TestClient:
    assert anonymous.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204
    return anonymous


# -- open mode ----------------------------------------------------------------


def test_open_mode_needs_no_sign_in(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert meta["auth"] == {"required": False, "authenticated": True}
    assert client.get("/api/settings").status_code == 200
    assert client.get("/api/runs").status_code == 200


def test_open_mode_login_is_a_no_op(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={"password": "anything"})
    assert response.status_code == 204
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000"])
def test_open_mode_accepts_loopback_host_names(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("path", ["/api/health", "/api/runs", "/", "/tokens.css"])
def test_open_mode_refuses_other_host_names(client: TestClient, path: str) -> None:
    response = client.get(path, headers={"host": "attacker.example"})
    assert response.status_code == 403
    error = _error(response)
    assert error["code"] == FORBIDDEN
    assert "attacker.example" in error["message"] and "CT_ALLOWED_HOSTS" in error["message"]


def test_open_mode_refuses_an_ip_literal_that_is_not_loopback(client: TestClient) -> None:
    assert client.get("/api/health", headers={"host": "192.168.1.20:8000"}).status_code == 403


def test_allowed_hosts_and_the_base_url_host_are_accepted(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(allowed_hosts=("research.lan",), base_url="https://counterthesis.example.com")
    with TestClient(app, base_url="http://localhost") as test_client:
        assert test_client.get("/api/health", headers={"host": "research.lan:8000"}).status_code == 200
        assert test_client.get("/api/health", headers={"host": "counterthesis.example.com"}).status_code == 200
        assert test_client.get("/api/health", headers={"host": "other.lan"}).status_code == 403


def test_open_loopback_server_refuses_remote_clients(app: FastAPI) -> None:
    with TestClient(app, base_url="http://localhost", client=REMOTE) as remote:
        response = remote.get("/api/health")
        assert response.status_code == 403
        assert "CT_PASSWORD" in _error(response)["message"]
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as local:
        assert local.get("/api/health").status_code == 200


def test_server_opened_without_sign_in_answers_remote_clients_by_ip(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(host="0.0.0.0", allow_no_auth=True)
    with TestClient(app, base_url="http://192.168.1.20:8000", client=REMOTE) as remote:
        assert remote.get("/api/meta").json()["auth"] == {"required": False, "authenticated": True}
        assert remote.get("/api/health", headers={"host": "localhost:8000"}).status_code == 200
        # A DNS name could be an attacker's, rebound to this address.
        assert remote.get("/api/health", headers={"host": "rebind.attacker.example"}).status_code == 403


# -- cross-site requests ------------------------------------------------------


def test_state_changing_requests_from_another_origin_are_refused(client: TestClient) -> None:
    response = client.post("/api/demo/seed", headers={"origin": "https://attacker.example"})
    assert response.status_code == 403
    assert _error(response)["code"] == FORBIDDEN
    assert client.get("/api/runs").json()["total"] == 0


def test_same_origin_requests_pass(client: TestClient) -> None:
    assert client.post("/api/demo/seed", headers={"origin": "http://localhost"}).status_code == 200
    assert client.delete("/api/demo", headers={"origin": "http://localhost", "sec-fetch-site": "same-origin"}).status_code == 200


def test_origin_must_match_the_port_too(client: TestClient) -> None:
    assert client.post("/api/demo/seed", headers={"origin": "http://localhost:3000"}).status_code == 403


def test_browser_marked_cross_site_requests_are_refused(client: TestClient) -> None:
    assert client.post("/api/demo/seed", headers={"sec-fetch-site": "cross-site"}).status_code == 403


def test_a_body_that_is_not_json_is_refused_before_it_is_read(client: TestClient) -> None:
    for content_type in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        response = client.post("/api/runs", content=b'{"ticker": "NWR.DEMO"}', headers={"content-type": content_type})
        assert response.status_code == 403, content_type
        assert "application/json" in _error(response)["message"]
    assert client.get("/api/runs").json()["total"] == 0


def test_reading_is_not_subject_to_the_origin_check(client: TestClient) -> None:
    assert client.get("/api/health", headers={"origin": "https://attacker.example"}).status_code == 200


def test_base_url_origin_is_accepted_behind_a_proxy(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(base_url="https://counterthesis.example.com")
    with TestClient(app, base_url="http://127.0.0.1:8000") as proxied:
        headers = {"origin": "https://counterthesis.example.com"}
        assert proxied.post("/api/demo/seed", headers=headers).status_code == 200


def test_websockets_are_refused(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as refusal, client.websocket_connect("/api/runs"):
        pass
    assert refusal.value.code == 1008


# -- password mode ------------------------------------------------------------


def test_password_mode_protects_the_api_but_not_the_app_shell(anonymous: TestClient) -> None:
    for method, path in (
        ("GET", "/api/runs"), ("GET", "/api/settings"), ("GET", "/api/license"), ("POST", "/api/demo/seed"),
        ("GET", "/api/quotes/NWR.DEMO"), ("GET", "/api/runs/run_x/events"), ("GET", "/api/unknown"),
    ):
        response = anonymous.request(method, path)
        assert response.status_code == 401, path
        assert _error(response) == {"code": AUTH_REQUIRED, "message": "Sign in to continue."}
    assert anonymous.get("/api/health").status_code == 200
    assert anonymous.get("/").status_code == 200


def test_meta_hides_install_details_until_signed_in(anonymous: TestClient) -> None:
    meta = anonymous.get("/api/meta").json()
    assert meta["auth"] == {"required": True, "authenticated": False}
    assert meta["providers"] and all("key_configured" not in p and "key_source" not in p for p in meta["providers"])
    assert meta["license"]["holder"] == ""
    assert anonymous.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204
    meta = anonymous.get("/api/meta").json()
    assert meta["auth"] == {"required": True, "authenticated": True}
    assert all(p["key_configured"] is False and p["key_source"] is None for p in meta["providers"])


def test_login_sets_a_hardened_session_cookie(anonymous: TestClient) -> None:
    response = anonymous.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 204 and response.content == b""
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=v1.")
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "samesite=strict", "path=/", f"max-age={SESSION_TTL_SECONDS}"} <= attributes
    assert "secure" not in attributes
    assert PASSWORD not in cookie
    assert anonymous.get("/api/settings").status_code == 200


def test_the_cookie_is_secure_over_https(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(password=PASSWORD, base_url="https://counterthesis.example.com")
    with TestClient(app, base_url="http://localhost") as behind_proxy:
        response = behind_proxy.post("/api/auth/login", json={"password": PASSWORD})
        assert "secure" in {part.strip().lower() for part in response.headers["set-cookie"].split(";")}


def test_the_cookie_is_secure_when_the_request_itself_is_https(password_app: FastAPI) -> None:
    with TestClient(password_app, base_url="https://localhost") as direct:
        response = direct.post("/api/auth/login", json={"password": PASSWORD})
        assert "secure" in {part.strip().lower() for part in response.headers["set-cookie"].split(";")}


def test_wrong_password_is_rejected_without_a_cookie(anonymous: TestClient) -> None:
    response = anonymous.post("/api/auth/login", json={"password": "wrong"})
    assert response.status_code == 401
    assert _error(response)["code"] == AUTH_REQUIRED
    assert "set-cookie" not in response.headers
    assert anonymous.get("/api/settings").status_code == 401


def test_login_needs_a_password_field(anonymous: TestClient) -> None:
    for body in ({}, {"password": ""}, {"password": 12345}):
        response = anonymous.post("/api/auth/login", json=body)
        assert response.status_code == 400
        assert _error(response)["field"] == "password"


def test_login_from_another_origin_is_refused(anonymous: TestClient) -> None:
    response = anonymous.post(
        "/api/auth/login", json={"password": PASSWORD}, headers={"origin": "https://attacker.example"}
    )
    assert response.status_code == 403 and "set-cookie" not in response.headers


def test_five_wrong_passwords_lock_the_client_out(password_app: FastAPI) -> None:
    with TestClient(password_app, base_url="http://localhost", client=("198.51.100.7", 40000)) as attacker:
        for _ in range(5):
            assert attacker.post("/api/auth/login", json={"password": "guess"}).status_code == 401
        locked = attacker.post("/api/auth/login", json={"password": PASSWORD})
        assert locked.status_code == 429
        assert _error(locked)["code"] == "rate_limited"
        assert 0 < int(locked.headers["retry-after"]) <= 300
        assert "set-cookie" not in locked.headers
    with TestClient(password_app, base_url="http://localhost", client=("198.51.100.8", 40000)) as other:
        assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204


def test_a_successful_login_resets_the_failure_count(anonymous: TestClient) -> None:
    for _ in range(4):
        assert anonymous.post("/api/auth/login", json={"password": "guess"}).status_code == 401
    assert anonymous.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204
    for _ in range(4):
        assert anonymous.post("/api/auth/login", json={"password": "guess"}).status_code == 401
    assert anonymous.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204


def test_logout_ends_the_session_everywhere(signed_in: TestClient, password_app: FastAPI) -> None:
    token = signed_in.cookies.get(SESSION_COOKIE)
    assert token
    response = signed_in.post("/api/auth/logout")
    assert response.status_code == 204
    cleared = response.headers["set-cookie"].lower()
    assert cleared.startswith(f"{SESSION_COOKIE}=") and "max-age=0" in cleared
    assert signed_in.get("/api/settings").status_code == 401
    with TestClient(password_app, base_url="http://localhost", cookies={SESSION_COOKIE: token}) as replay:
        assert replay.get("/api/settings").status_code == 401


def test_logout_without_a_session_is_harmless(anonymous: TestClient) -> None:
    assert anonymous.post("/api/auth/logout").status_code == 204


def test_a_forged_cookie_is_not_a_session(password_app: FastAPI) -> None:
    forged = "v1.9999999999.abcdefabcdef.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    with TestClient(password_app, base_url="http://localhost", cookies={SESSION_COOKIE: forged}) as forger:
        assert forger.get("/api/settings").status_code == 401


def test_sessions_survive_a_restart_but_not_a_password_change(
    signed_in: TestClient, make_app: Callable[..., FastAPI]
) -> None:
    token = signed_in.cookies.get(SESSION_COOKIE)
    with TestClient(make_app(password=PASSWORD), base_url="http://localhost", cookies={SESSION_COOKIE: token}) as same:
        assert same.get("/api/settings").status_code == 200
    with TestClient(make_app(password="a new password"), base_url="http://localhost", cookies={SESSION_COOKIE: token}) as changed:
        assert changed.get("/api/settings").status_code == 401


def test_password_mode_does_not_pin_the_host_unless_asked(make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app(password=PASSWORD), base_url="http://research.example.com") as anywhere:
        assert anywhere.get("/api/health").status_code == 200
    pinned = make_app(password=PASSWORD, allowed_hosts=("research.example.com",))
    with TestClient(pinned, base_url="http://research.example.com") as listed:
        assert listed.get("/api/health").status_code == 200
        assert listed.get("/api/health", headers={"host": "other.example.com"}).status_code == 403


def test_the_password_is_never_echoed(anonymous: TestClient) -> None:
    responses = [
        anonymous.post("/api/auth/login", json={"password": PASSWORD}),
        anonymous.get("/api/meta"),
        anonymous.get("/api/settings"),
    ]
    assert all(PASSWORD not in response.text for response in responses)


# -- API tokens ---------------------------------------------------------------


def test_without_the_commercial_package_no_token_is_valid(anonymous: TestClient, client: TestClient) -> None:
    for test_client in (anonymous, client):
        response = test_client.get("/api/runs", headers={"authorization": "Bearer ct_whatever"})
        assert response.status_code == 401
        assert _error(response)["code"] == AUTH_REQUIRED


def test_a_verified_token_signs_the_request_in(anonymous: TestClient, password_app: FastAPI) -> None:
    password_app.state.ctx.token_verifier = lambda token: token == "ct_good"
    good = {"authorization": "Bearer ct_good"}
    assert anonymous.get("/api/settings", headers=good).status_code == 200
    assert anonymous.get("/api/meta", headers=good).json()["auth"]["authenticated"] is True
    assert anonymous.get("/api/settings", headers={"authorization": "Bearer ct_bad"}).status_code == 401
    assert anonymous.get("/api/settings", headers={"authorization": "bearer ct_good"}).status_code == 200
    assert anonymous.get("/api/settings").status_code == 401


def test_token_requests_skip_the_origin_check_and_are_marked_as_api_runs(
    anonymous: TestClient, password_app: FastAPI
) -> None:
    password_app.state.ctx.token_verifier = lambda token: token == "ct_good"
    headers = {"authorization": "Bearer ct_good", "origin": "https://automation.example"}
    response = anonymous.post("/api/runs", json={"ticker": "NWR.DEMO"}, headers=headers)
    assert response.status_code == 201
    assert response.json()["source"] == "api"


def test_a_foreign_bearer_token_is_ignored_not_judged(client: TestClient, anonymous: TestClient) -> None:
    proxy_header = {"authorization": "Bearer eyJhbGciOiJSUzI1NiJ9.proxy.jwt"}
    assert client.get("/api/runs", headers=proxy_header).status_code == 200
    assert anonymous.get("/api/runs", headers=proxy_header).status_code == 401
    assert client.get("/api/runs", headers={"authorization": "Basic dXNlcjpwYXNz"}).status_code == 200
