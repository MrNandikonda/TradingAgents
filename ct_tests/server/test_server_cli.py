"""The command line, the doctor, and the real server process loop (uvicorn on loopback)."""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import types
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import PROVIDERS, FakeEnginePort
from fastapi import FastAPI

import counterthesis
from counterthesis import api as api_module, cli, doctor
from counterthesis.api import events as events_module
from counterthesis.config import Config
from counterthesis.db import Database
from counterthesis.listener import bind_failure, bind_listener, describe_address
from counterthesis.security import SECURITY_HEADERS, SecretStore

REPO_ROOT = Path(counterthesis.__file__).resolve().parent.parent
SECRET = "sk-test-0123456789abcdef"


# -- version and argument parsing ---------------------------------------------


def test_version_prints_one_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["version"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(f"Counterthesis {counterthesis.__version__}") and printed.out.count("\n") == 1
    assert printed.err == ""


def test_the_module_runs_from_the_command_line_without_loading_the_model_stack(tmp_path: Path) -> None:
    script = (
        "import sys\n"
        "from counterthesis.__main__ import main\n"
        "code = main(['version'])\n"
        "from counterthesis.api import create_app\n"
        "app = create_app()\n"
        "heavy = ('tradingagents', 'langchain', 'langchain_core', 'langgraph', 'pandas', 'yfinance', 'cli')\n"
        "loaded = sorted(name for name in sys.modules\n"
        "                if name.split('.')[0] in heavy or (name + '.').startswith('counterthesis.engine.'))\n"
        "print('exit', code, 'loaded', loaded)\n"
    )
    environment = {
        **{name: value for name, value in os.environ.items() if not name.startswith("CT_")},
        "PYTHONPATH": str(REPO_ROOT), "CT_DATA_DIR": str(tmp_path / "data"),
    }
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=str(tmp_path), env=environment, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.strip().splitlines()
    assert lines[0].startswith("Counterthesis ")
    # Neither the engine nor the upstream terminal app (which checks for updates online) is imported to start up.
    assert lines[1] == "exit 0 loaded []"


def test_serve_options(tmp_path: Path) -> None:
    args = cli.build_parser().parse_args(["serve", "--host", "0.0.0.0", "--port", "9000", "--data-dir", str(tmp_path), "--open"])
    assert (args.command, args.host, args.port, args.data_dir, args.open_browser) == ("serve", "0.0.0.0", 9000, tmp_path, True)
    defaults = cli.build_parser().parse_args(["serve"])
    assert (defaults.host, defaults.port, defaults.data_dir, defaults.open_browser) == (None, None, None, False)
    assert cli.build_parser().parse_args(["doctor", "--port", "8123"]).port == 8123


@pytest.mark.parametrize("argv", [[], ["launch"], ["serve", "--port", "eighty"], ["version", "--port", "1"]])
def test_bad_usage_exits_with_2(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(argv)
    assert stopped.value.code == 2
    assert "usage: python -m counterthesis" in capsys.readouterr().err


def test_options_win_over_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Config] = []
    monkeypatch.setattr(cli, "serve", lambda config, open_browser=False: seen.append(config) or 0)
    monkeypatch.setenv("CT_PORT", "8111")
    monkeypatch.setenv("CT_DATA_DIR", str(tmp_path / "from-env"))
    assert cli.main(["serve", "--port", "8222"]) == 0
    assert (seen[0].port, seen[0].data_dir, seen[0].host) == (8222, tmp_path / "from-env", "127.0.0.1")


def test_an_unsafe_configuration_is_refused_before_anything_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "serve", lambda *args, **kwargs: pytest.fail("the server must not start"))
    assert cli.main(["serve", "--host", "0.0.0.0", "--data-dir", str(tmp_path / "data")]) == 2
    error = capsys.readouterr().err
    assert error.startswith("error: Refusing to listen on 0.0.0.0 without a password")
    assert "CT_PASSWORD" in error and "CT_ALLOW_NO_AUTH=1" in error
    assert not (tmp_path / "data").exists()
    monkeypatch.setenv("CT_PORT", "http")
    assert cli.main(["doctor"]) == 2
    assert "CT_PORT must be a whole number" in capsys.readouterr().err


# -- what the operator is told ------------------------------------------------


def _lines(app: FastAPI, url: str = "http://127.0.0.1:8000") -> list[str]:
    return [text for _, text in cli.startup_lines(app.state.ctx, url)]


def test_startup_lines_for_a_private_server_without_a_key(make_app: Callable[..., FastAPI], data_dir: Path) -> None:
    lines = cli.startup_lines(make_app().state.ctx, "http://127.0.0.1:8000")
    assert [level for level, _ in lines] == [logging.INFO] * 4
    assert [text for _, text in lines] == [
        f"Counterthesis {counterthesis.__version__} is running at http://127.0.0.1:8000",
        f"Data directory: {data_dir}",
        "Sign-in: none. Only this computer can reach the server.",
        "No model provider key is configured yet. Add one under Settings to analyse real tickers. "
        "The sample analysis (ticker NWR.DEMO) works without a key.",
    ]


def test_startup_lines_with_a_password_and_a_key(make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-key-000000009999")
    lines = _lines(make_app(host="0.0.0.0", password="correct horse battery"))
    assert lines[2] == "Sign-in: a password is required (CT_PASSWORD)."
    assert len(lines) == 3, "with a key configured there is nothing more to say"
    assert not any("correct horse" in line or "sk-env" in line for line in lines)


def test_startup_warns_when_an_open_server_is_reachable_by_others(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(host="0.0.0.0", allow_no_auth=True)
    app.state.ctx.settings.set_key("fred", "fred-key-abcdefgh1234")  # a data key is not a model key
    levels = [level for level, _ in cli.startup_lines(app.state.ctx, "http://localhost:8000")]
    lines = _lines(app)
    assert levels[2] == logging.WARNING and lines[2].startswith("Sign-in: NONE, and other machines can reach this server")
    assert lines[3].startswith("No model provider key is configured yet.")


def test_startup_says_when_the_engine_is_missing(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("counterthesis.engine_port.ENGINE_MODULE", "counterthesis.ct_engine_that_is_not_there")
    lines = cli.startup_lines(api_module.create_app(Config(data_dir=data_dir)).state.ctx, "http://127.0.0.1:8000")
    assert lines[-1] == (
        logging.WARNING, "The analysis engine could not be loaded. Run 'python -m counterthesis doctor' for details.",
    )


@pytest.mark.parametrize(
    ("settings", "port", "url"),
    [
        ({}, 8000, "http://127.0.0.1:8000"),
        ({"host": "localhost"}, 8123, "http://localhost:8123"),
        ({"host": "::1"}, 8000, "http://[::1]:8000"),
        ({"host": "0.0.0.0", "password": "x" * 20}, 9000, "http://localhost:9000"),
        ({"host": "::", "password": "x" * 20}, 9000, "http://localhost:9000"),
        ({"host": "192.168.1.20", "password": "x" * 20}, 80, "http://192.168.1.20:80"),
        ({"base_url": "https://research.example.com"}, 8000, "https://research.example.com"),
    ],
)
def test_the_address_shown_is_one_a_browser_can_open(tmp_path: Path, settings: dict[str, Any], port: int, url: str) -> None:
    assert cli.public_url(Config(data_dir=tmp_path, **settings), port) == url


def test_logging_setup_silences_request_line_loggers(monkeypatch: pytest.MonkeyPatch) -> None:
    configured: dict[str, Any] = {}
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: configured.update(kwargs))
    for name in cli.QUIET_LOGGERS:
        monkeypatch.setattr(logging.getLogger(name), "level", logging.NOTSET)
    cli.configure_logging("debug")
    assert configured["level"] == "DEBUG" and "%(message)s" in configured["format"]
    assert cli.QUIET_LOGGERS == ("httpx", "httpcore")
    assert [logging.getLogger(name).level for name in cli.QUIET_LOGGERS] == [logging.WARNING, logging.WARNING]


# -- starting up --------------------------------------------------------------


@pytest.fixture
def busy_port() -> Iterator[int]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        yield taken.getsockname()[1]


def test_a_taken_port_is_explained(tmp_path: Path, busy_port: int, capsys: pytest.CaptureFixture[str]) -> None:
    config = Config(data_dir=tmp_path / "data", port=busy_port)
    with pytest.raises(OSError):
        bind_listener(config.host, config.port)
    assert describe_address(config) == f"127.0.0.1, port {busy_port}"
    assert cli.serve(config) == 1
    error = capsys.readouterr().err
    assert error.startswith(f"error: cannot listen on 127.0.0.1, port {busy_port}: ")
    assert "choose another one with --port or CT_PORT" in error
    assert not (tmp_path / "data").exists(), "nothing is created when the server cannot start"
    assert "Address already in use" in bind_failure(config, OSError(98, "Address already in use"))


def test_a_data_directory_that_cannot_be_opened_is_explained(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "file.txt").write_text("not a directory", encoding="utf-8")
    listener = bind_listener("127.0.0.1", 0)
    port = listener.getsockname()[1]
    listener.close()
    assert cli.serve(Config(data_dir=tmp_path / "file.txt" / "data", port=port)) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: Counterthesis could not open its data directory ")
    bind_listener("127.0.0.1", port).close()  # the port was released again


# -- the doctor ---------------------------------------------------------------


@pytest.fixture
def healthy_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("ct_fake_engine_module")
    module.engine_info = lambda: {"name": "TradingAgents", "version": "0.7.1", "license": "Apache-2.0"}  # type: ignore[attr-defined]
    module.list_providers = lambda: PROVIDERS  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ct_fake_engine_module", module)
    monkeypatch.setattr(doctor, "ENGINE_MODULE", "ct_fake_engine_module")


def _used_data_dir(data_dir: Path) -> None:
    """A data directory as a server leaves it, with one stored key."""
    data_dir.mkdir(mode=0o700, parents=True)
    database = Database(data_dir / "counterthesis.db")
    database.initialize()
    SecretStore.open(database, data_dir).set("provider:openai", SECRET)
    database.close()


def _doctor(config: Config) -> tuple[int, str]:
    out = io.StringIO()
    return doctor.run_doctor(config, out), out.getvalue()


def test_doctor_on_a_fresh_install_looks_but_does_not_touch(tmp_path: Path, healthy_engine: None) -> None:
    code, report = _doctor(Config(data_dir=tmp_path / "data", port=0))
    assert code == 0
    assert f"[ ok ] Counterthesis {counterthesis.__version__}" in report and "[ ok ] Python 3." in report
    assert "does not exist yet; the first start creates it." in report
    assert "[ ok ] No database yet" in report and "[ ok ] No encryption key yet" in report
    assert "[ ok ] Engine: TradingAgents 0.7.1 (Apache-2.0), 4 model providers." in report
    assert "[warn] No model provider key is configured." in report
    assert "[ ok ] Sign-in: none. Only this computer can reach the server." in report
    assert "[ ok ] Can listen on 127.0.0.1, port 0." in report
    assert report.rstrip().endswith("No problems that stop the server. Worth a look: 1 line marked [warn].")
    assert "[FAIL]" not in report
    assert not (tmp_path / "data").exists()


def test_doctor_reports_keys_by_name_and_never_by_value(
    data_dir: Path, healthy_engine: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _used_data_dir(data_dir)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-environment-key-0001")
    before = {path.name: path.stat().st_mtime_ns for path in data_dir.iterdir()}
    assert cli.main(["doctor", "--data-dir", str(data_dir), "--port", "0"]) == 0
    report = capsys.readouterr().out
    assert "[ ok ] Model provider keys: openai (stored), anthropic (ANTHROPIC_API_KEY)." in report
    assert f"[ ok ] Database {data_dir / 'counterthesis.db'} (schema 1)." in report
    assert f"[ ok ] Encryption key {data_dir / 'secret.key'} is present." in report
    assert SECRET not in report and "sk-ant" not in report and "…" not in report
    assert {path.name: path.stat().st_mtime_ns for path in data_dir.iterdir()} == before, "doctor changes nothing"


def test_doctor_reads_what_a_running_server_has_just_written(data_dir: Path, healthy_engine: None) -> None:
    _used_data_dir(data_dir)
    server_side = Database(data_dir / "counterthesis.db")
    SecretStore.open(server_side, data_dir).set("provider:anthropic", "sk-ant-stored-while-running-01")
    assert (data_dir / "counterthesis.db-wal").stat().st_size > 0, "the new key is still only in the write-ahead log"
    files = sorted(path.name for path in data_dir.iterdir())
    code, report = _doctor(Config(data_dir=data_dir, port=0))
    assert code == 0 and "Model provider keys: openai (stored), anthropic (stored)." in report
    assert sorted(path.name for path in data_dir.iterdir()) == files
    server_side.close()


def test_doctor_finds_what_is_broken(data_dir: Path, healthy_engine: None, busy_port: int) -> None:
    _used_data_dir(data_dir)
    (data_dir / "secret.key").unlink()
    code, report = _doctor(Config(data_dir=data_dir, port=busy_port))
    assert code == 1
    assert f"[FAIL] The encryption key {data_dir / 'secret.key'} is missing, so the 1 stored key cannot be read." in report
    assert f"[warn] Cannot listen on 127.0.0.1, port {busy_port} right now" in report
    assert report.rstrip().endswith("1 problem to fix, marked [FAIL] above.")


@pytest.mark.parametrize(
    ("levels", "code", "ending"),
    [
        ((), 0, "Everything looks fine."),
        (("ok", "warn", "warn"), 0, "No problems that stop the server. Worth a look: 2 lines marked [warn]."),
        (("fail", "warn", "fail"), 1, "2 problems to fix, marked [FAIL] above."),
    ],
)
def test_doctor_sums_up_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, levels: tuple[str, ...], code: int, ending: str
) -> None:
    monkeypatch.setattr(doctor, "diagnose", lambda config: [doctor.Finding(level, "A finding.") for level in levels])
    assert _doctor(Config(data_dir=tmp_path))[0] == code
    assert _doctor(Config(data_dir=tmp_path))[1].rstrip().endswith(ending)


def test_doctor_data_directory_checks(tmp_path: Path) -> None:
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    assert [f.level for f in doctor.check_data_dir(private)] == ["ok"]
    (tmp_path / "file").write_text("x", encoding="utf-8")
    assert doctor.check_data_dir(tmp_path / "file")[0].level == "fail"
    assert doctor.check_data_dir(tmp_path / "file" / "below")[0].level == "fail"
    assert doctor.check_data_dir(tmp_path / "new" / "deeper")[0].level == "ok"
    if os.name == "posix":
        shared = tmp_path / "shared"
        shared.mkdir()
        shared.chmod(0o755)
        findings = doctor.check_data_dir(shared)
        assert [f.level for f in findings] == ["ok", "warn"] and f"chmod 700 {shared}" in findings[1].text


def test_doctor_database_checks(tmp_path: Path) -> None:
    assert doctor.check_database(tmp_path / "absent.db") == ({}, [doctor.Finding("ok", "No database yet; the first start creates it.")])
    (tmp_path / "garbage.db").write_bytes(b"this is not a database" * 100)
    secrets, findings = doctor.check_database(tmp_path / "garbage.db")
    assert secrets == {} and findings[0].level == "fail" and "cannot be read" in findings[0].text

    database = Database(tmp_path / "newer.db")
    database.initialize()
    database.set_meta("schema_version", "999")
    database.close()
    assert doctor.check_database(tmp_path / "newer.db")[1][0].text.endswith("Upgrade Counterthesis.")
    assert doctor.check_database(tmp_path / "newer.db")[1][0].level == "fail"


def test_doctor_secret_key_checks(data_dir: Path) -> None:
    _used_data_dir(data_dir)
    key_path = data_dir / "secret.key"
    secrets, _ = doctor.check_database(data_dir / "counterthesis.db")
    assert list(secrets) == ["provider:openai"] and SECRET.encode() not in secrets["provider:openai"]
    fernet, findings = doctor.check_secret_key(key_path, secrets)
    assert fernet is not None and [f.level for f in findings] == ["ok"]
    assert [f.level for f in doctor.check_keys(PROVIDERS, secrets, fernet)] == ["ok"]
    if os.name == "posix":
        key_path.chmod(0o644)
        assert [f.level for f in doctor.check_secret_key(key_path, secrets)[1]] == ["ok", "warn"]

    original = key_path.read_bytes()
    key_path.write_bytes(b"not a key")
    assert doctor.check_secret_key(key_path, secrets)[1][0].level == "fail"

    from cryptography.fernet import Fernet

    key_path.write_bytes(Fernet.generate_key())
    other_key, _ = doctor.check_secret_key(key_path, secrets)
    undecryptable = doctor.check_keys(PROVIDERS, secrets, other_key)
    assert undecryptable[0].level == "fail" and "The stored key openai cannot be decrypted" in undecryptable[0].text
    key_path.write_bytes(original)
    assert doctor.check_keys(None, secrets, fernet) == []


def test_doctor_engine_and_sign_in_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "ENGINE_MODULE", "counterthesis.ct_engine_that_is_not_there")
    providers, finding = doctor.check_engine()
    assert providers is None and finding.level == "fail"
    assert "The analysis engine could not be loaded (ModuleNotFoundError" in finding.text

    module = types.ModuleType("ct_half_engine_module")
    module.engine_info = lambda: {"name": "TradingAgents", "version": None, "license": "Apache-2.0"}  # type: ignore[attr-defined]
    module.list_providers = lambda: []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ct_half_engine_module", module)
    monkeypatch.setattr(doctor, "ENGINE_MODULE", "ct_half_engine_module")
    assert doctor.check_engine()[1] == doctor.Finding("fail", "TradingAgents itself could not be imported. Reinstall Counterthesis.")

    assert doctor.check_sign_in(Config(data_dir=tmp_path, password="x" * 20)).text == "Sign-in: a password is required (CT_PASSWORD)."
    assert doctor.check_sign_in(Config(data_dir=tmp_path, host="0.0.0.0", allow_no_auth=True)).level == "warn"
    assert doctor.check_web_app().level in ("ok", "warn")


# -- the real server ----------------------------------------------------------


class LiveServer:
    def __init__(self, server: Any, thread: threading.Thread, exit_codes: list[int], app: FastAPI) -> None:
        self.server = server
        self.thread = thread
        self.exit_codes = exit_codes
        self.app = app
        self.url = f"http://127.0.0.1:{server.config.port}"
        self.client = httpx.Client(base_url=self.url, trust_env=False, timeout=httpx.Timeout(10.0))

    @property
    def hub(self) -> Any:
        return self.app.state.ctx.runs.hub

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(15)


@pytest.fixture
def start_server(
    data_dir: Path, fake_engine: FakeEnginePort, monkeypatch: pytest.MonkeyPatch, wait_until: Callable[..., None]
) -> Iterator[Callable[..., LiveServer]]:
    """Run ``cli.serve`` on a free loopback port in a thread, with the fake engine behind it."""
    servers: list[Any] = []
    apps: list[FastAPI] = []
    running: list[LiveServer] = []
    real_create_app = api_module.create_app

    class RecordedServer(cli._Server):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            servers.append(self)

    def create_app(config: Config) -> FastAPI:
        apps.append(real_create_app(config, engine=fake_engine))
        return apps[-1]

    monkeypatch.setattr(cli, "_Server", RecordedServer)
    monkeypatch.setattr(api_module, "create_app", create_app)
    monkeypatch.setattr(cli, "configure_logging", lambda level: None)

    def start(open_browser: bool = False, **settings: Any) -> LiveServer:
        config = Config(**{"data_dir": data_dir, "port": 0, "demo_speed": 0.0, **settings})
        exit_codes: list[int] = []
        thread = threading.Thread(target=lambda: exit_codes.append(cli.serve(config, open_browser=open_browser)), daemon=True)
        thread.start()
        wait_until(lambda: bool(servers) and servers[-1].started, "the server to accept connections")
        running.append(LiveServer(servers[-1], thread, exit_codes, apps[-1]))
        return running[-1]

    yield start
    fake_engine.gate.set()
    for live in running:
        live.client.close()
        live.stop()


def _read_events(lines: Iterator[str], until: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
    """Read SSE ``data:`` lines from an open stream up to and including the first event ``until`` accepts."""
    events: list[dict[str, Any]] = []
    for line in lines:
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: "):]))
            if until(events[-1]):
                break
    return events


def test_the_server_answers_over_real_http(
    start_server: Callable[..., LiveServer], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url) or True)
    with caplog.at_level(logging.INFO, logger="counterthesis.server"):
        live = start_server(open_browser=True)
    health = live.client.get("/api/health")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    assert "server" not in health.headers, "the server software is not advertised"
    for name, value in SECURITY_HEADERS:
        assert health.headers[name] == value
    assert live.client.get("/").headers["content-type"] == "text/html; charset=utf-8"
    refused = live.client.get("/api/health", headers={"Host": "evil.example"})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "forbidden"

    messages = [record.getMessage() for record in caplog.records if record.name == "counterthesis.server"]
    assert messages[0] == f"Counterthesis {counterthesis.__version__} is running at {live.url}"
    assert "Sign-in: none. Only this computer can reach the server." in messages
    assert any("The sample analysis (ticker NWR.DEMO) works without a key." in message for message in messages)
    live.thread.join(0)
    assert opened == [live.url]

    live.stop()
    assert live.exit_codes == [0] and not live.thread.is_alive()
    with pytest.raises(httpx.TransportError):
        live.client.get("/api/health")


def test_events_reach_the_browser_while_the_run_is_still_working(
    start_server: Callable[..., LiveServer], fake_engine: FakeEnginePort, wait_until: Callable[..., None]
) -> None:
    live = start_server()
    fake_engine.gate.clear()
    run_id = live.client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    with live.client.stream("GET", f"/api/runs/{run_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
        assert response.headers["cache-control"] == "no-store" and response.headers["x-accel-buffering"] == "no"
        lines = response.iter_lines()
        early = _read_events(lines, lambda event: event["seq"] == 8)
        # These arrived while the engine was held, so nothing is buffered until the end.
        assert [event["seq"] for event in early] == list(range(1, 9)) and fake_engine.waiting == 1
        fake_engine.gate.set()
        late = _read_events(lines, lambda event: event["type"] == "done")
        assert [event["seq"] for event in late] == list(range(9, late[-1]["seq"] + 1))
        assert late[-1]["data"] == {"status": "completed"}
        assert list(lines) in ([], [""]), "the stream ends after done"
    assert live.client.get(f"/api/runs/{run_id}/events", params={"after": late[-1]["seq"]}).status_code == 204
    wait_until(lambda: live.hub.subscriber_count() == 0, "the stream to unsubscribe")


def test_a_browser_that_goes_away_stops_costing_anything(
    start_server: Callable[..., LiveServer], fake_engine: FakeEnginePort, wait_until: Callable[..., None]
) -> None:
    live = start_server()
    fake_engine.gate.clear()
    run_id = live.client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    with live.client.stream("GET", f"/api/runs/{run_id}/events", params={"after": 6}) as response:
        # The iterator is kept: the client closes the connection as soon as it is dropped.
        lines = response.iter_lines()
        assert [event["seq"] for event in _read_events(lines, lambda event: event["seq"] == 8)] == [7, 8]
        assert live.hub.subscriber_count(run_id) == 1
    wait_until(lambda: live.hub.subscriber_count(run_id) == 0, "the abandoned stream to be dropped")
    # The run itself is unaffected.
    fake_engine.gate.set()
    wait_until(lambda: live.client.get(f"/api/runs/{run_id}").json()["status"] == "completed", "the run to complete")


def test_keep_alive_comments_cross_the_wire(
    start_server: Callable[..., LiveServer], fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(events_module, "SSE_KEEPALIVE_SECONDS", 0.05)
    live = start_server()
    fake_engine.gate.clear()
    run_id = live.client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    with live.client.stream("GET", f"/api/runs/{run_id}/events", params={"after": 8}) as response:
        lines = response.iter_lines()
        assert [next(lines) for _ in range(4)] == [": keep-alive", "", ": keep-alive", ""]


def test_shutdown_is_prompt_even_with_an_open_stream_and_a_working_run(
    start_server: Callable[..., LiveServer], fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    data_dir: Path,
) -> None:
    live = start_server()
    fake_engine.gate.clear()
    run_id = live.client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    ended: list[str | None] = []

    def watch() -> None:
        try:
            with live.client.stream("GET", f"/api/runs/{run_id}/events", params={"after": 8}) as response:
                ended.append("".join(response.iter_text()))
        except httpx.HTTPError as exc:
            ended.append(f"error: {type(exc).__name__}")

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    wait_until(lambda: live.hub.subscriber_count(run_id) == 1, "the stream to be open")

    live.server.should_exit = True
    live.thread.join(8)
    assert not live.thread.is_alive(), "shutdown must not wait for the stream or the run to time out"
    assert live.exit_codes == [0]
    watcher.join(5)
    assert ended == [""], "the open stream was ended cleanly, with nothing left half-sent"
    assert fake_engine.waiting == 0

    connection = sqlite3.connect(data_dir / "counterthesis.db")
    row = connection.execute("SELECT status, error_code FROM runs WHERE id = ?", (run_id,)).fetchone()
    last = connection.execute("SELECT type FROM run_events WHERE run_id = ? ORDER BY seq DESC LIMIT 1", (run_id,)).fetchone()
    connection.close()
    assert row == ("failed", "interrupted") and last == ("done",)
