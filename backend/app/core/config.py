"""
Application settings (pydantic-settings) and production secret guard.

All configuration comes from the environment/.env (no hardcoded
secrets); get_settings is lru-cached, and validate_production_secret
fails fast on missing/weak SECRET_KEY values.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed settings; SECRET_KEY has no default and must be supplied by the deployment."""
    APP_NAME: str = "ZeroOut"
    ENVIRONMENT: str = "development"
    # No hardcoded fallback: production (and every deployment) must supply a
    # strong SECRET_KEY (>= 32 chars) via the environment / secret manager.
    # The pytest fixture in tests/conftest.py sets an explicit test-only value.
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    DATABASE_URL: str = "sqlite:///./zeroout.db"

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:8000"
    # Exact deployed hostname(s) only (comma-separated, no scheme, no
    # wildcards). On Vercel set this in Environment Variables to the
    # exact project hostname, e.g. TRUSTED_HOSTS=zeroout-promptwars.vercel.app.
    # VERCEL_URL (per-deployment previews) is deliberately NOT trusted
    # automatically; add a preview hostname here explicitly if needed.
    TRUSTED_HOSTS: str = "localhost,127.0.0.1"

    # Demo seeding is disabled by default in production. Set explicitly to
    # "true" only for local development / demo deployments.
    ALLOW_DEMO_SEED: str = "false"
    # Public (unauthenticated) demo-login is separate from seeding:
    # unset = False in production / True elsewhere (see property below).
    ALLOW_PUBLIC_DEMO_LOGIN: str = ""
    REDIS_URL: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    # slowapi storage: memory:// in local dev/test, e.g. redis://... in prod.
    RATE_LIMIT_STORAGE_URI: str = "memory://"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    DEFAULT_PLANNING_PERIOD_DAYS: int = 30
    DEFAULT_REVIEW_PERIOD_DAYS: int = 7

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def normalized_database_url(self) -> str:
        """Rewrite legacy postgres:// URLs to the psycopg3 PostgreSQL dialect."""
        url = self.DATABASE_URL.strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def cors_origins_list(self) -> list[str]:
        """Comma-split CORS allow-list (exact origins only)."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        """Comma-split TrustedHost allow-list (exact hostnames only)."""
        return [host.strip() for host in self.TRUSTED_HOSTS.split(",") if host.strip()]

    @property
    def allow_demo_seed(self) -> bool:
        """True only when ALLOW_DEMO_SEED is explicitly 'true'."""
        return self.ALLOW_DEMO_SEED.strip().lower() == "true"

    @property
    def is_production(self) -> bool:
        """True when ENVIRONMENT is exactly 'production'."""
        return self.ENVIRONMENT.strip().lower() == "production"

    @property
    def allow_public_demo_login(self) -> bool:
        """Public demo-login opt-in: unset means False in production, True elsewhere."""
        raw = self.ALLOW_PUBLIC_DEMO_LOGIN.strip().lower()
        if raw in ("true", "1", "yes"):
            return True
        if raw in ("false", "0", "no"):
            return False
        return not self.is_production

    @property
    def effective_rate_limit_storage_uri(self) -> str:
        """Configured rate-limit storage, falling back to REDIS_URL, then memory:// (dev only)."""
        configured = self.RATE_LIMIT_STORAGE_URI.strip()
        if configured and configured != "memory://":
            return configured
        redis = self.REDIS_URL.strip()
        if redis:
            return redis
        return configured or "memory://"

    @property
    def demo_roles(self) -> list[str]:
        """Roles issuable via unauthenticated POST /api/auth/demo-login.

        Production never issues privileged roles unauthenticated: at most
        facility_manager/procurement_officer when ALLOW_PUBLIC_DEMO_LOGIN
        is explicitly true. Non-production keeps all four demo roles.
        """
        if self.is_production:
            if self.allow_public_demo_login:
                return ["facility_manager", "procurement_officer"]
            return []
        if self.allow_demo_seed or self.allow_public_demo_login:
            return ["network_admin", "system_admin", "facility_manager", "procurement_officer"]
        return []

    @property
    def cookie_secure(self) -> bool:
        """Auth cookies are Secure exactly in production."""
        return self.ENVIRONMENT == "production"


@lru_cache
def get_settings() -> Settings:
    """Process-wide cached Settings instance."""
    return Settings()


_WEAK_SECRET_SUBSTRINGS = (
    "dev-insecure",
    "replace-with",
    "changeme",
    "change-in-production",
    "your-secret",
    "placeholder",
    "example",
    "secret-key-min",
)


def validate_production_secret(cfg: Settings) -> None:
    """Fail fast on a missing/default/placeholder/short/low-entropy SECRET_KEY.

    There is no hardcoded fallback secret. In production the secret must be
    at least 32 characters with real entropy and no placeholder marker;
    outside production a SECRET must still be supplied (tests set an
    explicit test-only secret via the environment in conftest.py).
    """
    secret = cfg.SECRET_KEY or ""
    if len(secret) < 32:
        raise RuntimeError(
            "SECRET_KEY environment variable is required in all environments (>= 32 characters); "
            "set a random secret (the test suite sets an explicit test-only value)."
        )
    if cfg.ENVIRONMENT != "production":
        return
    normalized = secret.lower().replace("_", "-")
    weak = (
        len(secret) < 32
        or len(set(secret)) < 10
        or any(marker in normalized for marker in _WEAK_SECRET_SUBSTRINGS)
    )
    if weak:
        raise RuntimeError(
            "Refusing to start in production with a default, placeholder, short, "
            "or low-entropy SECRET_KEY; set a random SECRET_KEY of at least "
            "32 characters with high entropy."
        )
