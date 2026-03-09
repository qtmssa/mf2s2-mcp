from __future__ import annotations

from pathlib import Path

from mf2s2.mapping import build_project_graph
from mf2s2.metricflow.manifest import MetricFlowProject
from mf2s2.supersonic.importer import (
    SupersonicImporter,
    _resolve_metric_model_map,
    _build_dataset_model_configs,
    _extract_dataset_model_config_ids,
    _has_invalid_dataset_model_configs,
    _upsert_datasets_by_model_components,
    build_dataset_plan,
    _infer_model_relas_from_metricflow,
    _split_models_by_directional_groups,
    _upsert_domain_canvas_from_model_relas,
)


class _DummyClient:
    pass


def test_match_database_reuses_same_host_port_database() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    expected = {
        "type": "postgresql",
        "host": "127.0.0.1",
        "port": "5432",
        "database": "adventureworks",
        "schema": "public",
        "username": "new_user",
    }
    databases = [
        {
            "id": 101,
            "type": "postgresql",
            "host": "127.0.0.1",
            "port": 5432,
            "database": "adventureworks",
            "schema": "public",
            "username": "old_user",
        }
    ]
    matched = importer._match_database(databases, expected)
    assert matched is not None
    assert matched.get("id") == 101


def test_match_database_reuses_by_name_when_connection_fields_missing() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    expected = {
        "type": "postgresql",
        "name": "mf_tutorial_project",
        "database": "",
        "host": "",
        "port": "",
    }
    databases = [
        {"id": 201, "type": "postgresql", "name": "mf_tutorial_project"},
        {"id": 202, "type": "postgresql", "name": "other"},
    ]
    matched = importer._match_database(databases, expected)
    assert matched is not None
    assert matched.get("id") == 201


def test_build_dataset_model_configs_contains_model_id() -> None:
    configs = _build_dataset_model_configs(
        model_ids=[12, 13],
        metric_ids={101, 102},
        dimension_ids={201},
    )
    assert len(configs) == 2
    assert configs[0]["id"] == 12
    assert configs[1]["id"] == 13
    assert configs[0]["includesAll"] is True
    assert configs[0]["metrics"] == [101, 102]
    assert configs[0]["dimensions"] == [201]


def test_split_models_by_directional_groups_splits_a_to_b_back_from_c() -> None:
    # a -> b <- c 应拆成 [a,b] 和 [c,b]，而不是把 a,b,c 全部合并到一个 dataset。
    groups = _split_models_by_directional_groups(
        [1, 2, 3],
        [
            {"fromModelId": 1, "toModelId": 2},
            {"fromModelId": 3, "toModelId": 2},
        ],
    )
    assert groups == [(1, [1, 2]), (3, [2, 3])]


def test_build_dataset_plan_splits_directional_groups_and_excludes_time_spine() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_a",
                "model": "ref('fact_a')",
                "entities": [{"name": "customer", "type": "foreign", "expr": "customer_key"}],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer", "type": "primary", "expr": "customer_key"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "fact_c",
                "model": "ref('fact_c')",
                "entities": [{"name": "customer", "type": "foreign", "expr": "customer_key"}],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            # 约定：time_spine 不参与任何宽表 dataset 的计划计算。
            {
                "name": "time_spine",
                "model": "ref('time_spine')",
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )

    plan = build_dataset_plan(project)
    assert plan == [
        {
            "root_model_biz_name": "fact_a",
            "model_biz_names": ["fact_a", "dim_customer"],
        },
        {
            "root_model_biz_name": "fact_c",
            "model_biz_names": ["fact_c", "dim_customer"],
        },
    ]


def test_upsert_datasets_uses_caller_provided_dataset_naming() -> None:
    class _Client:
        def __init__(self) -> None:
            self.created: list[dict] = []
            self._next_id = 100

        def list_models(self, domain_id: int) -> list[dict]:
            assert domain_id == 13
            return [
                {"id": 1, "bizName": "fact_a"},
                {"id": 2, "bizName": "dim_customer"},
                {"id": 3, "bizName": "fact_c"},
            ]

        def list_datasets(self, domain_id: int) -> list[dict]:
            return []

        def list_metrics(self, model_id: int) -> list[dict]:
            return []

        def list_dimensions(self, model_id: int) -> list[dict]:
            return []

        def create_dataset(self, payload: dict) -> dict:
            self._next_id += 1
            item = dict(payload)
            item["id"] = self._next_id
            self.created.append(dict(item))
            return dict(item)

    client = _Client()
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={"demo": {"target": "default", "outputs": {"default": {"type": "postgresql"}}}},
        semantic_models=[],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )

    dataset_ids = _upsert_datasets_by_model_components(
        client,  # type: ignore[arg-type]
        project,
        13,
        profile_name=None,
        model_ids=[1, 2, 3],
        model_relas=[
            {"fromModelId": 1, "toModelId": 2},
            {"fromModelId": 3, "toModelId": 2},
        ],
        root_model_ids=[1, 3],
        overwrite=False,
        dataset_naming=[
            {
                "root_model_biz_name": "fact_a",
                "name": "在线销售数据集",
                "biz_name": "adventureworks_internet_sales",
            },
            {
                "root_model_biz_name": "fact_c",
                "name": "经销商销售数据集",
                "biz_name": "adventureworks_reseller_sales",
            },
        ],
    )

    assert dataset_ids == [101, 102]
    assert [item["bizName"] for item in client.created] == [
        "adventureworks_internet_sales",
        "adventureworks_reseller_sales",
    ]
    assert [item["name"] for item in client.created] == ["在线销售数据集", "经销商销售数据集"]


def test_upsert_domain_canvas_prunes_stale_edges_and_adds_end_arrow() -> None:
    class _Client:
        def __init__(self) -> None:
            self.payloads: list[dict] = []

        def list_canvases(self, domain_id: int) -> list[dict]:
            assert domain_id == 13
            # existing config contains:
            # - one "template" edge with style.endArrow (user-manual-like)
            # - one stale edge (no corresponding ModelRela)
            return [
                {
                    "id": 2,
                    "domainId": 13,
                    "type": "modelEdgeRelation",
                    "config": (
                        '[{"id":"edge-0.1","source":"DATASOURCE-1","target":"DATASOURCE-2","type":"cubic-horizontal","label":"模型关系编辑",'
                        '"curvePosition":[0.5,0.5],"minCurveOffset":[0,0],"sourceAnchor":2,"targetAnchor":1,'
                        '"style":{"endArrow":true,"stroke":"#296df3"}},'
                        '{"id":"edge-stale","source":"DATASOURCE-9","target":"DATASOURCE-10","type":"cubic-horizontal","label":"模型关系编辑"}]'
                    ),
                }
            ]

        def create_or_update_canvas(self, payload: dict) -> dict:
            self.payloads.append(dict(payload))
            return dict(payload)

    client = _Client()
    _upsert_domain_canvas_from_model_relas(
        client,  # type: ignore[arg-type]
        13,
        [
            {"fromModelId": 1, "toModelId": 2},
            {"fromModelId": 3, "toModelId": 2},
        ],
    )

    assert client.payloads
    updated = client.payloads[-1]
    assert updated.get("type") == "modelEdgeRelation"

    import json

    edges = json.loads(updated.get("config") or "[]")
    assert isinstance(edges, list)
    assert len(edges) == 2
    sigs = {(e.get("source"), e.get("target")) for e in edges if isinstance(e, dict)}
    assert sigs == {("DATASOURCE-1", "DATASOURCE-2"), ("DATASOURCE-3", "DATASOURCE-2")}
    for e in edges:
        assert isinstance(e, dict)
        style = e.get("style")
        assert isinstance(style, dict)
        assert style.get("endArrow") is True


def test_has_invalid_dataset_model_configs_detects_missing_id() -> None:
    dirty = {
        "id": 26,
        "dataSetDetail": {
            "dataSetModelConfigs": [
                {
                    "includesAll": True,
                    "metrics": [1],
                    "dimensions": [2],
                }
            ]
        },
    }
    assert _has_invalid_dataset_model_configs(dirty) is True


def test_extract_dataset_model_config_ids_supports_id_and_model_id() -> None:
    payload = {
        "dataSetDetail": {
            "dataSetModelConfigs": [
                {"id": 10, "includesAll": True},
                {"modelId": "11", "includesAll": True},
                {"id": None, "modelId": None},
            ]
        }
    }
    assert _extract_dataset_model_config_ids(payload) == [10, 11]
    assert _has_invalid_dataset_model_configs(payload) is True


def test_import_project_fails_when_metric_model_unresolved() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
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
            {
                "name": "broken_metric",
                "type": "derived",
                "type_params": {"metrics": [{"name": "missing_ref"}]},
            }
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
    )

    try:
        importer.import_project(project)
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "broken_metric" in str(exc)


def test_resolve_metric_model_map_supports_cumulative_and_conversion() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "events",
                "model": "ref('events')",
                "entities": [],
                "measures": [
                    {"name": "visits", "agg": "sum", "expr": "visits", "create_metric": True},
                    {"name": "signups", "agg": "sum", "expr": "signups", "create_metric": True},
                ],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {"name": "visits", "type": "simple", "type_params": {"measure": "visits"}},
            {"name": "signups", "type": "simple", "type_params": {"measure": "signups"}},
            {
                "name": "visits_7d",
                "type": "cumulative",
                "type_params": {
                    "cumulative_type_params": {
                        "metric": {"name": "visits"},
                        "window": {"count": 7, "granularity": "day"},
                    }
                },
            },
            {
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
            },
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    metric_model_map = _resolve_metric_model_map(project, graph)
    assert metric_model_map["visits"] == "events"
    assert metric_model_map["signups"] == "events"
    assert metric_model_map["visits_7d"] == "events"
    assert metric_model_map["signup_rate"] == "events"


def test_resolve_metric_model_map_supports_supersonic_snapshot_measures() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "在线销售事实表",
                "model": "fact_internet_sales",
                "entities": [],
                "measures": [
                    {
                        "name": "order_quantity",
                        "agg": "sum",
                        "expr": "order_quantity",
                        "bizName": "fact_internet_sales_order_quantity",
                        "isCreateMetric": 0,
                        "fieldName": "order_quantity",
                    }
                ],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {
                "name": "total_order_quantity",
                "type": "simple",
                "type_params": {"measure": {"name": "order_quantity"}},
            }
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    assert graph.models[0].name == "fact_internet_sales"
    metric_model_map = _resolve_metric_model_map(project, graph)
    assert metric_model_map["total_order_quantity"] == "fact_internet_sales"


def test_resolve_metric_model_map_raises_on_ambiguous_measure_owner() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_internet_sales",
                "model": "ref('fact_internet_sales')",
                "entities": [],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "fact_reseller_sales",
                "model": "ref('fact_reseller_sales')",
                "entities": [],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[
            {"name": "total_sales_amount", "type": "simple", "type_params": {"measure": {"name": "sales_amount"}}},
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    try:
        _resolve_metric_model_map(project, graph, snapshot=None)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        message = str(exc)
        assert "total_sales_amount" in message
        assert "sales_amount" in message
        assert "fact_internet_sales" in message and "fact_reseller_sales" in message


def test_resolve_metric_model_map_raises_on_cross_model_measures() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [],
                "measures": [{"name": "order_cnt", "agg": "sum", "expr": "order_cnt"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "fact_payments",
                "model": "ref('fact_payments')",
                "entities": [],
                "measures": [{"name": "payment_cnt", "agg": "sum", "expr": "payment_cnt"}],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[
            {
                "name": "payment_rate",
                "type": "ratio",
                "type_params": {"numerator": {"name": "payment_cnt"}, "denominator": {"name": "order_cnt"}},
            },
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    try:
        _resolve_metric_model_map(project, graph, snapshot=None)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        message = str(exc)
        assert "payment_rate" in message
        assert "payment_cnt" in message and "order_cnt" in message
        assert "fact_orders" in message and "fact_payments" in message


def test_resolve_metric_model_map_prefers_declared_semantic_model_over_measure_inference() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_internet_sales",
                "model": "ref('fact_internet_sales')",
                "entities": [],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
            {
                "name": "fact_reseller_sales",
                "model": "ref('fact_reseller_sales')",
                "entities": [],
                "measures": [{"name": "sales_amount", "agg": "sum", "expr": "sales_amount"}],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[
            {
                "name": "total_sales_amount",
                "type": "simple",
                "type_params": {
                    "measure": {"name": "sales_amount"},
                    "metric_aggregation_params": {"semantic_model": "fact_reseller_sales"},
                },
            },
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    metric_model_map = _resolve_metric_model_map(project, graph, snapshot=None)
    assert metric_model_map["total_sales_amount"] == "fact_reseller_sales"


def test_resolve_metric_model_map_raises_when_declared_semantic_model_unknown() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [],
                "measures": [{"name": "order_cnt", "agg": "sum", "expr": "order_cnt"}],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[
            {
                "name": "total_orders",
                "type": "simple",
                "type_params": {
                    "measure": {"name": "order_cnt"},
                    "metric_aggregation_params": {"semantic_model": "missing_model"},
                },
            },
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    try:
        _resolve_metric_model_map(project, graph, snapshot=None)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        message = str(exc)
        assert "missing_model" in message
        assert "total_orders" in message


def test_resolve_metric_model_map_supports_snapshot_dataset_metric_mapping() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "events",
                "model": "ref('events')",
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {
                "name": "metric_x",
                "type": "simple",
                "type_params": {"measure": {"name": "missing_measure"}},
            }
        ],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    snapshot = {
        "datasets": [
            {
                "dataSetModelConfigs": [
                    {
                        "modelBizName": "events",
                        "includesAll": True,
                        "metrics": [{"bizName": "metric_x"}],
                        "dimensions": [],
                    }
                ]
            }
        ]
    }
    metric_model_map = _resolve_metric_model_map(project, graph, snapshot=snapshot)
    assert metric_model_map["metric_x"] == "events"


def test_infer_model_relas_from_metricflow_builds_left_join_from_foreign_to_primary() -> None:
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [
                    {"name": "order_id", "type": "primary"},
                    {"name": "customer", "type": "foreign", "expr": "customer_id"},
                ],
                "measures": [],
                "dimensions": [],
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
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    graph = build_project_graph(project)
    relas = _infer_model_relas_from_metricflow(graph)
    assert len(relas) == 1
    assert relas[0]["joinType"] == "LEFT"
    assert relas[0]["joinConditions"] == [
        {"leftField": "customer_id", "operator": "=", "rightField": "customer_id"}
    ]


def test_import_project_creates_pk_fk_dimensions_and_model_relas_without_snapshot() -> None:
    class _Client:
        def __init__(self) -> None:
            self._db_id = 100
            self._domain_id = 200
            self._model_id = 300
            self._dimension_id = 400
            self._dataset_id = 500
            self._rela_id = 600
            self._metric_id = 700
            self.databases: list[dict] = []
            self.domains: list[dict] = []
            self.models: dict[int, list[dict]] = {}
            self.dimensions: dict[int, list[dict]] = {}
            self.metrics: dict[int, list[dict]] = {}
            self.datasets: dict[int, list[dict]] = {}
            self.model_relas: dict[int, list[dict]] = {}
            self.deleted_metric_ids: list[int] = []
            self.order_cnt_metric_id: int | None = None
            self.should_delete_metric_id: int | None = None

        def list_databases(self) -> list[dict]:
            return list(self.databases)

        def create_or_update_database(self, payload: dict) -> dict:
            self._db_id += 1
            item = dict(payload)
            item["id"] = self._db_id
            self.databases.append(item)
            return item

        def list_domains(self) -> list[dict]:
            return list(self.domains)

        def create_domain(self, payload: dict) -> dict:
            self._domain_id += 1
            item = dict(payload)
            item["id"] = self._domain_id
            self.domains.append(item)
            return item

        def update_domain(self, payload: dict) -> dict:
            return dict(payload)

        def list_models(self, domain_id: int) -> list[dict]:
            return list(self.models.get(domain_id, []))

        def create_model(self, payload: dict) -> dict:
            domain_id = int(payload.get("domainId") or 0)
            self._model_id += 1
            item = dict(payload)
            item["id"] = self._model_id
            self.models.setdefault(domain_id, []).append(item)
            self.dimensions.setdefault(self._model_id, [])
            self.metrics.setdefault(self._model_id, [])
            if str(item.get("bizName") or "") == "fact_orders":
                # 模拟 Supersonic 的“快速创建指标”已生成同名 metric，并混入一个多余指标供覆盖删除测试。
                self._metric_id += 1
                self.order_cnt_metric_id = self._metric_id
                self.metrics[self._model_id].append({"id": self._metric_id, "bizName": "order_cnt"})
                self._metric_id += 1
                self.should_delete_metric_id = self._metric_id
                self.metrics[self._model_id].append({"id": self._metric_id, "bizName": "should_delete"})
            return item

        def update_model(self, payload: dict) -> dict:
            return dict(payload)

        def delete_model(self, model_id: int) -> None:
            return None

        def list_dimensions(self, model_id: int) -> list[dict]:
            return list(self.dimensions.get(model_id, []))

        def create_dimension(self, payload: dict) -> dict:
            self._dimension_id += 1
            item = dict(payload)
            item["id"] = self._dimension_id
            self.dimensions.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_dimension(self, payload: dict) -> dict:
            return self.create_dimension(payload)

        def delete_dimension(self, dimension_id: int) -> None:
            return None

        def list_metrics(self, model_id: int) -> list[dict]:
            return list(self.metrics.get(model_id, []))

        def create_metric_req(self, payload: dict) -> dict:
            self._metric_id += 1
            item = dict(payload)
            item["id"] = self._metric_id
            self.metrics.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_metric(self, payload: dict) -> dict:
            return self.create_metric_req(payload)

        def delete_metric(self, metric_id: int) -> None:
            self.deleted_metric_ids.append(int(metric_id))
            for model_id, items in list(self.metrics.items()):
                self.metrics[model_id] = [m for m in items if int(m.get("id") or 0) != int(metric_id)]

        def list_datasets(self, domain_id: int) -> list[dict]:
            return list(self.datasets.get(domain_id, []))

        def create_dataset(self, payload: dict) -> dict:
            self._dataset_id += 1
            item = dict(payload)
            item["id"] = self._dataset_id
            self.datasets.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def update_dataset(self, payload: dict) -> dict:
            return self.create_dataset(payload)

        def delete_dataset(self, dataset_id: int) -> None:
            return None

        def list_model_relas(self, domain_id: int) -> list[dict]:
            return list(self.model_relas.get(domain_id, []))

        def create_model_rela(self, payload: dict) -> dict:
            self._rela_id += 1
            item = dict(payload)
            item["id"] = self._rela_id
            self.model_relas.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def delete_model_rela(self, rela_id: int) -> None:
            return None

    client = _Client()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo", "profile": "demo"},
        profiles={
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
            }
        },
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [
                    {"name": "order_id", "type": "primary"},
                    {"name": "customer", "type": "foreign", "expr": "customer_id"},
                ],
                "measures": [{"name": "order_cnt", "agg": "count", "expr": "order_id", "create_metric": True}],
                "dimensions": [],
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
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    summary = importer.import_project(project)
    assert summary.domain_id is not None
    domain_id = int(summary.domain_id)
    assert len(client.model_relas.get(domain_id, [])) == 1
    rela = client.model_relas[domain_id][0]
    assert rela["joinType"] == "LEFT"
    assert rela["joinConditions"] == [
        {"leftField": "customer_id", "operator": "=", "rightField": "customer_id"}
    ]

    model_ids = summary.model_ids
    assert len(model_ids) == 2
    fact_model_id = model_ids[0]
    dim_model_id = model_ids[1]

    fact_model = next(m for m in client.models[domain_id] if int(m.get("id") or 0) == fact_model_id)
    dim_model = next(m for m in client.models[domain_id] if int(m.get("id") or 0) == dim_model_id)
    fact_identifiers = (fact_model.get("modelDetail") or {}).get("identifiers") or []
    dim_identifiers = (dim_model.get("modelDetail") or {}).get("identifiers") or []
    assert any(i.get("type") == "primary" and i.get("fieldName") == "order_id" for i in fact_identifiers)
    assert any(i.get("type") == "foreign" and i.get("fieldName") == "customer_id" for i in fact_identifiers)
    assert any(i.get("type") == "primary" and i.get("fieldName") == "customer_id" for i in dim_identifiers)

    fact_metrics = client.metrics.get(fact_model_id, [])
    assert any(m.get("bizName") == "order_cnt" for m in fact_metrics)
    assert not any(m.get("bizName") == "should_delete" for m in fact_metrics)
    assert client.should_delete_metric_id in client.deleted_metric_ids
    assert client.order_cnt_metric_id not in client.deleted_metric_ids


def test_import_project_creates_datasets_by_connected_components_and_excludes_time_spine() -> None:
    class _Client:
        def __init__(self) -> None:
            self._db_id = 100
            self._domain_id = 200
            self._model_id = 300
            self._dimension_id = 400
            self._dataset_id = 500
            self._rela_id = 600
            self.databases: list[dict] = []
            self.domains: list[dict] = []
            self.models: dict[int, list[dict]] = {}
            self.dimensions: dict[int, list[dict]] = {}
            self.metrics: dict[int, list[dict]] = {}
            self.datasets: dict[int, list[dict]] = {}
            self.model_relas: dict[int, list[dict]] = {}

        def list_databases(self) -> list[dict]:
            return list(self.databases)

        def create_or_update_database(self, payload: dict) -> dict:
            self._db_id += 1
            item = dict(payload)
            item["id"] = self._db_id
            self.databases.append(item)
            return item

        def list_domains(self) -> list[dict]:
            return list(self.domains)

        def create_domain(self, payload: dict) -> dict:
            self._domain_id += 1
            item = dict(payload)
            item["id"] = self._domain_id
            self.domains.append(item)
            return item

        def update_domain(self, payload: dict) -> dict:
            return dict(payload)

        def list_models(self, domain_id: int) -> list[dict]:
            return list(self.models.get(domain_id, []))

        def create_model(self, payload: dict) -> dict:
            domain_id = int(payload.get("domainId") or 0)
            self._model_id += 1
            item = dict(payload)
            item["id"] = self._model_id
            self.models.setdefault(domain_id, []).append(item)
            self.dimensions.setdefault(self._model_id, [])
            self.metrics.setdefault(self._model_id, [])
            return item

        def update_model(self, payload: dict) -> dict:
            return dict(payload)

        def delete_model(self, model_id: int) -> None:
            return None

        def list_dimensions(self, model_id: int) -> list[dict]:
            return list(self.dimensions.get(model_id, []))

        def create_dimension(self, payload: dict) -> dict:
            self._dimension_id += 1
            item = dict(payload)
            item["id"] = self._dimension_id
            self.dimensions.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_dimension(self, payload: dict) -> dict:
            return self.create_dimension(payload)

        def delete_dimension(self, dimension_id: int) -> None:
            return None

        def list_metrics(self, model_id: int) -> list[dict]:
            return list(self.metrics.get(model_id, []))

        def create_metric_req(self, payload: dict) -> dict:
            return dict(payload)

        def update_metric(self, payload: dict) -> dict:
            return dict(payload)

        def delete_metric(self, metric_id: int) -> None:
            return None

        def list_datasets(self, domain_id: int) -> list[dict]:
            return list(self.datasets.get(domain_id, []))

        def create_dataset(self, payload: dict) -> dict:
            self._dataset_id += 1
            item = dict(payload)
            item["id"] = self._dataset_id
            self.datasets.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def update_dataset(self, payload: dict) -> dict:
            return self.create_dataset(payload)

        def delete_dataset(self, dataset_id: int) -> None:
            return None

        def list_model_relas(self, domain_id: int) -> list[dict]:
            return list(self.model_relas.get(domain_id, []))

        def create_model_rela(self, payload: dict) -> dict:
            self._rela_id += 1
            item = dict(payload)
            item["id"] = self._rela_id
            self.model_relas.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def delete_model_rela(self, rela_id: int) -> None:
            return None

    client = _Client()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo", "profile": "demo"},
        profiles={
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
            }
        },
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [
                    {"name": "order_id", "type": "primary"},
                    {"name": "customer", "type": "foreign", "expr": "customer_id"},
                ],
                "measures": [],
                "dimensions": [{"name": "order_date", "type": "time", "expr": None, "label": "订单日期"}],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer_id", "type": "primary"}],
                "measures": [],
                "dimensions": [{"name": "customer_id", "type": "categorical", "expr": None, "label": "客户ID"}],
                "defaults": {},
            },
            {
                "name": "fact_returns",
                "model": "ref('fact_returns')",
                "entities": [
                    {"name": "return_id", "type": "primary"},
                    {"name": "product", "type": "foreign", "expr": "product_id"},
                ],
                "measures": [],
                "dimensions": [{"name": "return_date", "type": "time", "expr": None, "label": "退货日期"}],
                "defaults": {},
            },
            {
                "name": "dim_product",
                "model": "ref('dim_product')",
                "entities": [{"name": "product_id", "type": "primary"}],
                "measures": [],
                "dimensions": [{"name": "product_id", "type": "categorical", "expr": None, "label": "产品ID"}],
                "defaults": {},
            },
            {
                "name": "time_spine",
                "model": "ref('time_spine')",
                "entities": [{"name": "date_day", "type": "primary", "expr": "date_day"}],
                "measures": [],
                "dimensions": [{"name": "date_day", "type": "time", "expr": None, "label": "日期"}],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    summary = importer.import_project(project)
    domain_id = int(summary.domain_id or 0)

    models = client.models.get(domain_id, [])
    model_id_by_biz = {m.get("bizName"): int(m.get("id") or 0) for m in models}
    assert model_id_by_biz.get("time_spine")

    datasets = client.datasets.get(domain_id, [])
    assert len(datasets) == 2

    component_sets: list[set[int]] = []
    for ds in datasets:
        detail = ds.get("dataSetDetail") or {}
        configs = detail.get("dataSetModelConfigs") or []
        ids = {int(c.get("id") or 0) for c in configs if isinstance(c, dict) and c.get("id")}
        component_sets.append(ids)
        assert model_id_by_biz["time_spine"] not in ids
        for cfg in configs:
            if not isinstance(cfg, dict):
                continue
            model_id = int(cfg.get("id") or 0)
            expected_dim_ids = sorted(
                int(d.get("id") or 0)
                for d in client.dimensions.get(model_id, [])
                if isinstance(d, dict) and d.get("id")
            )
            assert sorted(int(x) for x in (cfg.get("dimensions") or [])) == expected_dim_ids

    assert {model_id_by_biz["fact_orders"], model_id_by_biz["dim_customer"]} in component_sets
    assert {model_id_by_biz["fact_returns"], model_id_by_biz["dim_product"]} in component_sets


def test_import_project_pk_fk_dimension_prefers_entity_label_over_dimension_name() -> None:
    class _Client:
        def __init__(self) -> None:
            self._db_id = 100
            self._domain_id = 200
            self._model_id = 300
            self._dimension_id = 400
            self._dataset_id = 500
            self._rela_id = 600
            self._metric_id = 700
            self.databases: list[dict] = []
            self.domains: list[dict] = []
            self.models: dict[int, list[dict]] = {}
            self.dimensions: dict[int, list[dict]] = {}
            self.metrics: dict[int, list[dict]] = {}
            self.datasets: dict[int, list[dict]] = {}
            self.model_relas: dict[int, list[dict]] = {}

        def list_databases(self) -> list[dict]:
            return list(self.databases)

        def create_or_update_database(self, payload: dict) -> dict:
            self._db_id += 1
            item = dict(payload)
            item["id"] = self._db_id
            self.databases.append(item)
            return item

        def list_domains(self) -> list[dict]:
            return list(self.domains)

        def create_domain(self, payload: dict) -> dict:
            self._domain_id += 1
            item = dict(payload)
            item["id"] = self._domain_id
            self.domains.append(item)
            return item

        def update_domain(self, payload: dict) -> dict:
            return dict(payload)

        def list_models(self, domain_id: int) -> list[dict]:
            return list(self.models.get(domain_id, []))

        def create_model(self, payload: dict) -> dict:
            domain_id = int(payload.get("domainId") or 0)
            self._model_id += 1
            item = dict(payload)
            item["id"] = self._model_id
            self.models.setdefault(domain_id, []).append(item)
            self.dimensions.setdefault(self._model_id, [])
            self.metrics.setdefault(self._model_id, [])
            return item

        def update_model(self, payload: dict) -> dict:
            return dict(payload)

        def delete_model(self, model_id: int) -> None:
            return None

        def list_dimensions(self, model_id: int) -> list[dict]:
            return list(self.dimensions.get(model_id, []))

        def create_dimension(self, payload: dict) -> dict:
            self._dimension_id += 1
            item = dict(payload)
            item["id"] = self._dimension_id
            self.dimensions.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_dimension(self, payload: dict) -> dict:
            return self.create_dimension(payload)

        def delete_dimension(self, dimension_id: int) -> None:
            return None

        def list_metrics(self, model_id: int) -> list[dict]:
            return list(self.metrics.get(model_id, []))

        def create_metric_req(self, payload: dict) -> dict:
            self._metric_id += 1
            item = dict(payload)
            item["id"] = self._metric_id
            self.metrics.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_metric(self, payload: dict) -> dict:
            return self.create_metric_req(payload)

        def delete_metric(self, metric_id: int) -> None:
            return None

        def list_datasets(self, domain_id: int) -> list[dict]:
            return list(self.datasets.get(domain_id, []))

        def create_dataset(self, payload: dict) -> dict:
            self._dataset_id += 1
            item = dict(payload)
            item["id"] = self._dataset_id
            self.datasets.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def update_dataset(self, payload: dict) -> dict:
            return self.create_dataset(payload)

        def delete_dataset(self, dataset_id: int) -> None:
            return None

        def list_model_relas(self, domain_id: int) -> list[dict]:
            return list(self.model_relas.get(domain_id, []))

        def create_model_rela(self, payload: dict) -> dict:
            self._rela_id += 1
            item = dict(payload)
            item["id"] = self._rela_id
            self.model_relas.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def delete_model_rela(self, rela_id: int) -> None:
            return None

    client = _Client()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo", "profile": "demo"},
        profiles={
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
            }
        },
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [{"name": "customer", "type": "foreign", "expr": "customer_id", "label": "客户"}],
                "measures": [],
                "dimensions": [{"name": "customer_id", "type": "categorical"}],
                "defaults": {},
            },
            {
                "name": "dim_customer",
                "model": "ref('dim_customer')",
                "entities": [{"name": "customer_id", "type": "primary", "label": "客户键"}],
                "measures": [],
                "dimensions": [{"name": "customer_id", "type": "categorical"}],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    summary = importer.import_project(project)
    fact_model_id = summary.model_ids[0]
    fact_dims = client.dimensions.get(fact_model_id, [])
    assert any(d.get("type") == "foreign_key" and d.get("name") == "客户" for d in fact_dims)


def test_import_project_sets_foreign_key_type_when_dimension_expr_matches_foreign_entity() -> None:
    class _Client:
        def __init__(self) -> None:
            self._db_id = 100
            self._domain_id = 200
            self._model_id = 300
            self._dimension_id = 400
            self._dataset_id = 500
            self._rela_id = 600
            self._metric_id = 700
            self.databases: list[dict] = []
            self.domains: list[dict] = []
            self.models: dict[int, list[dict]] = {}
            self.dimensions: dict[int, list[dict]] = {}
            self.metrics: dict[int, list[dict]] = {}
            self.datasets: dict[int, list[dict]] = {}
            self.model_relas: dict[int, list[dict]] = {}

        def list_databases(self) -> list[dict]:
            return list(self.databases)

        def create_or_update_database(self, payload: dict) -> dict:
            self._db_id += 1
            item = dict(payload)
            item["id"] = self._db_id
            self.databases.append(item)
            return item

        def list_domains(self) -> list[dict]:
            return list(self.domains)

        def create_domain(self, payload: dict) -> dict:
            self._domain_id += 1
            item = dict(payload)
            item["id"] = self._domain_id
            self.domains.append(item)
            return item

        def update_domain(self, payload: dict) -> dict:
            return dict(payload)

        def list_models(self, domain_id: int) -> list[dict]:
            return list(self.models.get(domain_id, []))

        def create_model(self, payload: dict) -> dict:
            domain_id = int(payload.get("domainId") or 0)
            self._model_id += 1
            item = dict(payload)
            item["id"] = self._model_id
            self.models.setdefault(domain_id, []).append(item)
            self.dimensions.setdefault(self._model_id, [])
            self.metrics.setdefault(self._model_id, [])
            return item

        def update_model(self, payload: dict) -> dict:
            return dict(payload)

        def delete_model(self, model_id: int) -> None:
            return None

        def list_dimensions(self, model_id: int) -> list[dict]:
            return list(self.dimensions.get(model_id, []))

        def create_dimension(self, payload: dict) -> dict:
            self._dimension_id += 1
            item = dict(payload)
            item["id"] = self._dimension_id
            self.dimensions.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_dimension(self, payload: dict) -> dict:
            model_id = int(payload.get("modelId") or 0)
            dim_id = int(payload.get("id") or 0)
            items = self.dimensions.setdefault(model_id, [])
            for idx, existing in enumerate(items):
                if int(existing.get("id") or 0) == dim_id:
                    updated = {**existing, **payload}
                    items[idx] = updated
                    return updated
            return self.create_dimension(payload)

        def delete_dimension(self, dimension_id: int) -> None:
            return None

        def list_metrics(self, model_id: int) -> list[dict]:
            return list(self.metrics.get(model_id, []))

        def create_metric_req(self, payload: dict) -> dict:
            self._metric_id += 1
            item = dict(payload)
            item["id"] = self._metric_id
            self.metrics.setdefault(int(payload.get("modelId") or 0), []).append(item)
            return item

        def update_metric(self, payload: dict) -> dict:
            return self.create_metric_req(payload)

        def delete_metric(self, metric_id: int) -> None:
            return None

        def list_datasets(self, domain_id: int) -> list[dict]:
            return list(self.datasets.get(domain_id, []))

        def create_dataset(self, payload: dict) -> dict:
            self._dataset_id += 1
            item = dict(payload)
            item["id"] = self._dataset_id
            self.datasets.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def update_dataset(self, payload: dict) -> dict:
            return self.create_dataset(payload)

        def delete_dataset(self, dataset_id: int) -> None:
            return None

        def list_model_relas(self, domain_id: int) -> list[dict]:
            return list(self.model_relas.get(domain_id, []))

        def create_model_rela(self, payload: dict) -> dict:
            self._rela_id += 1
            item = dict(payload)
            item["id"] = self._rela_id
            self.model_relas.setdefault(int(payload.get("domainId") or 0), []).append(item)
            return item

        def delete_model_rela(self, rela_id: int) -> None:
            return None

    client = _Client()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo", "profile": "demo"},
        profiles={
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
            }
        },
        semantic_models=[
            {
                "name": "fact_orders",
                "model": "ref('fact_orders')",
                "entities": [{"name": "product", "type": "foreign", "expr": "product_key", "label": "产品"}],
                "measures": [],
                "dimensions": [{"name": "product", "type": "categorical", "expr": "product_key"}],
                "defaults": {},
            },
            {
                "name": "dim_product",
                "model": "ref('dim_product')",
                "entities": [{"name": "product_key", "type": "primary"}],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            },
        ],
        metrics=[],
        saved_queries=[],
        project_configuration={},
        time_spines=[],
        source_files=[],
        manifest=None,
    )
    summary = importer.import_project(project)
    fact_model_id = summary.model_ids[0]
    fact_dims = client.dimensions.get(fact_model_id, [])
    product_dims = [d for d in fact_dims if d.get("expr") == "product_key"]
    assert len(product_dims) == 1
    assert product_dims[0].get("type") == "foreign_key"
    assert product_dims[0].get("fieldName") == "product_key"
