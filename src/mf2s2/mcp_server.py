from __future__ import annotations

from typing import Annotated, Any, Iterable

from datetime import datetime
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
from pydantic import Field
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware, MiddlewareContext

from .config import AppConfig
from .metricflow import build_metricflow_project
from .supersonic import SupersonicClient
from .supersonic.importer import SupersonicImporter


def _format_http_error(exc: httpx.HTTPError) -> list[str]:
    """格式化 HTTP 异常为可读诊断信息。

    Args:
        exc: httpx 抛出的异常。

    Returns:
        诊断信息行列表。
    """
    details: list[str] = [f"异常: {type(exc).__name__}: {exc}"]
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        request = response.request
        details.append(f"HTTP {response.status_code} {response.reason_phrase}")
        details.append(f"请求: {request.method} {request.url}")
        if response.text:
            details.append(f"响应: {response.text[:2000]}")
    elif isinstance(exc, httpx.RequestError):
        request = exc.request
        details.append(f"请求失败: {request.method} {request.url}")
    return details


def _is_http_url(value: str) -> bool:
    """判断是否为 http/https URL。

    Args:
        value: 输入字符串。

    Returns:
        是否为 http/https URL。
    """
    lowered = value.strip().lower()
    return lowered.startswith("http://") or lowered.startswith("https://")


def _pick_text(source: dict[str, Any], keys: Iterable[str]) -> str:
    """从字典中按优先级选择非空字符串。

    Args:
        source: 源字典。
        keys: 候选键列表。

    Returns:
        匹配到的字符串，未命中则返回空字符串。
    """
    for key in keys:
        value = source.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _sanitize_segment(value: str, fallback: str) -> str:
    """清理路径片段，替换非法字符并提供兜底值。

    Args:
        value: 原始片段。
        fallback: 兜底片段。

    Returns:
        清理后的片段。
    """
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    cleaned = cleaned.strip("._-")
    return cleaned or fallback


def _sanitize_filename(value: str) -> str:
    """清理文件名，去除非法字符。

    Args:
        value: 原始文件名。

    Returns:
        清理后的文件名。
    """
    value = value.strip()
    if not value:
        return "downloaded_file"
    value = Path(value).name
    return re.sub(r'[<>:"/\\\\|?*]+', "_", value)


def _filename_from_content_disposition(value: str) -> str | None:
    """从 Content-Disposition 解析文件名。

    Args:
        value: Content-Disposition 头部值。

    Returns:
        解析到的文件名，失败返回 None。
    """
    if not value:
        return None
    segments = [segment.strip() for segment in value.split(";") if segment.strip()]
    for segment in segments:
        lower = segment.lower()
        if lower.startswith("filename*="):
            raw = segment.split("=", 1)[1].strip().strip("\"'")
            if "''" in raw:
                raw = raw.split("''", 1)[1]
                raw = unquote(raw)
            return _sanitize_filename(raw)
    for segment in segments:
        lower = segment.lower()
        if lower.startswith("filename="):
            raw = segment.split("=", 1)[1].strip().strip("\"'")
            return _sanitize_filename(raw)
    return None


def _resolve_filename(url: str, headers: httpx.Headers) -> str:
    """根据响应头和 URL 解析文件名。

    Args:
        url: 请求 URL。
        headers: 响应头。

    Returns:
        文件名。
    """
    filename = _filename_from_content_disposition(headers.get("content-disposition", ""))
    if filename:
        return filename
    path = urlparse(url).path
    name = Path(path).name
    if name:
        return _sanitize_filename(name)
    return "downloaded_file"


def _load_manifest_json(path: Path) -> dict[str, Any]:
    """加载 manifest.json 内容。

    Args:
        path: manifest.json 路径。

    Returns:
        解析后的字典。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolError(f"manifest.json 解析失败: {exc}") from exc
    if not isinstance(data, dict):
        raise ToolError("manifest.json 顶层必须是对象")
    return data


def _extract_project_version(manifest: dict[str, Any], manifest_path: Path) -> tuple[str, str]:
    """从 manifest 提取项目名与版本号。

    Args:
        manifest: manifest.json 内容。
        manifest_path: manifest.json 路径。

    Returns:
        (project, version)。
    """
    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    project_raw = _pick_text(metadata, ("project_name", "project", "name", "project_id"))
    if not project_raw:
        project_raw = manifest_path.parent.name
    version_raw = _pick_text(
        metadata,
        ("project_version", "version", "dbt_version", "manifest_schema_version", "semantic_manifest_version"),
    )
    project = _sanitize_segment(project_raw, "unknown_project")
    version = _sanitize_segment(version_raw or "unknown_version", "unknown_version")
    return project, version


def _build_inbox_paths(
    inbox_root: Path,
    date_stamp: str,
    project: str,
    version: str,
) -> tuple[Path, Path, Path, Path]:
    """构建归档目录路径。

    Args:
        inbox_root: 归档根目录。
        date_stamp: 日期字符串（YYYYMMDD）。
        project: 项目标识。
        version: 版本标识。

    Returns:
        (base_dir, manifest_dir, semantic_manifest_dir, design_doc_dir)。
    """
    base_dir = inbox_root / date_stamp / project / version
    return (
        base_dir,
        base_dir / "manifest",
        base_dir / "semantic_manifest",
        base_dir / "design_doc",
    )


def _move_with_overwrite(source: Path, target: Path) -> None:
    """移动文件并覆盖已有目标文件。

    Args:
        source: 源文件路径。
        target: 目标文件路径。
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    shutil.move(str(source), str(target))


def _download_with_retry(
    url: str,
    dest_dir: Path,
    timeout_s: float,
    attempts: int = 3,
    sleep_s: float = 30.0,
) -> Path:
    """下载文件并按固定次数重试。

    Args:
        url: 下载 URL。
        dest_dir: 目标目录。
        timeout_s: 请求超时秒数。
        attempts: 最大重试次数。
        sleep_s: 重试间隔秒数。

    Returns:
        下载后的文件路径。
    """
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = httpx.get(url, follow_redirects=True, timeout=timeout_s)
            response.raise_for_status()
            filename = _resolve_filename(url, response.headers)
            dest_dir.mkdir(parents=True, exist_ok=True)
            target_path = dest_dir / filename
            target_path.write_bytes(response.content)
            return target_path
        except Exception as exc:
            last_exc = exc
            if attempt < attempts:
                time.sleep(sleep_s)
                continue
    if last_exc is None:
        raise ToolError(f"下载失败: {url}")
    lines = [
        f"下载失败: {url}",
        f"重试次数: {attempts}",
        f"最后错误: {type(last_exc).__name__}: {last_exc}",
    ]
    if isinstance(last_exc, httpx.HTTPError):
        lines.extend(_format_http_error(last_exc))
    raise ToolError("\n".join(line for line in lines if line)) from last_exc


def _ensure_local_file(path: str, label: str) -> Path:
    """确保输入为本地文件路径。"""
    if _is_http_url(path):
        raise ToolError("import_local 仅支持本地路径，URL 请使用 import_remote。")
    local_path = Path(path)
    if not local_path.exists():
        raise ToolError(f"{label} 路径不存在: {path}")
    if not local_path.is_file():
        raise ToolError(f"{label} 不是文件: {path}")
    return local_path


class ApiKeyAuth(Middleware):
    """API Key 鉴权中间件。"""

    def __init__(self, api_key: str, header_name: str) -> None:
        self._api_key = api_key
        self._header_name = header_name

    async def on_call_tool(self, context: MiddlewareContext, call_next):  # type: ignore[override]
        if not self._api_key:
            raise ToolError("API key 未配置。请设置 MF2S2_API_KEY。")

        headers = {k.lower(): v for k, v in (get_http_headers() or {}).items()}
        header_name = self._header_name.lower()
        provided = headers.get(header_name)
        if not provided:
            auth_header = headers.get("authorization", "")
            if auth_header.lower().startswith("bearer "):
                provided = auth_header[7:]

        if provided != self._api_key:
            raise ToolError("API key 无效。")

        return await call_next(context)


def build_mcp_server(config: AppConfig) -> FastMCP:
    mcp = FastMCP(name="mf2s2")
    mcp.add_middleware(ApiKeyAuth(config.api_key, config.api_key_header))

    def _raise_tool_error(action: str, exc: Exception, extra: Iterable[str] | None = None) -> None:
        if isinstance(exc, ToolError):
            raise exc

        lines = [f"{action} 失败: {type(exc).__name__}: {exc}"]
        if isinstance(exc, httpx.HTTPError):
            lines.extend(_format_http_error(exc))
        if extra:
            lines.extend(extra)
        raise ToolError("\n".join(line for line in lines if line))

    def _append_diag(diags: list[str], label: str, value: Any | None = None) -> None:
        if value is None:
            line = label
        else:
            line = f"{label}: {value}"
        if len(line) > 500:
            line = line[:500] + "..."
        if len(diags) < 50:
            diags.append(line)

    def build_supersonic() -> SupersonicClient:
        return SupersonicClient(
            base_url=config.supersonic_base_url,
            api_key="",
            api_key_header="x-api-key",
            metric_path=config.supersonic_metric_path,
            login_key=config.supersonic_login_key,
            dbt_target=config.dbt_target,
            db_hex_key=config.supersonic_db_hex_key,
            timeout_s=config.timeout_s,
        )

    def _import_from_manifest_paths(
        manifest_path: Path,
        semantic_manifest_path: Path,
        diagnostics: list[str],
        client: SupersonicClient | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """从 manifest.json 与 semantic_manifest.json 路径执行导入。"""
        own_client = client is None
        client = client or build_supersonic()
        try:
            importer = SupersonicImporter(client)
            _append_diag(diagnostics, "阶段", "Supersonic 登录")
            importer.login(config.supersonic_username, config.supersonic_password)
            _append_diag(diagnostics, "阶段", "读取 manifest/semantic_manifest")
            project = build_metricflow_project(manifest_path, semantic_manifest_path)
            _append_diag(diagnostics, "工程名称", project.name)
            _append_diag(diagnostics, "语义模型数量", len(project.semantic_models))
            _append_diag(diagnostics, "指标数量", len(project.metrics))
            _append_diag(diagnostics, "saved_queries 数量", len(project.saved_queries))
            _append_diag(diagnostics, "time_spines 数量", len(project.time_spines))
            _append_diag(diagnostics, "阶段", "导入 Supersonic")
            summary = importer.import_project(project)
            _append_diag(diagnostics, "导入完成", summary.__dict__)
            return project, summary.__dict__
        finally:
            if own_client:
                client.close()

    def _import_local_files(
        manifest_path: Path,
        semantic_manifest_path: Path,
        diagnostics: list[str],
    ) -> dict[str, Any]:
        if not config.supersonic_base_url:
            raise ToolError("MF2S2_SUPERSONIC_BASE_URL 未配置。")
        _append_diag(diagnostics, "阶段", "初始化 Supersonic 客户端")
        _, summary = _import_from_manifest_paths(
            manifest_path,
            semantic_manifest_path,
            diagnostics,
        )
        return {"summary": summary}

    def _prepare_remote_files(
        manifest_url: str,
        semantic_manifest_url: str,
        design_doc_url: str,
        diagnostics: list[str],
    ) -> tuple[Path, Path, Path]:
        """下载并归档远程文件。

        Args:
            manifest_url: manifest.json 的 URL。
            semantic_manifest_url: semantic_manifest.json 的 URL。
            design_doc_url: 指标体系设计文档 URL。
            diagnostics: 诊断信息容器。

        Returns:
            (manifest_path, semantic_manifest_path, design_doc_path)。
        """
        if not _is_http_url(manifest_url):
            raise ToolError("manifest_url 必须是 http/https URL。")
        if not _is_http_url(semantic_manifest_url):
            raise ToolError("semantic_manifest_url 必须是 http/https URL。")
        if not _is_http_url(design_doc_url):
            raise ToolError("design_doc_url 必须是 http/https URL。")

        temp_root = Path(config.temp_dir) if config.temp_dir else Path(tempfile.mkdtemp())
        temp_root.mkdir(parents=True, exist_ok=True)
        _append_diag(diagnostics, "临时目录", temp_root)

        manifest_temp = _download_with_retry(manifest_url, temp_root, config.timeout_s)
        _append_diag(diagnostics, "manifest 下载", manifest_temp)
        semantic_temp = _download_with_retry(
            semantic_manifest_url,
            temp_root,
            config.timeout_s,
        )
        _append_diag(diagnostics, "semantic_manifest 下载", semantic_temp)
        manifest_data = _load_manifest_json(manifest_temp)
        project, version = _extract_project_version(manifest_data, manifest_temp)

        date_stamp = datetime.now().strftime("%Y%m%d")
        inbox_root = Path(config.inbox_dir)
        base_dir, manifest_dir, semantic_dir, design_dir = _build_inbox_paths(
            inbox_root,
            date_stamp,
            project,
            version,
        )
        _append_diag(diagnostics, "归档根目录", base_dir)
        _append_diag(diagnostics, "归档项目", project)
        _append_diag(diagnostics, "归档版本", version)

        manifest_target = manifest_dir / manifest_temp.name
        _move_with_overwrite(manifest_temp, manifest_target)
        semantic_target = semantic_dir / semantic_temp.name
        _move_with_overwrite(semantic_temp, semantic_target)
        design_target = _download_with_retry(design_doc_url, design_dir, config.timeout_s)
        _append_diag(diagnostics, "设计文档下载", design_target)

        return manifest_target, semantic_target, design_target

    @mcp.tool
    def ping() -> dict[str, Any]:
        """简要介绍:
        - 健康检查，确认 MCP 服务可用。

        详细描述:
        - 返回固定的 `{"status": "ok"}`，用于探测连通性与鉴权是否通过。

        流程:
        1. 通过 API Key 鉴权（如配置）。
        2. 返回健康状态。

        注意事项:
        - 仅用于连通性检查，不包含业务校验。
        - 鉴权失败会返回 ToolError。

        示例:
        - 调用 `ping` → 返回 `{"status": "ok"}`
        """
        return {"status": "ok"}

    @mcp.tool
    def import_local(
        manifest_path: Annotated[
            str,
            Field(
                description=(
                    "manifest.json 文件路径（仅本地路径）。示例: `target/manifest.json`。"
                )
            ),
        ],
        semantic_manifest_path: Annotated[
            str,
            Field(
                description=(
                    "semantic_manifest.json 文件路径（仅本地路径）。"
                )
            ),
        ],
    ) -> dict[str, Any]:
        """简要介绍:
        - 从本地 manifest.json 与 semantic_manifest.json 导入 Supersonic。

        详细描述:
        - 读取 manifest.json 与 semantic_manifest.json 后登录 Supersonic，
          解析语义模型、指标、saved_queries、time_spines 并执行导入，返回导入汇总。

        流程:
        1. 检查 Supersonic 连接与鉴权配置。
        2. 登录 Supersonic。
        3. 读取 manifest.json 与 semantic_manifest.json。
        4. 导入 Supersonic 并返回 summary。

        注意事项:
        - 仅支持本地文件路径，不支持 URL。
        - 需要配置 `MF2S2_SUPERSONIC_BASE_URL` 与登录账号密码。

        示例:
        - `manifest_path`: `target/manifest.json`
        - `semantic_manifest_path`: `target/semantic_manifest.json`
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "manifest_path", manifest_path)
        _append_diag(diagnostics, "semantic_manifest_path", semantic_manifest_path)
        try:
            local_manifest = _ensure_local_file(manifest_path, "manifest_path")
            local_semantic = _ensure_local_file(
                semantic_manifest_path,
                "semantic_manifest_path",
            )
            return _import_local_files(
                local_manifest,
                local_semantic,
                diagnostics,
            )
        except Exception as exc:
            _raise_tool_error(
                "Supersonic 导入",
                exc,
                [
                    "请确认 Supersonic 地址与认证配置正确。",
                    *diagnostics,
                ],
            )
        raise AssertionError("unreachable")

    @mcp.tool
    def import_remote(
        manifest_url: Annotated[
            str,
            Field(
                description=(
                    "manifest.json 文件的 URL（http/https）。"
                )
            ),
        ],
        semantic_manifest_url: Annotated[
            str,
            Field(
                description=(
                    "semantic_manifest.json 文件的 URL（http/https）。"
                )
            ),
        ],
        design_doc_url: Annotated[
            str,
            Field(
                description=(
                    "指标体系设计文档的 URL（http/https）。"
                )
            ),
        ],
    ) -> dict[str, Any]:
        """简要介绍:
        - 下载 manifest.json 与 semantic_manifest.json 及指标体系设计文档，并导入 Supersonic。

        详细描述:
        - 下载并归档 manifest.json、semantic_manifest.json 与设计文档，
          解析双清单后登录 Supersonic 执行导入。

        流程:
        1. 下载 manifest.json、semantic_manifest.json 与设计文档，按日期/项目/版本归档。
        2. 登录 Supersonic 并导入。

        注意事项:
        - 参数必须为 http/https URL。
        - 归档目录可通过 `MF2S2_INBOX_DIR` 指定。

        示例:
        - `manifest_url`: `https://.../manifest.json`
        - `semantic_manifest_url`: `https://.../semantic_manifest.json`
        - `design_doc_url`: `https://.../design_doc.pdf`
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "manifest_url", manifest_url)
        _append_diag(diagnostics, "semantic_manifest_url", semantic_manifest_url)
        _append_diag(diagnostics, "design_doc_url", design_doc_url)
        try:
            manifest_path, semantic_manifest_path, design_doc_path = _prepare_remote_files(
                manifest_url,
                semantic_manifest_url,
                design_doc_url,
                diagnostics,
            )
            result = _import_local_files(
                manifest_path,
                semantic_manifest_path,
                diagnostics,
            )
            return {
                **result,
                "manifest_path": str(manifest_path),
                "semantic_manifest_path": str(semantic_manifest_path),
                "design_doc_path": str(design_doc_path),
            }
        except Exception as exc:
            _raise_tool_error(
                "远程导入",
                exc,
                [
                    "请确认 Supersonic 地址与认证配置正确。",
                    *diagnostics,
                ],
            )
        raise AssertionError("unreachable")

    return mcp


def run_server(config: AppConfig) -> None:
    mcp = build_mcp_server(config)
    mcp.run(
        transport="http",
        host=config.host,
        port=config.port,
        path=config.mcp_path,
        stateless_http=True,
    )
