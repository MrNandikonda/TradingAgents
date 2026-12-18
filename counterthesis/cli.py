"""The command line: ``python -m counterthesis serve | version | doctor``."""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import webbrowser
from importlib import metadata
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import uvicorn

from counterthesis import BRAND_NAME, BRAND_TAGLINE, __version__
from counterthesis.app_context import AppContext
from counterthesis.config import Config, ConfigError
from counterthesis.db import DatabaseError
from counterthesis.doctor import run_doctor
from counterthesis.errors import ApiError
from counterthesis.listener import bind_failure, bind_listener
from counterthesis.security import SecretKeyError

logger = logging.getLogger("counterthesis.server")

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
# These log every outgoing request line; some providers carry the key in the URL.
QUIET_LOGGERS = ("httpx", "httpcore")
GRACEFUL_SHUTDOWN_SECONDS = 10
EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "version":
        print(version_line())
        return EXIT_OK
    try:
        config = Config.from_env(host=args.host, port=args.port, data_dir=args.data_dir)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.command == "doctor":
        return run_doctor(config)
    return serve(config, open_browser=args.open_browser)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m counterthesis",
        description=f"{BRAND_NAME}: {BRAND_TAGLINE} Settings come from CT_* environment variables; options win over them.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    serve_parser = commands.add_parser("serve", help="start the server")
    _add_location_options(serve_parser)
    serve_parser.add_argument(
        "--open", action="store_true", dest="open_browser", help="open the app in your browser once it is up"
    )
    commands.add_parser("version", help="print the version")
    doctor_parser = commands.add_parser("doctor", help="check this installation and print what it finds")
    _add_location_options(doctor_parser)
    return parser


def _add_location_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", help="address to listen on (CT_HOST, default 127.0.0.1)")
    parser.add_argument("--port", type=int, help="port to listen on (CT_PORT, default 8000)")
    parser.add_argument(
        "--data-dir", type=Path, help="where settings, keys and results are kept (CT_DATA_DIR, default ~/.counterthesis)"
    )


def version_line() -> str:
    """``Counterthesis 0.1.0 (TradingAgents 0.7.1)``, without importing the engine."""
    try:
        return f"{BRAND_NAME} {__version__} (TradingAgents {metadata.version('tradingagents')})"
    except metadata.PackageNotFoundError:
        return f"{BRAND_NAME} {__version__}"


def serve(config: Config, *, open_browser: bool = False) -> int:
    """Run the server until it is stopped. Returns the process exit code."""
    configure_logging(config.log_level)
    try:
        listener = bind_listener(config.host, config.port)
    except OSError as exc:
        print(f"error: {bind_failure(config, exc)}", file=sys.stderr)
        return EXIT_FAILED
    port = listener.getsockname()[1]
    try:
        # Imported here so that `version` and `doctor` do not load the web stack.
        from counterthesis.api import create_app

        app = create_app(config)
    except (SecretKeyError, DatabaseError, OSError) as exc:
        listener.close()
        print(f"error: {BRAND_NAME} could not open its data directory {config.data_dir}: {exc}", file=sys.stderr)
        return EXIT_FAILED
    ctx: AppContext = app.state.ctx
    url = public_url(config, port)

    def announce() -> None:
        for level, line in startup_lines(ctx, url):
            logger.log(level, line)
        if open_browser:
            threading.Thread(target=webbrowser.open, args=(url,), name="ct-open-browser", daemon=True).start()

    server = _Server(
        uvicorn.Config(
            app,
            host=config.host,
            port=port,
            log_config=None,
            log_level=config.log_level,
            access_log=config.log_level == "debug",
            server_header=False,
            lifespan="on",
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        ),
        on_started=announce,
        before_shutdown=ctx.runs.hub.close,
    )
    try:
        server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass  # uvicorn re-raises Ctrl+C after it has shut down cleanly
    return EXIT_OK if server.started else EXIT_FAILED


class _Server(uvicorn.Server):
    """uvicorn with two hooks: one when it accepts connections, one before it drains them."""

    def __init__(
        self, config: uvicorn.Config, *, on_started: Callable[[], None], before_shutdown: Callable[[], None]
    ) -> None:
        super().__init__(config)
        self._on_started = on_started
        self._before_shutdown = before_shutdown

    async def startup(self, sockets: Optional[List[socket.socket]] = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._on_started()

    async def shutdown(self, sockets: Optional[List[socket.socket]] = None) -> None:
        # Open event streams would hold the shutdown until its timeout; ending
        # them first lets every connection finish at once.
        self._before_shutdown()
        await super().shutdown(sockets=sockets)


def configure_logging(level: str) -> None:
    logging.basicConfig(level=level.upper(), format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def public_url(config: Config, port: int) -> str:
    """The address to open in a browser."""
    if config.base_url:
        return config.base_url
    host = config.host
    if host in ("", "0.0.0.0", "::"):
        host = "localhost"
    elif ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}"


def startup_lines(ctx: AppContext, url: str) -> List[Tuple[int, str]]:
    """What the operator should know once the server is up, as ``(log level, text)``."""
    config = ctx.config
    lines: List[Tuple[int, str]] = [
        (logging.INFO, f"{BRAND_NAME} {__version__} is running at {url}"),
        (logging.INFO, f"Data directory: {config.data_dir}"),
    ]
    if config.auth_required:
        lines.append((logging.INFO, "Sign-in: a password is required (CT_PASSWORD)."))
    elif config.is_loopback:
        lines.append((logging.INFO, "Sign-in: none. Only this computer can reach the server."))
    else:
        lines.append((
            logging.WARNING,
            "Sign-in: NONE, and other machines can reach this server (CT_ALLOW_NO_AUTH=1). "
            "Anyone who can connect can use your API keys; make sure another layer protects it.",
        ))
    try:
        providers = {provider["id"] for provider in ctx.engine.list_providers()}
        has_key = any(status["configured"] for status in ctx.settings.key_statuses() if status["name"] in providers)
        sample = next((entry["ticker"] for entry in ctx.engine.demo_tickers()), None)
    except ApiError:
        lines.append((
            logging.WARNING,
            "The analysis engine could not be loaded. Run 'python -m counterthesis doctor' for details.",
        ))
        return lines
    if not has_key:
        hint = "No model provider key is configured yet. Add one under Settings to analyse real tickers."
        if sample:
            hint += f" The sample analysis (ticker {sample}) works without a key."
        lines.append((logging.INFO, hint))
    return lines
