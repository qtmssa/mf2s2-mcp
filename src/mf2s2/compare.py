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


def _load_manifest(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest.json 顶层必须是对象")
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


def _normalize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    semantic_manifest = _extract_semantic_manifest(manifest)
    semantic_models = _collect_items(semantic_manifest.get("semantic_models"))
    metrics = _collect_items(semantic_manifest.get("metrics"))
    saved_queries = _collect_items(semantic_manifest.get("saved_queries"))
    time_spines = _extract_time_spines(semantic_manifest)
    return {
        "semantic_models": _normalize(_strip_meta(semantic_models)),
        "metrics": _normalize(_strip_meta(metrics)),
        "saved_queries": _normalize(_strip_meta(saved_queries)),
        "time_spines": _normalize(_strip_meta(time_spines)),
    }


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
        expected_data = _normalize_manifest(_load_manifest(expected_manifest))
        actual_data = _normalize_manifest(_load_manifest(actual_manifest))
    except Exception as exc:
        return [CompareIssue(path="manifest.json", message=f"解析失败: {exc}")]

    for key in ("semantic_models", "metrics", "saved_queries", "time_spines"):
        if expected_data.get(key) != actual_data.get(key):
            issues.append(CompareIssue(path=f"manifest.json:{key}", message="内容不一致"))

    return issues
