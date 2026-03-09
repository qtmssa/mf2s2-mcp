from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Iterable

from .validation import validate_dbt_manifest, validate_semantic_manifest

@dataclass(frozen=True)
class MetricFlowProject:
    """MetricFlow 工程解析结果。"""

    root: Path
    name: str
    dbt_project: dict[str, Any]
    profiles: dict[str, Any]
    semantic_models: list[dict[str, Any]]
    metrics: list[dict[str, Any]]
    saved_queries: list[dict[str, Any]]
    project_configuration: dict[str, Any]
    time_spines: list[dict[str, Any]]
    source_files: list[Path]
    manifest: dict[str, Any] | None = None  # 原始 manifest.json 内容


def _ensure_file(path: Path, label: str) -> Path:
    if not path.exists():
        raise ValueError(f"{label} 不存在: {path}")
    if not path.is_file():
        raise ValueError(f"{label} 不是文件: {path}")
    return path


def _load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} 解析失败: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} 顶层必须是对象")
    return data


def _pick_text(source: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = source.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _collect_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        items = list(raw.values())
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    return [item for item in items if isinstance(item, dict)]


def _extract_time_spines(semantic_manifest: dict[str, Any]) -> list[dict[str, Any]]:
    config = semantic_manifest.get("project_configuration")
    if isinstance(config, dict):
        return _collect_items(config.get("time_spines") or [])
    time_spines = semantic_manifest.get("time_spines")
    return _collect_items(time_spines)


def _infer_db_schema(
    manifest: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[str, str]:
    database = _pick_text(metadata, ("target_database", "database", "db"))
    schema = _pick_text(metadata, ("target_schema", "schema"))
    if database or schema:
        return database, schema

    for section in ("nodes", "sources", "semantic_models"):
        items = _collect_items(manifest.get(section))
        for item in items:
            if not database:
                value = item.get("database")
                if isinstance(value, str) and value.strip():
                    database = value.strip()
            if not schema:
                value = item.get("schema")
                if isinstance(value, str) and value.strip():
                    schema = value.strip()
            if database or schema:
                break
        if database or schema:
            break
    return database, schema


def _attach_source_paths(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[Path]]:
    output: list[dict[str, Any]] = []
    sources: list[Path] = []
    for item in items:
        payload = dict(item)
        if "_source_path" not in payload:
            source_path = _pick_text(
                payload,
                ("original_file_path", "file_path", "path", "source_file"),
            )
            if source_path:
                payload["_source_path"] = source_path
        source_path = payload.get("_source_path")
        if isinstance(source_path, str) and source_path:
            sources.append(Path(source_path))
        output.append(payload)
    return output, sources


def _build_profiles(
    metadata: dict[str, Any],
    project_name: str,
    database: str,
    schema: str,
) -> dict[str, Any]:
    profile_name = _pick_text(metadata, ("profile_name", "profile"))
    target_name = _pick_text(metadata, ("target_name", "target"))
    adapter_type = _pick_text(metadata, ("adapter_type", "adapter", "adapter_name"))

    if not profile_name:
        profile_name = project_name or "default"
    if not target_name:
        target_name = "default"

    output = {
        "type": adapter_type,
        "database": database,
        "schema": schema,
        "name": profile_name,
    }
    return {profile_name: {"target": target_name, "outputs": {target_name: output}}}


def build_metricflow_project(
    manifest_path: str | Path,
    semantic_manifest_path: str | Path,
) -> MetricFlowProject:
    """加载 manifest.json 与 semantic_manifest.json 文件。"""

    manifest_path = _ensure_file(Path(manifest_path).resolve(), "manifest.json")
    semantic_manifest_path = _ensure_file(
        Path(semantic_manifest_path).resolve(),
        "semantic_manifest.json",
    )

    manifest = _load_json(manifest_path, "manifest.json")
    semantic_manifest = _load_json(semantic_manifest_path, "semantic_manifest.json")

    validate_dbt_manifest(manifest, manifest_path)
    validate_semantic_manifest(semantic_manifest, semantic_manifest_path)

    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    project_name = _pick_text(metadata, ("project_name", "project", "name"))
    if not project_name:
        project_name = manifest_path.parent.name

    semantic_models_raw = _collect_items(semantic_manifest.get("semantic_models"))
    metrics_raw = _collect_items(semantic_manifest.get("metrics"))
    saved_queries_raw = _collect_items(semantic_manifest.get("saved_queries"))
    project_configuration = semantic_manifest.get("project_configuration")
    if not isinstance(project_configuration, dict):
        project_configuration = {}
    time_spines_raw = _extract_time_spines(semantic_manifest)

    semantic_models, semantic_sources = _attach_source_paths(semantic_models_raw)
    metrics, metric_sources = _attach_source_paths(metrics_raw)
    saved_queries, saved_sources = _attach_source_paths(saved_queries_raw)
    time_spines, time_sources = _attach_source_paths(time_spines_raw)

    database, schema = _infer_db_schema(manifest, metadata)
    profiles = _build_profiles(metadata, project_name, database, schema)
    dbt_project: dict[str, Any] = {"name": project_name}
    profile_name = _pick_text(metadata, ("profile_name", "profile"))
    if profile_name:
        dbt_project["profile"] = profile_name
    else:
        # build_metricflow_project 会合成 profiles（默认以 project_name 作为 profile key），
        # 若 metadata 未显式提供 profile，则同步写回 dbt_project.profile，确保下游 importer 能选中正确 profile。
        if isinstance(profiles, dict) and len(profiles) == 1:
            dbt_project["profile"] = next(iter(profiles.keys()))

    source_files: list[Path] = []
    for item in semantic_sources + metric_sources + saved_sources + time_sources:
        if item not in source_files:
            source_files.append(item)

    return MetricFlowProject(
        root=manifest_path,
        name=project_name,
        dbt_project=dbt_project,
        profiles=profiles,
        semantic_models=semantic_models,
        metrics=metrics,
        saved_queries=saved_queries,
        project_configuration=project_configuration,
        time_spines=time_spines,
        source_files=source_files,
        manifest=manifest,
    )
