"""Auth email redirects must target the public app, not a local default."""

from classroom_analytics.api.auth import auth_redirect_url


def test_auth_redirect_uses_public_base_url(monkeypatch) -> None:
    monkeypatch.delenv("INTERACTIQ_AUTH_REDIRECT_URL", raising=False)
    monkeypatch.setenv("INTERACTIQ_PUBLIC_BASE_URL", "https://caribbean-specifies-vast-sentence.trycloudflare.com")
    assert auth_redirect_url() == "https://caribbean-specifies-vast-sentence.trycloudflare.com/auth/callback"


def test_auth_redirect_explicit_override(monkeypatch) -> None:
    monkeypatch.setenv("INTERACTIQ_AUTH_REDIRECT_URL", "https://example.test/auth/callback")
    monkeypatch.setenv("INTERACTIQ_PUBLIC_BASE_URL", "https://caribbean-specifies-vast-sentence.trycloudflare.com")
    assert auth_redirect_url() == "https://example.test/auth/callback"
