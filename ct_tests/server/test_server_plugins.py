"""The extension points: feature gate, licence routes and loading the commercial package."""

from __future__ import annotations

import logging
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import BASE_URL, SHIPPED_PLUGIN_MODULES, FakeEnginePort
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from counterthesis import plugins
from counterthesis.api.deps import Ctx, require_auth, require_feature
from counterthesis.app_context import AppContext
from counterthesis.exports import Export
from counterthesis.features import (
    FEATURE_PATHS,
    FEATURES,
    PRO_PACKAGE_NEEDED,
    CommunityGate,
    feature_of_path,
)

COMMUNITY_LICENSE = {
    "tier": "community", "status": "none", "trial_days_left": 0, "holder": "", "expires_at": None,
    "features": {"watchlists": False, "schedules": False, "scorecard": False, "batch": False,
                 "export_html": False, "api_tokens": False, "webhooks": False},
}


class ProGate:
    """What a commercial package installs: a gate that knows about a licence."""

    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.licensed = True

    def state(self) -> dict[str, Any]:
        return {
            "tier": "pro" if self.licensed else "community", "status": "active" if self.licensed else "none",
            "trial_days_left": 0, "holder": "Ada Lovelace", "expires_at": None,
            "features": dict.fromkeys(FEATURES, self.licensed),
        }

    def allows(self, feature: str) -> bool:
        return self.licensed and feature in FEATURES

    def activate(self, key: str) -> dict[str, Any]:
        self.calls.append(("activate", key))
        self.licensed = True
        return self.state()

    def deactivate(self) -> None:
        self.calls.append(("deactivate",))
        self.licensed = False


def _plugin(monkeypatch: pytest.MonkeyPatch, name: str, register: Callable[[FastAPI, AppContext], None]) -> None:
    module = types.ModuleType(name)
    module.__file__ = f"<{name}>"
    module.register = register  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, name, module)


def _package_on_disk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, source: str) -> None:
    package = tmp_path / "site" / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(source, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    monkeypatch.delitem(sys.modules, name, raising=False)


def _scorecard_router() -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_auth)])

    @router.get("/scorecard", dependencies=[Depends(require_feature("scorecard"))])
    def scorecard(ctx: Ctx) -> dict[str, Any]:
        return {"calls": 0, "tier": ctx.gate.state()["tier"]}

    return router


# -- feature gate -------------------------------------------------------------


def test_a_gated_route_answers_402_in_the_community_edition(app: FastAPI, client: TestClient) -> None:
    app.include_router(_scorecard_router(), prefix="/api")
    response = client.get("/api/scorecard")
    assert response.status_code == 402
    assert response.json() == {
        "error": {"code": "pro_required", "message": "This feature needs a Pro licence or an active trial.",
                  "feature": "scorecard"},
        "feature": "scorecard",
    }
    app.state.ctx.gate = ProGate()
    assert client.get("/api/scorecard").json() == {"calls": 0, "tier": "pro"}
    app.state.ctx.gate.licensed = False
    assert client.get("/api/scorecard").status_code == 402


def test_sign_in_is_checked_before_the_licence(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(password="correct horse battery")
    app.include_router(_scorecard_router(), prefix="/api")
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/scorecard").status_code == 401
        assert client.post("/api/auth/login", json={"password": "correct horse battery"}).status_code == 204
        assert client.get("/api/scorecard").status_code == 402


@pytest.mark.parametrize(
    ("method", "path", "feature"),
    [
        ("GET", "/api/scorecard", "scorecard"),
        ("GET", "/api/scorecard?format=csv", "scorecard"),
        ("GET", "/api/watchlists", "watchlists"),
        ("PUT", "/api/watchlists/wl_123", "watchlists"),
        ("POST", "/api/schedules", "schedules"),
        ("POST", "/api/schedules/sch_123/run-now", "schedules"),
        ("POST", "/api/batches", "batch"),
        ("GET", "/api/batches/batch_123", "batch"),
        ("POST", "/api/tokens", "api_tokens"),
        ("DELETE", "/api/tokens/tok_123", "api_tokens"),
        ("GET", "/api/webhooks", "webhooks"),
        ("POST", "/api/webhooks/wh_123/test", "webhooks"),
    ],
)
def test_the_addresses_of_paid_features_answer_402_without_the_commercial_package(
    client: TestClient, method: str, path: str, feature: str
) -> None:
    response = client.request(method, path, json={} if method in ("POST", "PUT") else None)
    assert response.status_code == 402
    assert response.json() == {
        "error": {"code": "pro_required", "message": "This feature needs a Pro licence or an active trial.",
                  "feature": feature},
        "feature": feature,
    }
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/api/scorecards", "/api/batch", "/api/tokens-old", "/api/webhook", "/api/nothing"])
def test_addresses_that_only_resemble_a_paid_feature_are_still_unknown(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found")


def test_a_licensed_feature_without_a_route_is_simply_not_found(app: FastAPI, client: TestClient) -> None:
    assert feature_of_path("/api/watchlists/wl_1") == "watchlists" and feature_of_path("/api/runs") is None
    assert set(FEATURE_PATHS.values()) == set(FEATURES) - {"export_html"}
    app.state.ctx.gate = ProGate()
    assert client.get("/api/watchlists").status_code == 404
    app.state.ctx.gate.licensed = False
    assert client.get("/api/watchlists").status_code == 402


def test_a_visitor_learns_nothing_about_paid_features_before_signing_in(make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app(password="correct horse battery"), base_url=BASE_URL) as client:
        assert client.get("/api/scorecard").status_code == 401
        assert client.post("/api/auth/login", json={"password": "correct horse battery"}).status_code == 204
        assert client.get("/api/scorecard").status_code == 402


def test_the_community_gate_allows_nothing() -> None:
    gate = CommunityGate()
    assert gate.state() == COMMUNITY_LICENSE
    assert set(gate.state()["features"]) == set(FEATURES)
    assert not any(gate.allows(feature) for feature in (*FEATURES, "anything_else"))
    assert gate.deactivate() is None


# -- licence routes -----------------------------------------------------------


def test_licence_routes_in_the_community_edition(client: TestClient) -> None:
    assert client.get("/api/license").json() == COMMUNITY_LICENSE
    assert client.get("/api/meta").json()["license"] == COMMUNITY_LICENSE

    activation = client.post("/api/license", json={"key": "CT1.eyJwbGFuIjoicHJvIn0.c2lnbmF0dXJl"})
    assert activation.status_code == 400
    assert activation.json()["error"] == {"code": "validation_error", "message": PRO_PACKAGE_NEEDED, "field": "key"}
    assert "CT1." not in activation.text

    removal = client.request("DELETE", "/api/license")
    assert removal.status_code == 204 and removal.content == b""
    assert client.get("/api/license").json() == COMMUNITY_LICENSE


@pytest.mark.parametrize("body", [{}, {"key": ""}, {"key": "   "}, {"key": 12345}, {"key": None}, {"key": "k" * 4097}])
def test_a_licence_key_must_be_text(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post("/api/license", json=body)
    assert response.status_code == 400
    assert (response.json()["error"]["code"], response.json()["error"]["field"]) == ("validation_error", "key")
    assert response.json()["error"]["message"] != PRO_PACKAGE_NEEDED


def test_licence_routes_talk_to_the_installed_gate(app: FastAPI, client: TestClient) -> None:
    gate = ProGate()
    gate.licensed = False
    app.state.ctx.gate = gate
    activated = client.post("/api/license", json={"key": "  CT1.payload.signature \n"})
    assert activated.status_code == 200 and activated.json()["tier"] == "pro"
    assert gate.calls == [("activate", "CT1.payload.signature")]
    assert client.get("/api/license").json() == gate.state() == client.get("/api/meta").json()["license"]
    assert client.request("DELETE", "/api/license").status_code == 204
    assert gate.calls[-1] == ("deactivate",) and client.get("/api/license").json()["tier"] == "community"


# -- loading the commercial package -------------------------------------------


def test_without_a_commercial_package_the_app_is_the_community_edition(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_absent_pro", "ct_absent_parent.ee", "counterthesis.ct_absent_ee"))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        app = make_app()
    records = [record for record in caplog.records if record.name == "counterthesis.plugins"]
    assert [(record.levelname, record.getMessage()) for record in records] == [
        ("INFO", "Community edition: no commercial package is installed")
    ]
    assert isinstance(app.state.ctx.gate, CommunityGate)
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/license").json()["tier"] == "community"


def test_the_separately_installed_package_is_tried_before_the_bundled_one() -> None:
    assert SHIPPED_PLUGIN_MODULES == ("counterthesis_pro", "counterthesis.ee")


def test_a_commercial_package_extends_the_app(
    make_app: Callable[..., FastAPI], fake_engine: FakeEnginePort, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, wait_for_run: Callable[..., dict[str, Any]],
) -> None:
    order: list[str] = []
    heard: list[str] = []
    gate = ProGate()

    def register(app: FastAPI, ctx: AppContext) -> None:
        assert app.state.ctx is ctx and ctx.engine is fake_engine
        ctx.gate = gate
        ctx.token_verifier = lambda token: token == "ct_plugin_token"
        ctx.exporters["html"] = lambda run, vocabulary: Export(b"<p>memo</p>", "text/html; charset=utf-8", "html")
        ctx.runs.add_listener(lambda event, run: heard.append(event))

        async def start_scheduler() -> None:
            order.append("startup: async hook")

        ctx.startup_hooks.append(lambda: order.append("startup: plain hook"))
        ctx.startup_hooks.append(start_scheduler)
        ctx.shutdown_hooks.append(lambda: order.append("shutdown: registered first"))
        ctx.shutdown_hooks.append(lambda: order.append("shutdown: registered last"))
        app.include_router(_scorecard_router(), prefix="/api")

    def second(app: FastAPI, ctx: AppContext) -> None:
        raise AssertionError("only the first package found is registered")

    _plugin(monkeypatch, "ct_fake_pro", register)
    _plugin(monkeypatch, "ct_fake_ee", second)
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_absent_pro", "ct_fake_pro", "ct_fake_ee"))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        app = make_app(password="correct horse battery")
    assert "Loaded the commercial package ct_fake_pro" in caplog.text
    assert order == []

    token = {"Authorization": "Bearer ct_plugin_token"}
    with TestClient(app, base_url=BASE_URL, headers=token) as client:
        assert order == ["startup: plain hook", "startup: async hook"]
        anonymous = TestClient(app, base_url=BASE_URL)
        assert anonymous.get("/api/scorecard").status_code == 401
        assert anonymous.get("/api/meta").json()["license"]["holder"] == ""
        assert client.get("/api/scorecard").json() == {"calls": 0, "tier": "pro"}
        assert client.get("/api/meta").json()["license"]["holder"] == "Ada Lovelace"
        run = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()
        assert run["source"] == "api"
        assert wait_for_run(client, run["id"])["status"] == "completed"
        export = client.get(f"/api/runs/{run['id']}/export", params={"format": "html"})
        assert export.status_code == 200 and export.text == "<p>memo</p>"
    assert order[2:] == ["shutdown: registered last", "shutdown: registered first"]
    assert heard == ["run.created", "run.started", "run.completed"]


def test_a_package_that_fails_to_import_leaves_the_community_edition(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _package_on_disk(monkeypatch, tmp_path, "ct_broken_pro", "raise RuntimeError('licence table is corrupt')\n")
    registered: list[str] = []
    _plugin(monkeypatch, "ct_fake_ee", lambda app, ctx: registered.append("ee"))
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_broken_pro", "ct_fake_ee"))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        app = make_app()
    assert "ct_broken_pro failed to load; starting as community edition" in caplog.text
    assert "Traceback" in caplog.text and "licence table is corrupt" in caplog.text
    assert registered == [], "a broken install is not papered over by the next candidate"
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/license").json() == COMMUNITY_LICENSE


def test_a_package_with_a_missing_dependency_is_reported_not_ignored(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _package_on_disk(monkeypatch, tmp_path, "ct_needy_pro", "import ct_dependency_that_is_not_installed\n")
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_needy_pro",))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        app = make_app()
    assert "ct_needy_pro failed to load" in caplog.text
    assert "ct_dependency_that_is_not_installed" in caplog.text
    assert "no commercial package is installed" not in caplog.text
    assert isinstance(app.state.ctx.gate, CommunityGate)


def test_an_empty_directory_does_not_count_as_a_package(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "site" / "ct_hollow_pro").mkdir(parents=True)
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    monkeypatch.delitem(sys.modules, "ct_hollow_pro", raising=False)
    registered: list[str] = []
    _plugin(monkeypatch, "ct_fake_ee", lambda app, ctx: registered.append("ee"))
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_hollow_pro", "ct_fake_ee"))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        make_app()
    assert registered == ["ee"] and "Loaded the commercial package ct_fake_ee" in caplog.text


def test_a_failed_registration_is_undone(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def register(app: FastAPI, ctx: AppContext) -> None:
        ctx.gate = ProGate()
        ctx.token_verifier = lambda token: True
        ctx.exporters["html"] = lambda run, vocabulary: Export(b"", "text/html", "html")
        ctx.exporters.pop("json")
        ctx.startup_hooks.append(lambda: None)
        ctx.shutdown_hooks.append(lambda: None)
        ctx.runs.add_listener(lambda event, run: None)
        app.include_router(_scorecard_router(), prefix="/api")
        app.add_exception_handler(KeyError, lambda request, exc: None)  # type: ignore[arg-type,return-value]
        raise RuntimeError("the licence database is locked")

    _plugin(monkeypatch, "ct_fake_pro", register)
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ("ct_fake_pro",))
    with caplog.at_level(logging.INFO, logger="counterthesis.plugins"):
        app = make_app()
    assert "ct_fake_pro failed to register; starting as community edition" in caplog.text
    assert "the licence database is locked" in caplog.text
    ctx = app.state.ctx
    assert isinstance(ctx.gate, CommunityGate) and ctx.token_verifier is None
    assert sorted(ctx.exporters) == ["json", "md"]
    assert ctx.startup_hooks == [] and ctx.shutdown_hooks == [] and ctx.runs.listeners == []
    assert KeyError not in app.exception_handlers
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/scorecard").status_code == 402
        assert client.get("/api/license").json() == COMMUNITY_LICENSE
        assert client.get("/api/runs", headers={"Authorization": "Bearer ct_anything"}).status_code == 401
        # The route itself is gone: with a licence the address would be answered if it were still there.
        ctx.gate = ProGate()
        missing = client.get("/api/scorecard")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"


def test_a_failing_hook_does_not_stop_the_server(
    make_app: Callable[..., FastAPI], caplog: pytest.LogCaptureFixture
) -> None:
    app = make_app()
    order: list[str] = []

    def broken() -> None:
        raise RuntimeError("scheduler table missing")

    async def broken_async() -> None:
        raise RuntimeError("mail server unreachable")

    app.state.ctx.startup_hooks.extend([broken, broken_async, lambda: order.append("started")])
    app.state.ctx.shutdown_hooks.extend([lambda: order.append("stopped"), broken])
    with (
        caplog.at_level(logging.ERROR, logger="counterthesis.api.app"),
        TestClient(app, base_url=BASE_URL) as client,
    ):
        assert client.get("/api/health").status_code == 200
    assert order == ["started", "stopped"]
    assert caplog.text.count("A startup hook failed") == 2 and caplog.text.count("A shutdown hook failed") == 1
