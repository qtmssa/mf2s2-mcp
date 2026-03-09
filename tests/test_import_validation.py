from __future__ import annotations

from pathlib import Path

import pytest

from mf2s2.metricflow.manifest import MetricFlowProject


def _base_project(*, semantic_models: list[dict], metrics: list[dict]) -> MetricFlowProject:
    return MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=semantic_models,
        metrics=metrics,
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )


def test_validate_project_for_import_blocks_name_cleaning() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "orders",
                "model": "ref('orders')",
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {"name": "metric_a", "type": "simple", "label": "指标(1)", "type_params": {"measure": "m"}},
        ],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_NAME_CLEANING" for err in errors)
    cleaning = next(err for err in errors if err.get("code") == "E_NAME_CLEANING")
    meta = cleaning.get("meta") if isinstance(cleaning.get("meta"), dict) else {}
    assert meta.get("file") == "semantic_manifest.json"
    assert "illegal_chars" in meta


def test_validate_project_for_import_blocks_entity_dimension_name_conflict() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "orders",
                "model": "ref('orders')",
                "entities": [{"name": "order_id", "type": "primary", "expr": "order_id"}],
                "measures": [],
                "dimensions": [{"name": "order_id", "type": "categorical"}],
                "defaults": {},
            }
        ],
        metrics=[],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_IDENTIFIER_DIMENSION_CONFLICT" for err in errors)


def test_validate_project_for_import_blocks_biz_name_collision() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "orders",
                "model": "ref('orders')",
                "entities": [],
                "measures": [{"name": "m1", "agg": "sum", "expr": "m1"}],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {"name": "Total-Sales", "type": "simple", "type_params": {"measure": "m1"}},
            {"name": "Total Sales", "type": "simple", "type_params": {"measure": "m1"}},
        ],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_BIZNAME_COLLISION" for err in errors)


def test_validate_project_for_import_blocks_unresolved_metric_model() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "orders",
                "model": "ref('orders')",
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {"name": "broken_metric", "type": "derived", "type_params": {"metrics": [{"name": "missing_ref"}]}},
        ],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_METRIC_MODEL_UNRESOLVED" for err in errors)


def test_validate_project_for_import_accepts_clean_project() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "events",
                "model": "ref('events')",
                "entities": [],
                "measures": [{"name": "visits", "agg": "sum", "expr": "visits"}],
                "dimensions": [{"name": "event_date", "type": "time", "type_params": {"time_granularity": "day"}}],
                "defaults": {"agg_time_dimension": "event_date"},
            }
        ],
        metrics=[{"name": "visits", "type": "simple", "type_params": {"measure": "visits"}}],
    )
    errors = validate_project_for_import(project)
    assert errors == []


def test_validate_project_for_import_accepts_node_relation_alias_model_fallback() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "orders",
                "node_relation": {"alias": "stg_orders"},
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[],
    )
    errors = validate_project_for_import(project)
    assert errors == []


def test_format_validation_tool_error_contains_machine_readable_json() -> None:
    from mf2s2.import_validation import format_validation_tool_error

    text = format_validation_tool_error(
        [
            {
                "code": "E_TEST",
                "object_type": "metric",
                "path": "metrics[0]",
                "message": "boom",
                "meta": {"file": "target/semantic_manifest.json", "illegal_chars": ["("]},
                "original": "a(b)",
                "normalized": "a_b",
                "hint": "fix",
            }
        ]
    )
    assert "MF2S2_VALIDATION_ERRORS=" in text
    assert "file=target/semantic_manifest.json" in text
    assert "illegal_chars" in text
    assert "original:" in text
    payload = text.split("MF2S2_VALIDATION_ERRORS=", 1)[1].strip()
    assert payload.startswith("{") and payload.endswith("}")


def test_validate_project_for_import_raises_on_internal_error() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(semantic_models=[{"name": "bad"}], metrics=[])
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_INVALID_STRUCTURE" for err in errors)


def test_validate_dataset_naming_requires_all_roots_and_valid_biz_name() -> None:
    from mf2s2.import_validation import validate_dataset_naming_for_import

    plan = [
        {"root_model_biz_name": "fact_a", "model_biz_names": ["fact_a", "dim_customer"]},
        {"root_model_biz_name": "fact_c", "model_biz_names": ["fact_c", "dim_customer"]},
    ]

    errors = validate_dataset_naming_for_import(plan, dataset_naming=[{"root_model_biz_name": "fact_a", "name": "在线销售", "biz_name": "销售 数据集"}])
    assert any(err.get("code") == "E_DATASET_NAMING_INCOMPLETE" for err in errors)
    assert any(err.get("code") == "E_DATASET_BIZNAME_INVALID" for err in errors)


def test_validate_dataset_naming_accepts_complete_and_unique_names() -> None:
    from mf2s2.import_validation import validate_dataset_naming_for_import

    plan = [
        {"root_model_biz_name": "fact_a", "model_biz_names": ["fact_a", "dim_customer"]},
        {"root_model_biz_name": "fact_c", "model_biz_names": ["fact_c", "dim_customer"]},
    ]
    naming = [
        {
            "root_model_biz_name": "fact_a",
            "name": "在线销售事实宽表",
            "biz_name": "adventureworks_internet_sales",
            "description": (
                "核心语义模型：fact_a、dim_customer；关键指标：sales_amount、order_count；"
                "用于回答在线销售相关问题，粒度为订单明细。"
            ),
        },
        {
            "root_model_biz_name": "fact_c",
            "name": "经销商销售事实宽表",
            "biz_name": "adventureworks_reseller_sales",
            "description": (
                "核心语义模型：fact_c、dim_customer；关键指标：sales_amount、order_count；"
                "用于回答经销商销售相关问题，粒度为订单明细。"
            ),
        },
    ]
    assert validate_dataset_naming_for_import(plan, dataset_naming=naming) == []


def test_validate_dataset_naming_rejects_missing_or_too_short_description() -> None:
    from mf2s2.import_validation import validate_dataset_naming_for_import

    plan = [
        {"root_model_biz_name": "fact_a", "model_biz_names": ["fact_a", "dim_customer"]},
        {"root_model_biz_name": "fact_c", "model_biz_names": ["fact_c", "dim_customer"]},
    ]

    errors = validate_dataset_naming_for_import(
        plan,
        dataset_naming=[
            {
                "root_model_biz_name": "fact_a",
                "name": "在线销售事实宽表",
                "biz_name": "adventureworks_internet_sales",
                "description": "太短",
            },
            {
                "root_model_biz_name": "fact_c",
                "name": "经销商销售事实宽表",
                "biz_name": "adventureworks_reseller_sales",
            },
        ],
    )
    assert any(err.get("code") == "E_DATASET_DESCRIPTION_TOO_SHORT" for err in errors)
    assert any(err.get("code") == "E_DATASET_DESCRIPTION_REQUIRED" for err in errors)


def test_validate_dataset_naming_accepts_short_description_when_contains_required_sections() -> None:
    from mf2s2.import_validation import validate_dataset_naming_for_import

    plan = [{"root_model_biz_name": "fact_a", "model_biz_names": ["fact_a", "dim_customer"]}]
    naming = [
        {
            "root_model_biz_name": "fact_a",
            "name": "在线销售事实宽表",
            "biz_name": "adventureworks_internet_sales",
            "description": "核心语义模型：fact_a；关键指标：sales_amount。",
        }
    ]
    assert validate_dataset_naming_for_import(plan, dataset_naming=naming) == []


def test_validate_project_for_import_blocks_supersonic_database_field_too_long() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo", "profile": "demo"},
        profiles={
            "demo": {
                "target": "default",
                "outputs": {
                    "default": {
                        "type": "postgresql",
                        "host": "127.0.0.1",
                        "port": "5432",
                        "database": "adventureworks",
                        "schema": "public",
                        "user": "demo",
                        "password": "pw",
                        "label": "x" * 260,
                    }
                },
            }
        },
        semantic_models=[
            {"name": "orders", "model": "ref('orders')", "entities": [], "measures": [], "dimensions": [], "defaults": {}}
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_SUPERSONIC_DATABASE_LIMIT" for err in errors)


def test_validate_project_for_import_blocks_missing_foreign_entity_when_join_key_matches_unique_primary() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [{"name": "order_id", "type": "primary", "expr": "order_id"}],
                "measures": [{"name": "order_cnt", "agg": "count", "expr": "order_id"}],
                "dimensions": [{"name": "customer_id", "type": "categorical"}],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer_id", "type": "primary"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_MISSING_FOREIGN_ENTITY" for err in errors)
    missing = next(err for err in errors if err.get("code") == "E_MISSING_FOREIGN_ENTITY")
    assert missing.get("original") == "customer_id"


def test_validate_project_for_import_blocks_ambiguous_model_rela_inference() -> None:
    from mf2s2.import_validation import validate_project_for_import

    project = _base_project(
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [{"name": "order_id", "type": "primary"}, {"name": "customer", "type": "foreign", "expr": "customer_id"}],
                "measures": [{"name": "order_cnt", "agg": "count", "expr": "order_id"}],
                "dimensions": [{"name": "customer_id", "type": "categorical"}],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer_id", "type": "primary"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "dim_customer_shadow",
                "model": "ref('dim_customer_shadow')",
                "entities": [{"name": "customer_id", "type": "primary"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
    )
    errors = validate_project_for_import(project)
    assert any(err.get("code") == "E_MODEL_RELA_UNRESOLVED" for err in errors)
