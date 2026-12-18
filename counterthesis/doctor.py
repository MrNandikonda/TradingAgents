"""``python -m counterthesis doctor``: inspect an installation and say what it finds.

It only looks. Nothing is created, changed or sent anywhere, and no secret is
printed: keys are reported by name and by where they come from.
"""

from __future__ import annotations

import importlib
import os
import platform
import sqlite3
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from cryptography.fernet import Fernet, InvalidToken

from counterthesis import BRAND_NAME, __version__
from counterthesis.config import Config
from counterthesis.db import SCHEMA_VERSION
from counterthesis.engine_port import ENGINE_MODULE
from counterthesis.listener import bind_listener, describe_address
from counterthesis.security import SECRET_KEY_FILE

OK, WARN, FAIL = "ok", "warn", "fail"
_LABELS = {OK: "[ ok ]", WARN: "[warn]", FAIL: "[FAIL]"}
_MIN_PYTHON = (3, 11)
_MAX_REASON_CHARS = 300

Secrets = dict[str, bytes]


@dataclass(frozen=True)
class Finding:
    level: str
    text: str


def run_doctor(config: Config, out: TextIO | None = None) -> int:
    """Print the findings; the exit code is 1 when something must be fixed."""
    out = out or sys.stdout
    findings = diagnose(config)
    for finding in findings:
        print(f"{_LABELS[finding.level]} {finding.text}", file=out)
    failures = sum(1 for finding in findings if finding.level == FAIL)
    warnings = sum(1 for finding in findings if finding.level == WARN)
    if failures:
        print(f"\n{_count(failures, 'problem')} to fix, marked [FAIL] above.", file=out)
    elif warnings:
        print(f"\nNo problems that stop the server. Worth a look: {_count(warnings, 'line')} marked [warn].", file=out)
    else:
        print("\nEverything looks fine.", file=out)
    return 1 if failures else 0


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def diagnose(config: Config) -> list[Finding]:
    findings = [Finding(OK, f"{BRAND_NAME} {__version__}"), check_python()]
    findings += check_data_dir(config.data_dir)
    secrets, database_findings = check_database(config.db_path)
    findings += database_findings
    fernet, key_findings = check_secret_key(config.data_dir / SECRET_KEY_FILE, secrets)
    findings += key_findings
    providers, engine_finding = check_engine()
    findings.append(engine_finding)
    findings += check_keys(providers, secrets, fernet)
    findings.append(check_web_app())
    findings.append(check_sign_in(config))
    findings.append(check_port(config))
    return findings


def check_python() -> Finding:
    version = platform.python_version()
    if sys.version_info < _MIN_PYTHON:
        return Finding(FAIL, f"Python {version} is too old: {BRAND_NAME} needs 3.11 or newer.")
    return Finding(OK, f"Python {version}")


def check_data_dir(path: Path) -> list[Finding]:
    if path.is_dir():
        if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            return [Finding(FAIL, f"The data directory {path} is not writable by this user.")]
        findings = [Finding(OK, f"Data directory {path} is writable.")]
        if _open_to_others(path):
            findings.append(Finding(WARN, f"Other users of this computer can read {path}. Fix it with: chmod 700 {path}"))
        return findings
    if path.exists():
        return [Finding(FAIL, f"The data directory {path} is not a directory.")]
    parent = next((ancestor for ancestor in path.parents if ancestor.exists()), None)
    if parent is not None and parent.is_dir() and os.access(parent, os.W_OK | os.X_OK):
        return [Finding(OK, f"Data directory {path} does not exist yet; the first start creates it.")]
    return [Finding(FAIL, f"The data directory {path} cannot be created: {parent} is not writable.")]


def check_database(path: Path) -> tuple[Secrets, list[Finding]]:
    """Read the schema version and the stored (still encrypted) secrets."""
    if not path.exists():
        return {}, [Finding(OK, "No database yet; the first start creates it.")]
    try:
        connection = sqlite3.connect(_read_only_uri(path), uri=True)
        try:
            version = connection.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            secrets = {str(name): bytes(blob) for name, blob in connection.execute("SELECT name, ciphertext FROM secrets")}
        finally:
            connection.close()
    except sqlite3.Error as exc:
        return {}, [Finding(FAIL, f"The database {path} cannot be read: {exc}")]
    stored_version = int(version[0]) if version and str(version[0]).isdigit() else 0
    if stored_version > SCHEMA_VERSION:
        return secrets, [Finding(
            FAIL,
            f"The database {path} was written by a newer {BRAND_NAME} (schema {stored_version}; "
            f"this version reads up to {SCHEMA_VERSION}). Upgrade {BRAND_NAME}.",
        )]
    return secrets, [Finding(OK, f"Database {path} (schema {stored_version}).")]


def check_secret_key(path: Path, secrets: Secrets) -> tuple[Fernet | None, list[Finding]]:
    if not path.exists():
        if secrets:
            return None, [Finding(
                FAIL,
                f"The encryption key {path} is missing, so the {_count(len(secrets), 'stored key')} cannot be read. "
                "Restore the file from a backup, or enter the keys again in Settings.",
            )]
        return None, [Finding(OK, "No encryption key yet; the first start creates one.")]
    try:
        fernet = Fernet(path.read_bytes().strip())
    except (OSError, ValueError, TypeError):
        return None, [Finding(
            FAIL,
            f"The encryption key {path} is unreadable or damaged. Restore it from a backup, "
            "or delete it and enter your API keys again.",
        )]
    findings = [Finding(OK, f"Encryption key {path} is present.")]
    if _open_to_others(path):
        findings.append(Finding(WARN, f"Other users of this computer can read {path}. Fix it with: chmod 600 {path}"))
    return fernet, findings


def check_engine() -> tuple[list[dict[str, Any]] | None, Finding]:
    """Import the engine and list its providers (``None`` when it cannot be loaded)."""
    try:
        engine = importlib.import_module(ENGINE_MODULE)
        info = engine.engine_info()
        providers = list(engine.list_providers())
    except Exception as exc:  # whatever stops the import is the finding
        reason = f"{type(exc).__name__}: {exc}"[:_MAX_REASON_CHARS]
        return None, Finding(FAIL, f"The analysis engine could not be loaded ({reason}). Reinstall {BRAND_NAME}.")
    if not info.get("version"):
        return providers, Finding(
            FAIL, f"{info.get('name', 'The engine')} itself could not be imported. Reinstall {BRAND_NAME}."
        )
    return providers, Finding(
        OK, f"Engine: {info['name']} {info['version']} ({info.get('license')}), {len(providers)} model providers."
    )


def check_keys(providers: list[dict[str, Any]] | None, secrets: Secrets, fernet: Fernet | None) -> list[Finding]:
    """Which provider keys are configured, and whether the stored ones can be decrypted."""
    findings: list[Finding] = []
    if fernet is not None:
        for name in sorted(secrets):
            try:
                fernet.decrypt(secrets[name])
            except InvalidToken:
                findings.append(Finding(
                    FAIL,
                    f"The stored key {name.split(':', 1)[-1]} cannot be decrypted with the current "
                    f"{SECRET_KEY_FILE}. Enter it again in Settings.",
                ))
    if providers is None:
        return findings
    configured: list[str] = []
    for provider in providers:
        env = provider.get("key_env")
        if not env:
            continue
        if f"provider:{provider['id']}" in secrets:
            configured.append(f"{provider['id']} (stored)")
        elif os.environ.get(env, "").strip():
            configured.append(f"{provider['id']} ({env})")
    if configured:
        findings.append(Finding(OK, f"Model provider keys: {', '.join(configured)}."))
    else:
        findings.append(Finding(
            WARN,
            "No model provider key is configured. Sample tickers work without one; to analyse real "
            "tickers add a key under Settings or set a variable such as OPENAI_API_KEY.",
        ))
    return findings


def check_web_app() -> Finding:
    try:
        from counterthesis.api.static import INDEX_FILE, WEB_DIR
    except Exception as exc:  # a broken web stack is the finding
        reason = f"{type(exc).__name__}: {exc}"[:_MAX_REASON_CHARS]
        return Finding(FAIL, f"The web server components could not be loaded ({reason}). Reinstall {BRAND_NAME}.")
    if (WEB_DIR / INDEX_FILE).is_file():
        return Finding(OK, "The browser app is installed.")
    return Finding(WARN, f"The browser app is missing from {WEB_DIR}; the server would only offer its API.")


def check_sign_in(config: Config) -> Finding:
    if config.auth_required:
        return Finding(OK, "Sign-in: a password is required (CT_PASSWORD).")
    if config.is_loopback:
        return Finding(OK, "Sign-in: none. Only this computer can reach the server.")
    return Finding(
        WARN,
        "Sign-in: NONE, and other machines can reach the server (CT_ALLOW_NO_AUTH=1). "
        "Make sure another layer protects it.",
    )


def check_port(config: Config) -> Finding:
    try:
        bind_listener(config.host, config.port).close()
    except OSError as exc:
        return Finding(
            WARN,
            f"Cannot listen on {describe_address(config)} right now ({exc.strerror or exc}). That is expected "
            f"while {BRAND_NAME} is running; otherwise choose another port with --port or CT_PORT.",
        )
    return Finding(OK, f"Can listen on {describe_address(config)}.")


def _read_only_uri(path: Path) -> str:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    # With no write-ahead log beside it the file is complete on its own. Reading it as
    # immutable keeps SQLite from creating the log's side files just to look.
    if not path.with_name(f"{path.name}-wal").exists():
        uri += "&immutable=1"
    return uri


def _open_to_others(path: Path) -> bool:
    """True when group or other users have any access (POSIX only)."""
    if os.name != "posix":
        return False
    try:
        return bool(stat.S_IMODE(path.stat().st_mode) & 0o077)
    except OSError:
        return False
