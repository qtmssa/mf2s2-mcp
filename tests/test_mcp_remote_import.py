from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from fastmcp.exceptions import ToolError
from mf2s2.mcp_server import (
    _build_inbox_paths,
    _download_with_retry,
    _ensure_local_file,
    _extract_project_version,
)


def test_build_inbox_paths() -> None:
    """验证归档目录路径结构。

    Args:
        None.

    Returns:
        None.
    """
    base = Path("inbox")
    base_dir, manifest_dir, semantic_dir, design_dir = _build_inbox_paths(
        base,
        "20260221",
        "proj",
        "1.0.0",
    )
    assert base_dir.as_posix().endswith("inbox/20260221/proj/1.0.0")
    assert manifest_dir == base_dir / "manifest"
    assert semantic_dir == base_dir / "semantic_manifest"
    assert design_dir == base_dir / "design_doc"


def test_extract_project_version() -> None:
    """验证项目名与版本号提取逻辑。

    Args:
        None.

    Returns:
        None.
    """
    manifest = {
        "metadata": {
            "project_name": "demo_project",
            "project_version": "v1.2.3",
        }
    }
    project, version = _extract_project_version(manifest, Path("/tmp/manifest.json"))
    assert project == "demo_project"
    assert version == "v1.2.3"


def test_ensure_local_file_rejects_url() -> None:
    """验证 import_local 拒绝 URL 输入。

    Args:
        None.

    Returns:
        None.
    """
    with pytest.raises(ToolError):
        _ensure_local_file("https://example.com/manifest.json", "manifest_path")


def test_download_with_retry_retries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """验证下载重试与最终成功写入。

    Args:
        monkeypatch: pytest 的 monkeypatch fixture。
        tmp_path: pytest 的临时目录 fixture。

    Returns:
        None.
    """
    calls = {"count": 0}

    def fake_get(url: str, *, follow_redirects: bool, timeout: float) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 3:
            raise httpx.ConnectError("boom", request=httpx.Request("GET", url))
        return httpx.Response(200, content=b"ok", request=httpx.Request("GET", url))

    monkeypatch.setattr("mf2s2.mcp_server.httpx.get", fake_get)
    monkeypatch.setattr("mf2s2.mcp_server.time.sleep", lambda _: None)

    target = _download_with_retry(
        "https://example.com/manifest.json",
        tmp_path,
        timeout_s=1.0,
        attempts=3,
        sleep_s=0.0,
    )

    assert target.exists()
    assert target.name == "manifest.json"
    assert target.read_bytes() == b"ok"
    assert calls["count"] == 3
