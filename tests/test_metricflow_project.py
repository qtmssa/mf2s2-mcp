from __future__ import annotations

import json
from pathlib import Path

import pytest

from mf2s2.metricflow.manifest import build_metricflow_project


def _example_paths() -> tuple[Path, Path]:
    root = Path(__file__).resolve().parents[1]
    example_dir = root / "metricflow" / "examples"
    return example_dir / "manifest.json", example_dir / "semantic_manifest.json"


def test_build_metricflow_project_source_paths() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    assert project.semantic_models
    assert project.metrics
    assert project.name == "adventureworks_sales_analysis"

    assert project.dbt_project.get("name") == "adventureworks_sales_analysis"

    semantic = next(
        item for item in project.semantic_models if item.get("name") == "fact_internet_sales"
    )
    metric = next(item for item in project.metrics if item.get("name") == "total_sales_amount")

    assert semantic.get("name") == "fact_internet_sales"
    assert metric.get("name") == "total_sales_amount"


def test_build_metricflow_project_rejects_unknown_manifest_field(tmp_path: Path) -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["unexpected_field"] = {}

    manifest_copy = tmp_path / "manifest.json"
    manifest_copy.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    semantic_copy = tmp_path / "semantic_manifest.json"
    semantic_copy.write_text(semantic_manifest_path.read_text(encoding="utf-8"), encoding="utf-8")

    with pytest.raises(ValueError, match="manifest.json schema 验证失败"):
        build_metricflow_project(manifest_copy, semantic_copy)


def test_build_metricflow_project_allows_additional_semantic_manifest_fields(tmp_path: Path) -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    semantic_manifest = json.loads(semantic_manifest_path.read_text(encoding="utf-8"))
    semantic_manifest["unexpected_field"] = {}

    semantic_copy = tmp_path / "semantic_manifest.json"
    semantic_copy.write_text(
        json.dumps(semantic_manifest, ensure_ascii=False),
        encoding="utf-8",
    )

    project = build_metricflow_project(manifest_path, semantic_copy)
    assert project.semantic_models
