"""Shared pytest fixtures that prevent CI hangs when API keys are absent."""

import os
from unittest.mock import MagicMock, patch

import pytest

# pytest-postgresql is a soft dependency: tests marked `integration` that
# require Postgres should only run when the test extra is installed.  When
# absent, importing the factories raises ImportError and we skip the fixture
# so unit tests still run on a vanilla environment.
try:
    from pytest_postgresql import factories as _pg_factories  # noqa: F401

    postgresql_proc = _pg_factories.postgresql_proc(port=None)
    postgresql = _pg_factories.postgresql("postgresql_proc")
    _PG_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on test environment
    _PG_AVAILABLE = False


def pytest_configure(config):
    for marker in ("unit", "integration", "smoke"):
        config.addinivalue_line("markers", f"{marker}: {marker}-level tests")


_API_KEY_ENV_VARS = (
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
    "ANTHROPIC_API_KEY",
    "XAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "DASHSCOPE_API_KEY",
    "ZHIPU_API_KEY",
    "OPENROUTER_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "ALPHA_VANTAGE_API_KEY",
)


@pytest.fixture(autouse=True)
def _dummy_api_keys(monkeypatch):
    for env_var in _API_KEY_ENV_VARS:
        monkeypatch.setenv(env_var, os.environ.get(env_var, "placeholder"))


@pytest.fixture()
def mock_llm_client():
    client = MagicMock()
    client.get_llm.return_value = MagicMock()
    with patch(
        "tradingagents.llm_clients.factory.create_llm_client",
        return_value=client,
    ):
        yield client


@pytest.fixture
def pg_dsn(request, monkeypatch):
    """Yield a DSN pointing at a fresh test DB; sets ``SOLITON_POSTGRES_DSN``.

    Tests that need Postgres should depend on this fixture; the shim's
    ``resolve_dsn()`` then picks up the test instance with no boilerplate.
    Skips the test if pytest-postgresql is not installed.
    """
    if not _PG_AVAILABLE:
        pytest.skip("pytest-postgresql is not installed; install the 'test' extra")
    conn = request.getfixturevalue("postgresql")
    info = conn.info
    dsn = f"postgresql://{info.user}@{info.host}:{info.port}/{info.dbname}"
    monkeypatch.setenv("SOLITON_POSTGRES_DSN", dsn)
    return dsn
