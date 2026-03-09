import json
from pathlib import Path
from pathlib import Path

from mf2s2.mapping import (
    _pick_item_display_name,
    SemanticModelRef,
    dimension_biz_name,
    map_domain_req,
    map_profile_to_dataset_meta,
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


def test_map_profile_to_database_respects_output_label_and_description() -> None:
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
                "label": "演示库",
                "description": "演示库描述",
            }
        },
    }
    mapped = map_profile_to_database(profile)
    assert mapped["name"] == "演示库"
    assert mapped["description"] == "演示库描述"


def test_map_profile_to_database_ignores_profiles_root_label_and_description() -> None:
    profile = {
        "label": "数据集中文名",
        "description": "数据集描述",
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
    assert mapped["description"] == "MetricFlow import (demo)"


def test_map_profile_to_database_ignores_profiles_root_label_and_description_with_profile_name() -> None:
    profiles = {
        "label": "全局中文名",
        "description": "全局描述",
        "demo": {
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
        },
    }
    mapped = map_profile_to_database(profiles, profile_name="demo")
    assert mapped["name"] == "demo"
    assert mapped["description"] == "MetricFlow import (demo)"


def test_map_profile_to_database_requires_target_output() -> None:
    profile = {
        "target": "dev",
        "outputs": {"prod": {"type": "postgres", "host": "localhost", "port": 5432, "dbname": "demo"}},
    }
    try:
        map_profile_to_database(profile)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "outputs 缺少" in str(exc)


def test_map_profile_to_dataset_meta_prefers_profile_level_label_and_description() -> None:
    name, description = map_profile_to_dataset_meta(
        {"demo": {"label": "数据集中文名", "description": "数据集描述"}},
        profile_name="demo",
        fallback_name="fallback",
        fallback_description="fallback desc",
    )
    assert name == "数据集中文名"
    assert description == "数据集描述"


def test_map_profile_to_dataset_meta_falls_back_to_fallbacks() -> None:
    name, description = map_profile_to_dataset_meta(
        {"demo": {}},
        profile_name="demo",
        fallback_name="fallback",
        fallback_description="fallback desc",
    )
    assert name == "fallback"
    assert description == "fallback desc"


def test_map_profile_to_database_requires_profile_name_when_profiles_has_multiple_profiles() -> None:
    profiles = {
        "a": {"target": "dev", "outputs": {"dev": {"type": "postgres", "host": "a", "port": 5432, "dbname": "x"}}},
        "b": {"target": "dev", "outputs": {"dev": {"type": "postgres", "host": "b", "port": 5432, "dbname": "y"}}},
    }
    try:
        map_profile_to_database(profiles)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "profile 字段" in str(exc)


def test_map_profile_to_dataset_meta_requires_profile_name_when_profiles_has_multiple_profiles() -> None:
    profiles = {
        "a": {"label": "A", "description": "AA"},
        "b": {"label": "B", "description": "BB"},
    }
    try:
        map_profile_to_dataset_meta(
            profiles,
            profile_name="missing",
            fallback_name="fallback",
            fallback_description="fallback desc",
        )
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "profile='missing'" in str(exc)


def test_map_domain_req_prefers_vars_label_and_description() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo_project",
        dbt_project={
            "name": "demo_project",
            "vars": {"label": "数据域中文名", "description": "数据域描述"},
        },
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
    )
    req = map_domain_req(project)
    assert req["name"] == "数据域中文名"
    assert req["description"] == "数据域描述"
    assert req["bizName"] == "demo_project"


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
    assert req["metricDefineByMeasureParams"]["measures"][0]["bizName"] == "transactions"
    assert json.loads(req["typeParamsJson"])["name"] == "transactions"


def test_map_metric_req_simple_measure_object() -> None:
    metric = {
        "name": "total_sales_amount",
        "type": "simple",
        "type_params": {"measure": {"name": "sales_amount"}},
    }
    measures = {
        "sales_amount": {
            "name": "总销售金额",
            "bizName": "fact_internet_sales_sales_amount",
            "agg": "SUM",
            "expr": "sales_amount",
        }
    }

    req = map_metric_req(metric, model_id=1, measures_by_name=measures)

    assert req["metricDefineType"] == "MEASURE"
    assert isinstance(req["metricDefineByMeasureParams"]["expr"], str)
    assert req["metricDefineByMeasureParams"]["expr"] == "fact_internet_sales_sales_amount"
    assert (
        req["metricDefineByMeasureParams"]["measures"][0]["bizName"]
        == "fact_internet_sales_sales_amount"
    )


def test_map_metric_req_cumulative_uses_metric_define() -> None:
    metric = {
        "name": "transactions_7d",
        "type": "cumulative",
        "type_params": {
            "cumulative_type_params": {
                "metric": {"name": "transactions"},
                "window": {"count": 7, "granularity": "day"},
            }
        },
    }
    req = map_metric_req(metric, model_id=1, measures_by_name={})
    assert req["metricDefineType"] == "METRIC"
    assert req["metricDefineByMetricParams"]["expr"] == "transactions"
    assert {"id": None, "bizName": "transactions"} in req["metricDefineByMetricParams"]["metrics"]


def test_map_metric_req_conversion_rate_uses_metric_define() -> None:
    metric = {
        "name": "signup_rate",
        "type": "conversion",
        "type_params": {
            "conversion_type_params": {
                "entity": "user",
                "base_metric": {"name": "visits"},
                "conversion_metric": {"name": "signups"},
                "calculation": "conversion_rate",
            }
        },
    }
    req = map_metric_req(metric, model_id=1, measures_by_name={})
    assert req["metricDefineType"] == "METRIC"
    assert req["metricDefineByMetricParams"]["expr"] == "signups / visits"
    metric_biz_names = {item["bizName"] for item in req["metricDefineByMetricParams"]["metrics"]}
    assert metric_biz_names == {"visits", "signups"}


def test_map_metric_req_conversion_rate_supports_measure_inputs() -> None:
    metric = {
        "name": "signup_rate",
        "type": "conversion",
        "type_params": {
            "conversion_type_params": {
                "entity": "user",
                "base_measure": {"name": "visits"},
                "conversion_measure": {"name": "signups"},
                "calculation": "conversion_rate",
            }
        },
    }
    measures_by_name = {
        "visits": {"name": "visits", "bizName": "user_visits", "agg": "sum", "expr": "visits"},
        "signups": {"name": "signups", "bizName": "user_signups", "agg": "sum", "expr": "signups"},
    }
    req = map_metric_req(metric, model_id=1, measures_by_name=measures_by_name)
    assert req["metricDefineType"] == "MEASURE"
    assert req["metricDefineByMeasureParams"]["expr"] == "user_signups / user_visits"
    assert len(req["metricDefineByMeasureParams"]["measures"]) == 2
    biz_names = {item["bizName"] for item in req["metricDefineByMeasureParams"]["measures"]}
    assert biz_names == {"user_visits", "user_signups"}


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
        project_configuration={},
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
    assert model_detail["identifiers"][0]["bizName"] == "customer_key"
    assert model_detail["identifiers"][0]["fieldName"] == "customer_key"
    assert model_detail["identifiers"][0]["type"] == "foreign"
    assert model_detail["identifiers"][0]["isCreateDimension"] == 1


def test_map_model_req_does_not_materialize_entity_keys_as_dimensions() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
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
        entities=[{"name": "customer", "expr": "customer_key", "type": "foreign"}],
        measures=[],
        dimensions=[],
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
    assert all(dim.get("type") not in ("primary_key", "foreign_key") for dim in model_detail["dimensions"])


def test_map_model_req_skips_identifier_when_same_name_exists_in_dimensions() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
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


def test_map_model_req_preserves_model_label_when_dimensions_have_labels() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
    )
    model = SemanticModelRef(
        raw={"name": "dim_product", "label": "产品维度表"},
        name="dim_product",
        model_ref="ref('dim_product')",
        description=None,
        source_path=None,
        defaults={},
        entities=[],
        measures=[],
        dimensions=[{"name": "size", "label": "尺寸", "type": "categorical", "expr": "size"}],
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

    assert req["name"] == "产品维度表"
    assert req["modelDetail"]["dimensions"][0]["name"] == "尺寸"


def test_map_model_req_uses_node_relation_schema_and_alias() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="adventureworks_sales_analysis",
        dbt_project={"name": "adventureworks_sales_analysis"},
        profiles={},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest={},
    )
    model = SemanticModelRef(
        raw={
            "name": "dim_product",
            "label": "产品维度表",
            "node_relation": {
                "alias": "stg_adventureworks__dim_product",
                "schema_name": "public_staging",
                "database": "metricsys",
            },
        },
        name="dim_product",
        model_ref="ref('dim_product')",
        description=None,
        source_path=None,
        defaults={},
        entities=[],
        measures=[],
        dimensions=[],
        model_database="metricsys",
        model_schema="public_staging",
    )

    req = map_model_req(
        model=model,
        database_id=1,
        domain_id=1,
        project=project,
        db_type="postgresql",
        profile_map={"schema": "public", "database": "metricsys"},
        include_project_ext=False,
    )

    assert req["dbName"] == "public_staging"
    assert req["tableName"] == "stg_adventureworks__dim_product"
    assert req["modelDetail"]["tableQuery"] == "public_staging.stg_adventureworks__dim_product"


def test_sanitize_supersonic_name_removes_parentheses() -> None:
    assert sanitize_supersonic_name("库存周转率（出库/库存）", "fallback") == "库存周转率_出库/库存"
    assert sanitize_supersonic_name("name(test)", "fallback") == "name_test"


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
    assert req["name"] == "库存周转率_出库/库存"


def test_map_metric_req_persists_agg_time_dimension_in_ext() -> None:
    metric = {
        "name": "transactions",
        "type": "simple",
        "type_params": {"measure": "transactions"},
    }
    measures = {"transactions": {"name": "transactions", "agg": "SUM", "expr": "transactions"}}

    req = map_metric_req(metric, model_id=1, measures_by_name=measures, agg_time_dimension="order_date")

    assert req["ext"]["metricflow"]["name"] == "transactions"
    assert req["ext"]["agg_time_dimension"] == "order_date"
