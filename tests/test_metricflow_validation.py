from __future__ import annotations

from pathlib import Path


def test_validate_semantic_manifest_skips_supersonic_snapshot_payload() -> None:
    from mf2s2.metricflow.validation import validate_semantic_manifest

    payload = {
        "semantic_models": [
            {
                "name": "在线销售事实表",
                "model": "fact_internet_sales",
                "entities": [],
                "dimensions": [
                    {
                        "name": "销售订单号",
                        "type": "categorical",
                        "expr": "sales_order_number",
                        "bizName": "sales_order_number",
                        "fieldName": "sales_order_number",
                        "isCreateDimension": 1,
                    }
                ],
                "measures": [
                    {
                        "name": "销售金额总和",
                        "agg": "sum",
                        "expr": "sales_amount",
                        "bizName": "fact_internet_sales_sales_amount",
                        "fieldName": "sales_amount",
                        "isCreateMetric": 0,
                    }
                ],
            }
        ]
    }

    validate_semantic_manifest(payload, Path("semantic_manifest.json"))


def test_validate_semantic_manifest_allows_additional_properties() -> None:
    from mf2s2.metricflow.validation import validate_semantic_manifest

    payload = {
        "semantic_models": [],
        "metrics": [],
        "project_configuration": {},
        "extra_field": {"ok": True},
    }

    validate_semantic_manifest(payload, Path("semantic_manifest.json"))
