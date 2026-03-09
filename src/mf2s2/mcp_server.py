from __future__ import annotations

from typing import Annotated, Any, Callable, Iterable
from typing import Annotated, Any, Callable, Iterable

from datetime import datetime
from difflib import SequenceMatcher
from difflib import SequenceMatcher
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse
from zipfile import BadZipFile, ZipFile
from zipfile import BadZipFile, ZipFile

import httpx
import yaml
import yaml
from pydantic import Field
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware, MiddlewareContext

from .config import AppConfig
from .compare import compare_import_files
from .mapping import biz_name
from .import_validation import (
    format_validation_tool_error,
    validate_dataset_naming_for_import,
    validate_project_for_import,
)
from .metricflow import MetricFlowProject, build_metricflow_project
from .supersonic import SupersonicClient
from .supersonic.exporter import SupersonicExporter
from .supersonic.importer import SupersonicImporter, build_dataset_plan
from .supersonic.ref_migration import (
    ReferenceRollbackState,
    migrate_supersonic_references,
    rollback_supersonic_references,
)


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


def _require_dataset_naming_or_return_plan(
    project: MetricFlowProject,
    *,
    dataset_naming: Any,
) -> dict[str, Any] | None:
    """确保 MCP 调用方提供了数据集语义命名；若缺失则返回分组计划供调用方补全。"""
    plan = build_dataset_plan(project)
    if dataset_naming is None or dataset_naming == []:
        return {
            "status": "dataset_naming_required",
            "message": "需要由 MCP 调用方提供语义丰富的数据集命名（name/biz_name），才能继续导入。",
            "project_name": project.name,
            "dataset_plan": plan,
        }
    errors = validate_dataset_naming_for_import(plan, dataset_naming=dataset_naming)
    if errors:
        raise ToolError(format_validation_tool_error(errors))
    return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if raw.isdigit() or (raw.startswith("-") and raw[1:].isdigit()):
            try:
                return int(raw)
            except ValueError:
                return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_dataset_model_ids(dataset: dict[str, Any]) -> list[int]:
    detail = dataset.get("dataSetDetail")
    if not isinstance(detail, dict):
        return []
    configs = detail.get("dataSetModelConfigs")
    if not isinstance(configs, list):
        return []
    ids: list[int] = []
    for config in configs:
        if not isinstance(config, dict):
            continue
        model_id = _to_int(config.get("id"))
        if model_id is None:
            model_id = _to_int(config.get("modelId"))
        if model_id is not None:
            ids.append(model_id)
    return ids


def _build_dataset_signature(
    dataset: dict[str, Any],
    *,
    model_biz_by_id: dict[int, str],
) -> tuple[str, ...] | None:
    model_ids = _extract_dataset_model_ids(dataset)
    if not model_ids:
        return None
    biz_names: list[str] = []
    for mid in model_ids:
        biz = model_biz_by_id.get(int(mid))
        if isinstance(biz, str) and biz.strip():
            biz_names.append(biz.strip())
    if not biz_names:
        return None
    # 用“模型 bizName 集合”作为数据集指纹，避免依赖 dataset.bizName/name（现在允许调用方自定义）。
    return tuple(sorted(set(biz_names)))


def _build_dataset_id_map_by_signature(
    *,
    old_models: list[dict[str, Any]],
    old_datasets: list[dict[str, Any]],
    new_models: list[dict[str, Any]],
    new_datasets: list[dict[str, Any]],
) -> dict[int, int]:
    """基于数据集包含的模型集合（bizName 集合）构建 old_dataset_id -> new_dataset_id 的映射。"""
    old_model_biz_by_id: dict[int, str] = {}
    for model in old_models:
        if not isinstance(model, dict):
            continue
        mid = _to_int(model.get("id"))
        biz = model.get("bizName") or model.get("name")
        if mid is None or not isinstance(biz, str) or not biz.strip():
            continue
        old_model_biz_by_id[int(mid)] = biz.strip()

    new_model_biz_by_id: dict[int, str] = {}
    for model in new_models:
        if not isinstance(model, dict):
            continue
        mid = _to_int(model.get("id"))
        biz = model.get("bizName") or model.get("name")
        if mid is None or not isinstance(biz, str) or not biz.strip():
            continue
        new_model_biz_by_id[int(mid)] = biz.strip()

    old_by_sig: dict[tuple[str, ...], int] = {}
    sig_collisions_old: set[tuple[str, ...]] = set()
    for ds in old_datasets:
        if not isinstance(ds, dict):
            continue
        ds_id = _to_int(ds.get("id"))
        if ds_id is None:
            continue
        sig = _build_dataset_signature(ds, model_biz_by_id=old_model_biz_by_id)
        if sig is None:
            continue
        if sig in old_by_sig:
            sig_collisions_old.add(sig)
        old_by_sig.setdefault(sig, int(ds_id))

    new_by_sig: dict[tuple[str, ...], int] = {}
    sig_collisions_new: set[tuple[str, ...]] = set()
    for ds in new_datasets:
        if not isinstance(ds, dict):
            continue
        ds_id = _to_int(ds.get("id"))
        if ds_id is None:
            continue
        sig = _build_dataset_signature(ds, model_biz_by_id=new_model_biz_by_id)
        if sig is None:
            continue
        if sig in new_by_sig:
            sig_collisions_new.add(sig)
        new_by_sig.setdefault(sig, int(ds_id))

    for sig in sig_collisions_old:
        old_by_sig.pop(sig, None)
    for sig in sig_collisions_new:
        new_by_sig.pop(sig, None)

    dataset_id_map: dict[int, int] = {}
    for sig, old_id in old_by_sig.items():
        new_id = new_by_sig.get(sig)
        if new_id is None:
            continue
        dataset_id_map[int(old_id)] = int(new_id)
    return dataset_id_map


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


def _load_yaml_text(content: str, label: str) -> dict[str, Any]:
    """加载 YAML 文本。"""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ToolError(f"{label} 解析失败: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ToolError(f"{label} 顶层必须是对象")
    return data


def _find_zip_member(zip_file: ZipFile, target_name: str, label: str) -> str:
    """在 ZIP 中按文件名查找成员，允许存在子目录。"""
    lowered = target_name.lower()
    candidates = [
        member
        for member in zip_file.namelist()
        if not member.endswith("/") and Path(member).name.lower() == lowered
    ]
    if not candidates:
        raise ToolError(f"dbt 项目 ZIP 缺少 {target_name}（{label}）。")
    candidates.sort(key=lambda value: (value.count("/"), len(value)))
    return candidates[0]


def _load_dbt_configs_from_zip(zip_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """从 dbt 项目 ZIP 读取 dbt_project.yml 与 profiles.yml。"""
    try:
        with ZipFile(zip_path, "r") as zip_file:
            dbt_project_member = _find_zip_member(zip_file, "dbt_project.yml", "dbt_project")
            profiles_member = _find_zip_member(zip_file, "profiles.yml", "profiles")
            try:
                dbt_project_text = zip_file.read(dbt_project_member).decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ToolError(f"dbt_project.yml 编码必须为 UTF-8: {exc}") from exc
            try:
                profiles_text = zip_file.read(profiles_member).decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ToolError(f"profiles.yml 编码必须为 UTF-8: {exc}") from exc
    except BadZipFile as exc:
        raise ToolError(f"dbt 项目 ZIP 无法解压: {zip_path}") from exc

    dbt_project = _load_yaml_text(dbt_project_text, "dbt_project.yml")
    profiles = _load_yaml_text(profiles_text, "profiles.yml")
    return dbt_project, profiles


def _inject_dbt_configs(
    project: MetricFlowProject,
    dbt_project_zip_path: Path,
) -> MetricFlowProject:
    """用 dbt ZIP 中的配置覆盖项目 dbt 信息。"""
    dbt_project, profiles = _load_dbt_configs_from_zip(dbt_project_zip_path)
    if not str(dbt_project.get("name") or "").strip():
        dbt_project = {**dbt_project, "name": project.name}
    profile_name = str(dbt_project.get("profile") or "").strip()
    if not profile_name:
        fallback_profile = str(project.dbt_project.get("profile") or "").strip()
        if fallback_profile:
            dbt_project = {**dbt_project, "profile": fallback_profile}
            profile_name = fallback_profile
    if profile_name and profile_name not in profiles:
        raise ToolError(
            f"profiles.yml 缺少 dbt_project.yml 中声明的 profile: {profile_name}"
        )

    return MetricFlowProject(
        root=project.root,
        name=project.name,
        dbt_project=dbt_project,
        profiles=profiles,
        semantic_models=project.semantic_models,
        metrics=project.metrics,
        saved_queries=project.saved_queries,
        project_configuration=project.project_configuration,
        time_spines=project.time_spines,
        source_files=project.source_files,
        manifest=project.manifest,
    )


def _collect_dict_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        return [item for item in raw.values() if isinstance(item, dict)]
    return []


def _build_metricflow_project_relaxed(
    manifest_path: Path,
    semantic_manifest_path: Path,
) -> MetricFlowProject:
    """宽松构建 MetricFlowProject，用于回退恢复时兜底。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    semantic_manifest = json.loads(semantic_manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("manifest.json 顶层必须是对象")
    if not isinstance(semantic_manifest, dict):
        raise ValueError("semantic_manifest.json 顶层必须是对象")

    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    project_name = str(metadata.get("project_name") or manifest_path.parent.name)
    profile_name = str(metadata.get("profile_name") or metadata.get("profile") or "").strip()

    semantic_models = _collect_dict_items(semantic_manifest.get("semantic_models"))
    metrics = _collect_dict_items(semantic_manifest.get("metrics"))
    saved_queries = _collect_dict_items(semantic_manifest.get("saved_queries"))

    project_configuration = semantic_manifest.get("project_configuration")
    if not isinstance(project_configuration, dict):
        project_configuration = {}

    time_spines: list[dict[str, Any]] = []
    project_conf = semantic_manifest.get("project_configuration")
    if isinstance(project_conf, dict):
        time_spines = _collect_dict_items(project_conf.get("time_spines"))
    if not time_spines:
        time_spines = _collect_dict_items(semantic_manifest.get("time_spines"))

    database = str(metadata.get("target_database") or metadata.get("database") or "")
    schema = str(metadata.get("target_schema") or metadata.get("schema") or "")
    adapter_type = str(metadata.get("adapter_type") or "postgres")
    target_name = str(metadata.get("target_name") or "default")
    resolved_profile = profile_name or project_name
    profiles: dict[str, Any] = {
        resolved_profile: {
            "target": target_name,
            "outputs": {
                target_name: {
                    "type": adapter_type,
                    "database": database,
                    "schema": schema,
                    "name": resolved_profile,
                }
            },
        }
    }

    dbt_project: dict[str, Any] = {"name": project_name}
    if profile_name:
        dbt_project["profile"] = profile_name

    return MetricFlowProject(
        root=manifest_path.parent,
        name=project_name,
        dbt_project=dbt_project,
        profiles=profiles,
        semantic_models=semantic_models,
        metrics=metrics,
        saved_queries=saved_queries,
        project_configuration=project_configuration,
        time_spines=time_spines,
        source_files=[],
    )


def _looks_like_dbt_manifest_payload(payload: dict[str, Any]) -> bool:
    """判断 manifest.json 是否看起来像 dbt 的 manifest.json。"""
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    dbt_version = metadata.get("dbt_version")
    dbt_schema_version = metadata.get("dbt_schema_version")
    if isinstance(dbt_version, str) and dbt_version.strip() and isinstance(dbt_schema_version, str) and dbt_schema_version.strip():
        return True
    nodes = payload.get("nodes")
    if isinstance(nodes, dict) and nodes:
        return True
    return False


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
) -> tuple[Path, Path, Path, Path, Path]:
) -> tuple[Path, Path, Path, Path, Path]:
    """构建归档目录路径。

    Args:
        inbox_root: 归档根目录。
        date_stamp: 日期字符串（YYYYMMDD）。
        project: 项目标识。
        version: 版本标识。

    Returns:
        (base_dir, manifest_dir, semantic_manifest_dir, design_doc_dir, dbt_project_dir)。
        (base_dir, manifest_dir, semantic_manifest_dir, design_doc_dir, dbt_project_dir)。
    """
    base_dir = inbox_root / date_stamp / project / version
    return (
        base_dir,
        base_dir / "manifest",
        base_dir / "semantic_manifest",
        base_dir / "design_doc",
        base_dir / "dbt_project",
        base_dir / "dbt_project",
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


def _make_temp_dir(root: str | None, prefix: str) -> Path:
    base = Path(root) if root else None
    if base:
        base.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=prefix, dir=base))
    return Path(tempfile.mkdtemp(prefix=prefix))


def _snapshot_project_key(project_name: str) -> str:
    """将项目名转换为快照目录安全片段。"""
    cleaned = re.sub(r'[<>:"/\\\\|?*]+', "_", project_name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._-")
    return cleaned or "unknown_project"


def _snapshot_store_root(config: AppConfig) -> Path:
    """恢复快照存储根目录。"""
    return Path(config.inbox_dir) / "_restore_snapshots"


def _persist_restore_snapshot(
    snapshot_root: Path,
    project_name: str,
    manifest_path: Path,
    semantic_manifest_path: Path,
) -> Path:
    """将恢复快照持久化到固定目录，返回快照目录。"""
    project_dir = snapshot_root / _snapshot_project_key(project_name)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S_%f")
    target_dir = project_dir / stamp
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(manifest_path, target_dir / "manifest.json")
    shutil.copy2(semantic_manifest_path, target_dir / "semantic_manifest.json")
    snapshot_path = manifest_path.parent / "supersonic_snapshot.json"
    if snapshot_path.exists() and snapshot_path.is_file():
        shutil.copy2(snapshot_path, target_dir / "supersonic_snapshot.json")
    return target_dir


def _load_supersonic_snapshot(manifest_path: Path) -> dict[str, Any] | None:
    """读取可选的 Supersonic 关系快照 sidecar。"""
    snapshot_path = manifest_path.parent / "supersonic_snapshot.json"
    if not snapshot_path.exists():
        return None
    try:
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ToolError(f"supersonic_snapshot.json 解析失败: {snapshot_path} | {exc}") from exc
    if not isinstance(payload, dict):
        raise ToolError(f"supersonic_snapshot.json 顶层必须为对象: {snapshot_path}")
    return payload


def _resolve_restore_snapshot_paths(
    snapshot_root: Path,
    project_name: str,
    snapshot_dir: str | None = None,
) -> tuple[Path, Path, Path]:
    """解析恢复快照目录及双清单路径。"""
    if snapshot_dir:
        target_dir = Path(snapshot_dir).expanduser()
    else:
        project_dir = snapshot_root / _snapshot_project_key(project_name)
        if not project_dir.exists() or not project_dir.is_dir():
            raise ToolError(f"未找到项目 `{project_name}` 的恢复快照目录: {project_dir}")
        candidates = sorted(
            [item for item in project_dir.iterdir() if item.is_dir()],
            key=lambda item: item.name,
            reverse=True,
        )
        if not candidates:
            raise ToolError(f"项目 `{project_name}` 暂无可用恢复快照。")
        target_dir = candidates[0]

    manifest_path = target_dir / "manifest.json"
    semantic_path = target_dir / "semantic_manifest.json"
    if not manifest_path.exists():
        raise ToolError(f"恢复快照缺少 manifest.json: {manifest_path}")
    if not semantic_path.exists():
        raise ToolError(f"恢复快照缺少 semantic_manifest.json: {semantic_path}")
    return target_dir, manifest_path, semantic_path


_NONSTANDARD_NAME_CHARS_RE = re.compile(r"[()（）]")


def _collect_nonstandard_import_warnings(project: MetricFlowProject) -> list[str]:
    """收集导入前的非常规路径告警。"""
    warnings: list[str] = []

    identifier_conflicts: list[str] = []
    forbidden_name_hits = 0

    for model in project.semantic_models:
        if not isinstance(model, dict):
            continue
        model_name = str(model.get("name") or "")
        if _NONSTANDARD_NAME_CHARS_RE.search(model_name):
            forbidden_name_hits += 1

        dimension_names = {
            str(dimension.get("name") or "")
            for dimension in (model.get("dimensions") or [])
            if isinstance(dimension, dict) and str(dimension.get("name") or "")
        }
        entity_names = {
            str(entity.get("expr") or entity.get("name") or "")
            for entity in (model.get("entities") or [])
            if isinstance(entity, dict) and str(entity.get("expr") or entity.get("name") or "")
        }
        for name in sorted(dimension_names & entity_names):
            identifier_conflicts.append(f"{model_name}.{name}" if model_name else name)

        for section in ("dimensions", "measures"):
            for item in (model.get(section) or []):
                if not isinstance(item, dict):
                    continue
                display = str(
                    item.get("display_name")
                    or item.get("label")
                    or item.get("friendly_name")
                    or item.get("displayName")
                    or item.get("title")
                    or item.get("name")
                    or ""
                )
                if display and _NONSTANDARD_NAME_CHARS_RE.search(display):
                    forbidden_name_hits += 1

    for metric in project.metrics:
        if not isinstance(metric, dict):
            continue
        display = str(
            metric.get("display_name")
            or metric.get("label")
            or metric.get("friendly_name")
            or metric.get("displayName")
            or metric.get("title")
            or metric.get("name")
            or ""
        )
        if display and _NONSTANDARD_NAME_CHARS_RE.search(display):
            forbidden_name_hits += 1

    if identifier_conflicts:
        preview = "、".join(identifier_conflicts[:3])
        if len(identifier_conflicts) > 3:
            preview = f"{preview} 等 {len(identifier_conflicts)} 处"
        warnings.append(
            "检测到 entity 与 dimension 同名字段（"
            f"{preview}），将跳过对应 identifier 以避免重复维度名冲突。"
        )
    if forbidden_name_hits > 0:
        warnings.append(
            f"检测到 {forbidden_name_hits} 处名称包含 Supersonic 禁止字符（中英文括号），导入时将自动清洗显示名。"
        )

    return warnings


def _new_supersonic_client(config: AppConfig) -> SupersonicClient:
    return SupersonicClient(
        base_url=config.supersonic_base_url,
        api_key="",
        api_key_header="x-api-key",
        metric_path=config.supersonic_metric_path,
        login_key=config.supersonic_login_key,
        db_hex_key=config.supersonic_db_hex_key,
        timeout_s=config.timeout_s,
    )


def _format_health_error(exc: Exception) -> str:
    line = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, httpx.HTTPError):
        details = _format_http_error(exc)
        if len(details) > 1:
            line = f"{line} | {details[1]}"
    return line


def collect_mcp_health(
    config: AppConfig,
    client: SupersonicClient | None = None,
) -> dict[str, Any]:
    """采集 MCP 健康状态。

    Args:
        config: 应用配置。
        client: 可注入 Supersonic 客户端（测试时使用）。

    Returns:
        健康状态字典。
    """
    checks: dict[str, dict[str, Any]] = {
        "mcp_service": {"ok": True, "message": "MCP 服务运行中"},
    }

    missing: list[str] = []
    if not config.supersonic_base_url:
        missing.append("MF2S2_SUPERSONIC_BASE_URL")
    if not config.supersonic_username:
        missing.append("MF2S2_SUPERSONIC_USERNAME")
    if not config.supersonic_password:
        missing.append("MF2S2_SUPERSONIC_PASSWORD")

    if missing:
        checks["supersonic_config"] = {
            "ok": False,
            "message": f"缺少配置: {', '.join(missing)}",
        }
        checks["supersonic_login"] = {
            "ok": False,
            "message": "已跳过：Supersonic 配置不完整",
        }
        checks["supersonic_domain_api"] = {
            "ok": False,
            "message": "已跳过：登录未通过",
        }
        checks["supersonic_database_access"] = {
            "ok": False,
            "message": "已跳过：登录未通过",
        }
        return {
            "status": "degraded",
            "checks": checks,
        }

    checks["supersonic_config"] = {"ok": True, "message": "配置完整"}

    own_client = client is None
    supersonic_client = client or _new_supersonic_client(config)
    try:
        login_ok = False
        try:
            supersonic_client.login(
                config.supersonic_username,
                config.supersonic_password,
            )
            login_ok = True
            checks["supersonic_login"] = {"ok": True, "message": "登录成功"}
        except Exception as exc:
            checks["supersonic_login"] = {
                "ok": False,
                "message": _format_health_error(exc),
            }

        if login_ok:
            try:
                domains = supersonic_client.list_domains()
                checks["supersonic_domain_api"] = {
                    "ok": True,
                    "message": "域接口可访问",
                    "domain_count": len(domains),
                }
            except Exception as exc:
                checks["supersonic_domain_api"] = {
                    "ok": False,
                    "message": _format_health_error(exc),
                }

            try:
                databases = supersonic_client.list_databases()
                checks["supersonic_database_access"] = {
                    "ok": True,
                    "message": "数据库接口可访问",
                    "database_count": len(databases),
                }
            except Exception as exc:
                checks["supersonic_database_access"] = {
                    "ok": False,
                    "message": _format_health_error(exc),
                }
        else:
            checks["supersonic_domain_api"] = {
                "ok": False,
                "message": "已跳过：登录未通过",
            }
            checks["supersonic_database_access"] = {
                "ok": False,
                "message": "已跳过：登录未通过",
            }
    finally:
        if own_client:
            supersonic_client.close()

    overall_ok = all(item.get("ok") is True for item in checks.values())
    return {
        "status": "ok" if overall_ok else "degraded",
        "checks": checks,
    }


def _normalize_name_key(value: str) -> str:
    return value.strip().lower()


def _normalize_loose_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _normalize_name_key(value))


def _project_signature_keys(project: Any) -> tuple[set[str], set[str]]:
    model_keys: set[str] = set()
    metric_keys: set[str] = set()
    for item in getattr(project, "semantic_models", []) or []:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get("name") or "").strip()
        if raw_name:
            model_keys.add(biz_name(raw_name))
    for item in getattr(project, "metrics", []) or []:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get("name") or "").strip()
        if raw_name:
            metric_keys.add(biz_name(raw_name))
    return model_keys, metric_keys


def _domain_signature_keys(
    client: SupersonicClient,
    domain_id: int,
) -> tuple[set[str], set[str]]:
    model_keys: set[str] = set()
    metric_keys: set[str] = set()

    models = client.list_models(domain_id)
    for model in models:
        if not isinstance(model, dict):
            continue
        model_name = model.get("bizName") or model.get("name")
        if isinstance(model_name, str) and model_name:
            model_keys.add(biz_name(model_name))
        model_id = model.get("id")
        if model_id is None:
            continue
        metrics = client.list_metrics(int(model_id))
        for metric in metrics:
            if not isinstance(metric, dict):
                continue
            metric_name = metric.get("bizName") or metric.get("name")
            if isinstance(metric_name, str) and metric_name:
                metric_keys.add(biz_name(metric_name))
    return model_keys, metric_keys


def _overlap_ratio(left: set[str], right: set[str]) -> float:
    if not left:
        return 0.0
    return len(left & right) / len(left)


def _build_existing_project_candidates(
    project: Any,
    domains: list[dict[str, Any]],
    client: SupersonicClient,
    warn: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """分层判定已有项目候选域（strong / medium / weak）。"""
    project_name = str(getattr(project, "name", "") or "").strip()
    if not project_name:
        return []

    project_name_key = _normalize_name_key(project_name)
    project_biz_key = _normalize_name_key(biz_name(project_name))
    project_loose_key = _normalize_loose_key(project_name)
    project_model_keys, project_metric_keys = _project_signature_keys(project)

    strong_candidates: list[dict[str, Any]] = []
    for domain in domains:
        if not isinstance(domain, dict):
            continue
        name = str(domain.get("name") or "")
        biz = str(domain.get("bizName") or "")
        name_key = _normalize_name_key(name) if name else ""
        biz_key = _normalize_name_key(biz) if biz else ""
        if name_key in {project_name_key, project_biz_key} or biz_key in {project_name_key, project_biz_key}:
            strong_candidates.append(
                {
                    "domain_id": domain.get("id"),
                    "name": domain.get("name"),
                    "biz_name": domain.get("bizName"),
                    "match_level": "strong",
                    "score": 100.0,
                    "match_reason": "domain.name/domain.bizName 与 project.name 精确匹配",
                    "model_overlap": None,
                    "metric_overlap": None,
                    "name_similarity": 1.0,
                }
            )

    if strong_candidates:
        strong_candidates.sort(
            key=lambda item: (
                -(float(item.get("score") or 0)),
                str(item.get("name") or ""),
                str(item.get("biz_name") or ""),
            )
        )
        return strong_candidates

    layered_candidates: list[dict[str, Any]] = []
    for domain in domains:
        if not isinstance(domain, dict):
            continue
        domain_id_raw = domain.get("id")
        if domain_id_raw is None:
            continue
        domain_id = int(domain_id_raw)
        domain_name = str(domain.get("name") or "")
        domain_biz = str(domain.get("bizName") or "")
        name_similarity = max(
            SequenceMatcher(None, project_name_key, _normalize_name_key(domain_name)).ratio()
            if domain_name
            else 0.0,
            SequenceMatcher(None, project_name_key, _normalize_name_key(domain_biz)).ratio()
            if domain_biz
            else 0.0,
            1.0 if (_normalize_loose_key(domain_name) == project_loose_key and project_loose_key) else 0.0,
            1.0 if (_normalize_loose_key(domain_biz) == project_loose_key and project_loose_key) else 0.0,
        )

        model_overlap = 0.0
        metric_overlap = 0.0
        match_level = ""
        match_reason = ""
        score = 0.0

        try:
            domain_model_keys, domain_metric_keys = _domain_signature_keys(client, domain_id)
            model_overlap = _overlap_ratio(project_model_keys, domain_model_keys)
            metric_overlap = _overlap_ratio(project_metric_keys, domain_metric_keys)
        except Exception as exc:
            # 某个域探测失败时不阻断整体流程，回退到名称弱匹配。
            model_overlap = 0.0
            metric_overlap = 0.0
            if warn is not None:
                warn(
                    "分层匹配回退为名称弱匹配："
                    f"domain_id={domain_id}, name={domain_name or domain_biz or 'unknown'}, "
                    f"error={type(exc).__name__}: {exc}"
                )

        if model_overlap >= 0.80 or metric_overlap >= 0.70:
            match_level = "medium"
            score = max(model_overlap, metric_overlap) * 100.0
            match_reason = (
                f"结构重合度命中：model_overlap={model_overlap:.2f}, "
                f"metric_overlap={metric_overlap:.2f}"
            )
        elif name_similarity >= 0.86:
            match_level = "weak"
            score = name_similarity * 100.0
            match_reason = f"名称近似命中：name_similarity={name_similarity:.2f}"

        if match_level:
            layered_candidates.append(
                {
                    "domain_id": domain_id,
                    "name": domain.get("name"),
                    "biz_name": domain.get("bizName"),
                    "match_level": match_level,
                    "score": round(score, 2),
                    "match_reason": match_reason,
                    "model_overlap": round(model_overlap, 4),
                    "metric_overlap": round(metric_overlap, 4),
                    "name_similarity": round(name_similarity, 4),
                }
            )

    level_weight = {"strong": 3, "medium": 2, "weak": 1}
    layered_candidates.sort(
        key=lambda item: (
            -level_weight.get(str(item.get("match_level") or ""), 0),
            -(float(item.get("score") or 0)),
            str(item.get("name") or ""),
            str(item.get("biz_name") or ""),
        )
    )
    return layered_candidates


def _collect_domain_impact_summary(
    client: SupersonicClient,
    domain_id: int,
) -> dict[str, int]:
    """统计覆盖导入影响范围。"""
    model_count = 0
    metric_count = 0
    dimension_count = 0
    dataset_count = 0

    models = client.list_models(domain_id)
    model_count = len(models)
    for model in models:
        if not isinstance(model, dict):
            continue
        model_id = model.get("id")
        if model_id is None:
            continue
        metrics = client.list_metrics(int(model_id))
        metric_count += len(metrics)
        dimensions = client.list_dimensions(int(model_id))
        dimension_count += len(dimensions)

    datasets = client.list_datasets(domain_id)
    dataset_count = len(datasets)
    return {
        "models": model_count,
        "metrics": metric_count,
        "dimensions": dimension_count,
        "datasets": dataset_count,
    }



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

    def _emit_console_step(flow: str, step: str, detail: Any | None = None) -> None:
        """向控制台输出流程步骤，便于运行时排查。"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] [{flow}] {step}"
        if detail is not None:
            line = f"{line} | {detail}"
        print(line, flush=True)

    def _warn_nonstandard(flow: str, diagnostics: list[str], message: str) -> None:
        """记录非常规路径告警（控制台 + diagnostics）。"""
        _emit_console_step(flow, "⚠️ 非常规路径", message)
        _append_diag(diagnostics, "告警", message)

    def _build_health_diag_lines() -> list[str]:
        try:
            health = collect_mcp_health(config)
        except Exception as exc:
            return [f"健康快照获取失败: {type(exc).__name__}: {exc}"]

        checks = health.get("checks", {})
        lines = [f"Supersonic 健康状态: {health.get('status', 'unknown')}"]
        for key in (
            "supersonic_config",
            "supersonic_login",
            "supersonic_domain_api",
            "supersonic_database_access",
        ):
            check = checks.get(key, {})
            ok = "ok" if check.get("ok") is True else "failed"
            message = str(check.get("message") or "")
            lines.append(f"- {key}: {ok} | {message}")
        return lines

    def _emit_console_step(flow: str, step: str, detail: Any | None = None) -> None:
        """向控制台输出流程步骤，便于运行时排查。"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] [{flow}] {step}"
        if detail is not None:
            line = f"{line} | {detail}"
        print(line, flush=True)

    def _warn_nonstandard(flow: str, diagnostics: list[str], message: str) -> None:
        """记录非常规路径告警（控制台 + diagnostics）。"""
        _emit_console_step(flow, "⚠️ 非常规路径", message)
        _append_diag(diagnostics, "告警", message)

    def _build_health_diag_lines() -> list[str]:
        try:
            health = collect_mcp_health(config)
        except Exception as exc:
            return [f"健康快照获取失败: {type(exc).__name__}: {exc}"]

        checks = health.get("checks", {})
        lines = [f"Supersonic 健康状态: {health.get('status', 'unknown')}"]
        for key in (
            "supersonic_config",
            "supersonic_login",
            "supersonic_domain_api",
            "supersonic_database_access",
        ):
            check = checks.get(key, {})
            ok = "ok" if check.get("ok") is True else "failed"
            message = str(check.get("message") or "")
            lines.append(f"- {key}: {ok} | {message}")
        return lines

    def build_supersonic() -> SupersonicClient:
        return _new_supersonic_client(config)

    def _delete_domain_cascade(client: SupersonicClient, domain_id: int) -> None:
        """级联删除域下对象后删除域本身。"""
        datasets = client.list_datasets(domain_id)
        for dataset in datasets:
            if not isinstance(dataset, dict):
                continue
            dataset_id = dataset.get("id")
            if dataset_id is None:
                continue
            client.delete_dataset(int(dataset_id))

        models = client.list_models(domain_id)
        for model in models:
            if not isinstance(model, dict):
                continue
            model_id = model.get("id")
            if model_id is None:
                continue
            model_id_int = int(model_id)

            metrics = client.list_metrics(model_id_int)
            for metric in metrics:
                if not isinstance(metric, dict):
                    continue
                metric_id = metric.get("id")
                if metric_id is None:
                    continue
                client.delete_metric(int(metric_id))

            dimensions = client.list_dimensions(model_id_int)
            for dimension in dimensions:
                if not isinstance(dimension, dict):
                    continue
                dimension_id = dimension.get("id")
                if dimension_id is None:
                    continue
                client.delete_dimension(int(dimension_id))

            client.delete_model(model_id_int)

        # 再次清理一次数据集，防止并发/延迟生成。
        datasets_after = client.list_datasets(domain_id)
        for dataset in datasets_after:
            if not isinstance(dataset, dict):
                continue
            dataset_id = dataset.get("id")
            if dataset_id is None:
                continue
            client.delete_dataset(int(dataset_id))

        client.delete_domain(domain_id)
        return _new_supersonic_client(config)

    def _delete_domain_cascade(client: SupersonicClient, domain_id: int) -> None:
        """级联删除域下对象后删除域本身。"""
        datasets = client.list_datasets(domain_id)
        for dataset in datasets:
            if not isinstance(dataset, dict):
                continue
            dataset_id = dataset.get("id")
            if dataset_id is None:
                continue
            client.delete_dataset(int(dataset_id))

        models = client.list_models(domain_id)
        for model in models:
            if not isinstance(model, dict):
                continue
            model_id = model.get("id")
            if model_id is None:
                continue
            model_id_int = int(model_id)

            metrics = client.list_metrics(model_id_int)
            for metric in metrics:
                if not isinstance(metric, dict):
                    continue
                metric_id = metric.get("id")
                if metric_id is None:
                    continue
                client.delete_metric(int(metric_id))

            dimensions = client.list_dimensions(model_id_int)
            for dimension in dimensions:
                if not isinstance(dimension, dict):
                    continue
                dimension_id = dimension.get("id")
                if dimension_id is None:
                    continue
                client.delete_dimension(int(dimension_id))

            client.delete_model(model_id_int)

        # 再次清理一次数据集，防止并发/延迟生成。
        datasets_after = client.list_datasets(domain_id)
        for dataset in datasets_after:
            if not isinstance(dataset, dict):
                continue
            dataset_id = dataset.get("id")
            if dataset_id is None:
                continue
            client.delete_dataset(int(dataset_id))

        client.delete_domain(domain_id)

    def _import_from_manifest_paths(
        manifest_path: Path,
        semantic_manifest_path: Path,
        dbt_project_zip_path: Path | None,
        dbt_project_zip_path: Path | None,
        diagnostics: list[str],
        client: SupersonicClient | None = None,
        trace_label: str = "import_local",
        overwrite_mode: str = "force",
        dataset_naming: list[dict[str, Any]] | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """从 manifest.json 与 semantic_manifest.json 路径执行导入。"""
        own_client = client is None
        client = client or build_supersonic()
        try:
            importer = SupersonicImporter(client)
            exporter = SupersonicExporter(client)
            _emit_console_step(trace_label, "S2 登录 Supersonic")
            exporter = SupersonicExporter(client)
            _emit_console_step(trace_label, "S2 登录 Supersonic")
            _append_diag(diagnostics, "阶段", "Supersonic 登录")
            importer.login(config.supersonic_username, config.supersonic_password)
            _emit_console_step(trace_label, "S3 读取 manifest/semantic_manifest")
            _emit_console_step(trace_label, "S3 读取 manifest/semantic_manifest")
            _append_diag(diagnostics, "阶段", "读取 manifest/semantic_manifest")
            project = build_metricflow_project(manifest_path, semantic_manifest_path)
            snapshot = _load_supersonic_snapshot(manifest_path)
            if snapshot is not None:
                _append_diag(
                    diagnostics,
                    "supersonic_snapshot_path",
                    manifest_path.parent / "supersonic_snapshot.json",
                )
            if dbt_project_zip_path is not None:
                project = _inject_dbt_configs(project, dbt_project_zip_path)
                _append_diag(diagnostics, "dbt_project_zip_path", dbt_project_zip_path)
            snapshot = _load_supersonic_snapshot(manifest_path)
            if snapshot is not None:
                _append_diag(
                    diagnostics,
                    "supersonic_snapshot_path",
                    manifest_path.parent / "supersonic_snapshot.json",
                )
            if dbt_project_zip_path is not None:
                project = _inject_dbt_configs(project, dbt_project_zip_path)
                _append_diag(diagnostics, "dbt_project_zip_path", dbt_project_zip_path)
            _append_diag(diagnostics, "工程名称", project.name)
            _append_diag(diagnostics, "语义模型数量", len(project.semantic_models))
            _append_diag(diagnostics, "指标数量", len(project.metrics))
            _append_diag(diagnostics, "saved_queries 数量", len(project.saved_queries))
            _append_diag(diagnostics, "time_spines 数量", len(project.time_spines))
            _append_diag(diagnostics, "覆盖模式", overwrite_mode)

            _emit_console_step(trace_label, "S3.0 导入前校验")
            _append_diag(diagnostics, "阶段", "导入前校验")
            validation_errors = validate_project_for_import(project)
            if validation_errors:
                _emit_console_step(
                    trace_label,
                    "S3.0.1 校验失败",
                    f"errors={len(validation_errors)}",
                )
                raise ToolError(format_validation_tool_error(validation_errors))

            enforce_dataset_naming = trace_label in {"import_local", "import_remote"}
            dataset_plan: list[dict[str, Any]] = []
            if enforce_dataset_naming:
                dataset_plan = build_dataset_plan(project)
                _append_diag(diagnostics, "dataset_count", len(dataset_plan))

            for warning in _collect_nonstandard_import_warnings(project):
                _warn_nonstandard(trace_label, diagnostics, warning)
            _emit_console_step(
                trace_label,
                "S3.1 解析完成",
                f"project={project.name}, models={len(project.semantic_models)}, metrics={len(project.metrics)}",
            )

            _emit_console_step(trace_label, "S3.2 分层检测已存在项目（strong/medium/weak）")
            domains = client.list_domains()
            existing_candidates = _build_existing_project_candidates(
                project,
                domains,
                client,
                warn=lambda msg: _warn_nonstandard(trace_label, diagnostics, msg),
            )
            strong_candidates = [
                item for item in existing_candidates if item.get("match_level") == "strong"
            ]
            preexisting_domain_id: int | None = None
            preexisting_datasets: list[dict[str, Any]] = []
            rollback_manifest_path: Path | None = None
            rollback_semantic_manifest_path: Path | None = None
            _append_diag(diagnostics, "匹配候选数", len(existing_candidates))
            if existing_candidates:
                top = existing_candidates[0]
                _append_diag(
                    diagnostics,
                    "最佳候选",
                    (
                        f"id={top.get('domain_id')}, name={top.get('name')}, "
                        f"level={top.get('match_level')}, score={top.get('score')}"
                    ),
                )

            if overwrite_mode == "force":
                if len(strong_candidates) > 1:
                    raise ToolError(
                        "检测到多个 strong 匹配候选，无法安全覆盖。请先使用 overwrite_mode=prompt 选择目标。"
                    )
                if not strong_candidates and existing_candidates:
                    raise ToolError(
                        "存在 medium/weak 匹配候选，force 模式仅允许 strong 匹配自动覆盖。"
                        "请先使用 overwrite_mode=prompt 确认。"
                    )
                if strong_candidates:
                    domain_id = strong_candidates[0].get("domain_id")
                    if isinstance(domain_id, int):
                        preexisting_domain_id = domain_id
                        _emit_console_step(trace_label, "S3.4 覆盖前备份现有项目")
                        rollback_dir = _make_temp_dir(config.temp_dir, "mf2s2_rollback_")
                        rollback_export = exporter.export_project(
                            rollback_dir,
                            domain_name=str(strong_candidates[0].get("name") or project.name),
                        )
                        rollback_manifest_path = rollback_export.output_dir / "manifest.json"
                        rollback_semantic_manifest_path = (
                            rollback_export.output_dir / "semantic_manifest.json"
                        )
                        _append_diag(diagnostics, "回退备份目录", rollback_export.output_dir)
                        try:
                            snapshot_dir = _persist_restore_snapshot(
                                _snapshot_store_root(config),
                                project.name,
                                rollback_manifest_path,
                                rollback_semantic_manifest_path,
                            )
                            _append_diag(diagnostics, "恢复快照目录", snapshot_dir)
                            _emit_console_step(trace_label, "S3.5 保存恢复快照", snapshot_dir)
                        except Exception as snapshot_exc:
                            _warn_nonstandard(
                                trace_label,
                                diagnostics,
                                f"保存恢复快照失败：{type(snapshot_exc).__name__}: {snapshot_exc}",
                            )
                        try:
                            preexisting_datasets = client.list_datasets(preexisting_domain_id)
                            _append_diag(diagnostics, "覆盖前数据集数量", len(preexisting_datasets))
                        except Exception as dataset_exc:
                            _warn_nonstandard(
                                trace_label,
                                diagnostics,
                                f"读取覆盖前数据集失败：{type(dataset_exc).__name__}: {dataset_exc}",
                            )

            if existing_candidates and overwrite_mode == "prompt":
                selected = existing_candidates[0]
                selected_domain_id = selected.get("domain_id")
                impact_summary = {
                    "models": 0,
                    "metrics": 0,
                    "dimensions": 0,
                    "datasets": 0,
                }
                if isinstance(selected_domain_id, int):
                    impact_summary = _collect_domain_impact_summary(client, selected_domain_id)
                _append_diag(diagnostics, "覆盖影响", impact_summary)
                _emit_console_step(trace_label, "S3.3 命中候选，等待用户确认")
                return project, {
                    "status": "confirm_required",
                    "message": "检测到已存在项目候选，请确认是否覆盖。",
                    "project_name": project.name,
                    "candidate_count": len(existing_candidates),
                    "dataset_naming_required": enforce_dataset_naming
                    and (dataset_naming is None or dataset_naming == []),
                    "dataset_plan": dataset_plan,
                    "existing_project": {
                        "domain_id": selected.get("domain_id"),
                        "name": selected.get("name"),
                        "biz_name": selected.get("biz_name"),
                        "match_level": selected.get("match_level"),
                        "match_reason": selected.get("match_reason"),
                    },
                    "impact_summary": impact_summary,
                    "candidates": existing_candidates[:5],
                    "next_action": {
                        "tool": trace_label,
                        "overwrite_mode": "force",
                    },
                }

            if existing_candidates and overwrite_mode == "skip":
                selected = existing_candidates[0]
                selected_domain_id = selected.get("domain_id")
                impact_summary = {
                    "models": 0,
                    "metrics": 0,
                    "dimensions": 0,
                    "datasets": 0,
                }
                if isinstance(selected_domain_id, int):
                    impact_summary = _collect_domain_impact_summary(client, selected_domain_id)
                _emit_console_step(trace_label, "S3.3 命中候选，按 skip 跳过导入")
                return project, {
                    "status": "skipped",
                    "message": "检测到已存在项目，已按 skip 模式跳过导入。",
                    "project_name": project.name,
                    "dataset_naming_required": enforce_dataset_naming
                    and (dataset_naming is None or dataset_naming == []),
                    "dataset_plan": dataset_plan,
                    "existing_project": {
                        "domain_id": selected.get("domain_id"),
                        "name": selected.get("name"),
                        "biz_name": selected.get("biz_name"),
                        "match_level": selected.get("match_level"),
                        "match_reason": selected.get("match_reason"),
                    },
                    "impact_summary": impact_summary,
                    "candidates": existing_candidates[:5],
                }

            if enforce_dataset_naming:
                dataset_naming_gate = _require_dataset_naming_or_return_plan(
                    project,
                    dataset_naming=dataset_naming,
                )
                if dataset_naming_gate is not None:
                    dataset_naming_gate["next_action"] = {
                        "tool": trace_label,
                        "overwrite_mode": overwrite_mode,
                    }
                    return project, dataset_naming_gate

            _emit_console_step(trace_label, "S4 导入 Supersonic")
            _append_diag(diagnostics, "阶段", "导入 Supersonic")
            ref_rollback = ReferenceRollbackState()
            reference_migration: dict[str, Any] | None = None
            try:
                summary = importer.import_project(
                    project,
                    snapshot=snapshot,
                    dataset_naming=dataset_naming,
                )
                if preexisting_domain_id is not None and preexisting_datasets:
                    new_domain_id = int(summary.domain_id) if summary.domain_id is not None else preexisting_domain_id
                    _emit_console_step(trace_label, "S4.2 迁移 Supersonic 引用")
                    try:
                        old_dataset_ids: set[int] = set()
                        for item in preexisting_datasets:
                            if not isinstance(item, dict):
                                continue
                            raw_id = item.get("id")
                            if raw_id is None:
                                continue
                            old_id = int(raw_id)
                            old_dataset_ids.add(old_id)
                        new_datasets = client.list_datasets(new_domain_id)
                        old_models = client.list_models(preexisting_domain_id)
                        new_models = client.list_models(new_domain_id)
                        dataset_id_map = _build_dataset_id_map_by_signature(
                            old_models=old_models,
                            old_datasets=preexisting_datasets,
                            new_models=new_models,
                            new_datasets=new_datasets,
                        )
                        if not dataset_id_map:
                            # 兼容兜底：若 dataset signature 无法构建（接口字段缺失），回退使用 bizName/name 映射。
                            old_by_biz: dict[str, int] = {}
                            for item in preexisting_datasets:
                                if not isinstance(item, dict):
                                    continue
                                raw_id = item.get("id")
                                if raw_id is None:
                                    continue
                                old_id = int(raw_id)
                                biz = item.get("bizName") or item.get("name")
                                if isinstance(biz, str) and biz.strip():
                                    old_by_biz[biz.strip()] = old_id
                            new_by_biz: dict[str, int] = {}
                            for item in new_datasets:
                                if not isinstance(item, dict):
                                    continue
                                raw_id = item.get("id")
                                if raw_id is None:
                                    continue
                                new_id = int(raw_id)
                                biz = item.get("bizName") or item.get("name")
                                if isinstance(biz, str) and biz.strip():
                                    new_by_biz[biz.strip()] = new_id
                            dataset_id_map = {}
                            for biz, old_id in old_by_biz.items():
                                new_id = new_by_biz.get(biz)
                                if new_id is None:
                                    continue
                                dataset_id_map[old_id] = new_id
                        _append_diag(diagnostics, "dataset_id_map_size", len(dataset_id_map))
                        reference_migration = migrate_supersonic_references(
                            client,
                            old_domain_id=preexisting_domain_id,
                            new_domain_id=new_domain_id,
                            old_domain_dataset_ids=old_dataset_ids,
                            dataset_id_map=dataset_id_map,
                            rollback_state=ref_rollback,
                        )
                        _append_diag(diagnostics, "引用迁移", reference_migration)
                    except Exception as migration_exc:
                        _emit_console_step(
                            trace_label,
                            "S4.2.1 引用迁移失败，开始回退",
                            f"{type(migration_exc).__name__}: {migration_exc}",
                        )
                        try:
                            rollback_supersonic_references(client, ref_rollback)
                        except Exception as rollback_ref_exc:
                            _warn_nonstandard(
                                trace_label,
                                diagnostics,
                                f"引用迁移回退失败：{type(rollback_ref_exc).__name__}: {rollback_ref_exc}",
                            )
                        raise
            except Exception as import_exc:
                _emit_console_step(
                    trace_label,
                    "S4.1 导入失败，开始回退",
                    f"{type(import_exc).__name__}: {import_exc}",
                )
                rollback_status = "未执行"
                rollback_error = ""
                if (
                    preexisting_domain_id is not None
                    and rollback_manifest_path is not None
                    and rollback_semantic_manifest_path is not None
                    and rollback_manifest_path.exists()
                    and rollback_semantic_manifest_path.exists()
                ):
                    try:
                        manifest_payload = json.loads(
                            rollback_manifest_path.read_text(encoding="utf-8")
                        )
                        if isinstance(manifest_payload, dict) and not _looks_like_dbt_manifest_payload(manifest_payload):
                            _append_diag(diagnostics, "回退快照解析", "非 dbt manifest，使用宽松解析")
                            backup_project = _build_metricflow_project_relaxed(
                                rollback_manifest_path,
                                rollback_semantic_manifest_path,
                            )
                        else:
                            try:
                                backup_project = build_metricflow_project(
                                    rollback_manifest_path,
                                    rollback_semantic_manifest_path,
                                )
                            except Exception as parse_exc:
                                _warn_nonstandard(
                                    trace_label,
                                    diagnostics,
                                    "回退快照触发宽松解析："
                                    f"{type(parse_exc).__name__}: {parse_exc}",
                                )
                                backup_project = _build_metricflow_project_relaxed(
                                    rollback_manifest_path,
                                    rollback_semantic_manifest_path,
                                )
                        rollback_snapshot = _load_supersonic_snapshot(rollback_manifest_path)
                        importer.import_project(backup_project, snapshot=rollback_snapshot)
                        rollback_status = "已回退：恢复覆盖前项目快照"
                    except Exception as exc:
                        rollback_status = "回退失败：恢复覆盖前快照失败"
                        rollback_error = f"{type(exc).__name__}: {exc}"
                elif preexisting_domain_id is None:
                    try:
                        domains_after = client.list_domains()
                        after_candidates = _build_existing_project_candidates(
                            project,
                            domains_after,
                            client,
                        )
                        created_domain = next(
                            (
                                item
                                for item in after_candidates
                                if item.get("match_level") == "strong"
                            ),
                            None,
                        )
                        created_domain_id = (
                            int(created_domain.get("domain_id"))
                            if isinstance(created_domain, dict)
                            and isinstance(created_domain.get("domain_id"), int)
                            else None
                        )
                        if created_domain_id is not None:
                            _delete_domain_cascade(client, created_domain_id)
                            rollback_status = (
                                f"已回退：清理新建项目 domain_id={created_domain_id}"
                            )
                        else:
                            rollback_status = "无需回退：未发现新建项目"
                    except Exception as exc:
                        rollback_status = "回退失败：清理新建项目失败"
                        rollback_error = f"{type(exc).__name__}: {exc}"

                _append_diag(diagnostics, "回退状态", rollback_status)
                if rollback_error:
                    _append_diag(diagnostics, "回退异常", rollback_error)
                raise
            _emit_console_step(
                trace_label,
                "S5 导入完成",
                f"models={len(summary.model_ids)}, metrics={len(summary.metric_ids)}, dimensions={len(summary.dimension_ids)}",
            )
            _append_diag(diagnostics, "导入完成", summary.__dict__)
            _emit_console_step(trace_label, "S6 导出 Supersonic 数据用于对比")
            _append_diag(diagnostics, "阶段", "导出对比")
            export_dir = _make_temp_dir(config.temp_dir, "mf2s2_export_")
            export_result = exporter.export_project(export_dir, domain_name=project.name)
            _emit_console_step(trace_label, "S7 导出完成", export_result.output_dir)
            _append_diag(diagnostics, "导出目录", export_result.output_dir)
            _emit_console_step(trace_label, "S8 执行导入前后文件对比")
            issues = compare_import_files(
                manifest_path,
                semantic_manifest_path,
                export_result.output_dir,
            )
            if issues:
                _emit_console_step(trace_label, "S8.1 对比失败", f"issues={len(issues)}")
                lines = [f"导出对比失败，发现 {len(issues)} 处不一致。"]
                for issue in issues[:20]:
                    lines.append(f"- {issue.path}: {issue.message}")
                if len(issues) > 20:
                    lines.append(f"... 其余 {len(issues) - 20} 条已省略")
                raise ToolError("\n".join(lines))
            compare_result = {
                "status": "ok",
                "issues": [],
                "export_dir": str(export_result.output_dir),
            }
            _emit_console_step(trace_label, "S9 对比通过")
            _append_diag(diagnostics, "导出对比", "通过")
            summary_payload = summary.__dict__
            summary_payload["compare"] = compare_result
            if reference_migration is not None:
                summary_payload["reference_migration"] = reference_migration
            return project, summary_payload
        finally:
            if own_client:
                client.close()

    def _import_local_files(
        manifest_path: Path,
        semantic_manifest_path: Path,
        dbt_project_zip_path: Path | None,
        dbt_project_zip_path: Path | None,
        diagnostics: list[str],
        trace_label: str = "import_local",
        overwrite_mode: str = "force",
        dataset_naming: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not config.supersonic_base_url:
            raise ToolError("MF2S2_SUPERSONIC_BASE_URL 未配置。")
        _emit_console_step(trace_label, "S1 初始化 Supersonic 客户端")
        _emit_console_step(trace_label, "S1 初始化 Supersonic 客户端")
        _append_diag(diagnostics, "阶段", "初始化 Supersonic 客户端")
        _, summary = _import_from_manifest_paths(
            manifest_path,
            semantic_manifest_path,
            dbt_project_zip_path,
            dbt_project_zip_path,
            diagnostics,
            trace_label=trace_label,
            overwrite_mode=overwrite_mode,
            dataset_naming=dataset_naming,
        )
        if summary.get("status") in {"confirm_required", "skipped"}:
            return summary
        if summary.get("status") == "dataset_naming_required":
            return summary
        return {"summary": summary}

    def _prepare_remote_files(
        manifest_url: str,
        semantic_manifest_url: str,
        dbt_project_zip_url: str,
        dbt_project_zip_url: str,
        design_doc_url: str,
        diagnostics: list[str],
    ) -> tuple[Path, Path, Path, Path]:
    ) -> tuple[Path, Path, Path, Path]:
        """下载并归档远程文件。

        Args:
            manifest_url: manifest.json 的 URL。
            semantic_manifest_url: semantic_manifest.json 的 URL。
            dbt_project_zip_url: dbt 项目 ZIP 的 URL。
            dbt_project_zip_url: dbt 项目 ZIP 的 URL。
            design_doc_url: 指标体系设计文档 URL。
            diagnostics: 诊断信息容器。

        Returns:
            (manifest_path, semantic_manifest_path, dbt_project_zip_path, design_doc_path)。
            (manifest_path, semantic_manifest_path, dbt_project_zip_path, design_doc_path)。
        """
        if not _is_http_url(manifest_url):
            raise ToolError("manifest_url 必须是 http/https URL。")
        if not _is_http_url(semantic_manifest_url):
            raise ToolError("semantic_manifest_url 必须是 http/https URL。")
        if not _is_http_url(dbt_project_zip_url):
            raise ToolError("dbt_project_zip_url 必须是 http/https URL。")
        if not _is_http_url(dbt_project_zip_url):
            raise ToolError("dbt_project_zip_url 必须是 http/https URL。")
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
        base_dir, manifest_dir, semantic_dir, design_dir, dbt_dir = _build_inbox_paths(
        base_dir, manifest_dir, semantic_dir, design_dir, dbt_dir = _build_inbox_paths(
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
        dbt_zip_target = _download_with_retry(dbt_project_zip_url, dbt_dir, config.timeout_s)
        _append_diag(diagnostics, "dbt_project_zip 下载", dbt_zip_target)
        dbt_zip_target = _download_with_retry(dbt_project_zip_url, dbt_dir, config.timeout_s)
        _append_diag(diagnostics, "dbt_project_zip 下载", dbt_zip_target)
        design_target = _download_with_retry(design_doc_url, design_dir, config.timeout_s)
        _append_diag(diagnostics, "设计文档下载", design_target)

        return manifest_target, semantic_target, dbt_zip_target, design_target
        return manifest_target, semantic_target, dbt_zip_target, design_target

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
    def health() -> dict[str, Any]:
        """简要介绍:
        - 返回 MCP 当前健康状态（包含 Supersonic 关键链路）。

        详细描述:
        - 执行 Supersonic 配置完整性、登录、域接口访问、数据库接口访问检查，
          并返回结构化状态，便于排查环境问题。

        流程:
        1. 检查 Supersonic 必需配置。
        2. 尝试登录 Supersonic。
        3. 调用 Domain API 验证受鉴权接口可访问。
        4. 调用 Database API 验证数据库接口可访问。

        注意事项:
        - 该工具会真实访问 Supersonic 接口。
        - 返回 `status=degraded` 表示至少有一项检查失败。
        """
        return collect_mcp_health(config)

    @mcp.tool
    def health() -> dict[str, Any]:
        """简要介绍:
        - 返回 MCP 当前健康状态（包含 Supersonic 关键链路）。

        详细描述:
        - 执行 Supersonic 配置完整性、登录、域接口访问、数据库接口访问检查，
          并返回结构化状态，便于排查环境问题。

        流程:
        1. 检查 Supersonic 必需配置。
        2. 尝试登录 Supersonic。
        3. 调用 Domain API 验证受鉴权接口可访问。
        4. 调用 Database API 验证数据库接口可访问。

        注意事项:
        - 该工具会真实访问 Supersonic 接口。
        - 返回 `status=degraded` 表示至少有一项检查失败。
        """
        return collect_mcp_health(config)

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
        dbt_project_zip_path: Annotated[
            str,
            Field(
                description=(
                    "dbt 项目 ZIP 文件路径（仅本地路径，必须包含 "
                    "`dbt_project.yml` 与 `profiles.yml`）。"
                )
            ),
        ],
        overwrite_mode: Annotated[
            str,
            Field(
                description=(
                    "覆盖模式：`prompt`=检测到已存在项目时返回确认信息；"
                    "`force`=直接覆盖导入；`skip`=检测到已存在项目时跳过导入。"
                ),
            ),
        ] = "prompt",
        dataset_naming: Annotated[
            list[dict[str, Any]] | None,
            Field(
                description=(
                    "数据集命名（必须由 MCP 调用方提供，且即使只生成 1 个数据集也需要提供）。"
                    "每项包含：root_model_biz_name（与 dataset_plan 返回一致）、name（展示名）、"
                    "biz_name（SQL 标识符）、description（可选）。"
                    "若缺失会返回 status=dataset_naming_required 与 dataset_plan 供调用方补全。"
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        """简要介绍:
        - 从本地双清单与 dbt 项目 ZIP 导入 Supersonic。
        - 从本地双清单与 dbt 项目 ZIP 导入 Supersonic。

        详细描述:
        - 读取 manifest.json、semantic_manifest.json 以及 dbt 项目 ZIP 后登录 Supersonic，
          从 ZIP 中解析 `dbt_project.yml` / `profiles.yml`，再执行导入并返回导入汇总。
        - 默认两阶段确认：若检测到同名项目，先返回 `confirm_required`，需用户显式选择覆盖。
        - 读取 manifest.json、semantic_manifest.json 以及 dbt 项目 ZIP 后登录 Supersonic，
          从 ZIP 中解析 `dbt_project.yml` / `profiles.yml`，再执行导入并返回导入汇总。
        - 默认两阶段确认：若检测到同名项目，先返回 `confirm_required`，需用户显式选择覆盖。

        流程:
        1. 检查 Supersonic 连接与鉴权配置。
        2. 登录 Supersonic。
        3. 读取 manifest.json 与 semantic_manifest.json。
        4. 读取 dbt 项目 ZIP 中的 `dbt_project.yml` 与 `profiles.yml`。
        5. 检测同名项目并根据 `overwrite_mode` 执行确认/跳过/覆盖导入。
        4. 读取 dbt 项目 ZIP 中的 `dbt_project.yml` 与 `profiles.yml`。
        5. 检测同名项目并根据 `overwrite_mode` 执行确认/跳过/覆盖导入。

        注意事项:
        - 仅支持本地文件路径，不支持 URL。
        - 需要配置 `MF2S2_SUPERSONIC_BASE_URL` 与登录账号密码。

        示例:
        - `manifest_path`: `target/manifest.json`
        - `semantic_manifest_path`: `target/semantic_manifest.json`
        - `dbt_project_zip_path`: `target/dbt_project.zip`
        - `dbt_project_zip_path`: `target/dbt_project.zip`
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "manifest_path", manifest_path)
        _append_diag(diagnostics, "semantic_manifest_path", semantic_manifest_path)
        _append_diag(diagnostics, "dbt_project_zip_path", dbt_project_zip_path)
        _append_diag(diagnostics, "overwrite_mode", overwrite_mode)
        _append_diag(diagnostics, "dataset_naming_provided", bool(dataset_naming))
        _emit_console_step("import_local", "S0 接收导入请求")
        _emit_console_step("import_local", "输入文件", f"manifest={manifest_path}")
        _emit_console_step("import_local", "输入文件", f"semantic_manifest={semantic_manifest_path}")
        _emit_console_step("import_local", "输入文件", f"dbt_project_zip={dbt_project_zip_path}")
        normalized_mode = overwrite_mode.strip().lower()
        if normalized_mode not in {"prompt", "force", "skip"}:
            raise ToolError("overwrite_mode 仅支持: prompt / force / skip")
        try:
            local_manifest = _ensure_local_file(manifest_path, "manifest_path")
            local_semantic = _ensure_local_file(
                semantic_manifest_path,
                "semantic_manifest_path",
            )
            local_dbt_zip = _ensure_local_file(
                dbt_project_zip_path,
                "dbt_project_zip_path",
            )
            local_dbt_zip = _ensure_local_file(
                dbt_project_zip_path,
                "dbt_project_zip_path",
            )
            return _import_local_files(
                local_manifest,
                local_semantic,
                local_dbt_zip,
                local_dbt_zip,
                diagnostics,
                trace_label="import_local",
                overwrite_mode=normalized_mode,
                dataset_naming=dataset_naming,
            )
        except Exception as exc:
            _raise_tool_error(
                "Supersonic 导入",
                exc,
                [
                    "导入失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
                    "导入失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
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
        dbt_project_zip_url: Annotated[
            str,
            Field(
                description=(
                    "dbt 项目 ZIP 文件的 URL（http/https，ZIP 内必须包含 "
                    "`dbt_project.yml` 与 `profiles.yml`）。"
                )
            ),
        ],
        dbt_project_zip_url: Annotated[
            str,
            Field(
                description=(
                    "dbt 项目 ZIP 文件的 URL（http/https，ZIP 内必须包含 "
                    "`dbt_project.yml` 与 `profiles.yml`）。"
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
        dataset_naming: Annotated[
            list[dict[str, Any]] | None,
            Field(
                description=(
                    "数据集命名（必须由 MCP 调用方提供）。结构同 import_local.dataset_naming。"
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        """简要介绍:
        - 下载双清单、dbt 项目 ZIP 与指标体系设计文档，并导入 Supersonic。
        - 下载双清单、dbt 项目 ZIP 与指标体系设计文档，并导入 Supersonic。

        详细描述:
        - 下载并归档 manifest.json、semantic_manifest.json、dbt 项目 ZIP 与设计文档，
          从 ZIP 中解析 `dbt_project.yml` / `profiles.yml` 后执行导入。
        - 下载并归档 manifest.json、semantic_manifest.json、dbt 项目 ZIP 与设计文档，
          从 ZIP 中解析 `dbt_project.yml` / `profiles.yml` 后执行导入。

        流程:
        1. 下载双清单、dbt 项目 ZIP 与设计文档，按日期/项目/版本归档。
        1. 下载双清单、dbt 项目 ZIP 与设计文档，按日期/项目/版本归档。
        2. 登录 Supersonic 并导入。

        注意事项:
        - 参数必须为 http/https URL。
        - 归档目录可通过 `MF2S2_INBOX_DIR` 指定。

        示例:
        - `manifest_url`: `https://.../manifest.json`
        - `semantic_manifest_url`: `https://.../semantic_manifest.json`
        - `dbt_project_zip_url`: `https://.../dbt_project.zip`
        - `dbt_project_zip_url`: `https://.../dbt_project.zip`
        - `design_doc_url`: `https://.../design_doc.pdf`
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "manifest_url", manifest_url)
        _append_diag(diagnostics, "semantic_manifest_url", semantic_manifest_url)
        _append_diag(diagnostics, "dbt_project_zip_url", dbt_project_zip_url)
        _append_diag(diagnostics, "dbt_project_zip_url", dbt_project_zip_url)
        _append_diag(diagnostics, "design_doc_url", design_doc_url)
        _append_diag(diagnostics, "dataset_naming_provided", bool(dataset_naming))
        try:
            manifest_path, semantic_manifest_path, dbt_project_zip_path, design_doc_path = _prepare_remote_files(
            manifest_path, semantic_manifest_path, dbt_project_zip_path, design_doc_path = _prepare_remote_files(
                manifest_url,
                semantic_manifest_url,
                dbt_project_zip_url,
                dbt_project_zip_url,
                design_doc_url,
                diagnostics,
            )
            result = _import_local_files(
                manifest_path,
                semantic_manifest_path,
                dbt_project_zip_path,
                dbt_project_zip_path,
                diagnostics,
                trace_label="import_remote",
                overwrite_mode="force",
                dataset_naming=dataset_naming,
            )
            return {
                **result,
                "manifest_path": str(manifest_path),
                "semantic_manifest_path": str(semantic_manifest_path),
                "dbt_project_zip_path": str(dbt_project_zip_path),
                "dbt_project_zip_path": str(dbt_project_zip_path),
                "design_doc_path": str(design_doc_path),
            }
        except Exception as exc:
            _raise_tool_error(
                "远程导入",
                exc,
                [
                    "远程导入失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
                    *diagnostics,
                ],
            )
        raise AssertionError("unreachable")

    @mcp.tool
    def restore_project(
        project_name: Annotated[
            str,
            Field(
                description=(
                    "需要恢复的项目名（用于自动选择最近一次恢复快照）。"
                )
            ),
        ],
        snapshot_dir: Annotated[
            str,
            Field(
                description=(
                    "恢复快照目录（可选）。不传则从 MF2S2_INBOX_DIR/_restore_snapshots "
                    "按 project_name 自动选择最新快照。"
                )
            ),
        ] = "",
        overwrite_mode: Annotated[
            str,
            Field(
                description=(
                    "覆盖模式：`prompt`=检测到已存在项目时返回确认信息；"
                    "`force`=直接覆盖导入；`skip`=检测到已存在项目时跳过导入。"
                ),
            ),
        ] = "force",
    ) -> dict[str, Any]:
        """简要介绍:
        - 使用本地恢复快照恢复某个项目的 Supersonic 配置数据。

        详细描述:
        - 默认按 `project_name` 自动选择最近一次快照目录中的
          manifest.json 与 semantic_manifest.json 执行恢复导入。
        - 支持通过 `snapshot_dir` 指定快照目录进行恢复。

        流程:
        1. 定位恢复快照目录。
        2. 校验快照双清单存在。
        3. 调用导入流程恢复项目配置。

        注意事项:
        - 仅恢复配置，不涉及业务数据库数据回填。
        - 若传入 `snapshot_dir`，会以该目录中的双清单为准。
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "project_name", project_name)
        _append_diag(diagnostics, "snapshot_dir", snapshot_dir or "(auto)")
        _append_diag(diagnostics, "overwrite_mode", overwrite_mode)
        _emit_console_step("restore_project", "S0 接收恢复请求")
        normalized_mode = overwrite_mode.strip().lower()
        if normalized_mode not in {"prompt", "force", "skip"}:
            raise ToolError("overwrite_mode 仅支持: prompt / force / skip")

        try:
            resolved_dir, manifest_path, semantic_path = _resolve_restore_snapshot_paths(
                _snapshot_store_root(config),
                project_name,
                snapshot_dir.strip() or None,
            )
            _emit_console_step("restore_project", "S1 定位恢复快照", resolved_dir)
            _append_diag(diagnostics, "恢复快照目录", resolved_dir)
            _append_diag(diagnostics, "manifest_path", manifest_path)
            _append_diag(diagnostics, "semantic_manifest_path", semantic_path)

            manifest_payload = _load_manifest_json(manifest_path)
            snapshot_project, _ = _extract_project_version(manifest_payload, manifest_path)
            if (
                project_name.strip()
                and _normalize_loose_key(project_name) != _normalize_loose_key(snapshot_project)
            ):
                _warn_nonstandard(
                    "restore_project",
                    diagnostics,
                    (
                        f"请求项目名 `{project_name}` 与快照项目 `{snapshot_project}` 不一致，"
                        "将按快照内容继续恢复。"
                    ),
                )

            result = _import_local_files(
                manifest_path,
                semantic_path,
                None,
                diagnostics,
                trace_label="restore_project",
                overwrite_mode=normalized_mode,
            )
            result["snapshot_dir"] = str(resolved_dir)
            result["manifest_path"] = str(manifest_path)
            result["semantic_manifest_path"] = str(semantic_path)
            return result
        except Exception as exc:
            _raise_tool_error(
                "Supersonic 项目恢复",
                exc,
                [
                    "恢复失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
                    "远程导入失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
                    *diagnostics,
                ],
            )
        raise AssertionError("unreachable")

    @mcp.tool
    def restore_project(
        project_name: Annotated[
            str,
            Field(
                description=(
                    "需要恢复的项目名（用于自动选择最近一次恢复快照）。"
                )
            ),
        ],
        snapshot_dir: Annotated[
            str,
            Field(
                description=(
                    "恢复快照目录（可选）。不传则从 MF2S2_INBOX_DIR/_restore_snapshots "
                    "按 project_name 自动选择最新快照。"
                )
            ),
        ] = "",
        overwrite_mode: Annotated[
            str,
            Field(
                description=(
                    "覆盖模式：`prompt`=检测到已存在项目时返回确认信息；"
                    "`force`=直接覆盖导入；`skip`=检测到已存在项目时跳过导入。"
                ),
            ),
        ] = "force",
    ) -> dict[str, Any]:
        """简要介绍:
        - 使用本地恢复快照恢复某个项目的 Supersonic 配置数据。

        详细描述:
        - 默认按 `project_name` 自动选择最近一次快照目录中的
          manifest.json 与 semantic_manifest.json 执行恢复导入。
        - 支持通过 `snapshot_dir` 指定快照目录进行恢复。

        流程:
        1. 定位恢复快照目录。
        2. 校验快照双清单存在。
        3. 调用导入流程恢复项目配置。

        注意事项:
        - 仅恢复配置，不涉及业务数据库数据回填。
        - 若传入 `snapshot_dir`，会以该目录中的双清单为准。
        """
        diagnostics: list[str] = []
        _append_diag(diagnostics, "project_name", project_name)
        _append_diag(diagnostics, "snapshot_dir", snapshot_dir or "(auto)")
        _append_diag(diagnostics, "overwrite_mode", overwrite_mode)
        _emit_console_step("restore_project", "S0 接收恢复请求")
        normalized_mode = overwrite_mode.strip().lower()
        if normalized_mode not in {"prompt", "force", "skip"}:
            raise ToolError("overwrite_mode 仅支持: prompt / force / skip")

        try:
            resolved_dir, manifest_path, semantic_path = _resolve_restore_snapshot_paths(
                _snapshot_store_root(config),
                project_name,
                snapshot_dir.strip() or None,
            )
            _emit_console_step("restore_project", "S1 定位恢复快照", resolved_dir)
            _append_diag(diagnostics, "恢复快照目录", resolved_dir)
            _append_diag(diagnostics, "manifest_path", manifest_path)
            _append_diag(diagnostics, "semantic_manifest_path", semantic_path)

            manifest_payload = _load_manifest_json(manifest_path)
            snapshot_project, _ = _extract_project_version(manifest_payload, manifest_path)
            if (
                project_name.strip()
                and _normalize_loose_key(project_name) != _normalize_loose_key(snapshot_project)
            ):
                _warn_nonstandard(
                    "restore_project",
                    diagnostics,
                    (
                        f"请求项目名 `{project_name}` 与快照项目 `{snapshot_project}` 不一致，"
                        "将按快照内容继续恢复。"
                    ),
                )

            result = _import_local_files(
                manifest_path,
                semantic_path,
                None,
                diagnostics,
                trace_label="restore_project",
                overwrite_mode=normalized_mode,
            )
            result["snapshot_dir"] = str(resolved_dir)
            result["manifest_path"] = str(manifest_path)
            result["semantic_manifest_path"] = str(semantic_path)
            return result
        except Exception as exc:
            _raise_tool_error(
                "Supersonic 项目恢复",
                exc,
                [
                    "恢复失败时附带 Supersonic 健康快照如下：",
                    *_build_health_diag_lines(),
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
