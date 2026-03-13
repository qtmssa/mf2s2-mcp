from __future__ import annotations

import mf2s2.cli as cli


def test_main_defaults_to_serve_when_no_args(monkeypatch) -> None:
    started = {"value": False}

    monkeypatch.setattr(cli, "_cmd_serve", lambda: started.__setitem__("value", True) or 0)
    monkeypatch.setattr(cli.sys, "argv", ["mf2s2"])

    assert cli.main() == 0
    assert started["value"] is True
