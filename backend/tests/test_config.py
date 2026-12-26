import pytest

from app.config import ConfigError, load_settings

PRODUCTION = {"APP_ENV": "production", "DB_PASSWORD": "u8Jq2-real-one"}


def test_defaults_and_empty_values():
    settings = load_settings({"DB_PORT": "", "COOKIE_SECURE": ""})
    assert (settings.app_env, settings.db_port, settings.db_pool_size, settings.cookie_secure) == (
        "development", 3306, 10, True)
    assert load_settings({"PUBLIC_ORIGIN": "https://Games.Example.com/"}).public_origin == "https://games.example.com"


def test_good_production_settings():
    assert load_settings(PRODUCTION).production
    assert not load_settings({**PRODUCTION, "COOKIE_SECURE": "false", "ALLOW_INSECURE_HTTP": "true"}).cookie_secure


@pytest.mark.parametrize("changes", [
    {"DB_PASSWORD": ""},
    {"DB_PASSWORD": "change-me"},
    {"DB_PASSWORD": "ChangeMeNow"},
    {"DB_PASSWORD": "password"},
    {"COOKIE_SECURE": "false"},
])
def test_production_refusals(changes):
    with pytest.raises(ConfigError):
        load_settings({**PRODUCTION, **changes})


@pytest.mark.parametrize("env", [
    {"APP_ENV": "prod"},
    {"DB_PORT": "abc"},
    {"DB_POOL_SIZE": "0"},
    {"SESSION_DAYS": "-1"},
    {"DEMO_ENABLED": "maybe"},
    {"PUBLIC_ORIGIN": "games.example.com"},
    {"PUBLIC_ORIGIN": "https://example.com/app"},
])
def test_invalid_values(env):
    with pytest.raises(ConfigError):
        load_settings(env)
