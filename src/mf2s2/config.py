from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def _load_env_file(path: Path) -> dict[str, str]:
    if not path.exists() or not path.is_file():
        return {}
    data: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key:
            data[key] = value
    return data


def _find_env_file() -> Path | None:
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


@dataclass(frozen=True)
class AppConfig:
    """应用配置。"""

    host: str
    port: int
    mcp_path: str
    supersonic_base_url: str
    supersonic_metric_path: str
    supersonic_login_key: str
    supersonic_db_hex_key: str
    dbt_target: str
    supersonic_username: str
    supersonic_password: str
    api_key: str
    api_key_header: str
    timeout_s: float
    temp_dir: str | None
    inbox_dir: str


def load_config(env: dict[str, str] | None = None) -> AppConfig:
    """从环境变量加载配置。

    Args:
        env: 可注入的环境变量字典，用于测试。

    Returns:
        AppConfig: 配置对象。
    """

    if env is None:
        file_env = {}
        env_path = _find_env_file()
        if env_path:
            file_env = _load_env_file(env_path)
        source = {**file_env, **os.environ}
    else:
        source = env
    host = source.get("MF2S2_HOST", "127.0.0.1")
    port = int(source.get("MF2S2_PORT", "8000"))
    mcp_path = source.get("MF2S2_MCP_PATH", "/mcp")
    supersonic_base_url = source.get("MF2S2_SUPERSONIC_BASE_URL", "").rstrip("/")
    supersonic_metric_path = source.get("MF2S2_SUPERSONIC_METRIC_PATH", "/api/v1/metric/")
    supersonic_login_key = source.get("MF2S2_SUPERSONIC_LOGIN_KEY", "supersonic@2024")
    supersonic_db_hex_key = source.get(
        "MF2S2_SUPERSONIC_DB_HEX_KEY",
        "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    )
    dbt_target = source.get("MF2S2_DBT_TARGET", "").strip()
    supersonic_username = source.get("MF2S2_SUPERSONIC_USERNAME", "")
    supersonic_password = source.get("MF2S2_SUPERSONIC_PASSWORD", "")
    api_key = source.get("MF2S2_API_KEY", "")
    api_key_header = source.get("MF2S2_API_KEY_HEADER", "x-api-key").lower()
    timeout_s = float(source.get("MF2S2_TIMEOUT_S", "30"))
    temp_dir = source.get("MF2S2_TEMP_DIR")
    inbox_dir = source.get("MF2S2_INBOX_DIR", "").strip()
    if not inbox_dir:
        inbox_dir = str(Path.cwd() / "mf2s2_inbox")

    return AppConfig(
        host=host,
        port=port,
        mcp_path=mcp_path,
        supersonic_base_url=supersonic_base_url,
        supersonic_metric_path=supersonic_metric_path,
        supersonic_login_key=supersonic_login_key,
        supersonic_db_hex_key=supersonic_db_hex_key,
        dbt_target=dbt_target,
        supersonic_username=supersonic_username,
        supersonic_password=supersonic_password,
        api_key=api_key,
        api_key_header=api_key_header,
        timeout_s=timeout_s,
        temp_dir=temp_dir,
        inbox_dir=inbox_dir,
    )
