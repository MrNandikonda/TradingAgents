"""Configuration: defaults, CT_* parsing and the refusal to start insecurely."""

from __future__ import annotations

from pathlib import Path

import pytest

from counterthesis.config import Config, ConfigError, is_loopback_host


def test_defaults_are_private_to_this_machine(tmp_path: Path) -> None:
    config = Config.from_env({"CT_DATA_DIR": str(tmp_path)})
    assert (config.host, config.port) == ("127.0.0.1", 8000)
    assert config.is_loopback and not config.auth_required and not config.allow_no_auth
    assert config.max_concurrent_runs == 2
    assert config.demo_speed == 1.0
    assert config.log_level == "info"
    assert config.db_path == tmp_path / "counterthesis.db"
    assert config.engine_dir == tmp_path / "engine"


def test_default_data_dir_is_in_the_home_directory() -> None:
    assert Config.from_env({}).data_dir == Path.home() / ".counterthesis"


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::", "example.com"])
def test_refuses_a_public_address_without_a_password(host: str) -> None:
    with pytest.raises(ConfigError) as refusal:
        Config.from_env({"CT_HOST": host})
    message = str(refusal.value)
    assert host in message
    assert "CT_PASSWORD" in message and "CT_ALLOW_NO_AUTH=1" in message and "CT_HOST=127.0.0.1" in message


def test_a_password_allows_a_public_address() -> None:
    config = Config.from_env({"CT_HOST": "0.0.0.0", "CT_PASSWORD": "correct horse battery staple"})
    assert config.auth_required and not config.is_loopback
    assert config.password == "correct horse battery staple"


def test_explicit_opt_out_allows_a_public_address_without_a_password() -> None:
    config = Config.from_env({"CT_HOST": "0.0.0.0", "CT_ALLOW_NO_AUTH": "1"})
    assert config.allow_no_auth and not config.auth_required


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.5.5.5", "[::1]"])
def test_loopback_names(host: str) -> None:
    assert is_loopback_host(host)
    assert Config(host=host).is_loopback


def test_a_blank_password_is_no_password() -> None:
    assert Config.from_env({"CT_PASSWORD": "   "}).password is None
    with pytest.raises(ConfigError):
        Config.from_env({"CT_HOST": "0.0.0.0", "CT_PASSWORD": ""})


def test_reads_every_variable(tmp_path: Path) -> None:
    config = Config.from_env({
        "CT_DATA_DIR": str(tmp_path / "d"),
        "CT_HOST": "localhost",
        "CT_PORT": "9001",
        "CT_PASSWORD": " spaced secret ",
        "CT_ALLOWED_HOSTS": "Research.Example.com, .lan ,",
        "CT_BASE_URL": "https://research.example.com/",
        "CT_MAX_CONCURRENT_RUNS": "4",
        "CT_DEMO_SPEED": "0",
        "CT_LOG_LEVEL": "DEBUG",
        "CT_ALLOW_PRIVATE_WEBHOOKS": "true",
        "CT_CHECKOUT_PRO_URL": "https://shop.example.com/pro",
        "CT_CHECKOUT_TEAM_URL": "https://shop.example.com/team",
        "CT_PRICING_URL": "https://example.com/pricing",
        "CT_SUPPORT_URL": "https://example.com/support",
    })
    assert config.port == 9001
    assert config.password == " spaced secret "
    assert config.allowed_hosts == ("research.example.com", ".lan")
    assert config.base_url == "https://research.example.com"
    assert config.max_concurrent_runs == 4
    assert config.demo_speed == 0.0
    assert config.log_level == "debug"
    assert config.allow_private_webhooks is True
    assert config.checkout_pro_url == "https://shop.example.com/pro"
    assert config.checkout_team_url == "https://shop.example.com/team"
    assert config.pricing_url == "https://example.com/pricing"
    assert config.support_url == "https://example.com/support"


def test_command_line_overrides_win_and_none_means_not_given(tmp_path: Path) -> None:
    config = Config.from_env({"CT_PORT": "9001", "CT_HOST": "localhost"}, port=9100, host=None, data_dir=tmp_path)
    assert (config.host, config.port, config.data_dir) == ("localhost", 9100, tmp_path)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CT_PORT", "eighty"),
        ("CT_PORT", "70000"),
        ("CT_MAX_CONCURRENT_RUNS", "0"),
        ("CT_MAX_CONCURRENT_RUNS", "99"),
        ("CT_DEMO_SPEED", "-1"),
        ("CT_DEMO_SPEED", "fast"),
        ("CT_LOG_LEVEL", "chatty"),
        ("CT_ALLOW_NO_AUTH", "maybe"),
        ("CT_BASE_URL", "research.example.com"),
        ("CT_PRICING_URL", "javascript:alert(1)"),
    ],
)
def test_bad_values_name_the_variable(name: str, value: str) -> None:
    with pytest.raises(ConfigError) as refusal:
        Config.from_env({name: value})
    assert name in str(refusal.value)


def test_the_environment_is_read_when_no_mapping_is_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CT_PORT", "8123")
    config = Config.from_env()
    assert (config.data_dir, config.port) == (tmp_path, 8123)
