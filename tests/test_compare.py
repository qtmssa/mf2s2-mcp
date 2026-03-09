from __future__ import annotations

import json
from pathlib import Path

from mf2s2.compare import compare_import_files


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_compare_import_files_ignores_manifest_semantic_and_null_equivalent(tmp_path: Path) -> None:
    expected_manifest = tmp_path / "expected_manifest.json"
    expected_semantic = tmp_path / "expected_semantic_manifest.json"
    actual_root = tmp_path / "actual"

    _write_json(
        expected_manifest,
        {
            "metadata": {
                "project_name": "adventureworks_sales_analysis",
                "profile_name": "adventureworks_sales_analysis",
                "adapter_type": "postgres",
                "target_database": "metricsys",
                "target_schema": "public_marts",
            },
            # manifest 中带有大量编译时语义字段；compare_import_files 不应以此作为主比对来源
            "semantic_models": [
                {
                    "name": "dim_customer",
                    "unique_id": "semantic_model.demo.dim_customer",
                    "created_at": 123.0,
                }
            ],
            "metrics": [
                {
                    "name": "average_customer_income",
                    "resource_type": "metric",
                }
            ],
        },
    )
    _write_json(
        expected_semantic,
        {
            "semantic_models": [
                {
                    "name": "dim_customer",
                    "description": "customer dim",
                    "entities": [],
                    "dimensions": [],
                    "measures": [],
                }
            ],
            "metrics": [
                {
                    "name": "average_customer_income",
                    "label": "average_customer_income",
                    "type": "simple",
                    "filter": None,
                    "metadata": None,
                    "time_granularity": None,
                    "type_params": {
                        "measure": "customer_yearly_income",
                        "expr": None,
                    },
                }
            ],
            "saved_queries": [],
            "project_configuration": {
                "time_spines": [
                    {
                        "name": "time_spine",
                        "standard_granularity_column": "date_day",
                    }
                ]
            },
        },
    )
    _write_json(
        actual_root / "manifest.json",
        {
            "metadata": {
                "project_name": "adventureworks_sales_analysis",
                "profile_name": "adventureworks_sales_analysis",
                "adapter_type": "postgres",
                "target_database": "metricsys",
                "target_schema": "public_marts",
            },
            # 实际导出中 manifest 的语义字段可与 expected_manifest 结构不同
            "semantic_models": [{"name": "dim_customer"}],
            "metrics": [{"name": "average_customer_income"}],
            "project_configuration": {
                "time_spines": [
                    {
                        "name": "time_spine",
                        "standard_granularity_column": "date_day",
                    }
                ]
            },
        },
    )
    _write_json(
        actual_root / "semantic_manifest.json",
        {
            "semantic_models": [
                {
                    "name": "dim_customer",
                    "description": "customer dim",
                    "entities": [],
                    "dimensions": [],
                    "measures": [],
                }
            ],
            "metrics": [
                {
                    "name": "average_customer_income",
                    "label": "average_customer_income",
                    "type": "simple",
                    "type_params": {
                        "measure": "customer_yearly_income",
                    },
                }
            ],
            "saved_queries": [],
            "project_configuration": {
                "time_spines": [
                    {
                        "name": "time_spine",
                        "standard_granularity_column": "date_day",
                    }
                ]
            },
        },
    )

    issues = compare_import_files(expected_manifest, expected_semantic, actual_root)
    assert issues == []


def test_compare_import_files_detects_manifest_metadata_diff(tmp_path: Path) -> None:
    expected_manifest = tmp_path / "expected_manifest.json"
    expected_semantic = tmp_path / "expected_semantic_manifest.json"
    actual_root = tmp_path / "actual"

    _write_json(
        expected_manifest,
        {"metadata": {"project_name": "demo", "adapter_type": "postgres"}},
    )
    _write_json(expected_semantic, {"semantic_models": [], "metrics": [], "saved_queries": []})
    _write_json(
        actual_root / "manifest.json",
        {"metadata": {"project_name": "demo_changed", "adapter_type": "postgres"}},
    )
    _write_json(
        actual_root / "semantic_manifest.json",
        {"semantic_models": [], "metrics": [], "saved_queries": []},
    )

    issues = compare_import_files(expected_manifest, expected_semantic, actual_root)
    assert any(item.path == "manifest.json:metadata" for item in issues)


def test_compare_import_files_detects_supersonic_snapshot_diff(tmp_path: Path) -> None:
    expected_manifest = tmp_path / "expected_manifest.json"
    expected_semantic = tmp_path / "expected_semantic_manifest.json"
    actual_root = tmp_path / "actual"

    _write_json(expected_manifest, {"metadata": {"project_name": "demo"}})
    _write_json(expected_semantic, {"semantic_models": [], "metrics": [], "saved_queries": []})
    _write_json(actual_root / "manifest.json", {"metadata": {"project_name": "demo"}})
    _write_json(actual_root / "semantic_manifest.json", {"semantic_models": [], "metrics": [], "saved_queries": []})

    _write_json(
        tmp_path / "supersonic_snapshot.json",
        {
            "version": 1,
            "datasets": [
                {
                    "name": "demo_dataset",
                    "bizName": "demo_dataset",
                    "dataSetModelConfigs": [
                        {"modelBizName": "orders", "includesAll": True, "metrics": [], "dimensions": []}
                    ],
                }
            ],
            "model_relas": [],
        },
    )
    _write_json(
        actual_root / "supersonic_snapshot.json",
        {
            "version": 1,
            "datasets": [
                {
                    "name": "demo_dataset",
                    "bizName": "demo_dataset",
                    "dataSetModelConfigs": [
                        {"modelBizName": "customers", "includesAll": True, "metrics": [], "dimensions": []}
                    ],
                }
            ],
            "model_relas": [],
        },
    )

    issues = compare_import_files(expected_manifest, expected_semantic, actual_root)
    assert any(item.path == "supersonic_snapshot.json" for item in issues)
