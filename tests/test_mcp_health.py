from __future__ import annotations

import pytest

from mf2s2.config import AppConfig, load_config
from mf2s2.mcp_server import collect_mcp_health


def _config_with_supersonic() -> AppConfig:
    return load_config(
        {
            "MF2S2_SUPERSONIC_BASE_URL": "http://127.0.0.1:9080",
            "MF2S2_SUPERSONIC_USERNAME": "demo",
            "MF2S2_SUPERSONIC_PASSWORD": "secret",
        }
    )


def test_collect_mcp_health_ok() -> None:
    config = _config_with_supersonic()

    class DummyClient:
        def login(self, username: str, password: str) -> str:
            assert username == "demo"
            assert password == "secret"
            return "token"

        def list_domains(self) -> list[dict[str, object]]:
            return [{"id": 1}]

        def list_databases(self) -> list[dict[str, object]]:
            return [{"id": 100}]

    result = collect_mcp_health(config, client=DummyClient())
    assert result["status"] == "ok"
    checks = result["checks"]
    assert checks["supersonic_login"]["ok"] is True
    assert checks["supersonic_domain_api"]["ok"] is True
    assert checks["supersonic_domain_api"]["domain_count"] == 1
    assert checks["supersonic_database_access"]["ok"] is True
    assert checks["supersonic_database_access"]["database_count"] == 1


def test_collect_mcp_health_degraded_when_login_failed() -> None:
    config = _config_with_supersonic()

    class DummyClient:
        def login(self, username: str, password: str) -> str:
            raise RuntimeError("invalid credentials")

        def list_domains(self) -> list[dict[str, object]]:
            raise AssertionError("should not be called")

        def list_databases(self) -> list[dict[str, object]]:
            raise AssertionError("should not be called")

    result = collect_mcp_health(config, client=DummyClient())
    assert result["status"] == "degraded"
    checks = result["checks"]
    assert checks["supersonic_login"]["ok"] is False
    assert checks["supersonic_domain_api"]["ok"] is False
    assert checks["supersonic_database_access"]["ok"] is False


def test_collect_mcp_health_degraded_when_config_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    config = load_config({})

    monkeypatch.setattr(
        "mf2s2.mcp_server._new_supersonic_client",
        lambda _: (_ for _ in ()).throw(AssertionError("should not build client")),
    )
    result = collect_mcp_health(config)
    assert result["status"] == "degraded"
    checks = result["checks"]
    assert checks["supersonic_config"]["ok"] is False
    assert checks["supersonic_login"]["ok"] is False
