"""Settings from environment variables, checked once at startup."""
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

# A password containing one of these was copied from an example file, not chosen.
PLACEHOLDER_PARTS = ("changeme", "change-me", "change_me", "placeholder", "replace")
PLACEHOLDERS = {"password", "secret", "cs348_pass", "gametracker"}


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "gametracker"
    db_user: str = "gametracker"
    db_password: str = ""
    db_pool_size: int = 10
    cookie_secure: bool = True
    allow_insecure_http: bool = False
    session_days: int = 30
    registration_enabled: bool = True
    demo_enabled: bool = True
    public_origin: str = ""
    data_dir: str = "/data"
    load_sample_users: bool = True

    @property
    def production(self):
        return self.app_env == "production"


def load_settings(env=None):
    env = os.environ if env is None else env
    defaults = Settings()

    # An empty variable means "not set": Compose passes ${X:-} through as "".
    def text(name, default):
        return env.get(name) or default

    def number(name, default, low, high):
        raw = text(name, str(default))
        if not raw.isdecimal() or not low <= int(raw) <= high:
            raise ConfigError(f"{name} must be a whole number from {low} to {high}, not {raw!r}")
        return int(raw)

    def flag(name, default):
        raw = text(name, "true" if default else "false").strip().lower()
        if raw not in ("true", "false", "1", "0", "yes", "no"):
            raise ConfigError(f"{name} must be true or false, not {raw!r}")
        return raw in ("true", "1", "yes")

    origin = text("PUBLIC_ORIGIN", "").rstrip("/").lower()
    if origin:
        parts = urlsplit(origin)
        if parts.scheme not in ("http", "https") or not parts.netloc or origin != f"{parts.scheme}://{parts.netloc}":
            raise ConfigError("PUBLIC_ORIGIN must look like https://games.example.com, with no path")

    s = Settings(
        # A typo such as "prod" must not silently run without the production checks.
        app_env=text("APP_ENV", defaults.app_env).strip().lower(),
        db_host=text("DB_HOST", defaults.db_host),
        db_port=number("DB_PORT", defaults.db_port, 1, 65535),
        db_name=text("DB_NAME", defaults.db_name),
        db_user=text("DB_USER", defaults.db_user),
        db_password=text("DB_PASSWORD", ""),
        db_pool_size=number("DB_POOL_SIZE", defaults.db_pool_size, 1, 100),
        cookie_secure=flag("COOKIE_SECURE", defaults.cookie_secure),
        allow_insecure_http=flag("ALLOW_INSECURE_HTTP", defaults.allow_insecure_http),
        session_days=number("SESSION_DAYS", defaults.session_days, 1, 3650),
        registration_enabled=flag("REGISTRATION_ENABLED", defaults.registration_enabled),
        demo_enabled=flag("DEMO_ENABLED", defaults.demo_enabled),
        public_origin=origin,
        data_dir=text("DATA_DIR", defaults.data_dir),
        load_sample_users=flag("LOAD_SAMPLE_USERS", defaults.load_sample_users),
    )
    if s.app_env not in ("development", "production"):
        raise ConfigError(f"APP_ENV must be development or production, not {s.app_env!r}")
    if s.production:
        password = s.db_password.lower()
        if not password or password in PLACEHOLDERS or any(p in password for p in PLACEHOLDER_PARTS):
            raise ConfigError("DB_PASSWORD is empty or a placeholder; set a real password for production")
        if not s.cookie_secure and not s.allow_insecure_http:
            raise ConfigError("COOKIE_SECURE=false is refused in production unless ALLOW_INSECURE_HTTP=true")
    return s
