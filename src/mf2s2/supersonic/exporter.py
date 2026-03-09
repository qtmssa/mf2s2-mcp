from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import yaml

from ..mapping import biz_name
from .client import SupersonicClient


@dataclass(frozen=True)
class ExportResult:
    output_dir: Path
    files: list[Path]


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _strip_meta(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_meta(v) for k, v in value.items() if k != "_source_path"}
    if isinstance(value, list):
        return [_strip_meta(item) for item in value]
    return value


def _load_sql_variable(model_detail: dict[str, Any], name: str) -> str | None:
    variables = model_detail.get("sqlVariables") or []
    if not isinstance(variables, list):
        return None
    for item in variables:
        if not isinstance(item, dict):
            continue
        if item.get("name") != name:
            continue
        defaults = item.get("defaultValues")
        if isinstance(defaults, list) and defaults:
            return str(defaults[0])
    return None


def _safe_load(raw: str) -> Any:
    try:
        return json.loads(raw)
    except Exception:
        try:
            return yaml.safe_load(raw)
        except Exception:
            return None


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _sorted_ref_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: (
            str(item.get("modelBizName") or ""),
            str(item.get("bizName") or ""),
            str(item.get("name") or ""),
        ),
    )


def _build_dataset_snapshot(
    datasets: list[dict[str, Any]],
    model_ref_by_id: dict[int, dict[str, Any]],
    metric_ref_by_id: dict[int, dict[str, Any]],
    dimension_ref_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for dataset in datasets:
        if not isinstance(dataset, dict):
            continue
        detail = dataset.get("dataSetDetail")
        if not isinstance(detail, dict):
            continue
        raw_configs = detail.get("dataSetModelConfigs")
        if not isinstance(raw_configs, list):
            raw_configs = []
        configs: list[dict[str, Any]] = []
        for config in raw_configs:
            if not isinstance(config, dict):
                continue
            model_id = _to_int(config.get("id"))
            if model_id is None:
                model_id = _to_int(config.get("modelId"))
            model_ref = model_ref_by_id.get(model_id or -1)
            model_biz_name = str(model_ref.get("bizName") or "") if isinstance(model_ref, dict) else ""
            if not model_biz_name:
                continue
            metric_refs: list[dict[str, Any]] = []
            raw_metric_ids = config.get("metrics")
            if isinstance(raw_metric_ids, list):
                for metric_id in raw_metric_ids:
                    ref = metric_ref_by_id.get(_to_int(metric_id) or -1)
                    if isinstance(ref, dict):
                        metric_refs.append(dict(ref))
            dim_refs: list[dict[str, Any]] = []
            raw_dim_ids = config.get("dimensions")
            if isinstance(raw_dim_ids, list):
                for dim_id in raw_dim_ids:
                    ref = dimension_ref_by_id.get(_to_int(dim_id) or -1)
                    if isinstance(ref, dict):
                        dim_refs.append(dict(ref))
            configs.append(
                {
                    "modelBizName": model_biz_name,
                    "includesAll": bool(config.get("includesAll")),
                    "metrics": _sorted_ref_items(metric_refs),
                    "dimensions": _sorted_ref_items(dim_refs),
                }
            )
        configs.sort(key=lambda item: str(item.get("modelBizName") or ""))
        result.append(
            {
                "name": dataset.get("name"),
                "bizName": dataset.get("bizName"),
                "description": dataset.get("description"),
                "alias": dataset.get("alias"),
                "queryConfig": dataset.get("queryConfig"),
                "admins": dataset.get("admins"),
                "adminOrgs": dataset.get("adminOrgs"),
                "dataSetModelConfigs": configs,
            }
        )
    result.sort(key=lambda item: (str(item.get("bizName") or ""), str(item.get("name") or "")))
    return result


def _build_model_rela_snapshot(
    model_relas: list[dict[str, Any]],
    model_ref_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in model_relas:
        if not isinstance(item, dict):
            continue
        from_id = _to_int(item.get("fromModelId"))
        to_id = _to_int(item.get("toModelId"))
        if from_id is None or to_id is None:
            continue
        from_ref = model_ref_by_id.get(from_id)
        to_ref = model_ref_by_id.get(to_id)
        from_model_biz = str(from_ref.get("bizName") or "") if isinstance(from_ref, dict) else ""
        to_model_biz = str(to_ref.get("bizName") or "") if isinstance(to_ref, dict) else ""
        if not from_model_biz or not to_model_biz:
            continue
        raw_conditions = item.get("joinConditions")
        if not isinstance(raw_conditions, list):
            raw_conditions = []
        conditions: list[dict[str, Any]] = []
        for condition in raw_conditions:
            if not isinstance(condition, dict):
                continue
            conditions.append(
                {
                    "leftField": condition.get("leftField"),
                    "operator": condition.get("operator"),
                    "rightField": condition.get("rightField"),
                }
            )
        result.append(
            {
                "fromModelBizName": from_model_biz,
                "toModelBizName": to_model_biz,
                "joinType": item.get("joinType"),
                "joinConditions": conditions,
            }
        )
    result.sort(
        key=lambda item: (
            str(item.get("fromModelBizName") or ""),
            str(item.get("toModelBizName") or ""),
            str(item.get("joinType") or ""),
        )
    )
    return result


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _sorted_ref_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: (
            str(item.get("modelBizName") or ""),
            str(item.get("bizName") or ""),
            str(item.get("name") or ""),
        ),
    )


def _build_dataset_snapshot(
    datasets: list[dict[str, Any]],
    model_ref_by_id: dict[int, dict[str, Any]],
    metric_ref_by_id: dict[int, dict[str, Any]],
    dimension_ref_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for dataset in datasets:
        if not isinstance(dataset, dict):
            continue
        detail = dataset.get("dataSetDetail")
        if not isinstance(detail, dict):
            continue
        raw_configs = detail.get("dataSetModelConfigs")
        if not isinstance(raw_configs, list):
            raw_configs = []
        configs: list[dict[str, Any]] = []
        for config in raw_configs:
            if not isinstance(config, dict):
                continue
            model_id = _to_int(config.get("id"))
            if model_id is None:
                model_id = _to_int(config.get("modelId"))
            model_ref = model_ref_by_id.get(model_id or -1)
            model_biz_name = str(model_ref.get("bizName") or "") if isinstance(model_ref, dict) else ""
            if not model_biz_name:
                continue
            metric_refs: list[dict[str, Any]] = []
            raw_metric_ids = config.get("metrics")
            if isinstance(raw_metric_ids, list):
                for metric_id in raw_metric_ids:
                    ref = metric_ref_by_id.get(_to_int(metric_id) or -1)
                    if isinstance(ref, dict):
                        metric_refs.append(dict(ref))
            dim_refs: list[dict[str, Any]] = []
            raw_dim_ids = config.get("dimensions")
            if isinstance(raw_dim_ids, list):
                for dim_id in raw_dim_ids:
                    ref = dimension_ref_by_id.get(_to_int(dim_id) or -1)
                    if isinstance(ref, dict):
                        dim_refs.append(dict(ref))
            configs.append(
                {
                    "modelBizName": model_biz_name,
                    "includesAll": bool(config.get("includesAll")),
                    "metrics": _sorted_ref_items(metric_refs),
                    "dimensions": _sorted_ref_items(dim_refs),
                }
            )
        configs.sort(key=lambda item: str(item.get("modelBizName") or ""))
        result.append(
            {
                "name": dataset.get("name"),
                "bizName": dataset.get("bizName"),
                "description": dataset.get("description"),
                "alias": dataset.get("alias"),
                "queryConfig": dataset.get("queryConfig"),
                "admins": dataset.get("admins"),
                "adminOrgs": dataset.get("adminOrgs"),
                "dataSetModelConfigs": configs,
            }
        )
    result.sort(key=lambda item: (str(item.get("bizName") or ""), str(item.get("name") or "")))
    return result


def _build_model_rela_snapshot(
    model_relas: list[dict[str, Any]],
    model_ref_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in model_relas:
        if not isinstance(item, dict):
            continue
        from_id = _to_int(item.get("fromModelId"))
        to_id = _to_int(item.get("toModelId"))
        if from_id is None or to_id is None:
            continue
        from_ref = model_ref_by_id.get(from_id)
        to_ref = model_ref_by_id.get(to_id)
        from_model_biz = str(from_ref.get("bizName") or "") if isinstance(from_ref, dict) else ""
        to_model_biz = str(to_ref.get("bizName") or "") if isinstance(to_ref, dict) else ""
        if not from_model_biz or not to_model_biz:
            continue
        raw_conditions = item.get("joinConditions")
        if not isinstance(raw_conditions, list):
            raw_conditions = []
        conditions: list[dict[str, Any]] = []
        for condition in raw_conditions:
            if not isinstance(condition, dict):
                continue
            conditions.append(
                {
                    "leftField": condition.get("leftField"),
                    "operator": condition.get("operator"),
                    "rightField": condition.get("rightField"),
                }
            )
        result.append(
            {
                "fromModelBizName": from_model_biz,
                "toModelBizName": to_model_biz,
                "joinType": item.get("joinType"),
                "joinConditions": conditions,
            }
        )
    result.sort(
        key=lambda item: (
            str(item.get("fromModelBizName") or ""),
            str(item.get("toModelBizName") or ""),
            str(item.get("joinType") or ""),
        )
    )
    return result


def _build_metadata(dbt_project: dict[str, Any], profiles: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if isinstance(dbt_project, dict):
        name = dbt_project.get("name")
        if isinstance(name, str) and name:
            metadata["project_name"] = name
        profile = dbt_project.get("profile")
        if isinstance(profile, str) and profile:
            metadata["profile_name"] = profile

        if isinstance(profiles, dict) and profiles:
            profile_name = metadata.get("profile_name") or next(iter(profiles.keys()))
            profile = profiles.get(profile_name)
            if isinstance(profile, dict):
                target = profile.get("target")
                outputs = profile.get("outputs")
                if isinstance(target, str) and target:
                    metadata["target_name"] = target
                if isinstance(outputs, dict) and outputs:
                    output = outputs.get(target) if target in outputs else next(iter(outputs.values()))
                    if isinstance(output, dict):
                        adapter_type = output.get("type") or output.get("adapter_type")
                        if adapter_type:
                            metadata["adapter_type"] = adapter_type
                        if output.get("database"):
                            metadata["target_database"] = output.get("database")
                        if output.get("schema"):
                            metadata["target_schema"] = output.get("schema")
    return metadata


class SupersonicExporter:
    def __init__(self, client: SupersonicClient) -> None:
        self._client = client

    def export_project(
        self,
        output_dir: str | Path,
        domain_name: str | None = None,
    ) -> ExportResult:
        out_dir = Path(output_dir)
        domains = self._client.list_domains()
        domain = None
        if domain_name:
            for item in domains:
                if item.get("name") == domain_name or item.get("bizName") == biz_name(domain_name):
                    domain = item
                    break
        if not domain and domains:
            domain = domains[0]

        models: list[dict[str, Any]] = []
        if domain and domain.get("id") is not None:
            models = self._client.list_models(int(domain["id"]))

        semantic_models: list[dict[str, Any]] = []
        metrics: list[dict[str, Any]] = []
        saved_queries: list[dict[str, Any]] = []
        time_spines: list[dict[str, Any]] = []
        project_configuration: dict[str, Any] = {}
        dbt_project: dict[str, Any] = {}
        profiles: dict[str, Any] = {}
        model_ref_by_id: dict[int, dict[str, Any]] = {}
        metric_ref_by_id: dict[int, dict[str, Any]] = {}
        dimension_ref_by_id: dict[int, dict[str, Any]] = {}
        model_ref_by_id: dict[int, dict[str, Any]] = {}
        metric_ref_by_id: dict[int, dict[str, Any]] = {}
        dimension_ref_by_id: dict[int, dict[str, Any]] = {}

        for model in models:
            model_item = model
            model_detail = model.get("modelDetail") or {}
            if model.get("id") is not None and not model_detail:
                detail = self._client.get_model_detail(int(model["id"]))
                if isinstance(detail, dict):
                    model_item = detail
                    model_detail = detail.get("modelDetail") or {}

            ext = model_item.get("ext") or {}
            mf_semantic = None
            if isinstance(ext, dict):
                mf_semantic = ext.get("metricflow", {}).get("semantic_model")

            mf_semantic_raw = _load_sql_variable(model_detail, "mf2s2_semantic_model")
            if mf_semantic_raw:
                mf_semantic = _safe_load(mf_semantic_raw) or mf_semantic

            mf_project_raw = _load_sql_variable(model_detail, "mf2s2_project")
            if mf_project_raw and not dbt_project and not profiles and not saved_queries and not time_spines:
                mf_project = _safe_load(mf_project_raw)
                if isinstance(mf_project, dict):
                    dbt_project = mf_project.get("dbt_project") or dbt_project
                    profiles = mf_project.get("profiles") or profiles
                    saved_queries = mf_project.get("saved_queries") or saved_queries
                    project_configuration = mf_project.get("project_configuration") or project_configuration
                    time_spines = mf_project.get("time_spines") or time_spines

            if isinstance(ext, dict) and not dbt_project and not profiles and not saved_queries and not time_spines:
                mf_project = ext.get("metricflow_project")
                if isinstance(mf_project, dict):
                    dbt_project = mf_project.get("dbt_project") or dbt_project
                    profiles = mf_project.get("profiles") or profiles
                    saved_queries = mf_project.get("saved_queries") or saved_queries
                    project_configuration = mf_project.get("project_configuration") or project_configuration
                    time_spines = mf_project.get("time_spines") or time_spines

            model_detail = model_item.get("modelDetail") or model_detail

            if isinstance(mf_semantic, dict):
                semantic_models.append(_strip_meta(mf_semantic))
            else:
                semantic_models.append(
                    {
                        "name": model_item.get("name"),
                        "description": model_item.get("description"),
                        "model": model_item.get("bizName"),
                        "entities": [],
                        "measures": model_detail.get("measures", []),
                        "dimensions": model_detail.get("dimensions", []),
                        "defaults": {},
                    }
                )

            if model.get("id") is None:
                continue
            model_id = int(model["id"])
            model_ref_by_id[model_id] = {
                "bizName": model_item.get("bizName") or model.get("bizName"),
                "name": model_item.get("name") or model.get("name"),
            }
            dimension_items = self._client.list_dimensions(model_id)
            for dimension_item in dimension_items:
                if not isinstance(dimension_item, dict):
                    continue
                dimension_id = _to_int(dimension_item.get("id"))
                if dimension_id is None:
                    continue
                dimension_ref_by_id[dimension_id] = {
                    "modelBizName": model_ref_by_id[model_id].get("bizName"),
                    "bizName": dimension_item.get("bizName") or dimension_item.get("name"),
                    "name": dimension_item.get("name"),
                }
            model_ref_by_id[model_id] = {
                "bizName": model_item.get("bizName") or model.get("bizName"),
                "name": model_item.get("name") or model.get("name"),
            }
            dimension_items = self._client.list_dimensions(model_id)
            for dimension_item in dimension_items:
                if not isinstance(dimension_item, dict):
                    continue
                dimension_id = _to_int(dimension_item.get("id"))
                if dimension_id is None:
                    continue
                dimension_ref_by_id[dimension_id] = {
                    "modelBizName": model_ref_by_id[model_id].get("bizName"),
                    "bizName": dimension_item.get("bizName") or dimension_item.get("name"),
                    "name": dimension_item.get("name"),
                }
            metric_items = self._client.list_metrics(model_id)
            for metric_item in metric_items:
                metric_id = _to_int(metric_item.get("id")) if isinstance(metric_item, dict) else None
                if metric_id is not None:
                    metric_ref_by_id[metric_id] = {
                        "modelBizName": model_ref_by_id[model_id].get("bizName"),
                        "bizName": metric_item.get("bizName") or metric_item.get("name"),
                        "name": metric_item.get("name"),
                    }
                metric_id = _to_int(metric_item.get("id")) if isinstance(metric_item, dict) else None
                if metric_id is not None:
                    metric_ref_by_id[metric_id] = {
                        "modelBizName": model_ref_by_id[model_id].get("bizName"),
                        "bizName": metric_item.get("bizName") or metric_item.get("name"),
                        "name": metric_item.get("name"),
                    }
                metric_payload = None
                type_params = metric_item.get("typeParamsJson")
                if isinstance(type_params, str) and type_params.strip():
                    metric_payload = _safe_load(type_params)
                if not metric_payload:
                    ext = metric_item.get("ext") or {}
                    if isinstance(ext, dict):
                        metric_payload = ext.get("metricflow")
                if isinstance(metric_payload, dict):
                    metrics.append(_strip_meta(metric_payload))
                    continue
                metrics.append(
                    {
                        "name": metric_item.get("bizName") or metric_item.get("name"),
                        "label": metric_item.get("name"),
                        "type": "derived",
                        "type_params": {},
                    }
                )

        if not project_configuration and time_spines:
            project_configuration = {"time_spines": time_spines}
        if not isinstance(project_configuration, dict):
            project_configuration = {}
        if "time_spines" not in project_configuration and time_spines:
            project_configuration = {**project_configuration, "time_spines": time_spines}

        semantic_manifest: dict[str, Any] = {
            "semantic_models": semantic_models,
            "metrics": metrics,
            "saved_queries": [_strip_meta(item) for item in saved_queries if isinstance(item, dict)],
            "project_configuration": _strip_meta(project_configuration),
        }

        manifest: dict[str, Any] = {
            "metadata": _build_metadata(dbt_project, profiles),
            **semantic_manifest,
        }
        snapshot: dict[str, Any] = {"version": 1, "datasets": [], "model_relas": []}
        domain_id = _to_int(domain.get("id")) if isinstance(domain, dict) else None
        if domain_id is not None:
            datasets = self._client.list_datasets(domain_id)
            model_relas = self._client.list_model_relas(domain_id)
            snapshot = {
                "version": 1,
                "domain": {
                    "name": domain.get("name") if isinstance(domain, dict) else None,
                    "bizName": domain.get("bizName") if isinstance(domain, dict) else None,
                },
                "datasets": _build_dataset_snapshot(
                    datasets,
                    model_ref_by_id,
                    metric_ref_by_id,
                    dimension_ref_by_id,
                ),
                "model_relas": _build_model_rela_snapshot(model_relas, model_ref_by_id),
            }

        manifest_path = out_dir / "manifest.json"
        _write_json(manifest_path, manifest)
        semantic_path = out_dir / "semantic_manifest.json"
        _write_json(semantic_path, semantic_manifest)
        snapshot_path = out_dir / "supersonic_snapshot.json"
        _write_json(snapshot_path, snapshot)
        return ExportResult(output_dir=out_dir, files=[manifest_path, semantic_path, snapshot_path])
        semantic_path = out_dir / "semantic_manifest.json"
        _write_json(semantic_path, semantic_manifest)
        snapshot_path = out_dir / "supersonic_snapshot.json"
        _write_json(snapshot_path, snapshot)
        return ExportResult(output_dir=out_dir, files=[manifest_path, semantic_path, snapshot_path])
