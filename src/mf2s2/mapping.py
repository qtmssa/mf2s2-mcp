from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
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


def dimension_biz_name(model_name: str, field_name: str) -> str:
    """生成主题域内稳定且唯一的维度 bizName。"""
    model_key = biz_name(model_name)
    field_key = biz_name(field_name)
    if model_key and field_key:
        return f"{model_key}__{field_key}"
    return field_key or model_key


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

_CHINESE_NAME_KEYS = (
    "name_zh",
    "biz_name_zh",
    "display_name_zh",
    "label_zh",
    "cn_name",
    "chinese_name",
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_FORBIDDEN_NAME_CHARS_RE = re.compile(r"[()（）]")


def _pick_text(item: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _contains_cjk(value: str) -> bool:
    return bool(_CJK_RE.search(value))


def _pick_metadata_text(item: dict[str, Any], keys: tuple[str, ...]) -> str:
    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        value = _pick_text(metadata, keys)
        if value:
            return value
    config = item.get("config")
    if isinstance(config, dict):
        meta = config.get("meta")
        if isinstance(meta, dict):
            value = _pick_text(meta, keys)
            if value:
                return value
    return ""


def _pick_item_display_name(item: dict[str, Any], fallback: str) -> str:
    # label > description > title > name
    # 检查 label（包括 metadata 中的 label）
    label = _pick_text(item, ("label",))
    if label:
        return label
    label = _pick_metadata_text(item, ("label",))
    if label:
        return label

    # 检查 description（包括 metadata 中的 description）
    description = _pick_text(item, ("description",))
    if description:
        return description
    description = _pick_metadata_text(item, ("description",))
    if description:
        return description

    # 检查 title（包括 metadata 中的 title）
    title = _pick_text(item, ("title",))
    if title:
        return title
    title = _pick_metadata_text(item, ("title",))
    if title:
        return title

    # 回退到 name 字段
    name = item.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return fallback


def _pick_item_description(item: dict[str, Any], fallback: str = "") -> str:
    # 优先取 description 字段
    description = _pick_text(item, _DESCRIPTION_KEYS)
    if description:
        return description

    # 回退策略：检查 metadata 中的 description
    description = _pick_metadata_text(item, _DESCRIPTION_KEYS)
    if description:
        return description

    # 进一步回退：尝试 label 和 title 作为描述
    label = _pick_text(item, ("label",))
    if label:
        return label
    label = _pick_metadata_text(item, ("label",))
    if label:
        return label

    title = _pick_text(item, ("title",))
    if title:
        return title
    title = _pick_metadata_text(item, ("title",))
    if title:
        return title

    # 最后回退到调用方提供的 fallback
    return fallback


def _pick_item_owner(item: dict[str, Any]) -> str:
    return _pick_text(item, ("owner", "maintainer"))


def sanitize_supersonic_name(value: str, fallback: str | None = None) -> str:
    """清理 Supersonic 不允许的名称字符，优先保留中文可读性。"""

    def _clean(raw: str) -> str:
        cleaned = _FORBIDDEN_NAME_CHARS_RE.sub(" ", raw.strip())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    cleaned = _clean(value)
    if cleaned:
        return cleaned
    if fallback:
        fallback_cleaned = _clean(fallback)
        if fallback_cleaned:
            return fallback_cleaned
    return value.strip() or (fallback or "")


def _pick_ref_name(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("name", "bizName", "alias"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate:
                return candidate
    return ""


def _pick_sql_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("where_sql_template", "sql", "expr", "value"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                return candidate
    return str(value)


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

    # 从 output 和 resolved_profile 中提取 label 和 description
    output_label = output.get("label")
    output_description = output.get("description")
    profile_label = resolved_profile.get("label") if isinstance(resolved_profile, dict) else None
    profile_description = resolved_profile.get("description") if isinstance(resolved_profile, dict) else None

    # 确定显示名称：output.label > profile.label > 现有的 name 逻辑
    display_name = name  # 现有的 name 已经经过处理（可能来自 output.name、project_name 或 database）
    if isinstance(output_label, str) and output_label.strip():
        display_name = output_label.strip()
    elif isinstance(profile_label, str) and profile_label.strip():
        display_name = profile_label.strip()

    # 确定描述：output.description > profile.description > output.label > profile.label > 默认描述
    db_description = f"MetricFlow import ({display_name})"
    if isinstance(output_description, str) and output_description.strip():
        db_description = output_description.strip()
    elif isinstance(profile_description, str) and profile_description.strip():
        db_description = profile_description.strip()
    elif isinstance(output_label, str) and output_label.strip():
        db_description = output_label.strip()
    elif isinstance(profile_label, str) and profile_label.strip():
        db_description = profile_label.strip()

    return {
        "name": display_name,
        "type": db_type,
        "databaseType": db_type,
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "database": database,
        "schema": schema,
        "url": url,
        "description": db_description,
    }


def map_domain_req(project: MetricFlowProject) -> dict[str, Any]:
    # 从 dbt_project 中提取显示名称，优先级：label > description > title > project.name
    dbt_project = project.dbt_project or {}

    # 获取候选字段
    label = dbt_project.get("label")
    description = dbt_project.get("description")
    title = dbt_project.get("title")
    project_name = project.name

    # 确定显示名称
    display_name = ""
    if isinstance(label, str) and label.strip():
        display_name = label.strip()
    elif isinstance(description, str) and description.strip():
        display_name = description.strip()
    elif isinstance(title, str) and title.strip():
        display_name = title.strip()
    else:
        display_name = project_name

    # 确定描述，优先级：description > label > title > 默认描述
    domain_description = ""
    if isinstance(description, str) and description.strip():
        domain_description = description.strip()
    elif isinstance(label, str) and label.strip():
        domain_description = label.strip()
    elif isinstance(title, str) and title.strip():
        domain_description = title.strip()
    else:
        domain_description = f"MetricFlow domain for {project_name}"

    return {
        "name": display_name,
        "bizName": biz_name(project_name),  # bizName 保持基于 project.name 的稳定性
        "description": domain_description,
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
    display_name = sanitize_supersonic_name(_pick_model_display_name(model), model_name)
    model_description = _pick_model_description(model)
    table_name = _clean_ref(model.model_ref or model.name)
    raw_db = str(profile_map.get("database") or "")
    db_name = _derive_db_name(db_type, raw_db)
    table_query = f"{db_name}.{table_name}" if db_name else table_name
    agg_time = model.defaults.get("agg_time_dimension")
    dimension_raw_names = {
        str(dimension.get("name") or "")
        for dimension in model.dimensions
        if isinstance(dimension, dict) and str(dimension.get("name") or "")
    }

    identifiers = []
    for entity in model.entities:
        if not isinstance(entity, dict):
            continue
        raw_identifier = str(entity.get("expr") or entity.get("name") or "")
        if not raw_identifier:
            continue
        # 同名字段已在 dimensions 中定义时，不再重复作为 identifier 传入，
        # 避免 Supersonic 将其视为重复维度字段名。
        if raw_identifier in dimension_raw_names:
            continue
        identifier = {
            "name": entity.get("name") or raw_identifier,
            "bizName": dimension_biz_name(model_name, raw_identifier),
            "type": _lower(entity.get("type") or ""),
            # 标识字段保留语义，不自动创建维度，避免与同名 dimension 冲突。
            "isCreateDimension": 0,
            "fieldName": raw_identifier,
        }
        identifiers.append(identifier)

    dimensions = []
    for dimension in model.dimensions:
        if not isinstance(dimension, dict):
            continue
        raw_name = str(dimension.get("name") or "")
        display_name = sanitize_supersonic_name(_pick_item_display_name(dimension, raw_name), raw_name)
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
                "bizName": dimension_biz_name(model_name, raw_name),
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
        display_name = sanitize_supersonic_name(_pick_item_display_name(measure, raw_name), raw_name)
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
    filter_sql = _pick_sql_text(metric.get("filter"))

    req: dict[str, Any] = {
        "name": sanitize_supersonic_name(display_name or name, name),
        "bizName": biz_name(name),
        "description": description,
        "modelId": model_id,
        "metricType": "ATOMIC" if metric_type == "simple" else "DERIVED",
        "typeParamsJson": None,
        "ext": {"metricflow": metric},
    }

    if metric_type == "simple":
        measure_name = _pick_ref_name(metric_params.get("measure")) or name
        measure = measures_by_name.get(str(measure_name), {"name": measure_name, "agg": "sum"})
        agg = _lower(measure.get("agg") or "sum")
        expr = _pick_sql_text(measure.get("expr")) or measure_name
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
        numerator = _pick_ref_name(metric_params.get("numerator"))
        denominator = _pick_ref_name(metric_params.get("denominator"))
        expr = _pick_sql_text(metric_params.get("expr"))
        if numerator and denominator:
            expr = f"{numerator} / {denominator}"
        metrics = metric_params.get("metrics") or []
        metric_refs = []
        if isinstance(metrics, list) and metrics:
            for item in metrics:
                ref_name = _pick_ref_name(item)
                if ref_name:
                    metric_refs.append({"id": None, "bizName": biz_name(ref_name)})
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
        measure_name = _pick_ref_name(metric_params.get("measure")) or name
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
