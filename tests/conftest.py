"""Shared test settings."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated_api_settings(monkeypatch: pytest.MonkeyPatch):
    """Login is on by default in the product. Tests that need it switch it back on."""
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "0")
    monkeypatch.delenv("INTERACTIQ_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("INTERACTIQ_SIGNUP", raising=False)
    from classroom_analytics.api import ingest, protection

    monkeypatch.setattr(ingest, "MIN_FREE_BYTES", 0)  # a nearly full development disk must not fail the tests
    protection.LIMITS.clear()
    yield
    protection.LIMITS.clear()
