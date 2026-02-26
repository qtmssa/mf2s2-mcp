from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..mapping import (
    ProjectGraph,
    biz_name,
    build_project_graph,
    map_domain_req,
    map_metric_req,
    map_model_req,
    map_profile_to_database,
    normalize_db_type,
)
from ..metricflow.manifest import MetricFlowProject
from .client import SupersonicClient


@dataclass(frozen=True)
class ImportSummary:
    database_id: int | None
    domain_id: int | None
    model_ids: list[int]
    metric_ids: list[int]
    dimension_ids: list[int]
    dataset_ids: list[int]


def _index_by(items: list[dict[str, Any]], keys: list[str]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in keys:
            value = item.get(key)
            if isinstance(value, str) and value:
                index[value] = item
    return index


_DISPLAY_NAME_KEYS = (
    "display_name",
    "label",
    "friendly_name",
    "displayName",
    "title",
)

_DESCRIPTION_KEYS = (
    "description",
    "metric_description",
    "model_description",
    "entity_description",
    "dimension_description",
    "measure_description",
    "time_granularity_description",
    "grain_description",
    "filter_description",
    "constraint_description",
    "notes",
    "comment",
    "doc",
    "documentation",
    "column_description",
    "field_description",
)


def _pick_text(item: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _pick_display_name(item: dict[str, Any], fallback: str) -> str:
    display = _pick_text(item, _DISPLAY_NAME_KEYS)
    if display:
        return display
    name = item.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return fallback


def _pick_description(item: dict[str, Any], fallback: str) -> str:
    description = _pick_text(item, _DESCRIPTION_KEYS)
    if description:
        return description
    return fallback


def _pick_owner(item: dict[str, Any]) -> str:
    return _pick_text(item, ("owner", "maintainer"))


def _extract_id(item: dict[str, Any] | None) -> int | None:
    if not item:
        return None
    value = item.get("id") if isinstance(item, dict) else None
    return int(value) if value is not None else None


def _build_drill_down_dimensions(
    model: Any, dimensions_by_name: dict[str, int]
) -> list[dict[str, Any]]:
    defaults = getattr(model, "defaults", {}) or {}
    agg_time = None
    if isinstance(defaults, dict):
        agg_time = defaults.get("agg_time_dimension")
    names: list[str] = []
    if isinstance(agg_time, str) and agg_time:
        names.append(agg_time)
    dims = getattr(model, "dimensions", []) or []
    for dim in dims:
        if not isinstance(dim, dict):
            continue
        name = dim.get("name")
        if isinstance(name, str) and name and name not in names:
            names.append(name)

    drill: list[dict[str, Any]] = []
    for name in names:
        dim_id = dimensions_by_name.get(name) or dimensions_by_name.get(biz_name(name))
        if not dim_id:
            continue
        drill.append(
            {
                "dimensionId": dim_id,
                "necessary": False,
                "inheritedFromModel": True,
            }
        )
    return drill


class SupersonicImporter:
    def __init__(self, client: SupersonicClient) -> None:
        self._client = client

    def _match_database(
        self,
        databases: list[dict[str, Any]],
        expected: dict[str, Any],
    ) -> dict[str, Any] | None:
        exp_type = normalize_db_type(expected.get("type") or "", allow_unknown=True)
        exp_host = str(expected.get("host") or "").strip()
        exp_user = str(expected.get("username") or "").strip()
        exp_schema = str(expected.get("schema") or "").strip()
        exp_db = str(expected.get("database") or "").strip()

        for item in databases:
            if not isinstance(item, dict):
                continue
            item_type = normalize_db_type(
                item.get("type") or item.get("databaseType") or "", allow_unknown=True
            )
            if exp_type and item_type and exp_type != item_type:
                continue
            if exp_type == "duckdb":
                item_db = str(item.get("database") or "").strip()
                if exp_db and item_db and exp_db == item_db:
                    return item
                continue

            item_host = str(item.get("host") or "").strip()
            item_user = str(item.get("username") or "").strip()
            item_schema = str(item.get("schema") or "").strip()
            item_db = str(item.get("database") or "").strip()
            if exp_host and exp_user and exp_schema and exp_db:
                if exp_host == item_host and exp_user == item_user and exp_db == item_db:
                    if exp_schema == item_schema or not item_schema:
                        return item
            elif exp_host and exp_user and exp_db:
                if exp_host == item_host and exp_user == item_user and exp_db == item_db:
                    return item
        return None

    def login(self, username: str, password: str) -> None:
        if not username or not password:
            raise RuntimeError("未提供 Supersonic 用户名或密码，无法登录。")
        self._client.login(username, password)

    def import_project(
        self,
        project: MetricFlowProject,
    ) -> ImportSummary:
        graph = build_project_graph(project)
        overwrite = True
        metric_model_map: dict[str, str] = {}
        unresolved_metrics: list[dict[str, Any]] = []
        measure_to_model: dict[str, str] = {}
        for model in graph.models:
            for measure in model.measures:
                if isinstance(measure, dict) and measure.get("name"):
                    measure_to_model[str(measure.get("name"))] = model.name

        for metric in project.metrics:
            name = str(metric.get("name") or "")
            metric_type = str(metric.get("type") or "").lower()
            type_params = metric.get("type_params") or {}
            target_model = None
            if metric_type in ("simple", "cumulative"):
                measure_name = type_params.get("measure")
                target_model = measure_to_model.get(str(measure_name))
            if target_model:
                metric_model_map[name] = target_model
            else:
                unresolved_metrics.append(metric)

        changed = True
        while changed and unresolved_metrics:
            changed = False
            remaining: list[dict[str, Any]] = []
            for metric in unresolved_metrics:
                name = str(metric.get("name") or "")
                type_params = metric.get("type_params") or {}
                candidates: list[str] = []
                for key in ("numerator", "denominator"):
                    if type_params.get(key):
                        candidates.append(str(type_params.get(key)))
                metrics_list = type_params.get("metrics") or []
                if isinstance(metrics_list, list):
                    for item in metrics_list:
                        if isinstance(item, dict) and item.get("name"):
                            candidates.append(str(item.get("name")))
                target_model = None
                for candidate in candidates:
                    if candidate in metric_model_map:
                        target_model = metric_model_map[candidate]
                        break
                    if candidate in measure_to_model:
                        target_model = measure_to_model[candidate]
                        break
                if target_model:
                    metric_model_map[name] = target_model
                    changed = True
                else:
                    remaining.append(metric)
            unresolved_metrics = remaining

        for metric in unresolved_metrics:
            name = str(metric.get("name") or "")
            target_model = graph.models[0].name if graph.models else ""
            metric_model_map[name] = target_model
        profile_name = None
        if isinstance(project.dbt_project, dict):
            profile_name = project.dbt_project.get("profile")
        profile_map = map_profile_to_database(
            project.profiles,
            profile_name=profile_name,
            project_name=project.name,
            target_override=self._client.dbt_target or None,
        )
        db_list = self._client.list_databases()
        matched_db = self._match_database(db_list, profile_map)
        if matched_db:
            db_id = _extract_id(matched_db)
            if db_id and profile_map.get("password"):
                update_req = dict(profile_map)
                update_req["id"] = db_id
                self._client.create_or_update_database(update_req)
        else:
            db_resp = self._client.create_or_update_database(profile_map)
            db_list = self._client.list_databases()
            db_index = _index_by(db_list, ["name", "database"])
            db_id = _extract_id(db_resp) or _extract_id(db_index.get(profile_map.get("name", "")))

        domain_req = map_domain_req(project)
        domain_list = self._client.list_domains()
        domain_index = _index_by(domain_list, ["bizName", "name"])
        existing_domain = domain_index.get(domain_req["bizName"]) or domain_index.get(
            domain_req["name"]
        )
        if existing_domain:
            domain_req["id"] = existing_domain.get("id")
            domain_resp = self._client.update_domain(domain_req)
        else:
            domain_resp = self._client.create_domain(domain_req)
        domain_id = _extract_id(domain_resp) or _extract_id(existing_domain)

        model_ids: list[int] = []
        metric_ids: list[int] = []
        dimension_ids: list[int] = []
        dataset_ids: list[int] = []
        all_metric_ids: set[int] = set()
        all_dimension_ids: set[int] = set()

        model_list = self._client.list_models(domain_id or 0) if domain_id else []
        if overwrite and domain_id:
            for existing in model_list:
                existing_id = _extract_id(existing)
                if existing_id:
                    for metric_item in self._client.list_metrics(existing_id):
                        metric_id = _extract_id(metric_item)
                        if metric_id:
                            self._client.delete_metric(metric_id)
                    for dim_item in self._client.list_dimensions(existing_id):
                        dim_id = _extract_id(dim_item)
                        if dim_id:
                            self._client.delete_dimension(dim_id)
                    self._client.delete_model(existing_id)
            model_list = []
        model_index = _index_by(model_list, ["bizName", "name"])

        for idx, model in enumerate(graph.models):
            metrics_by_name: dict[str, int] = {}
            dimensions_by_name: dict[str, int] = {}
            model_req = map_model_req(
                model=model,
                database_id=db_id or 0,
                domain_id=domain_id or 0,
                project=project,
                db_type=profile_map.get("databaseType") or profile_map.get("type") or "postgresql",
                profile_map=profile_map,
                include_project_ext=idx == 0,
            )
            existing_model = model_index.get(model_req["bizName"]) or model_index.get(
                model_req["name"]
            )
            if existing_model:
                model_req["id"] = existing_model.get("id")
                model_resp = self._client.update_model(model_req)
            else:
                model_resp = self._client.create_model(model_req)
            model_id = _extract_id(model_resp) or _extract_id(existing_model)
            if not model_id and domain_id:
                refreshed_models = self._client.list_models(domain_id)
                refreshed_index = _index_by(refreshed_models, ["bizName", "name"])
                refreshed = refreshed_index.get(model_req["bizName"]) or refreshed_index.get(
                    model_req["name"]
                )
                model_id = _extract_id(refreshed)
            if not model_id:
                continue
            model_ids.append(model_id)

            dim_list = self._client.list_dimensions(model_id)
            desired_dims = {
                biz_name(str(dimension.get("name") or ""))
                for dimension in model.dimensions
                if isinstance(dimension, dict)
            }
            if overwrite:
                for existing_dim in dim_list:
                    existing_name = existing_dim.get("bizName") or existing_dim.get("name")
                    if not existing_name or existing_name in desired_dims:
                        continue
                    ext = existing_dim.get("ext") if isinstance(existing_dim, dict) else None
                    has_metricflow = (
                        isinstance(ext, dict)
                        and isinstance(ext.get("metricflow"), dict)
                    )
                    if has_metricflow:
                        existing_id = _extract_id(existing_dim)
                        if existing_id:
                            self._client.delete_dimension(existing_id)
                dim_list = self._client.list_dimensions(model_id)
            dim_index = _index_by(dim_list, ["bizName", "name"])
            for dimension in model.dimensions:
                raw_name = str(dimension.get("name") or "")
                display_name = _pick_display_name(dimension, raw_name)
                description = _pick_description(dimension, display_name)
                owner = _pick_owner(dimension)
                if owner and owner not in description:
                    description = f"{description}（负责人：{owner}）"
                dim_req = {
                    "name": display_name,
                    "bizName": raw_name,
                    "description": description,
                    "modelId": model_id,
                    "type": "time" if dimension.get("type") == "time" else "categorical",
                    "expr": dimension.get("expr") or raw_name,
                    "typeParams": dimension.get("type_params"),
                    "ext": {"metricflow": dimension},
                }
                existing_dim = dim_index.get(dim_req["bizName"]) or dim_index.get(
                    dim_req["name"]
                )
                if existing_dim:
                    dim_req["id"] = existing_dim.get("id")
                    dim_resp = self._client.update_dimension(dim_req)
                else:
                    dim_resp = self._client.create_dimension(dim_req)
                dim_id = _extract_id(dim_resp) or _extract_id(existing_dim)
                if dim_id:
                    dimension_ids.append(dim_id)
                    dimensions_by_name[dim_req["bizName"]] = dim_id
                    all_dimension_ids.add(dim_id)

            refreshed_dims = self._client.list_dimensions(model_id)
            for dim_item in refreshed_dims:
                dim_id = _extract_id(dim_item)
                if dim_id:
                    all_dimension_ids.add(dim_id)

            drill_down = _build_drill_down_dimensions(model, dimensions_by_name)
            if drill_down:
                model_update = dict(model_req)
                model_update["id"] = model_id
                model_update["drillDownDimensions"] = drill_down
                self._client.update_model(model_update)

            measures_by_name: dict[str, dict[str, Any]] = {}
            for measure in model.measures:
                if not isinstance(measure, dict):
                    continue
                name = measure.get("name")
                if not name:
                    continue
                measures_by_name[str(name)] = measure

            metric_list = self._client.list_metrics(model_id)
            desired_metrics = {
                biz_name(str(metric.get("name") or ""))
                for metric in project.metrics
                if isinstance(metric, dict) and metric_model_map.get(str(metric.get("name") or "")) in (model.name, "")
            }
            if overwrite:
                for existing_metric in metric_list:
                    existing_name = existing_metric.get("bizName") or existing_metric.get("name")
                    if existing_name and existing_name not in desired_metrics:
                        existing_id = _extract_id(existing_metric)
                        if existing_id:
                            self._client.delete_metric(existing_id)
                metric_list = self._client.list_metrics(model_id)
            metric_index = _index_by(metric_list, ["bizName", "name"])

            for metric in project.metrics:
                metric_name = str(metric.get("name") or "")
                if metric_model_map.get(metric_name) not in (model.name, ""):
                    continue
                metric_req = map_metric_req(metric, model_id, measures_by_name)
                existing_metric = metric_index.get(metric_req["bizName"]) or metric_index.get(
                    metric_req["name"]
                )
                if existing_metric:
                    metric_req["id"] = existing_metric.get("id")
                    metric_resp = self._client.update_metric(metric_req)
                else:
                    metric_resp = self._client.create_metric_req(metric_req)
                metric_id = _extract_id(metric_resp) or _extract_id(existing_metric)
                if metric_id:
                    metric_ids.append(metric_id)
                    metrics_by_name[metric_req["bizName"]] = metric_id
                    all_metric_ids.add(metric_id)

        if domain_id:
            data_set_name = f"{project.name}_dataset"
            data_set_req = {
                "name": data_set_name,
                "bizName": biz_name(data_set_name),
                "description": f"MetricFlow dataset for {project.name}",
                "domainId": domain_id,
                "dataSetDetail": {
                    "dataSetModelConfigs": [
                        {
                            "includesAll": True,
                            "metrics": sorted(all_metric_ids),
                            "dimensions": sorted(all_dimension_ids),
                        }
                    ]
                },
            }
            existing_datasets = self._client.list_datasets(domain_id)
            if overwrite:
                for existing in existing_datasets:
                    if not isinstance(existing, dict):
                        continue
                    if existing.get("bizName") == data_set_req["bizName"]:
                        continue
                    description = str(existing.get("description") or "")
                    if description.startswith("MetricFlow dataset"):
                        existing_id = _extract_id(existing)
                        if existing_id:
                            self._client.delete_dataset(existing_id)
                existing_datasets = self._client.list_datasets(domain_id)
            dataset_index = _index_by(existing_datasets, ["bizName", "name"])
            existing_dataset = dataset_index.get(data_set_req["bizName"]) or dataset_index.get(
                data_set_req["name"]
            )
            if existing_dataset:
                data_set_req["id"] = existing_dataset.get("id")
                ds_resp = self._client.update_dataset(data_set_req)
            else:
                ds_resp = self._client.create_dataset(data_set_req)
            ds_id = _extract_id(ds_resp) or _extract_id(existing_dataset)
            if ds_id:
                dataset_ids.append(ds_id)

        return ImportSummary(
            database_id=db_id,
            domain_id=domain_id,
            model_ids=model_ids,
            metric_ids=metric_ids,
            dimension_ids=dimension_ids,
            dataset_ids=dataset_ids,
        )
