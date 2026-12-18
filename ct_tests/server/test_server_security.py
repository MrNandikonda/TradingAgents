"""Secrets at rest, the password check, session cookies, rate limiting, host and origin rules."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import List

import pytest
from cryptography.fernet import Fernet

from counterthesis.db import Database
from counterthesis.security import (
    LOGIN_MAX_FAILURES,
    SECRET_KEY_FILE,
    SESSION_KEY_FILE,
    LoginRateLimiter,
    SecretKeyError,
    SecretStore,
    SessionSigner,
    host_allowed,
    mask_hint,
    origin_allowed,
    password_matches,
    read_or_create_secret,
    secure_mkdir,
    split_host_port,
)

API_KEY = "sk-test-0123456789abcdef"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    path = tmp_path / "data"
    secure_mkdir(path)
    return path


@pytest.fixture
def database(data_dir: Path) -> Database:
    database = Database(data_dir / "counterthesis.db")
    database.initialize()
    return database


class Clock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


# -- the secret store ---------------------------------------------------------


def test_secret_round_trip(database: Database, data_dir: Path) -> None:
    store = SecretStore.open(database, data_dir)
    assert store.get("provider:openai") is None and store.hint("provider:openai") is None
    store.set("provider:openai", API_KEY)
    assert store.get("provider:openai") == API_KEY
    assert store.hint("provider:openai") == "…cdef"
    store.set("provider:openai", "sk-test-replacement-9876")
    assert store.get("provider:openai") == "sk-test-replacement-9876"
    store.set("data:fred", "fred-key-000000001")
    assert store.names() == ["data:fred", "provider:openai"]
    assert store.names("provider:") == ["provider:openai"]
    assert store.delete("provider:openai") is True
    assert store.delete("provider:openai") is False
    assert store.get("provider:openai") is None


def test_secrets_are_encrypted_at_rest_and_survive_a_restart(database: Database, data_dir: Path) -> None:
    SecretStore.open(database, data_dir).set("provider:openai", API_KEY)
    database.close()
    for path in data_dir.iterdir():
        assert API_KEY.encode() not in path.read_bytes(), path.name
    reopened = Database(data_dir / "counterthesis.db")
    assert SecretStore.open(reopened, data_dir).get("provider:openai") == API_KEY


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX notion")
def test_key_files_and_data_directory_are_private(database: Database, data_dir: Path) -> None:
    SecretStore.open(database, data_dir)
    SessionSigner.open(database, data_dir, "a password")
    assert stat.S_IMODE(data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE((data_dir / SECRET_KEY_FILE).stat().st_mode) == 0o600
    assert stat.S_IMODE((data_dir / SESSION_KEY_FILE).stat().st_mode) == 0o600


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX notion")
def test_loose_permissions_are_tightened_on_open(database: Database, data_dir: Path) -> None:
    SecretStore.open(database, data_dir)
    (data_dir / SECRET_KEY_FILE).chmod(0o644)
    data_dir.chmod(0o755)
    secure_mkdir(data_dir)
    SecretStore.open(database, data_dir)
    assert stat.S_IMODE((data_dir / SECRET_KEY_FILE).stat().st_mode) == 0o600
    assert stat.S_IMODE(data_dir.stat().st_mode) == 0o700


def test_the_key_file_is_created_once_and_reused(data_dir: Path) -> None:
    calls: List[int] = []

    def factory() -> bytes:
        calls.append(1)
        return Fernet.generate_key()

    first = read_or_create_secret(data_dir / "some.key", factory)
    second = read_or_create_secret(data_dir / "some.key", factory)
    assert first == second and len(calls) == 1


def test_a_secret_written_with_another_key_reads_as_missing(
    database: Database, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    SecretStore.open(database, data_dir).set("provider:openai", API_KEY)
    (data_dir / SECRET_KEY_FILE).write_bytes(Fernet.generate_key())
    store = SecretStore.open(database, data_dir)
    assert store.get("provider:openai") is None
    assert store.get("provider:openai") is None
    warnings = [record for record in caplog.records if "cannot be decrypted" in record.getMessage()]
    assert len(warnings) == 1
    assert API_KEY not in caplog.text


def test_a_damaged_key_file_is_reported_clearly(database: Database, data_dir: Path) -> None:
    (data_dir / SECRET_KEY_FILE).write_bytes(b"not a fernet key")
    with pytest.raises(SecretKeyError) as failure:
        SecretStore.open(database, data_dir)
    assert SECRET_KEY_FILE in str(failure.value)


def test_hints_show_the_last_four_characters_of_long_values_only() -> None:
    assert mask_hint(API_KEY) == "…cdef"
    assert mask_hint("short") == "…"
    assert mask_hint("elevenchars") == "…"


# -- password and sessions ----------------------------------------------------


def test_password_comparison() -> None:
    assert password_matches("correct horse", "correct horse")
    assert not password_matches("correct horse ", "correct horse")
    assert not password_matches("", "correct horse")
    assert password_matches("pässwörd", "pässwörd")


def test_session_tokens_verify_until_they_expire(database: Database) -> None:
    clock = Clock()
    signer = SessionSigner(b"server-secret", "password", database, ttl_seconds=100, clock=clock)
    token = signer.issue()
    assert signer.verify(token)
    clock.now += 99
    assert signer.verify(token)
    clock.now += 2
    assert not signer.verify(token)


@pytest.mark.parametrize("tamper", ["payload", "signature", "garbage", "empty", "none", "long"])
def test_forged_session_tokens_are_rejected(database: Database, tamper: str) -> None:
    signer = SessionSigner(b"server-secret", "password", database)
    version, expires, session_id, signature = signer.issue().split(".")
    forged = {
        "payload": f"{version}.{int(expires) + 1000}.{session_id}.{signature}",
        "signature": f"{version}.{expires}.{session_id}.{signature[:-2]}AA",
        "garbage": "v1.not.a.token",
        "empty": "",
        "none": None,
        "long": "v1." + "9" * 300 + ".x.y",
    }[tamper]
    assert not signer.verify(forged)


def test_a_token_from_another_password_or_server_is_rejected(database: Database) -> None:
    token = SessionSigner(b"server-secret", "old password", database).issue()
    assert not SessionSigner(b"server-secret", "new password", database).verify(token)
    assert not SessionSigner(b"another-secret", "old password", database).verify(token)
    assert SessionSigner(b"server-secret", "old password", database).verify(token)


def test_sign_out_revokes_the_session_across_restarts(database: Database, data_dir: Path) -> None:
    signer = SessionSigner.open(database, data_dir, "password")
    kept, ended = signer.issue(), signer.issue()
    signer.revoke(ended)
    signer.revoke("not a token")
    assert signer.verify(kept) and not signer.verify(ended)
    restarted = SessionSigner.open(database, data_dir, "password")
    assert restarted.verify(kept) and not restarted.verify(ended)


# -- login rate limiting ------------------------------------------------------


def test_five_failures_lock_a_client_out_for_the_window() -> None:
    clock = Clock()
    limiter = LoginRateLimiter(clock=clock)
    for _ in range(LOGIN_MAX_FAILURES - 1):
        limiter.record_failure("10.0.0.1")
        clock.now += 1
    assert limiter.retry_after("10.0.0.1") == 0
    limiter.record_failure("10.0.0.1")
    assert 0 < limiter.retry_after("10.0.0.1") <= 300
    assert limiter.retry_after("10.0.0.2") == 0
    clock.now += 297
    assert limiter.retry_after("10.0.0.1") == 0


def test_a_successful_sign_in_clears_the_count() -> None:
    limiter = LoginRateLimiter(clock=Clock())
    for _ in range(LOGIN_MAX_FAILURES):
        limiter.record_failure("client")
    limiter.reset("client")
    assert limiter.retry_after("client") == 0


# -- host and origin ----------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("localhost:8000", ("localhost", "8000")),
        ("LocalHost", ("localhost", None)),
        ("127.0.0.1:80", ("127.0.0.1", "80")),
        ("[::1]:8000", ("::1", "8000")),
        ("[::1]", ("::1", None)),
        ("example.com.", ("example.com", None)),
    ],
)
def test_split_host_port(header: str, expected: tuple) -> None:
    assert split_host_port(header) == expected


@pytest.mark.parametrize("header", ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LOCALHOST."])
def test_loopback_hosts_always_pass(header: str) -> None:
    assert host_allowed(header, ())


@pytest.mark.parametrize("header", [None, "", "evil.example", "localhost.evil.example", "127.0.0.1.evil.example:8000"])
def test_other_hosts_need_to_be_listed(header: str) -> None:
    assert not host_allowed(header, ())


def test_listed_hosts_suffixes_and_wildcard() -> None:
    assert host_allowed("research.example.com:8443", ("research.example.com",))
    assert host_allowed("a.lan", (".lan",)) and host_allowed("lan", (".lan",))
    assert not host_allowed("evillan", (".lan",))
    assert host_allowed("anything.example", ("*",))


@pytest.mark.parametrize(
    ("origin", "host", "base_url", "expected"),
    [
        ("http://localhost:8000", "localhost:8000", None, True),
        ("http://localhost", "localhost", None, True),
        ("http://localhost:8000", "localhost:9000", None, False),
        ("http://127.0.0.1:8000", "localhost:8000", None, False),
        ("https://evil.example", "localhost:8000", None, False),
        ("null", "localhost:8000", None, False),
        ("file://", "localhost:8000", None, False),
        ("https://research.example.com", "127.0.0.1:8000", "https://research.example.com", True),
        ("http://research.example.com", "127.0.0.1:8000", "https://research.example.com", False),
        ("https://research.example.com", "research.example.com", None, True),
        ("https://research.example.com:8443", "research.example.com:8443", None, True),
        ("http://localhost:8000", None, None, False),
    ],
)
def test_origin_must_be_this_server(origin: str, host: str, base_url: str, expected: bool) -> None:
    assert origin_allowed(origin, host, base_url) is expected
