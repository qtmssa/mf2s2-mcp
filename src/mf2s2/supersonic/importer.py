from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..mapping import (
    ProjectGraph,
    biz_name,
    build_project_graph,
    dimension_biz_name,
    map_domain_req,
    map_metric_req,
    map_model_req,
    map_profile_to_database,
    normalize_db_type,
    sanitize_supersonic_name,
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


def _pick_ref_name(value: Any) -> str:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict):
        for key in ("name", "bizName", "alias"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate:
                return candidate
    return ""


def _extract_id(item: dict[str, Any] | None) -> int | None:
    if not item:
        return None
    value = item.get("id") if isinstance(item, dict) else None
    return int(value) if value is not None else None


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _extract_dataset_model_config_ids(dataset: dict[str, Any]) -> list[int]:
    """提取 dataset.dataSetDetail.dataSetModelConfigs 中的模型 id 列表。"""
    detail = dataset.get("dataSetDetail")
    if not isinstance(detail, dict):
        return []
    configs = detail.get("dataSetModelConfigs")
    if not isinstance(configs, list):
        return []
    ids: list[int] = []
    for config in configs:
        if not isinstance(config, dict):
            continue
        model_id = _to_int(config.get("id"))
        if model_id is None:
            model_id = _to_int(config.get("modelId"))
        if model_id is not None:
            ids.append(model_id)
    return ids


def _has_invalid_dataset_model_configs(dataset: dict[str, Any]) -> bool:
    """判断 dataset 是否存在缺失模型 id 的脏配置。"""
    detail = dataset.get("dataSetDetail")
    if not isinstance(detail, dict):
        return True
    configs = detail.get("dataSetModelConfigs")
    if not isinstance(configs, list) or not configs:
        return True
    for config in configs:
        if not isinstance(config, dict):
            return True
        model_id = _to_int(config.get("id"))
        if model_id is None:
            model_id = _to_int(config.get("modelId"))
        if model_id is None:
            return True
    return False


def _build_dataset_model_configs(
    model_ids: list[int],
    metric_ids: set[int],
    dimension_ids: set[int],
) -> list[dict[str, Any]]:
    """构建包含 model id 的 dataSetModelConfigs，避免 Supersonic 后端 NPE。"""
    metrics = sorted(metric_ids)
    dimensions = sorted(dimension_ids)
    return [
        {
            "id": model_id,
            "includesAll": True,
            "metrics": metrics,
            "dimensions": dimensions,
        }
        for model_id in sorted(set(model_ids))
        if isinstance(model_id, int)
    ]


def _build_drill_down_dimensions(
    model_name: str,
    model: Any,
    dimensions_by_name: dict[str, int],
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
        dim_key = dimension_biz_name(model_name, name)
        dim_id = (
            dimensions_by_name.get(dim_key)
            or dimensions_by_name.get(name)
            or dimensions_by_name.get(biz_name(name))
        )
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


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _build_model_biz_to_id(models: list[dict[str, Any]]) -> dict[str, int]:
    result: dict[str, int] = {}
    for model in models:
        if not isinstance(model, dict):
            continue
        model_id = _extract_id(model)
        model_biz = str(model.get("bizName") or "")
        if model_id is None or not model_biz:
            continue
        result[model_biz] = model_id
    return result


def _build_item_indexes(
    client: SupersonicClient,
    domain_id: int,
    model_biz_to_id: dict[str, int],
) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str], int]]:
    metric_index: dict[tuple[str, str], int] = {}
    dimension_index: dict[tuple[str, str], int] = {}
    for model_biz, model_id in model_biz_to_id.items():
        for metric in client.list_metrics(model_id):
            if not isinstance(metric, dict):
                continue
            metric_id = _extract_id(metric)
            metric_biz = str(metric.get("bizName") or metric.get("name") or "")
            if metric_id is not None and metric_biz:
                metric_index[(model_biz, metric_biz)] = metric_id
        for dimension in client.list_dimensions(model_id):
            if not isinstance(dimension, dict):
                continue
            dimension_id = _extract_id(dimension)
            dimension_biz = str(dimension.get("bizName") or dimension.get("name") or "")
            if dimension_id is not None and dimension_biz:
                dimension_index[(model_biz, dimension_biz)] = dimension_id
    return metric_index, dimension_index


def _restore_datasets_from_snapshot(
    client: SupersonicClient,
    domain_id: int,
    datasets_snapshot: list[dict[str, Any]],
    model_biz_to_id: dict[str, int],
) -> list[int]:
    metric_index, dimension_index = _build_item_indexes(client, domain_id, model_biz_to_id)
    existing_datasets = client.list_datasets(domain_id)
    existing_by_biz = _index_by(existing_datasets, ["bizName", "name"])
    snapshot_biz_names = {
        str(item.get("bizName") or "")
        for item in datasets_snapshot
        if isinstance(item, dict) and str(item.get("bizName") or "")
    }
    for existing in existing_datasets:
        if not isinstance(existing, dict):
            continue
        existing_id = _extract_id(existing)
        if existing_id is None:
            continue
        existing_biz = str(existing.get("bizName") or "")
        if existing_biz and existing_biz in snapshot_biz_names:
            continue
        client.delete_dataset(existing_id)

    restored_ids: list[int] = []
    for dataset in datasets_snapshot:
        if not isinstance(dataset, dict):
            continue
        dataset_name = str(dataset.get("name") or "")
        dataset_biz = str(dataset.get("bizName") or "")
        if not dataset_biz:
            continue
        raw_configs = _as_dict_list(dataset.get("dataSetModelConfigs"))
        data_set_model_configs: list[dict[str, Any]] = []
        for config in raw_configs:
            model_biz = str(config.get("modelBizName") or "")
            model_id = model_biz_to_id.get(model_biz)
            if model_id is None:
                continue

            metric_ids: set[int] = set()
            for metric_ref in _as_dict_list(config.get("metrics")):
                metric_model_biz = str(metric_ref.get("modelBizName") or model_biz)
                metric_biz = str(metric_ref.get("bizName") or metric_ref.get("name") or "")
                if not metric_biz:
                    continue
                metric_id = metric_index.get((metric_model_biz, metric_biz))
                if metric_id is not None:
                    metric_ids.add(metric_id)

            dimension_ids: set[int] = set()
            for dim_ref in _as_dict_list(config.get("dimensions")):
                dim_model_biz = str(dim_ref.get("modelBizName") or model_biz)
                dim_biz = str(dim_ref.get("bizName") or dim_ref.get("name") or "")
                if not dim_biz:
                    continue
                dim_id = dimension_index.get((dim_model_biz, dim_biz))
                if dim_id is not None:
                    dimension_ids.add(dim_id)

            data_set_model_configs.append(
                {
                    "id": model_id,
                    "includesAll": bool(config.get("includesAll")),
                    "metrics": sorted(metric_ids),
                    "dimensions": sorted(dimension_ids),
                }
            )
        if not data_set_model_configs:
            continue
        payload: dict[str, Any] = {
            "name": dataset_name or dataset_biz,
            "bizName": dataset_biz,
            "description": dataset.get("description"),
            "alias": dataset.get("alias"),
            "domainId": domain_id,
            "queryConfig": dataset.get("queryConfig") or {},
            "admins": dataset.get("admins") or [],
            "adminOrgs": dataset.get("adminOrgs") or [],
            "dataSetDetail": {"dataSetModelConfigs": data_set_model_configs},
        }
        existing = existing_by_biz.get(dataset_biz) or (
            existing_by_biz.get(dataset_name) if dataset_name else None
        )
        if existing:
            payload["id"] = existing.get("id")
            response = client.update_dataset(payload)
        else:
            response = client.create_dataset(payload)
        restored_id = _extract_id(response) or _extract_id(existing)
        if restored_id is not None:
            restored_ids.append(restored_id)
    return restored_ids


def _restore_model_relas_from_snapshot(
    client: SupersonicClient,
    domain_id: int,
    model_relas_snapshot: list[dict[str, Any]],
    model_biz_to_id: dict[str, int],
) -> None:
    existing_relas = client.list_model_relas(domain_id)
    for existing in existing_relas:
        if not isinstance(existing, dict):
            continue
        existing_id = _extract_id(existing)
        if existing_id is not None:
            client.delete_model_rela(existing_id)

    for item in model_relas_snapshot:
        if not isinstance(item, dict):
            continue
        from_model_biz = str(item.get("fromModelBizName") or "")
        to_model_biz = str(item.get("toModelBizName") or "")
        from_model_id = model_biz_to_id.get(from_model_biz)
        to_model_id = model_biz_to_id.get(to_model_biz)
        if from_model_id is None or to_model_id is None:
            continue
        raw_conditions = _as_dict_list(item.get("joinConditions"))
        join_conditions: list[dict[str, Any]] = []
        for condition in raw_conditions:
            left = condition.get("leftField")
            operator = condition.get("operator")
            right = condition.get("rightField")
            if not left or not operator or not right:
                continue
            join_conditions.append(
                {"leftField": left, "operator": operator, "rightField": right}
            )
        if not join_conditions:
            continue
        payload: dict[str, Any] = {
            "domainId": domain_id,
            "fromModelId": from_model_id,
            "toModelId": to_model_id,
            "joinConditions": join_conditions,
        }
        join_type = item.get("joinType")
        if isinstance(join_type, str) and join_type.strip():
            payload["joinType"] = join_type
        client.create_model_rela(payload)


class SupersonicImporter:
    def __init__(self, client: SupersonicClient) -> None:
        self._client = client

    def _match_database(
        self,
        databases: list[dict[str, Any]],
        expected: dict[str, Any],
    ) -> dict[str, Any] | None:
        def _norm(value: Any) -> str:
            return str(value or "").strip().lower()

        exp_type = normalize_db_type(expected.get("type") or "", allow_unknown=True)
        exp_host = _norm(expected.get("host"))
        exp_port = _norm(expected.get("port"))
        exp_schema = _norm(expected.get("schema"))
        exp_db = _norm(expected.get("database"))
        exp_name = _norm(expected.get("name"))
        exp_url = _norm(expected.get("url"))

        candidates: list[tuple[int, dict[str, Any]]] = []
        for item in databases:
            if not isinstance(item, dict):
                continue
            item_type = normalize_db_type(
                item.get("type") or item.get("databaseType") or "",
                allow_unknown=True,
            )
            if exp_type and item_type and exp_type != item_type:
                continue

            item_host = _norm(item.get("host"))
            item_port = _norm(item.get("port"))
            item_schema = _norm(item.get("schema"))
            item_db = _norm(item.get("database"))
            item_name = _norm(item.get("name"))
            item_url = _norm(item.get("url"))

            # duckdb 以 database/path 为最主要唯一键。
            if exp_type == "duckdb":
                if exp_db and item_db and exp_db == item_db:
                    return item
                if exp_name and item_name and exp_name == item_name:
                    return item
                continue

            # 连接信息缺失时，允许按名称直接复用（常见于历史手工配置）。
            if not exp_host and not exp_port and not exp_db and exp_name and item_name == exp_name:
                return item

            score = 0
            if exp_host and item_host and exp_host == item_host:
                score += 40
            if exp_port and item_port and exp_port == item_port:
                score += 20
            if exp_db and item_db and exp_db == item_db:
                score += 40
            # schema 常有空值，匹配到加分，不匹配不直接淘汰。
            if exp_schema and item_schema and exp_schema == item_schema:
                score += 10
            if exp_name and item_name and exp_name == item_name:
                score += 15
            if exp_url and item_url and exp_url == item_url:
                score += 15

            # 强匹配：host+port+database 命中即可视为同库。
            if exp_host and exp_port and exp_db:
                if exp_host == item_host and exp_port == item_port and exp_db == item_db:
                    return item

            if score > 0:
                candidates.append((score, item))

        if not candidates:
            return None
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        best_score, best_item = candidates[0]
        # 至少要有 database 或 name 或 url 的实体匹配，避免仅 host 命中误复用。
        if best_score >= 40:
            return best_item
        return None

    def login(self, username: str, password: str) -> None:
        if not username or not password:
            raise RuntimeError("未提供 Supersonic 用户名或密码，无法登录。")
        self._client.login(username, password)

    def import_project(
        self,
        project: MetricFlowProject,
        snapshot: dict[str, Any] | None = None,
    ) -> ImportSummary:
        graph = build_project_graph(project)
        overwrite = True
        snapshot_payload = snapshot if isinstance(snapshot, dict) else {}
        snapshot_datasets = _as_dict_list(snapshot_payload.get("datasets"))
        snapshot_model_relas = _as_dict_list(snapshot_payload.get("model_relas"))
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
                measure_name = _pick_ref_name(type_params.get("measure"))
                target_model = measure_to_model.get(measure_name)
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
                    ref_name = _pick_ref_name(type_params.get(key))
                    if ref_name:
                        candidates.append(ref_name)
                metrics_list = type_params.get("metrics") or []
                if isinstance(metrics_list, list):
                    for item in metrics_list:
                        ref_name = _pick_ref_name(item)
                        if ref_name:
                            candidates.append(ref_name)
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

        if unresolved_metrics:
            unresolved_names = [
                str(metric.get("name") or "")
                for metric in unresolved_metrics
                if isinstance(metric, dict) and str(metric.get("name") or "")
            ]
            unresolved_names = sorted(set(unresolved_names))
            preview = "、".join(unresolved_names[:10]) if unresolved_names else "unknown"
            if len(unresolved_names) > 10:
                preview = f"{preview} 等 {len(unresolved_names)} 个指标"
            raise RuntimeError(
                "无法确定以下指标所属语义模型，请补充可解析的依赖关系后重试: "
                f"{preview}"
            )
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
                dimension_biz_name(model.name, str(dimension.get("name") or ""))
                for dimension in model.dimensions
                if isinstance(dimension, dict) and str(dimension.get("name") or "")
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
                if not raw_name:
                    continue
                dim_key = dimension_biz_name(model.name, raw_name)
                display_name = sanitize_supersonic_name(_pick_display_name(dimension, raw_name), raw_name)
                description = _pick_description(dimension, display_name)
                owner = _pick_owner(dimension)
                if owner and owner not in description:
                    description = f"{description}（负责人：{owner}）"
                dim_req = {
                    "name": display_name,
                    "bizName": dim_key,
                    "description": description,
                    "modelId": model_id,
                    "type": "time" if dimension.get("type") == "time" else "categorical",
                    "expr": dimension.get("expr") or raw_name,
                    "typeParams": dimension.get("type_params"),
                    "ext": {"metricflow": dimension},
                }
                existing_dim = dim_index.get(dim_req["bizName"]) or dim_index.get(
                    raw_name
                ) or dim_index.get(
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
                    dimensions_by_name[raw_name] = dim_id
                    dimensions_by_name[biz_name(raw_name)] = dim_id
                    all_dimension_ids.add(dim_id)

            refreshed_dims = self._client.list_dimensions(model_id)
            for dim_item in refreshed_dims:
                dim_id = _extract_id(dim_item)
                if dim_id:
                    all_dimension_ids.add(dim_id)

            drill_down = _build_drill_down_dimensions(model.name, model, dimensions_by_name)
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
            model_biz_to_id = _build_model_biz_to_id(self._client.list_models(domain_id))
            restored_dataset_ids: list[int] = []
            if snapshot_datasets:
                restored_dataset_ids = _restore_datasets_from_snapshot(
                    self._client,
                    domain_id,
                    snapshot_datasets,
                    model_biz_to_id,
                )
                dataset_ids.extend(restored_dataset_ids)
            if not restored_dataset_ids:
                model_configs = _build_dataset_model_configs(
                    model_ids,
                    all_metric_ids,
                    all_dimension_ids,
                )
                if not model_configs:
                    raise RuntimeError("未生成有效的数据集模型配置（缺少 model id），已中止导入。")
                data_set_name = f"{project.name}_dataset"
                data_set_req = {
                    "name": data_set_name,
                    "bizName": biz_name(data_set_name),
                    "description": f"MetricFlow dataset for {project.name}",
                    "domainId": domain_id,
                    "dataSetDetail": {
                        "dataSetModelConfigs": model_configs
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
                        if description.startswith("MetricFlow dataset") or _has_invalid_dataset_model_configs(existing):
                            existing_id = _extract_id(existing)
                            if existing_id:
                                self._client.delete_dataset(existing_id)
                    existing_datasets = self._client.list_datasets(domain_id)
                dataset_index = _index_by(existing_datasets, ["bizName", "name"])
                existing_dataset = dataset_index.get(data_set_req["bizName"]) or dataset_index.get(
                    data_set_req["name"]
                )
                if existing_dataset and _has_invalid_dataset_model_configs(existing_dataset):
                    existing_id = _extract_id(existing_dataset)
                    if existing_id:
                        self._client.delete_dataset(existing_id)
                    existing_dataset = None
                if existing_dataset:
                    data_set_req["id"] = existing_dataset.get("id")
                    ds_resp = self._client.update_dataset(data_set_req)
                else:
                    ds_resp = self._client.create_dataset(data_set_req)
                ds_id = _extract_id(ds_resp) or _extract_id(existing_dataset)
                if ds_id:
                    dataset_ids.append(ds_id)

            if snapshot_model_relas:
                _restore_model_relas_from_snapshot(
                    self._client,
                    domain_id,
                    snapshot_model_relas,
                    model_biz_to_id,
                )

        return ImportSummary(
            database_id=db_id,
            domain_id=domain_id,
            model_ids=model_ids,
            metric_ids=metric_ids,
            dimension_ids=dimension_ids,
            dataset_ids=dataset_ids,
        )
