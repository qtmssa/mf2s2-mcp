from __future__ import annotations

import pytest

import mf2s2.cli as cli
from mf2s2.config import AppConfig, load_config


def _build_config() -> AppConfig:
    return load_config(
        {
            "MF2S2_SUPERSONIC_BASE_URL": "http://127.0.0.1:9080",
            "MF2S2_SUPERSONIC_USERNAME": "demo",
            "MF2S2_SUPERSONIC_PASSWORD": "secret",
        }
    )


def test_serve_validates_supersonic_and_starts_server(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _build_config()
    calls: list[str] = []

    class DummyClient:
        def __init__(self, **_: object) -> None:
            pass

        def login(self, username: str, password: str) -> str:
            calls.append(f"login:{username}:{password}")
            return "token"

        def list_domains(self) -> list[dict[str, object]]:
            calls.append("list_domains")
            return []

        def close(self) -> None:
            calls.append("close")

    started = {"value": False}
    monkeypatch.setattr(cli, "load_config", lambda: config)
    monkeypatch.setattr(cli, "SupersonicClient", DummyClient)
    monkeypatch.setattr(cli, "_run_server", lambda _: started.__setitem__("value", True))

    assert cli._cmd_serve() == 0
    output = capsys.readouterr().out
    assert started["value"] is True
    assert calls == ["login:demo:secret", "list_domains", "close"]
    assert "正在校验 Supersonic 连接..." in output
    assert "Supersonic 登录校验成功。" in output
    assert "Supersonic API 访问校验成功。" in output
    assert "预检通过，正在启动 MCP 服务:" in output


def test_serve_exits_gracefully_on_ctrl_c(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _build_config()
    calls: list[str] = []

    class DummyClient:
        def __init__(self, **_: object) -> None:
            pass

        def login(self, username: str, password: str) -> str:
            calls.append(f"login:{username}:{password}")
            return "token"

        def list_domains(self) -> list[dict[str, object]]:
            calls.append("list_domains")
            return []

        def close(self) -> None:
            calls.append("close")

    def _raise_keyboard_interrupt(_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "load_config", lambda: config)
    monkeypatch.setattr(cli, "SupersonicClient", DummyClient)
    monkeypatch.setattr(cli, "_run_server", _raise_keyboard_interrupt)

    assert cli._cmd_serve() == 0
    output = capsys.readouterr().out
    assert calls == ["login:demo:secret", "list_domains", "close"]
    assert "预检通过，正在启动 MCP 服务:" in output
    assert "收到 Ctrl+C，正在退出。" in output


def test_serve_exits_when_supersonic_api_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _build_config()
    calls: list[str] = []

    class DummyClient:
        def __init__(self, **_: object) -> None:
            pass

        def login(self, username: str, password: str) -> str:
            calls.append(f"login:{username}:{password}")
            return "token"

        def list_domains(self) -> list[dict[str, object]]:
            calls.append("list_domains")
            raise RuntimeError("api down")

        def close(self) -> None:
            calls.append("close")

    started = {"value": False}
    monkeypatch.setattr(cli, "load_config", lambda: config)
    monkeypatch.setattr(cli, "SupersonicClient", DummyClient)
    monkeypatch.setattr(cli, "_run_server", lambda _: started.__setitem__("value", True))

    with pytest.raises(SystemExit, match="Supersonic API 访问校验失败"):
        cli._cmd_serve()

    output = capsys.readouterr().out
    assert started["value"] is False
    assert calls == ["login:demo:secret", "list_domains", "close"]
    assert "正在校验 Supersonic 连接..." in output
    assert "Supersonic 登录校验成功。" in output
