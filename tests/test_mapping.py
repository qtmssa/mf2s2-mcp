import json
from pathlib import Path

from mf2s2.mapping import (
    _pick_item_display_name,
    SemanticModelRef,
    dimension_biz_name,
    map_metric_req,
    map_model_req,
    map_profile_to_database,
    sanitize_supersonic_name,
)
from mf2s2.metricflow.manifest import MetricFlowProject


def test_map_profile_to_database() -> None:
    profile = {
        "target": "dev",
        "outputs": {
            "dev": {
                "type": "postgres",
                "host": "localhost",
                "port": 5432,
                "dbname": "demo",
                "schema": "public",
                "user": "demo",
                "password": "secret",
                "name": "demo",
            }
        },
    }
    mapped = map_profile_to_database(profile)
    assert mapped["name"] == "demo"
    assert mapped["database"] == "demo"
    assert mapped["url"] == "jdbc:postgresql://localhost:5432/demo"


def test_map_metric_req_simple() -> None:
    metric = {
        "name": "transactions",
        "type": "simple",
        "type_params": {"measure": "transactions"},
    }
    measures = {"transactions": {"name": "transactions", "agg": "SUM", "expr": "transactions"}}

    req = map_metric_req(metric, model_id=1, measures_by_name=measures)

    assert req["metricDefineType"] == "MEASURE"
    assert req["metricDefineByMeasureParams"]["expr"] == "transactions"
    assert json.loads(req["typeParamsJson"])["name"] == "transactions"


def test_map_metric_req_simple_measure_object() -> None:
    metric = {
        "name": "total_sales_amount",
        "type": "simple",
        "type_params": {"measure": {"name": "sales_amount"}},
    }
    measures = {"sales_amount": {"name": "sales_amount", "agg": "SUM", "expr": "sales_amount"}}

    req = map_metric_req(metric, model_id=1, measures_by_name=measures)

    assert req["metricDefineType"] == "MEASURE"
    assert isinstance(req["metricDefineByMeasureParams"]["expr"], str)
    assert req["metricDefineByMeasureParams"]["expr"] == "sales_amount"


def test_pick_item_display_name_prefers_chinese_label() -> None:
    item = {
        "name": "total_sales_amount",
        "label": "总销售金额",
        "description": "all sales amount",
    }
    assert _pick_item_display_name(item, "fallback") == "总销售金额"


def test_pick_item_display_name_falls_back_to_chinese_description() -> None:
    item = {
        "name": "order_quantity",
        "description": "订单数量总和",
    }
    assert _pick_item_display_name(item, "fallback") == "订单数量总和"


def test_dimension_biz_name_prefixed_by_model() -> None:
    assert dimension_biz_name("fact_internet_sales", "date_day") == "fact_internet_sales__date_day"


def test_map_model_req_uses_domain_unique_dimension_biz_name() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        time_spines=[],
        source_files=[],
    )
    model = SemanticModelRef(
        raw={"name": "fact_sales"},
        name="fact_sales",
        model_ref="ref('fact_sales')",
        description=None,
        source_path=None,
        defaults={},
        entities=[{"name": "customer_key", "type": "foreign"}],
        measures=[],
        dimensions=[{"name": "date_day", "type": "time", "expr": "date_day", "type_params": {}}],
    )

    req = map_model_req(
        model=model,
        database_id=1,
        domain_id=1,
        project=project,
        db_type="postgresql",
        profile_map={"database": "demo"},
        include_project_ext=False,
    )

    model_detail = req["modelDetail"]
    assert model_detail["dimensions"][0]["bizName"] == "fact_sales__date_day"
    assert model_detail["identifiers"][0]["bizName"] == "fact_sales__customer_key"
    assert model_detail["identifiers"][0]["isCreateDimension"] == 0


def test_map_model_req_skips_identifier_when_same_name_exists_in_dimensions() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        time_spines=[],
        source_files=[],
    )
    model = SemanticModelRef(
        raw={"name": "time_spine"},
        name="time_spine",
        model_ref="ref('time_spine')",
        description=None,
        source_path=None,
        defaults={},
        entities=[{"name": "date_day", "expr": "date_day", "type": "primary"}],
        measures=[],
        dimensions=[{"name": "date_day", "type": "time", "expr": "date_day", "type_params": {}}],
    )
    req = map_model_req(
        model=model,
        database_id=1,
        domain_id=1,
        project=project,
        db_type="postgresql",
        profile_map={"database": "demo"},
        include_project_ext=False,
    )
    model_detail = req["modelDetail"]
    assert model_detail["dimensions"][0]["bizName"] == "time_spine__date_day"
    assert model_detail["identifiers"] == []


def test_sanitize_supersonic_name_removes_parentheses() -> None:
    assert sanitize_supersonic_name("库存周转率（出库/库存）", "fallback") == "库存周转率 出库/库存"
    assert sanitize_supersonic_name("name(test)", "fallback") == "name test"


def test_map_metric_req_name_sanitized() -> None:
    metric = {
        "name": "inventory_turnover",
        "label": "库存周转率（出库/库存）",
        "type": "simple",
        "type_params": {"measure": "inventory_turnover"},
    }
    measures = {
        "inventory_turnover": {
            "name": "inventory_turnover",
            "agg": "SUM",
            "expr": "inventory_turnover",
        }
    }
    req = map_metric_req(metric, model_id=1, measures_by_name=measures)
    assert req["name"] == "库存周转率 出库/库存"
