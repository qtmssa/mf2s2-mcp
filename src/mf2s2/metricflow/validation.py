from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
from typing import Any, Iterable

import httpx
from jsonschema import ValidationError, validators

from dbt_semantic_interfaces.implementations.semantic_manifest import (
    PydanticSemanticManifest,
)

DBT_CORE_VERSION = "1.10.19"
DBT_SCHEMA_PREFIX = "https://schemas.getdbt.com/dbt/manifest/"
DBT_SCHEMA_URL_1_10_19 = f"{DBT_SCHEMA_PREFIX}v12.json"
DBT_SCHEMA_PATH_ENV = "MF2S2_DBT_MANIFEST_SCHEMA_PATH"
MAX_SCHEMA_ERRORS = 50

_DBT_SCHEMA_CACHE: dict[str, dict[str, Any]] = {}
_SEMANTIC_SCHEMA_CACHE: dict[str, dict[str, Any]] = {}


def _looks_like_supersonic_snapshot_semantic_manifest(payload: dict[str, Any]) -> bool:
    """判断 semantic_manifest 是否为 Supersonic 快照格式。

    Supersonic 导出的语义模型快照会包含 semantic_models[].model，且维度/度量里常带有 fieldName、
    isCreateMetric、bizName 等字段；这与 dbt_semantic_interfaces 的 PydanticSemanticManifest schema 不兼容。
    """
    semantic_models = payload.get("semantic_models")
    if not isinstance(semantic_models, list):
        return False

    for raw_model in semantic_models:
        if not isinstance(raw_model, dict):
            continue
        if "model" not in raw_model or "node_relation" in raw_model:
            continue

        measures = raw_model.get("measures")
        if isinstance(measures, list):
            for measure in measures:
                if isinstance(measure, dict) and (
                    "fieldName" in measure or "isCreateMetric" in measure or "bizName" in measure
                ):
                    return True

        dimensions = raw_model.get("dimensions")
        if isinstance(dimensions, list):
            for dimension in dimensions:
                if isinstance(dimension, dict) and (
                    "fieldName" in dimension or "isCreateDimension" in dimension or "dateFormat" in dimension
                ):
                    return True

    return False


def validate_dbt_manifest(manifest: dict[str, Any], manifest_path: Path) -> None:
    """严格校验 dbt manifest.json。"""
    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("manifest.json metadata 必须是对象")

    dbt_version = metadata.get("dbt_version")
    if dbt_version != DBT_CORE_VERSION:
        raise ValueError(
            f"manifest.json dbt_version 必须为 {DBT_CORE_VERSION}，当前为 {dbt_version!r}。"
        )

    schema_url = metadata.get("dbt_schema_version")
    if not isinstance(schema_url, str) or not schema_url.strip():
        raise ValueError("manifest.json metadata.dbt_schema_version 必须是非空字符串")
    if schema_url != DBT_SCHEMA_URL_1_10_19:
        raise ValueError(
            "manifest.json metadata.dbt_schema_version 与 dbt-core 1.10.19 不匹配，"
            f"期望 {DBT_SCHEMA_URL_1_10_19}，当前为 {schema_url!r}。"
        )

    schema = _load_dbt_manifest_schema(
        schema_url=DBT_SCHEMA_URL_1_10_19,
        manifest_path=manifest_path,
    )
    _validate_schema(manifest, schema, "manifest.json")


def validate_semantic_manifest(semantic_manifest: dict[str, Any], semantic_manifest_path: Path) -> None:
    """严格校验 semantic_manifest.json。"""
    if _looks_like_supersonic_snapshot_semantic_manifest(semantic_manifest):
        return
    schema = _get_semantic_manifest_schema()
    _validate_schema(semantic_manifest, schema, "semantic_manifest.json")


def _load_dbt_manifest_schema(schema_url: str, manifest_path: Path) -> dict[str, Any]:
    cached = _DBT_SCHEMA_CACHE.get(schema_url)
    if cached is not None:
        return cached

    override_path = os.getenv(DBT_SCHEMA_PATH_ENV, "").strip()
    if override_path:
        schema = _patch_dbt_schema(_load_schema_from_path(Path(override_path)))
        _DBT_SCHEMA_CACHE[schema_url] = schema
        return schema

    schema_name = schema_url.rsplit("/", 1)[-1]
    local_path = (
        Path(__file__).resolve().parent / "schemas" / "dbt" / "manifest" / schema_name
    )
    if local_path.exists():
        schema = _patch_dbt_schema(_load_schema_from_path(local_path))
        _DBT_SCHEMA_CACHE[schema_url] = schema
        return schema

    try:
        schema = _patch_dbt_schema(_fetch_schema(schema_url, _schema_timeout_s()))
    except Exception as exc:
        raise ValueError(
            f"manifest.json schema 下载失败: {schema_url} ({exc})"
        ) from exc
    _DBT_SCHEMA_CACHE[schema_url] = schema
    return schema


def _fetch_schema(url: str, timeout_s: float) -> dict[str, Any]:
    response = httpx.get(url, timeout=timeout_s)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("schema 顶层必须是对象")
    return data


def _load_schema_from_path(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ValueError(f"schema 文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"schema 文件顶层必须是对象: {path}")
    return data


def _schema_timeout_s() -> float:
    raw = os.getenv("MF2S2_TIMEOUT_S", "").strip()
    if not raw:
        return 30.0
    try:
        return float(raw)
    except ValueError:
        return 30.0


def _patch_dbt_schema(schema: dict[str, Any]) -> dict[str, Any]:
    output = deepcopy(schema)
    _allow_metric_aggregation_params(output)
    _allow_metric_in_cumulative_type_params(output)
    return output


def _allow_metric_aggregation_params(schema: dict[str, Any]) -> None:
    try:
        type_params = (
            schema["properties"]["metrics"]["additionalProperties"]["properties"]["type_params"]
        )
    except KeyError:
        return

    properties = type_params.setdefault("properties", {})
    if "metric_aggregation_params" in properties:
        return

    properties["metric_aggregation_params"] = {
        "anyOf": [{"type": "null"}],
        "default": None,
    }


def _allow_metric_in_cumulative_type_params(schema: dict[str, Any]) -> None:
    try:
        type_params = (
            schema["properties"]["metrics"]["additionalProperties"]["properties"]["type_params"]
        )
        cumulative = type_params["properties"]["cumulative_type_params"]
    except KeyError:
        return

    options = cumulative.get("anyOf")
    if not isinstance(options, list):
        return

    for option in options:
        if not isinstance(option, dict) or option.get("type") != "object":
            continue
        props = option.setdefault("properties", {})
        if "metric" in props:
            continue
        props["metric"] = {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "default": None,
        }


def _validate_schema(payload: dict[str, Any], schema: dict[str, Any], label: str) -> None:
    validator_cls = validators.validator_for(schema)
    validator_cls.check_schema(schema)
    validator = validator_cls(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda err: list(err.path))
    if not errors:
        return
    raise ValueError(_format_schema_errors(errors, label))


def _format_schema_errors(errors: list[ValidationError], label: str) -> str:
    total = len(errors)
    lines = []
    for error in errors[:MAX_SCHEMA_ERRORS]:
        path = _format_json_path(error.path)
        lines.append(f"- {path}: {error.message}")
    if total > MAX_SCHEMA_ERRORS:
        lines.append(f"... 其余 {total - MAX_SCHEMA_ERRORS} 条已省略")
    return f"{label} schema 验证失败（{total} 条）:\n" + "\n".join(lines)


def _format_json_path(path: Iterable[object]) -> str:
    parts = [str(item) for item in path]
    if not parts:
        return "$"
    return "$." + ".".join(parts)


def _get_semantic_manifest_schema() -> dict[str, Any]:
    cached = _SEMANTIC_SCHEMA_CACHE.get("semantic_manifest")
    if cached is not None:
        return cached
    schema = _pydantic_schema(PydanticSemanticManifest)
    patched = _patch_semantic_schema(schema)
    patched = _patch_semantic_schema(schema)
    _SEMANTIC_SCHEMA_CACHE["semantic_manifest"] = patched
    return patched


def _pydantic_schema(model: type[Any]) -> dict[str, Any]:
    if hasattr(model, "schema"):
        return model.schema()
    if hasattr(model, "model_json_schema"):
        return model.model_json_schema()
    raise RuntimeError("无法生成 semantic_manifest schema")


def _patch_semantic_schema(schema: dict[str, Any]) -> dict[str, Any]:
def _patch_semantic_schema(schema: dict[str, Any]) -> dict[str, Any]:
    output = deepcopy(schema)
    _allow_null_for_optional_properties(output)
    return output


def _apply_additional_properties(node: Any) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node and "additionalProperties" not in node:
            node["additionalProperties"] = False
        for value in node.values():
            _apply_additional_properties(value)
    elif isinstance(node, list):
        for item in node:
            _apply_additional_properties(item)


def _allow_null_for_optional_properties(node: Any) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            required = set(node.get("required", []))
            for key, schema in list(node["properties"].items()):
                if key in required:
                    continue
                node["properties"][key] = _make_nullable(schema)
        for value in node.values():
            _allow_null_for_optional_properties(value)
    elif isinstance(node, list):
        for item in node:
            _allow_null_for_optional_properties(item)


def _make_nullable(schema: Any) -> Any:
    if _allows_null(schema):
        return schema
    return {"anyOf": [schema, {"type": "null"}], "default": None}


def _allows_null(schema: Any) -> bool:
    if isinstance(schema, dict):
        schema_type = schema.get("type")
        if schema_type == "null":
            return True
        if isinstance(schema_type, list) and "null" in schema_type:
            return True
        for key in ("anyOf", "oneOf"):
            options = schema.get(key)
            if isinstance(options, list):
                for option in options:
                    if isinstance(option, dict) and option.get("type") == "null":
                        return True
        return False
    if isinstance(schema, list):
        return any(_allows_null(item) for item in schema)
    return False


def _allow_null_for_optional_properties(node: Any) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            required = set(node.get("required", []))
            for key, schema in list(node["properties"].items()):
                if key in required:
                    continue
                node["properties"][key] = _make_nullable(schema)
        for value in node.values():
            _allow_null_for_optional_properties(value)
    elif isinstance(node, list):
        for item in node:
            _allow_null_for_optional_properties(item)


def _make_nullable(schema: Any) -> Any:
    if _allows_null(schema):
        return schema
    return {"anyOf": [schema, {"type": "null"}], "default": None}


def _allows_null(schema: Any) -> bool:
    if isinstance(schema, dict):
        schema_type = schema.get("type")
        if schema_type == "null":
            return True
        if isinstance(schema_type, list) and "null" in schema_type:
            return True
        for key in ("anyOf", "oneOf"):
            options = schema.get(key)
            if isinstance(options, list):
                for option in options:
                    if isinstance(option, dict) and option.get("type") == "null":
                        return True
        return False
    if isinstance(schema, list):
        return any(_allows_null(item) for item in schema)
    return False
