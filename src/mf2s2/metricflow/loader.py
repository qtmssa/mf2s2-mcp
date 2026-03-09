from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import yaml

from .validation import validate_dbt_manifest

@dataclass(frozen=True)
class MetricFlowMetric:
    """MetricFlow 指标定义。"""

    name: str
    metric_type: str
    type_params: dict[str, Any]
    label: str | None = None
    metric_filter: str | None = None


def load_metricflow_metrics(path: str | Path) -> list[MetricFlowMetric]:
    """读取 MetricFlow 指标并解析指标列表。

    Args:
        path: MetricFlow 指标 YAML 文件，或 manifest.json 文件/目录。

    Returns:
        解析后的 MetricFlow 指标列表。
    """

    source_path = Path(path)
    metrics_raw: list[dict[str, Any]] = []
    if source_path.is_dir():
        manifest_path = source_path / "manifest.json"
        if not manifest_path.exists():
            raise ValueError(f"未找到 manifest.json: {source_path}")
        data = _load_manifest_json(manifest_path)
        validate_dbt_manifest(data, manifest_path)
        metrics_raw = _collect_items(data.get("metrics"))
    elif source_path.name == "manifest.json":
        data = _load_manifest_json(source_path)
        validate_dbt_manifest(data, source_path)
        metrics_raw = _collect_items(data.get("metrics"))
    else:
        data = yaml.safe_load(source_path.read_text(encoding="utf-8"))
        metrics_raw = data.get("metrics", []) if isinstance(data, dict) else []

    if not metrics_raw and isinstance(data, dict):
        semantic_manifest = data.get("semantic_manifest")
        if isinstance(semantic_manifest, dict):
            metrics_raw = _collect_items(semantic_manifest.get("metrics"))

    metrics: list[MetricFlowMetric] = []
    for item in metrics_raw:
        if not isinstance(item, dict) or "name" not in item:
            continue
        metrics.append(
            MetricFlowMetric(
                name=str(item.get("name")),
                metric_type=str(item.get("type", "")),
                type_params=item.get("type_params", {}) or {},
                label=item.get("label"),
                metric_filter=item.get("filter"),
            )
        )

    return metrics


def _load_manifest_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"manifest.json 解析失败: {exc}") from exc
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
