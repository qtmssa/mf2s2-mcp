from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .metricflow.manifest import MetricFlowProject


def biz_name(value: str) -> str:
    return (
        value.strip()
        .replace(" ", "_")
        .replace("-", "_")
        .replace("/", "_")
        .lower()
    )


def _lower(value: str | None) -> str:
    return value.lower() if value else ""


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


def _pick_item_display_name(item: dict[str, Any], fallback: str) -> str:
    display = _pick_text(item, _DISPLAY_NAME_KEYS)
    if display:
        return display
    name = item.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return fallback


def _pick_item_description(item: dict[str, Any], fallback: str = "") -> str:
    description = _pick_text(item, _DESCRIPTION_KEYS)
    if description:
        return description
    return fallback


def _pick_item_owner(item: dict[str, Any]) -> str:
    return _pick_text(item, ("owner", "maintainer"))


_SUPPORTED_DB_TYPES: set[str] = {
    "mysql",
    "hive2",
    "kyuubi",
    "oracle",
    "sqlserver",
    "h2",
    "phoenix",
    "mongo",
    "elasticsearch",
    "presto",
    "trino",
    "moonbox",
    "cassandra",
    "clickhouse",
    "kylin",
    "vertica",
    "sap",
    "impala",
    "taos",
    "postgresql",
    "duckdb",
}

_DB_TYPE_ALIASES: dict[str, str] = {
    "postgres": "postgresql",
}


def normalize_db_type(raw: str | None, *, allow_unknown: bool = False) -> str:
    value = _lower(str(raw or "")).strip()
    if not value:
        return "postgresql"
    value = _DB_TYPE_ALIASES.get(value, value)
    if value not in _SUPPORTED_DB_TYPES:
        if allow_unknown:
            return value
        supported = ", ".join(sorted(_SUPPORTED_DB_TYPES))
        raise ValueError(f"不支持的数据库类型: {raw}. Supersonic 内置类型仅支持: {supported}")
    return value


def _clean_ref(value: str) -> str:
    raw = value.strip()
    if raw.startswith("ref(") and raw.endswith(")"):
        inner = raw[4:-1].strip()
        if inner and inner[0] in "\"'":
            inner = inner[1:]
        if inner and inner[-1] in "\"'":
            inner = inner[:-1]
        return inner.strip()
    return raw


def _pick_model_display_name(model: SemanticModelRef) -> str:
    return _pick_item_display_name(model.raw, model.name)


def _pick_model_description(model: SemanticModelRef) -> str:
    fallback = model.description or _pick_model_display_name(model)
    description = _pick_item_description(model.raw, fallback)
    owner = _pick_item_owner(model.raw)
    if owner and owner not in description:
        return f"{description}（负责人：{owner}）"
    return description


def _derive_db_name(db_type: str, raw_database: str) -> str:
    value = raw_database.strip()
    if not value:
        return ""
    if _lower(db_type) == "duckdb":
        try:
            return Path(value).stem or value
        except Exception:
            return value
    return value


@dataclass(frozen=True)
class SemanticModelRef:
    raw: dict[str, Any]
    name: str
    model_ref: str
    description: str | None
    source_path: str | None
    defaults: dict[str, Any]
    entities: list[dict[str, Any]]
    measures: list[dict[str, Any]]
    dimensions: list[dict[str, Any]]


@dataclass(frozen=True)
class ProjectGraph:
    project: MetricFlowProject
    models: list[SemanticModelRef]


def build_project_graph(project: MetricFlowProject) -> ProjectGraph:
    models: list[SemanticModelRef] = []
    for item in project.semantic_models:
        if not isinstance(item, dict):
            continue
        models.append(
            SemanticModelRef(
                raw=dict(item),
                name=str(item.get("name")),
                model_ref=str(item.get("model", "")),
                description=item.get("description"),
                source_path=str(item.get("_source_path")) if item.get("_source_path") else None,
                defaults=item.get("defaults") or {},
                entities=item.get("entities") or [],
                measures=item.get("measures") or [],
                dimensions=item.get("dimensions") or [],
            )
        )
    return ProjectGraph(project=project, models=models)


def map_profile_to_database(
    profile: dict[str, Any],
    profile_name: str | None = None,
    project_name: str | None = None,
    target_override: str | None = None,
) -> dict[str, Any]:
    output = {}
    resolved_profile = profile
    if profile_name and isinstance(profile, dict) and profile_name in profile:
        candidate = profile.get(profile_name)
        if isinstance(candidate, dict):
            resolved_profile = candidate

    outputs = resolved_profile.get("outputs") if isinstance(resolved_profile, dict) else None
    target = resolved_profile.get("target") if isinstance(resolved_profile, dict) else None
    if target_override and isinstance(outputs, dict) and target_override in outputs:
        output = outputs.get(target_override) or {}
    elif isinstance(outputs, dict) and target in outputs:
        output = outputs.get(target) or {}
    elif isinstance(outputs, dict) and outputs:
        output = next(iter(outputs.values()))

    raw_type = output.get("type") or output.get("databaseType") or ""
    db_type = normalize_db_type(raw_type)
    host = str(output.get("host") or "")
    port = str(output.get("port") or "")
    database = str(output.get("dbname") or output.get("database") or "")
    schema = str(output.get("schema") or "")
    username = str(output.get("user") or output.get("username") or "")
    password = str(output.get("password") or output.get("pass") or "")
    name = str(output.get("name") or "")

    url = ""
    if db_type == "duckdb":
        duck_path = str(output.get("path") or output.get("database") or "")
        if duck_path:
            database = duck_path
        if duck_path:
            url = f"jdbc:duckdb:{duck_path}"
        if not name:
            name = Path(duck_path).stem if duck_path else ""

    if not name:
        name = project_name or database or "metricflow_db"

    if not url and host and port and database:
        url = f"jdbc:{db_type}://{host}:{port}/{database}"

    return {
        "name": name,
        "type": db_type,
        "databaseType": db_type,
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "database": database,
        "schema": schema,
        "url": url,
        "description": f"MetricFlow import ({name})",
    }


def map_domain_req(project: MetricFlowProject) -> dict[str, Any]:
    name = project.name
    return {
        "name": name,
        "bizName": biz_name(name),
        "description": f"MetricFlow domain for {name}",
        "isOpen": 1,
    }


def map_model_req(
    model: SemanticModelRef,
    database_id: int,
    domain_id: int,
    project: MetricFlowProject,
    db_type: str,
    profile_map: dict[str, Any],
    include_project_ext: bool,
) -> dict[str, Any]:
    db_type = normalize_db_type(db_type)
    model_name = model.name
    display_name = _pick_model_display_name(model)
    model_description = _pick_model_description(model)
    table_name = _clean_ref(model.model_ref or model.name)
    raw_db = str(profile_map.get("database") or "")
    db_name = _derive_db_name(db_type, raw_db)
    table_query = f"{db_name}.{table_name}" if db_name else table_name
    agg_time = model.defaults.get("agg_time_dimension")

    identifiers = []
    for entity in model.entities:
        if not isinstance(entity, dict):
            continue
        identifier = {
            "name": entity.get("name"),
            "bizName": entity.get("expr") or entity.get("name"),
            "type": _lower(entity.get("type") or ""),
            "isCreateDimension": 1,
            "fieldName": entity.get("expr") or entity.get("name"),
        }
        identifiers.append(identifier)

    dimensions = []
    for dimension in model.dimensions:
        if not isinstance(dimension, dict):
            continue
        raw_name = str(dimension.get("name") or "")
        display_name = _pick_item_display_name(dimension, raw_name)
        description = _pick_item_description(dimension, display_name)
        owner = _pick_item_owner(dimension)
        if owner and owner not in description:
            description = f"{description}（负责人：{owner}）"
        dim_type = _lower(dimension.get("type"))
        sup_type = "categorical"
        type_params = None
        date_format = "yyyy-MM-dd"
        if dim_type == "time":
            sup_type = "time"
            time_params = dimension.get("type_params") or {}
            type_params = {
                "isPrimary": "true" if dimension.get("name") == agg_time else "false",
                "timeGranularity": time_params.get("time_granularity", "day"),
            }
            if dimension.get("name") == agg_time:
                sup_type = "partition_time"
        dimensions.append(
            {
                "name": display_name,
                "bizName": raw_name,
                "type": sup_type,
                "expr": dimension.get("expr") or raw_name,
                "dateFormat": date_format,
                "typeParams": type_params,
                "isCreateDimension": 1,
                "description": description,
                "fieldName": dimension.get("expr") or raw_name,
            }
        )

    measures = []
    for measure in model.measures:
        if not isinstance(measure, dict):
            continue
        raw_name = str(measure.get("name") or "")
        display_name = _pick_item_display_name(measure, raw_name)
        description = _pick_item_description(measure, display_name)
        owner = _pick_item_owner(measure)
        if owner and owner not in description:
            description = f"{description}（负责人：{owner}）"
        agg = _lower(measure.get("agg") or "sum")
        measures.append(
            {
                "name": display_name,
                "bizName": raw_name,
                "agg": agg,
                "expr": measure.get("expr") or raw_name,
                "isCreateMetric": 1,
                "alias": raw_name,
                "description": description,
            }
        )

    fields = []
    for candidate in identifiers + dimensions + measures:
        field_name = candidate.get("fieldName") or candidate.get("expr") or candidate.get("bizName")
        if field_name and field_name not in fields:
            fields.append({"fieldName": field_name})

    semantic_payload = dict(model.raw)
    sql_variables = [
        {
            "name": "mf2s2_semantic_model",
            "valueType": "STRING",
            "defaultValues": [json_dumps(semantic_payload)],
        }
    ]
    if include_project_ext:
        sql_variables.append(
            {
                "name": "mf2s2_project",
                "valueType": "STRING",
                "defaultValues": [
                    json_dumps(
                        {
                            "dbt_project": project.dbt_project,
                            "profiles": project.profiles,
                            "saved_queries": project.saved_queries,
                            "time_spines": project.time_spines,
                        }
                    )
                ],
            }
        )

    ext: dict[str, Any] = {
        "metricflow": {
            "source_path": model.source_path,
            "model_ref": model.model_ref,
        }
    }

    return {
        "name": display_name,
        "bizName": biz_name(model_name),
        "description": model_description,
        "databaseId": database_id,
        "domainId": domain_id,
        "filterSql": "",
        "isOpen": 1,
        "alias": biz_name(model_name),
        "dbName": db_name,
        "tableName": table_name,
        "sourceType": "TABLE",
        "modelDetail": {
            "queryType": "table_query",
            "dbType": _lower(db_type),
            "sqlQuery": "",
            "tableQuery": table_query,
            "identifiers": identifiers,
            "dimensions": dimensions,
            "measures": measures,
            "fields": fields,
            "sqlVariables": sql_variables,
        },
        "ext": ext,
    }


def map_metric_req(
    metric: dict[str, Any],
    model_id: int,
    measures_by_name: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    name = str(metric.get("name") or "")
    metric_type = _lower(metric.get("type"))
    display_name = _pick_item_display_name(metric, name)
    description = _pick_item_description(metric, display_name)
    owner = _pick_item_owner(metric)
    if owner and owner not in description:
        description = f"{description}（负责人：{owner}）"
    metric_params = metric.get("type_params") or {}
    filter_sql = metric.get("filter")

    req: dict[str, Any] = {
        "name": display_name or name,
        "bizName": biz_name(name),
        "description": description,
        "modelId": model_id,
        "metricType": "ATOMIC" if metric_type == "simple" else "DERIVED",
        "typeParamsJson": None,
        "ext": {"metricflow": metric},
    }

    if metric_type == "simple":
        measure_name = metric_params.get("measure") or name
        measure = measures_by_name.get(str(measure_name), {"name": measure_name, "agg": "sum"})
        agg = _lower(measure.get("agg") or "sum")
        expr = measure.get("expr") or measure_name
        req.update(
            {
                "metricDefineType": "MEASURE",
                "metricDefineByMeasureParams": {
                    "expr": expr,
                    "filterSql": filter_sql,
                    "measures": [
                        {
                            "name": measure.get("name"),
                            "bizName": measure.get("name"),
                            "agg": agg,
                            "expr": measure.get("expr") or measure_name,
                            "isCreateMetric": 0,
                        }
                    ],
                },
            }
        )
    elif metric_type in ("ratio", "derived"):
        numerator = metric_params.get("numerator")
        denominator = metric_params.get("denominator")
        expr = metric_params.get("expr")
        if numerator and denominator:
            expr = f"{numerator} / {denominator}"
        metrics = metric_params.get("metrics") or []
        metric_refs = []
        if isinstance(metrics, list) and metrics:
            for item in metrics:
                if isinstance(item, dict) and "name" in item:
                    metric_refs.append({"id": None, "bizName": biz_name(item["name"])})
        if numerator:
            metric_refs.append({"id": None, "bizName": biz_name(numerator)})
        if denominator:
            metric_refs.append({"id": None, "bizName": biz_name(denominator)})
        req.update(
            {
                "metricDefineType": "METRIC",
                "metricDefineByMetricParams": {
                    "expr": expr or name,
                    "filterSql": filter_sql,
                    "metrics": metric_refs,
                },
            }
        )
    else:
        measure_name = metric_params.get("measure") or name
        req.update(
            {
                "metricDefineType": "MEASURE",
                "metricDefineByMeasureParams": {
                    "expr": measure_name,
                    "filterSql": filter_sql,
                    "measures": [
                        {
                            "name": measure_name,
                            "bizName": measure_name,
                            "agg": "sum",
                            "expr": measure_name,
                            "isCreateMetric": 0,
                        }
                    ],
                },
            }
        )

    req["typeParamsJson"] = json_dumps(metric)
    return req


def json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)
