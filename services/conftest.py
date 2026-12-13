"""Root test isolation fixtures for backend suites (services/api + services/workers).

Ensures `pytest` behavior is completely independent of developer `.env` keys
and `ALLOW_MOCK_ENGINES` settings: every test starts with empty provider API
keys, `allow_mock_engines=False`, and deterministic `judge_mode='rules'`. Tests
that need mock engines or fake keys opt in explicitly via `monkeypatch`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from services.api.app.config import settings

_PROVIDER_ATTRS = (
    "openai_api_key",
    "gemini_api_key",
    "perplexity_api_key",
    "xai_api_key",
    "anthropic_api_key",
    "google_aio_api_key",
    "pagespeed_api_key",
)

_PROVIDER_ENV_VARS = tuple(attr.upper() for attr in _PROVIDER_ATTRS)


@pytest.fixture(autouse=True)
def _isolate_provider_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Reset provider API keys & mock flags around every test so `.env` never leaks."""
    saved_attrs = {attr: getattr(settings, attr) for attr in _PROVIDER_ATTRS}
    saved_mock = settings.allow_mock_engines
    saved_judge = settings.judge_mode
    saved_env = {var: os.environ.get(var) for var in (*_PROVIDER_ENV_VARS, "ALLOW_MOCK_ENGINES")}

    for attr in _PROVIDER_ATTRS:
        monkeypatch.setattr(settings, attr, "")
    monkeypatch.setattr(settings, "allow_mock_engines", False)
    monkeypatch.setattr(settings, "judge_mode", "rules")

    for var in _PROVIDER_ENV_VARS:
        monkeypatch.setenv(var, "")
    monkeypatch.setenv("ALLOW_MOCK_ENGINES", "false")

    try:
        yield
    finally:
        for attr, val in saved_attrs.items():
            setattr(settings, attr, val)
        settings.allow_mock_engines = saved_mock
        settings.judge_mode = saved_judge
        for var, val in saved_env.items():
            if val is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = val
