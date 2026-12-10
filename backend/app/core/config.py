from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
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
        url = self.DATABASE_URL.strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [host.strip() for host in self.TRUSTED_HOSTS.split(",") if host.strip()]

    @property
    def allow_demo_seed(self) -> bool:
        return self.ALLOW_DEMO_SEED.strip().lower() == "true"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "production"

    @property
    def allow_public_demo_login(self) -> bool:
        raw = self.ALLOW_PUBLIC_DEMO_LOGIN.strip().lower()
        if raw in ("true", "1", "yes"):
            return True
        if raw in ("false", "0", "no"):
            return False
        return not self.is_production

    @property
    def effective_rate_limit_storage_uri(self) -> str:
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
        return self.ENVIRONMENT == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
