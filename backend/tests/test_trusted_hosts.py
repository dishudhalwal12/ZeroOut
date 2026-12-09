"""Deploy-coherence proofs: render.yaml declares TRUSTED_HOSTS and the
production TrustedHostMiddleware contract accepts only listed hosts."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.testclient import TestClient

from app.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_render_yaml_declares_trusted_hosts_and_admin_bootstrap():
    text = (REPO_ROOT / "render.yaml").read_text()
    assert "TRUSTED_HOSTS" in text
    assert "sync: false" in text
    assert "ADMIN_EMAIL" in text
    assert "ADMIN_PASSWORD" in text
    assert "ENVIRONMENT" in text
    assert "production" in text


def test_trusted_host_middleware_accepts_only_listed_host():
    settings = Settings(
        ENVIRONMENT="production",
        TRUSTED_HOSTS="zeroout.example.com",
        SECRET_KEY="zeroout-test-only-secret-key-0123456789abcdef-XYZ!",
    )
    assert settings.trusted_hosts_list == ["zeroout.example.com"]

    app = FastAPI()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)

    @app.get("/health")
    def health():
        return {"status": "healthy"}

    client = TestClient(app, raise_server_exceptions=False)
    ok = client.get("/health", headers={"Host": "zeroout.example.com"})
    assert ok.status_code == 200
    bad = client.get("/health", headers={"Host": "evil.example.com"})
    assert bad.status_code == 400
