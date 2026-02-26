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
        dbt_project: dict[str, Any] = {}
        profiles: dict[str, Any] = {}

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
                    time_spines = mf_project.get("time_spines") or time_spines

            if isinstance(ext, dict) and not dbt_project and not profiles and not saved_queries and not time_spines:
                mf_project = ext.get("metricflow_project")
                if isinstance(mf_project, dict):
                    dbt_project = mf_project.get("dbt_project") or dbt_project
                    profiles = mf_project.get("profiles") or profiles
                    saved_queries = mf_project.get("saved_queries") or saved_queries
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
            metric_items = self._client.list_metrics(model_id)
            for metric_item in metric_items:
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

        manifest: dict[str, Any] = {
            "metadata": _build_metadata(dbt_project, profiles),
            "semantic_models": semantic_models,
            "metrics": metrics,
            "saved_queries": [_strip_meta(item) for item in saved_queries if isinstance(item, dict)],
            "project_configuration": {
                "time_spines": [
                    _strip_meta(item) for item in time_spines if isinstance(item, dict)
                ]
            },
        }

        manifest_path = out_dir / "manifest.json"
        _write_json(manifest_path, manifest)
        return ExportResult(output_dir=out_dir, files=[manifest_path])
