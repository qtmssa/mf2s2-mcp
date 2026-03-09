from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CompareIssue:
    path: str
    message: str


_META_KEYS = {"_source_path", "original_file_path", "file_path", "path"}


def _resolve_manifest_path(path: Path) -> Path:
    if path.is_file():
        return path
    if path.is_dir():
        candidate = path / "manifest.json"
        if candidate.exists():
            return candidate
        matches = [p for p in path.rglob("manifest.json") if "__MACOSX" not in p.parts]
        if len(matches) == 1:
            return matches[0]
    raise ValueError(f"未找到 manifest.json: {path}")


def _resolve_semantic_manifest_path(path: Path) -> Path:
    if path.is_file():
        return path
    if path.is_dir():
        candidate = path / "semantic_manifest.json"
        if candidate.exists():
            return candidate
        matches = [
            p
            for p in path.rglob("semantic_manifest.json")
            if "__MACOSX" not in p.parts
        ]
        if len(matches) == 1:
            return matches[0]
    raise ValueError(f"未找到 semantic_manifest.json: {path}")


def _resolve_snapshot_path(path: Path) -> Path | None:
    base = path.parent if path.is_file() else path
    candidate = base / "supersonic_snapshot.json"
    if candidate.exists() and candidate.is_file():
        return candidate
    return None


def _resolve_semantic_manifest_path(path: Path) -> Path:
    if path.is_file():
        return path
    if path.is_dir():
        candidate = path / "semantic_manifest.json"
        if candidate.exists():
            return candidate
        matches = [
            p
            for p in path.rglob("semantic_manifest.json")
            if "__MACOSX" not in p.parts
        ]
        if len(matches) == 1:
            return matches[0]
    raise ValueError(f"未找到 semantic_manifest.json: {path}")


def _resolve_snapshot_path(path: Path) -> Path | None:
    base = path.parent if path.is_file() else path
    candidate = base / "supersonic_snapshot.json"
    if candidate.exists() and candidate.is_file():
        return candidate
    return None


def _load_manifest(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest.json 顶层必须是对象")
    return data


def _load_snapshot(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("supersonic_snapshot.json 顶层必须是对象")
    return data


def _load_snapshot(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("supersonic_snapshot.json 顶层必须是对象")
    return data


def _collect_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        items = list(raw.values())
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    return [item for item in items if isinstance(item, dict)]


def _strip_meta(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_meta(v) for k, v in obj.items() if k not in _META_KEYS}
    if isinstance(obj, list):
        return [_strip_meta(item) for item in obj]
    return obj


def _drop_nones(obj: Any) -> Any:
    """递归去除空值，使 null 与缺失字段在对比时等价。"""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for key, value in obj.items():
            if value is None:
                continue
            cleaned[key] = _drop_nones(value)
        return cleaned
    if isinstance(obj, list):
        return [_drop_nones(item) for item in obj if item is not None]
    return obj


def _drop_nones(obj: Any) -> Any:
    """递归去除空值，使 null 与缺失字段在对比时等价。"""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for key, value in obj.items():
            if value is None:
                continue
            cleaned[key] = _drop_nones(value)
        return cleaned
    if isinstance(obj, list):
        return [_drop_nones(item) for item in obj if item is not None]
    return obj


def _sort_key(item: dict[str, Any]) -> str:
    for key in ("name", "unique_id", "id"):
        value = item.get(key)
        if value is not None:
            return str(value)
    return json.dumps(item, sort_keys=True, ensure_ascii=False)


def _normalize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _normalize(obj[k]) for k in sorted(obj.keys(), key=str)}
    if isinstance(obj, list):
        normalized = [_normalize(item) for item in obj]
        if normalized and all(isinstance(item, dict) for item in normalized):
            return sorted(normalized, key=_sort_key)
        return sorted(normalized, key=lambda item: str(item))
    return obj


def _extract_semantic_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    candidate = manifest.get("semantic_manifest")
    return candidate if isinstance(candidate, dict) else manifest


def _extract_time_spines(semantic_manifest: dict[str, Any]) -> list[dict[str, Any]]:
    config = semantic_manifest.get("project_configuration")
    if isinstance(config, dict):
        return _collect_items(config.get("time_spines") or [])
    return _collect_items(semantic_manifest.get("time_spines"))


def _normalize_project_configuration(semantic_manifest: dict[str, Any]) -> dict[str, Any]:
    raw = semantic_manifest.get("project_configuration")
    if not isinstance(raw, dict):
        raw = {}
    output: dict[str, Any] = _drop_nones(_strip_meta(raw))

    time_spines = _extract_time_spines(semantic_manifest)
    output["time_spines"] = _normalize(_drop_nones(_strip_meta(time_spines)))

    table_configs = _collect_items(output.get("time_spine_table_configurations") or [])
    if table_configs:
        output["time_spine_table_configurations"] = _normalize(
            _drop_nones(_strip_meta(table_configs))
        )

    return _normalize(output)


def _normalize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    semantic_manifest = _extract_semantic_manifest(manifest)
    return _normalize_semantic_manifest(semantic_manifest)


def _normalize_semantic_manifest(semantic_manifest: dict[str, Any]) -> dict[str, Any]:
    return _normalize_semantic_manifest(semantic_manifest)


def _normalize_semantic_manifest(semantic_manifest: dict[str, Any]) -> dict[str, Any]:
    semantic_models = _collect_items(semantic_manifest.get("semantic_models"))
    metrics = _collect_items(semantic_manifest.get("metrics"))
    saved_queries = _collect_items(semantic_manifest.get("saved_queries"))
    return {
        "semantic_models": _normalize(_drop_nones(_strip_meta(semantic_models))),
        "metrics": _normalize(_drop_nones(_strip_meta(metrics))),
        "saved_queries": _normalize(_drop_nones(_strip_meta(saved_queries))),
        "project_configuration": _normalize_project_configuration(semantic_manifest),
    }


def _normalize_ref_list(raw: Any) -> list[dict[str, Any]]:
    refs = _collect_items(raw)
    normalized: list[dict[str, Any]] = []
    for item in refs:
        model_biz = item.get("modelBizName")
        biz = item.get("bizName")
        name = item.get("name")
        normalized.append(
            _drop_nones(
                {
                    "modelBizName": model_biz,
                    "bizName": biz,
                    "name": name,
                }
            )
        )
    return _normalize(normalized)


def _normalize_supersonic_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    domain = snapshot.get("domain")
    domain_payload: dict[str, Any] = {}
    if isinstance(domain, dict):
        domain_payload = _drop_nones(
            {
                "name": domain.get("name"),
                "bizName": domain.get("bizName"),
            }
        )

    datasets_payload: list[dict[str, Any]] = []
    for dataset in _collect_items(snapshot.get("datasets")):
        configs_payload: list[dict[str, Any]] = []
        for config in _collect_items(dataset.get("dataSetModelConfigs")):
            configs_payload.append(
                _drop_nones(
                    {
                        "modelBizName": config.get("modelBizName"),
                        "includesAll": bool(config.get("includesAll")),
                        "metrics": _normalize_ref_list(config.get("metrics")),
                        "dimensions": _normalize_ref_list(config.get("dimensions")),
                    }
                )
            )
        datasets_payload.append(
            _drop_nones(
                {
                    "name": dataset.get("name"),
                    "bizName": dataset.get("bizName"),
                    "description": dataset.get("description"),
                    "alias": dataset.get("alias"),
                    "queryConfig": _drop_nones(_strip_meta(dataset.get("queryConfig"))),
                    "admins": _normalize(_drop_nones(_strip_meta(dataset.get("admins")))),
                    "adminOrgs": _normalize(_drop_nones(_strip_meta(dataset.get("adminOrgs")))),
                    "dataSetModelConfigs": _normalize(configs_payload),
                }
            )
        )

    relas_payload: list[dict[str, Any]] = []
    for rela in _collect_items(snapshot.get("model_relas")):
        conditions_payload: list[dict[str, Any]] = []
        for condition in _collect_items(rela.get("joinConditions")):
            conditions_payload.append(
                _drop_nones(
                    {
                        "leftField": condition.get("leftField"),
                        "operator": condition.get("operator"),
                        "rightField": condition.get("rightField"),
                    }
                )
            )
        relas_payload.append(
            _drop_nones(
                {
                    "fromModelBizName": rela.get("fromModelBizName"),
                    "toModelBizName": rela.get("toModelBizName"),
                    "joinType": rela.get("joinType"),
                    "joinConditions": _normalize(conditions_payload),
                }
            )
        )

    return {
        "domain": _normalize(domain_payload),
        "datasets": _normalize(datasets_payload),
        "model_relas": _normalize(relas_payload),
    }


_MANIFEST_METADATA_KEYS = (
    "project_name",
    "profile_name",
    "target_name",
    "adapter_type",
    "target_database",
    "target_schema",
)


def _normalize_manifest_metadata(manifest: dict[str, Any]) -> dict[str, Any]:
    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        return {}
    selected = {key: metadata.get(key) for key in _MANIFEST_METADATA_KEYS if key in metadata}
    return _normalize(_drop_nones(_strip_meta(selected)))


def _metadata_subset_match(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """expected 中声明的 metadata 必须在 actual 中等值命中，允许 actual 存在额外字段。"""
    for key, value in expected.items():
        if actual.get(key) != value:
            return False
    return True


def compare_directories(expected_root: str | Path, actual_root: str | Path) -> list[CompareIssue]:
    expected = Path(expected_root)
    actual = Path(actual_root)
    issues: list[CompareIssue] = []

    try:
        expected_manifest = _resolve_manifest_path(expected)
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"输入文件缺失: {exc}")]

    try:
        actual_manifest = _resolve_manifest_path(actual)
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"导出文件缺失: {exc}")]

    try:
        expected_raw = _load_manifest(expected_manifest)
        actual_raw = _load_manifest(actual_manifest)
        expected_data = _normalize_manifest(expected_raw)
        actual_data = _normalize_manifest(actual_raw)
        expected_meta = _normalize_manifest_metadata(expected_raw)
        actual_meta = _normalize_manifest_metadata(actual_raw)
        expected_raw = _load_manifest(expected_manifest)
        actual_raw = _load_manifest(actual_manifest)
        expected_data = _normalize_manifest(expected_raw)
        actual_data = _normalize_manifest(actual_raw)
        expected_meta = _normalize_manifest_metadata(expected_raw)
        actual_meta = _normalize_manifest_metadata(actual_raw)
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"解析失败: {exc}")]

    for key in ("semantic_models", "metrics", "saved_queries", "project_configuration"):
        if expected_data.get(key) != actual_data.get(key):
            issues.append(CompareIssue(path=f"manifest.json:{key}", message="内容不一致"))
    if not _metadata_subset_match(expected_meta, actual_meta):
        issues.append(CompareIssue(path="manifest.json:metadata", message="内容不一致"))

    expected_snapshot_path = _resolve_snapshot_path(expected)
    actual_snapshot_path = _resolve_snapshot_path(actual)
    if expected_snapshot_path is not None:
        if actual_snapshot_path is None:
            issues.append(CompareIssue(path="supersonic_snapshot.json", message="导出文件缺失"))
        else:
            try:
                expected_snapshot = _normalize_supersonic_snapshot(
                    _load_snapshot(expected_snapshot_path)
                )
                actual_snapshot = _normalize_supersonic_snapshot(
                    _load_snapshot(actual_snapshot_path)
                )
            except Exception as exc:
                issues.append(
                    CompareIssue(path="supersonic_snapshot.json", message=f"解析失败: {exc}")
                )
            else:
                if expected_snapshot != actual_snapshot:
                    issues.append(CompareIssue(path="supersonic_snapshot.json", message="内容不一致"))

    return issues


def compare_import_files(
    expected_manifest_path: str | Path,
    expected_semantic_manifest_path: str | Path,
    actual_root: str | Path,
) -> list[CompareIssue]:
    expected_manifest = Path(expected_manifest_path)
    expected_semantic = Path(expected_semantic_manifest_path)
    actual = Path(actual_root)
    issues: list[CompareIssue] = []

    if not expected_manifest.exists():
        issues.append(CompareIssue(path="manifest.json", message="输入文件缺失"))
        return issues
    if not expected_semantic.exists():
        issues.append(CompareIssue(path="semantic_manifest.json", message="输入文件缺失"))
        return issues

    try:
        actual_manifest = _resolve_manifest_path(actual)
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"导出文件缺失: {exc}")]

    try:
        actual_semantic = _resolve_semantic_manifest_path(actual)
    except Exception as exc:
        return [CompareIssue(path="semantic_manifest.json", message=f"导出文件缺失: {exc}")]

    try:
        expected_manifest_raw = _load_manifest(expected_manifest)
        actual_manifest_raw = _load_manifest(actual_manifest)
        expected_manifest_meta = _normalize_manifest_metadata(expected_manifest_raw)
        actual_manifest_meta = _normalize_manifest_metadata(actual_manifest_raw)
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"解析失败: {exc}")]

    try:
        expected_semantic_data = _normalize_semantic_manifest(_load_manifest(expected_semantic))
        actual_semantic_data = _normalize_semantic_manifest(_load_manifest(actual_semantic))
    except Exception as exc:
        return [CompareIssue(path="semantic_manifest.json", message=f"解析失败: {exc}")]

    if not _metadata_subset_match(expected_manifest_meta, actual_manifest_meta):
        issues.append(CompareIssue(path="manifest.json:metadata", message="内容不一致"))

    for key in ("semantic_models", "metrics", "saved_queries", "project_configuration"):
        if expected_semantic_data.get(key) != actual_semantic_data.get(key):
            issues.append(
                CompareIssue(path=f"semantic_manifest.json:{key}", message="内容不一致")
            )

    expected_snapshot_path = _resolve_snapshot_path(expected_manifest)
    actual_snapshot_path = _resolve_snapshot_path(actual)
    if expected_snapshot_path is not None:
        if actual_snapshot_path is None:
            issues.append(CompareIssue(path="supersonic_snapshot.json", message="导出文件缺失"))
        else:
            try:
                expected_snapshot = _normalize_supersonic_snapshot(
                    _load_snapshot(expected_snapshot_path)
                )
                actual_snapshot = _normalize_supersonic_snapshot(
                    _load_snapshot(actual_snapshot_path)
                )
            except Exception as exc:
                issues.append(
                    CompareIssue(path="supersonic_snapshot.json", message=f"解析失败: {exc}")
                )
            else:
                if expected_snapshot != actual_snapshot:
                    issues.append(CompareIssue(path="supersonic_snapshot.json", message="内容不一致"))

    return issues
