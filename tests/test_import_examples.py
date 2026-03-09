from __future__ import annotations

import json
from pathlib import Path

from mf2s2.metricflow.manifest import build_metricflow_project
from mf2s2.supersonic.importer import SupersonicImporter


def _example_paths() -> tuple[Path, Path]:
    root = Path(__file__).resolve().parents[1]
    example_dir = root / "metricflow" / "examples"
    return example_dir / "manifest.json", example_dir / "semantic_manifest.json"


class _FakeSupersonicClient:
    def __init__(self) -> None:
        self._db_id = 10
        self._domain_id = 20
        self._model_id = 200
        self._dimension_id = 2000
        self._metric_id = 3000
        self._dataset_id = 4000
        self._rela_id = 5000
        self._view_info_id = 6000

        self.databases: list[dict] = []
        self.domains: list[dict] = []
        self.models: dict[int, list[dict]] = {}
        self.dimensions: dict[int, list[dict]] = {}
        self.metrics: dict[int, list[dict]] = {}
        self.datasets: dict[int, list[dict]] = {}
        self.model_relas: dict[int, list[dict]] = {}
        self.view_infos: dict[int, list[dict]] = {}

    def list_databases(self) -> list[dict]:
        return list(self.databases)

    def create_or_update_database(self, payload: dict) -> dict:
        if payload.get("id"):
            for idx, existing in enumerate(self.databases):
                if int(existing.get("id") or 0) == int(payload.get("id") or 0):
                    updated = {**existing, **payload}
                    self.databases[idx] = updated
                    return updated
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
        # 仿真 Supersonic：domain 创建后会有默认 viewInfo（画布配置占位）。
        self.view_infos.setdefault(self._domain_id, []).append(
            {"id": self._view_info_id, "domainId": self._domain_id, "type": "modelEdgeRelation", "config": "[]"}
        )
        return item

    def update_domain(self, payload: dict) -> dict:
        domain_id = int(payload.get("id") or 0)
        for idx, existing in enumerate(self.domains):
            if int(existing.get("id") or 0) == domain_id:
                updated = {**existing, **payload}
                self.domains[idx] = updated
                return updated
        return self.create_domain(payload)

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
        self._apply_identifier_dimensions(self._model_id, item)
        self._prefix_measure_biz_names(item)
        return item

    def update_model(self, payload: dict) -> dict:
        domain_id = int(payload.get("domainId") or 0)
        model_id = int(payload.get("id") or 0)
        items = self.models.setdefault(domain_id, [])
        for idx, existing in enumerate(items):
            if int(existing.get("id") or 0) == model_id:
                updated = {**existing, **payload}
                items[idx] = updated
                self._apply_identifier_dimensions(model_id, updated)
                self._prefix_measure_biz_names(updated)
                return updated
        return self.create_model(payload)

    def get_model_detail(self, model_id: int) -> dict | None:
        for items in self.models.values():
            for model in items:
                if int(model.get("id") or 0) == int(model_id):
                    return dict(model)
        return None

    def _apply_identifier_dimensions(self, model_id: int, model_payload: dict) -> None:
        model_detail = model_payload.get("modelDetail") or {}
        identifiers = model_detail.get("identifiers") or []
        if not isinstance(identifiers, list):
            return
        dims = self.dimensions.setdefault(model_id, [])
        dim_by_biz = {d.get("bizName"): d for d in dims if isinstance(d, dict)}
        for identify in identifiers:
            if not isinstance(identify, dict):
                continue
            identify_type = str(identify.get("type") or "").strip().lower()
            if identify_type not in ("primary", "foreign"):
                continue
            biz_name = str(identify.get("bizName") or "").strip()
            if not biz_name:
                continue
            dim_type = "primary_key" if identify_type == "primary" else "foreign_key"
            dim_payload = {
                "modelId": model_id,
                "name": identify.get("name") or biz_name,
                "bizName": biz_name,
                "expr": biz_name,
                "fieldName": identify.get("fieldName") or biz_name,
                "type": dim_type,
                "semanticType": "CATEGORY",
            }
            existing = dim_by_biz.get(biz_name)
            if existing and existing.get("id"):
                dim_payload["id"] = existing["id"]
                self.update_dimension(dim_payload)
            else:
                self.create_dimension(dim_payload)

    def _prefix_measure_biz_names(self, model_payload: dict) -> None:
        """仿真 Supersonic：对模型 measures.bizName 进行前缀化重写。

        该行为会导致导入时若仍使用 MetricFlow measure.name 写入指标 expr，会与模型真实 measures.bizName 不一致，
        进而触发 Supersonic 前端“表达式 → 按度量”回显异常（首次进入不回显）。
        """

        model_biz = str(model_payload.get("bizName") or "").strip()
        if not model_biz:
            return
        model_detail = model_payload.get("modelDetail") or {}
        if not isinstance(model_detail, dict):
            return
        measures = model_detail.get("measures") or []
        if not isinstance(measures, list):
            return
        for measure in measures:
            if not isinstance(measure, dict):
                continue
            alias = str(measure.get("alias") or "").strip()
            if not alias:
                alias = str(measure.get("bizName") or "").strip()
            if not alias:
                continue
            measure.setdefault("alias", alias)
            measure["bizName"] = f"{model_biz}_{alias}"

    def delete_model(self, model_id: int) -> None:
        for domain_id, items in list(self.models.items()):
            self.models[domain_id] = [m for m in items if int(m.get("id") or 0) != int(model_id)]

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
        for model_id, items in list(self.dimensions.items()):
            self.dimensions[model_id] = [
                d for d in items if int(d.get("id") or 0) != int(dimension_id)
            ]

    def list_metrics(self, model_id: int) -> list[dict]:
        return list(self.metrics.get(model_id, []))

    def create_metric_req(self, payload: dict) -> dict:
        self._metric_id += 1
        item = dict(payload)
        item["id"] = self._metric_id
        self.metrics.setdefault(int(payload.get("modelId") or 0), []).append(item)
        return item

    def update_metric(self, payload: dict) -> dict:
        model_id = int(payload.get("modelId") or 0)
        metric_id = int(payload.get("id") or 0)
        items = self.metrics.setdefault(model_id, [])
        for idx, existing in enumerate(items):
            if int(existing.get("id") or 0) == metric_id:
                updated = {**existing, **payload}
                items[idx] = updated
                return updated
        return self.create_metric_req(payload)

    def delete_metric(self, metric_id: int) -> None:
        for model_id, items in list(self.metrics.items()):
            self.metrics[model_id] = [
                m for m in items if int(m.get("id") or 0) != int(metric_id)
            ]

    def list_datasets(self, domain_id: int) -> list[dict]:
        return list(self.datasets.get(domain_id, []))

    def create_dataset(self, payload: dict) -> dict:
        self._dataset_id += 1
        item = dict(payload)
        item["id"] = self._dataset_id
        self.datasets.setdefault(int(payload.get("domainId") or 0), []).append(item)
        return item

    def update_dataset(self, payload: dict) -> dict:
        domain_id = int(payload.get("domainId") or 0)
        dataset_id = int(payload.get("id") or 0)
        items = self.datasets.setdefault(domain_id, [])
        for idx, existing in enumerate(items):
            if int(existing.get("id") or 0) == dataset_id:
                updated = {**existing, **payload}
                items[idx] = updated
                return updated
        return self.create_dataset(payload)

    def delete_dataset(self, dataset_id: int) -> None:
        for domain_id, items in list(self.datasets.items()):
            self.datasets[domain_id] = [
                d for d in items if int(d.get("id") or 0) != int(dataset_id)
            ]

    def list_model_relas(self, domain_id: int) -> list[dict]:
        return list(self.model_relas.get(domain_id, []))

    def create_model_rela(self, payload: dict) -> dict:
        self._rela_id += 1
        item = dict(payload)
        item["id"] = self._rela_id
        self.model_relas.setdefault(int(payload.get("domainId") or 0), []).append(item)
        return item

    def update_model_rela(self, payload: dict) -> dict:
        domain_id = int(payload.get("domainId") or 0)
        rela_id = int(payload.get("id") or 0)
        items = self.model_relas.setdefault(domain_id, [])
        for idx, existing in enumerate(items):
            if int(existing.get("id") or 0) == rela_id:
                updated = {**existing, **payload}
                items[idx] = updated
                return updated
        return self.create_model_rela(payload)

    def delete_model_rela(self, rela_id: int) -> None:
        for domain_id, items in list(self.model_relas.items()):
            self.model_relas[domain_id] = [
                r for r in items if int(r.get("id") or 0) != int(rela_id)
            ]

    def list_view_infos(self, domain_id: int) -> list[dict]:
        return list(self.view_infos.get(domain_id, []))

    def create_or_update_view_info(self, payload: dict) -> dict:
        domain_id = int(payload.get("domainId") or 0)
        items = self.view_infos.setdefault(domain_id, [])
        record_id = payload.get("id")
        if record_id:
            record_id_int = int(record_id)
            for idx, existing in enumerate(items):
                if int(existing.get("id") or 0) == record_id_int:
                    updated = {**existing, **payload}
                    items[idx] = updated
                    return updated
        self._view_info_id += 1
        item = dict(payload)
        item["id"] = self._view_info_id
        items.append(item)
        return item

    # SupersonicClient 兼容接口（语义模型画布）
    def list_canvases(self, domain_id: int) -> list[dict]:
        return self.list_view_infos(domain_id)

    def create_or_update_canvas(self, payload: dict) -> dict:
        return self.create_or_update_view_info(payload)


def test_import_example_files_creates_fact_internet_sales_product_key_fk_dimension() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    assert client.domains
    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    fact = next(m for m in models if m.get("bizName") == "fact_internet_sales")
    fact_id = int(fact.get("id") or 0)

    dims = client.dimensions.get(fact_id, [])
    product_dim = next(d for d in dims if str(d.get("expr") or "") == "product_key")
    assert product_dim.get("type") == "foreign_key"
    assert product_dim.get("semanticType") == "CATEGORY"
    assert product_dim.get("bizName") == "product_key"
    assert product_dim.get("fieldName") == "product_key"


def test_import_does_not_create_primary_key_dimension_for_composite_entity_expr() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    fact = next(m for m in models if m.get("bizName") == "fact_internet_sales")
    model_detail = fact.get("modelDetail") or {}
    identifiers = model_detail.get("identifiers") or []
    assert not any("||" in str(i.get("fieldName") or "") for i in identifiers)

def test_import_example_files_model_detail_contains_fk_dimensions() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    fact = next(m for m in models if m.get("bizName") == "fact_internet_sales")

    model_detail = fact.get("modelDetail") or {}
    identifiers = model_detail.get("identifiers") or []
    product_id = next(i for i in identifiers if i.get("fieldName") == "product_key")
    customer_id = next(i for i in identifiers if i.get("fieldName") == "customer_key")
    assert product_id.get("type") == "foreign"
    assert product_id.get("bizName") == "product_key"
    assert customer_id.get("type") == "foreign"
    assert customer_id.get("bizName") == "customer_key"


def test_import_example_files_creates_model_rela_fact_to_dim_product() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    model_id_by_biz = {m.get("bizName"): int(m.get("id") or 0) for m in models}
    fact_id = model_id_by_biz["fact_internet_sales"]
    product_id = model_id_by_biz["dim_product"]

    relas = client.model_relas.get(domain_id, [])
    rela = next(
        r
        for r in relas
        if int(r.get("fromModelId") or 0) == fact_id and int(r.get("toModelId") or 0) == product_id
    )
    conditions = rela.get("joinConditions") or []
    cond = next(c for c in conditions if c.get("leftField") == "product_key")
    assert cond.get("operator") == "="
    assert cond.get("rightField") == "product_key"


def test_import_example_files_backfills_metric_measure_expr_to_prefixed_biz_name() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    model_id_by_biz = {m.get("bizName"): int(m.get("id") or 0) for m in models}
    fact_id = model_id_by_biz["fact_internet_sales"]

    metric_items = client.metrics.get(fact_id, [])
    measure_metrics = [
        m
        for m in metric_items
        if isinstance(m, dict)
        and str(m.get("metricDefineType") or "") == "MEASURE"
        and isinstance(m.get("metricDefineByMeasureParams"), dict)
    ]
    assert measure_metrics, "expected at least one MEASURE metric in example import"

    single_measure_metrics = []
    for metric in measure_metrics:
        params = metric.get("metricDefineByMeasureParams") or {}
        measures = params.get("measures") or []
        if isinstance(measures, list) and len(measures) == 1 and isinstance(measures[0], dict):
            single_measure_metrics.append(metric)

    assert single_measure_metrics, "expected at least one single-measure metric in example import"
    for metric in single_measure_metrics:
        params = metric["metricDefineByMeasureParams"]
        measures = params["measures"]
        assert params["expr"] == measures[0]["bizName"]
        assert str(params["expr"]).startswith("fact_internet_sales_")


def test_import_example_files_writes_canvas_view_info_with_model_edges() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]
    importer.import_project(project)

    domain_id = int(client.domains[0].get("id") or 0)
    models = client.models.get(domain_id, [])
    model_id_by_biz = {m.get("bizName"): int(m.get("id") or 0) for m in models}
    fact_id = model_id_by_biz["fact_internet_sales"]
    product_id = model_id_by_biz["dim_product"]

    view_infos = client.view_infos.get(domain_id, [])
    view = next(v for v in view_infos if v.get("type") == "modelEdgeRelation")
    config = json.loads(str(view.get("config") or "[]"))
    assert isinstance(config, list)
    assert any(
        str(e.get("source") or "") == f"DATASOURCE-{fact_id}"
        and str(e.get("target") or "") == f"DATASOURCE-{product_id}"
        for e in config
        if isinstance(e, dict)
    )


def test_import_raises_when_foreign_key_matches_multiple_primary_models() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    dup = next(m for m in project.semantic_models if m.get("name") == "dim_customer")
    dup_model = dict(dup)
    dup_model["name"] = "dim_customer_dup"
    dup_model["node_relation"] = {
        **(dup_model.get("node_relation") or {}),
        "alias": "stg_dim_customer_dup",
    }

    project = type(project)(
        **{
            **project.__dict__,
            "semantic_models": [*project.semantic_models, dup_model],
        }
    )

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]

    try:
        importer.import_project(project)
    except RuntimeError as exc:
        assert "ambiguous" in str(exc) or "歧义" in str(exc) or "匹配" in str(exc)
    else:
        raise AssertionError("expected RuntimeError due to ambiguous foreign key mapping")


def test_import_raises_when_foreign_entity_missing_expr_even_if_name_matches() -> None:
    manifest_path, semantic_manifest_path = _example_paths()
    project = build_metricflow_project(manifest_path, semantic_manifest_path)

    # Create a target model whose primary key field name matches the foreign entity.name ('customer').
    extra = {
        "name": "dim_customer_name",
        "description": "extra model for testing",
        "node_relation": {
            "alias": "stg_dim_customer_name",
            "schema_name": "public",
            "database": "metricsys",
            "relation_name": "\"metricsys\".\"public\".\"stg_dim_customer_name\"",
        },
        "defaults": {},
        "entities": [
            {"name": "customer", "type": "primary", "expr": None, "label": "Customer", "config": {"meta": {}}}
        ],
        "dimensions": [],
        "measures": [],
    }

    semantic_models = []
    for sm in project.semantic_models:
        if sm.get("name") == "fact_internet_sales":
            patched = dict(sm)
            entities = []
            for ent in patched.get("entities") or []:
                if isinstance(ent, dict) and ent.get("name") == "customer":
                    new_ent = dict(ent)
                    new_ent["expr"] = ""
                    entities.append(new_ent)
                else:
                    entities.append(ent)
            patched["entities"] = entities
            semantic_models.append(patched)
        else:
            semantic_models.append(sm)
    semantic_models.append(extra)

    project = type(project)(
        **{
            **project.__dict__,
            "semantic_models": semantic_models,
        }
    )

    client = _FakeSupersonicClient()
    importer = SupersonicImporter(client)  # type: ignore[arg-type]

    try:
        importer.import_project(project)
    except RuntimeError as exc:
        assert "missing" in str(exc) or "expr" in str(exc) or "join" in str(exc)
    else:
        raise AssertionError("expected RuntimeError due to missing foreign entity expr")
