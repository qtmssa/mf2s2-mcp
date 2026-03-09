from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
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
_SIMPLE_FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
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
        cleaned = _FORBIDDEN_NAME_CHARS_RE.sub("_", raw.strip())
        cleaned = re.sub(r"\s+", "_", cleaned)
        cleaned = re.sub(r"_+", "_", cleaned).strip("_")
        return cleaned

    cleaned = _clean(value)
    if cleaned:
        return cleaned
    if fallback:
        fallback_cleaned = _clean(fallback)
        if fallback_cleaned:
            return fallback_cleaned
    return value.strip() or (fallback or "")


def _is_simple_field_name(value: str) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return False
    return _SIMPLE_FIELD_NAME_RE.fullmatch(raw) is not None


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
    """清理引用字符串，提取表名。

    对于 ref('model_name'): 返回 'model_name'
    对于 ref('package_name', 'model_name'): 返回 'model_name'
    对于 source('source_name', 'table_name'): 返回 'table_name'
    对于原始表名: 返回原值
    """
    raw = value.strip()

    # 使用 _parse_model_ref 解析，确保一致性
    ref_type, arg1, arg2 = _parse_model_ref(raw)

    if ref_type == 'ref':
        # arg1 已经是模型名（对于两个参数的ref，arg1是模型名）
        return arg1
    elif ref_type == 'source':
        # arg2 是表名
        return arg2 if arg2 else arg1
    else:
        # raw 类型
        return raw


def _parse_model_ref(model_ref: str) -> tuple[str, str, str]:
    """解析 model_ref 字符串，返回 (type, arg1, arg2)。

    type 可以是 'ref', 'source', 或 'raw'。
    对于 ref('model_name'): ('ref', 'model_name', '')
    对于 ref('package_name', 'model_name'): ('ref', 'model_name', '')  # 忽略包名，使用模型名
    对于 source('source_name', 'table_name'): ('source', 'source_name', 'table_name')
    对于原始表名: ('raw', model_ref, '')
    """
    raw = model_ref.strip()

    # 匹配 ref('model_name') 或 ref('package_name', 'model_name')
    # 支持单引号、双引号或没有引号
    # 先尝试匹配两个参数
    ref_two_args = r"ref\s*\(\s*['\"]?([^'\",)]+)['\"]?\s*,\s*['\"]?([^'\")]+)['\"]?\s*\)"
    ref_match = re.match(ref_two_args, raw, re.IGNORECASE)
    if ref_match:
        # 两个参数：第一个是包名，第二个是模型名
        model_name = ref_match.group(2).strip()
        return ('ref', model_name, '')

    # 匹配单个参数
    ref_one_arg = r"ref\s*\(\s*['\"]?([^'\")]+)['\"]?\s*\)"
    ref_match = re.match(ref_one_arg, raw, re.IGNORECASE)
    if ref_match:
        model_name = ref_match.group(1).strip()
        return ('ref', model_name, '')

    # 匹配 source('source_name', 'table_name')
    source_pattern = r"source\s*\(\s*['\"]?([^'\",]+)['\"]?\s*,\s*['\"]?([^'\")]+)['\"]?\s*\)"
    source_match = re.match(source_pattern, raw, re.IGNORECASE)
    if source_match:
        return ('source', source_match.group(1).strip(), source_match.group(2).strip())

    # 原始表名
    return ('raw', raw, '')


def _find_model_in_manifest(
    manifest: dict[str, Any],
    ref_type: str,
    arg1: str,
    arg2: str
) -> tuple[str | None, str | None]:
    """在 manifest 中查找模型，返回 (database, schema)。"""
    if not manifest:
        return None, None

    if ref_type == 'ref':
        # 在 nodes 中查找
        nodes = manifest.get("nodes")
        if not isinstance(nodes, dict):
            return None, None

        # 搜索节点，key 格式如 "model.project_name.model_name"
        for node_key, node in nodes.items():
            if not isinstance(node, dict):
                continue

            # 检查节点名称或别名匹配
            node_name = node.get("name")
            node_alias = node.get("alias")
            if node_name == arg1 or node_alias == arg1:
                database = node.get("database")
                schema = node.get("schema")
                return (
                    str(database) if isinstance(database, str) else None,
                    str(schema) if isinstance(schema, str) else None
                )

            # 备选方案：检查节点key是否以模型名结尾
            # dbt节点key格式: "resource_type.project_name.node_name"
            if node_key.endswith(f".{arg1}"):
                database = node.get("database")
                schema = node.get("schema")
                return (
                    str(database) if isinstance(database, str) else None,
                    str(schema) if isinstance(schema, str) else None
                )

    elif ref_type == 'source':
        # 在 sources 中查找
        sources = manifest.get("sources")
        if not isinstance(sources, dict):
            return None, None

        for source_key, source in sources.items():
            if not isinstance(source, dict):
                continue
            source_name = source.get("name")
            if source_name != arg1:
                continue

            # 在 source 的 tables 中查找
            tables = source.get("tables")
            if isinstance(tables, dict):
                # tables 可能是字典，key 是表名
                table = tables.get(arg2)
                if isinstance(table, dict):
                    database = table.get("database") or source.get("database")
                    schema = table.get("schema") or source.get("schema")
                    return (
                        str(database) if isinstance(database, str) else None,
                        str(schema) if isinstance(schema, str) else None
                    )
            elif isinstance(tables, list):
                # tables 可能是列表
                for table in tables:
                    if not isinstance(table, dict):
                        continue
                    if table.get("name") == arg2:
                        database = table.get("database") or source.get("database")
                        schema = table.get("schema") or source.get("schema")
                        return (
                            str(database) if isinstance(database, str) else None,
                            str(schema) if isinstance(schema, str) else None
                        )

    return None, None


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
    model_database: str | None = None  # 模型实际所在的数据库
    model_schema: str | None = None    # 模型实际所在的 schema


@dataclass(frozen=True)
class ProjectGraph:
    project: MetricFlowProject
    models: list[SemanticModelRef]


def build_project_graph(project: MetricFlowProject) -> ProjectGraph:
    models: list[SemanticModelRef] = []
    manifest = project.manifest

    for item in project.semantic_models:
        if not isinstance(item, dict):
            continue

        model_ref = str(item.get("model") or "").strip()
        model_name = str(item.get("name") or "")

        def _is_plain_identifier(value: str) -> bool:
            return bool(re.fullmatch(r"[A-Za-z0-9._-]+", value))

        def _looks_like_supersonic_snapshot_model(raw: dict[str, Any]) -> bool:
            measures = raw.get("measures")
            if isinstance(measures, list):
                for measure in measures:
                    if isinstance(measure, dict) and (
                        "fieldName" in measure or "isCreateMetric" in measure or "bizName" in measure
                    ):
                        return True
            dimensions = raw.get("dimensions")
            if isinstance(dimensions, list):
                for dimension in dimensions:
                    if isinstance(dimension, dict) and (
                        "fieldName" in dimension or "bizName" in dimension or "dateFormat" in dimension
                    ):
                        return True
            return False

        # Supersonic 导出快照的 semantic_model.name 常为展示名（可能含中文），
        # semantic_model.model 则为稳定的 modelBizName。回退恢复时以 modelBizName 作为稳定 id。
        if (
            _looks_like_supersonic_snapshot_model(item)
            and _is_plain_identifier(model_ref)
            and model_ref
            and _contains_cjk(model_name)
        ):
            model_name = model_ref
        model_database = None
        model_schema = None

        node_relation = item.get("node_relation")
        if isinstance(node_relation, dict):
            # MetricFlow/DBT 生成的 semantic_manifest.json 中可能不包含 semantic_model.model，
            # 但会提供 node_relation.alias（dbt model 的 alias）。此时用 alias 回填 model_ref，
            # 以保持后续解析/追溯的一致性（并避免误判为空字符串）。
            if not model_ref:
                alias = node_relation.get("alias")
                if isinstance(alias, str) and alias.strip():
                    model_ref = f"ref('{alias.strip()}')"
            schema_name = node_relation.get("schema_name")
            if isinstance(schema_name, str) and schema_name.strip():
                model_schema = schema_name.strip()
            database_name = node_relation.get("database")
            if isinstance(database_name, str) and database_name.strip():
                model_database = database_name.strip()

        # 如果存在 manifest，尝试查找模型的实际 database 和 schema（作为补充兜底）
        if (model_database is None or model_schema is None) and manifest and model_ref:
            ref_type, arg1, arg2 = _parse_model_ref(model_ref)
            if ref_type in ("ref", "source"):
                db, schema = _find_model_in_manifest(manifest, ref_type, arg1, arg2)
                model_database = model_database or db
                model_schema = model_schema or schema

        models.append(
            SemanticModelRef(
                raw=dict(item),
                name=model_name,
                model_ref=model_ref,
                description=item.get("description"),
                source_path=str(item.get("_source_path")) if item.get("_source_path") else None,
                defaults=item.get("defaults") or {},
                entities=item.get("entities") or [],
                measures=item.get("measures") or [],
                dimensions=item.get("dimensions") or [],
                model_database=model_database,
                model_schema=model_schema,
            )
        )
    return ProjectGraph(project=project, models=models)


def map_profile_to_database(
    profile: dict[str, Any],
    profile_name: str | None = None,
    project_name: str | None = None,
) -> dict[str, Any]:
    output = {}
    resolved_profile = profile
    if profile_name and isinstance(profile, dict):
        if profile_name in profile:
            candidate = profile.get(profile_name)
            if isinstance(candidate, dict):
                resolved_profile = candidate
        else:
            # 当传入的是整个 profiles.yml（包含多个 profile）时，profile_name 必须存在。
            if "outputs" not in profile:
                raise ValueError(
                    f"profiles.yml 不包含 profile='{profile_name}' 的配置，请确认 dbt_project.yml 的 profile 字段。"
                )

    outputs = resolved_profile.get("outputs") if isinstance(resolved_profile, dict) else None
    target = resolved_profile.get("target") if isinstance(resolved_profile, dict) else None
    if not isinstance(outputs, dict) or not outputs:
        raise ValueError(
            "profiles.yml 未找到 outputs 配置（可能读取了错误的 profile 节点；请确认 dbt_project.yml 的 profile 字段）。"
        )
    if not isinstance(target, str) or not target.strip():
        raise ValueError("profiles.yml 未找到 target 配置，无法定位 outputs.<target> 数据库连接。")
    if target not in outputs:
        raise ValueError(f"profiles.yml outputs 缺少 target='{target}' 的配置。")
    output = outputs.get(target) or {}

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

    # 数据库（Supersonic Database）的名称/描述来源：
    # - profiles.yml 中 outputs.<target>.label/description
    output_label = output.get("label") if isinstance(output, dict) else None
    output_description = output.get("description") if isinstance(output, dict) else None

    # 确定显示名称：output.label > 现有的 name 逻辑
    display_name = name  # 现有的 name 已经经过处理（可能来自 output.name、project_name 或 database）
    if isinstance(output_label, str) and output_label.strip():
        display_name = output_label.strip()

    # 确定描述：output.description > output.label > 默认描述
    db_description = f"MetricFlow import ({display_name})"
    if isinstance(output_description, str) and output_description.strip():
        db_description = output_description.strip()
    elif isinstance(output_label, str) and output_label.strip():
        db_description = output_label.strip()

    return {
        "name": display_name,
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


def map_profile_to_dataset_meta(
    profiles: dict[str, Any],
    profile_name: str | None,
    fallback_name: str,
    fallback_description: str,
) -> tuple[str, str]:
    """数据集（Supersonic Dataset）的名称/描述来源：只使用 profiles.yml 第二级（profile 节点）label/description。"""
    resolved_profile = profiles
    if profile_name and isinstance(profiles, dict):
        if profile_name in profiles:
            candidate = profiles.get(profile_name)
            if isinstance(candidate, dict):
                resolved_profile = candidate
        else:
            # 当传入的是整个 profiles.yml（包含多个 profile）时，profile_name 必须存在。
            if "outputs" not in profiles:
                raise ValueError(
                    f"profiles.yml 不包含 profile='{profile_name}' 的配置，请确认 dbt_project.yml 的 profile 字段。"
                )

    label = resolved_profile.get("label") if isinstance(resolved_profile, dict) else None
    description = resolved_profile.get("description") if isinstance(resolved_profile, dict) else None
    name = label.strip() if isinstance(label, str) and label.strip() else fallback_name
    if isinstance(description, str) and description.strip():
        desc = description.strip()
    elif isinstance(label, str) and label.strip():
        desc = label.strip()
    else:
        desc = fallback_description
    return name, desc


def map_domain_req(project: MetricFlowProject) -> dict[str, Any]:
    # 从 dbt_project 中提取显示名称，优先级：
    # vars.label/vars.project_label > label > vars.description/vars.project_description > description > title > project.name
    dbt_project = project.dbt_project or {}
    vars_block = dbt_project.get("vars") if isinstance(dbt_project, dict) else None
    vars_payload = vars_block if isinstance(vars_block, dict) else {}

    # 获取候选字段
    vars_label = _pick_text(vars_payload, ("label", "project_label"))
    vars_description = _pick_text(vars_payload, ("description", "project_description"))
    label = dbt_project.get("label") if isinstance(dbt_project, dict) else None
    description = dbt_project.get("description") if isinstance(dbt_project, dict) else None
    title = dbt_project.get("title") if isinstance(dbt_project, dict) else None
    project_name = project.name

    # 确定显示名称
    display_name = ""
    if vars_label:
        display_name = vars_label
    elif isinstance(label, str) and label.strip():
        display_name = label.strip()
    elif vars_description:
        display_name = vars_description
    elif isinstance(description, str) and description.strip():
        display_name = description.strip()
    elif isinstance(title, str) and title.strip():
        display_name = title.strip()
    else:
        display_name = project_name

    # 确定描述，优先级：vars.project_description/vars.description > description > vars.label/label > title > 默认描述
    domain_description = ""
    if vars_description:
        domain_description = vars_description
    elif isinstance(description, str) and description.strip():
        domain_description = description.strip()
    elif isinstance(label, str) and label.strip():
        domain_description = label.strip()
    elif vars_label:
        domain_description = vars_label
    elif isinstance(title, str) and title.strip():
        domain_description = title.strip()
    else:
        domain_description = f"MetricFlow domain for {project_name}"

    return {
        "name": display_name,
        "bizName": biz_name(project_name),  # bizName 保持基于 project.name 的稳定性
        "description": domain_description,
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
    model_display_name = sanitize_supersonic_name(_pick_model_display_name(model), model_name)
    model_description = _pick_model_description(model)
    node_relation = model.raw.get("node_relation")
    node_alias = ""
    if isinstance(node_relation, dict):
        alias = node_relation.get("alias")
        if isinstance(alias, str) and alias.strip():
            node_alias = alias.strip()
    table_name = node_alias or _clean_ref(model.model_ref or model.name)

    # 获取模型实际的 database 和 schema（可能为 None）
    model_db = model.model_database
    model_schema = model.model_schema

    # 获取 profile 中的默认值
    profile_db = str(profile_map.get("database") or "")
    profile_schema = str(profile_map.get("schema") or "")

    # 根据数据库类型决定 db_name 的来源
    db_name = ""
    db_type_lower = _lower(db_type)

    # 使用 schema 作为 dbName 的数据库类型
    if db_type_lower in ("postgresql", "sqlserver", "oracle", "vertica", "h2", "sap"):
        # 这些数据库使用 schema 作为命名空间
        db_name = model_schema or profile_schema
    elif db_type_lower in ("mysql", "clickhouse", "hive2", "kyuubi", "phoenix", "impala", "taos"):
        # 这些数据库使用 database 作为命名空间
        db_name = model_db or profile_db
    elif db_type_lower in ("presto", "trino"):
        # Presto/Trino 支持 catalog.database.table 或 catalog.schema.table
        # 优先使用 schema，如果没有则使用 database
        db_name = model_schema or model_db or profile_schema or profile_db
    else:
        # 其他数据库：默认使用 database
        db_name = model_db or profile_db

    # 统一处理 db_name（对 duckdb 特殊处理文件路径）
    db_name = _derive_db_name(db_type, db_name)

    table_query = f"{db_name}.{table_name}" if db_name else table_name
    agg_time = model.defaults.get("agg_time_dimension")
    dimension_raw_names = {
        str(dimension.get("name") or "")
        for dimension in model.dimensions
        if isinstance(dimension, dict) and str(dimension.get("name") or "")
    }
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
        if not _is_simple_field_name(raw_identifier):
            continue
        # 同名字段已在 dimensions 中定义时，不再重复作为 identifier 传入，
        # 避免 Supersonic 将其视为重复维度字段名。
        if raw_identifier in dimension_raw_names:
            continue
        entity_type = _lower(entity.get("type") or "")
        if entity_type not in ("primary", "foreign"):
            continue
        display_name = sanitize_supersonic_name(
            _pick_item_display_name(entity, raw_identifier),
            raw_identifier,
        )
        identifier = {
            "name": display_name,
            "bizName": raw_identifier,
            "type": entity_type,
            "isCreateDimension": 1,
            "fieldName": raw_identifier,
        }
        identifiers.append(identifier)

    dimensions = []
    for dimension in model.dimensions:
        if not isinstance(dimension, dict):
            continue
        raw_name = str(dimension.get("name") or "")
        dimension_display_name = sanitize_supersonic_name(
            _pick_item_display_name(dimension, raw_name),
            raw_name,
        )
        description = _pick_item_description(dimension, dimension_display_name)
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
                "name": dimension_display_name,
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
        measure_display_name = sanitize_supersonic_name(
            _pick_item_display_name(measure, raw_name),
            raw_name,
        )
        description = _pick_item_description(measure, measure_display_name)
        owner = _pick_item_owner(measure)
        if owner and owner not in description:
            description = f"{description}（负责人：{owner}）"
        agg = _lower(measure.get("agg") or "sum")
        is_create_metric = 1 if measure.get("create_metric") is True else 0
        field_name = _pick_sql_text(measure.get("expr")) or raw_name
        measures.append(
            {
                "name": measure_display_name,
                "bizName": raw_name,
                "agg": agg,
                "expr": field_name,
                "fieldName": field_name,
                "isCreateMetric": is_create_metric,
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
                            "project_configuration": project.project_configuration,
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
        "name": model_display_name,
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
    agg_time_dimension: str | None = None,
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

    ext: dict[str, Any] = {"metricflow": metric}
    if isinstance(agg_time_dimension, str) and agg_time_dimension:
        ext["agg_time_dimension"] = agg_time_dimension

    req: dict[str, Any] = {
        "name": sanitize_supersonic_name(display_name or name, name),
        "name": sanitize_supersonic_name(display_name or name, name),
        "bizName": biz_name(name),
        "description": description,
        "modelId": model_id,
        "metricType": "ATOMIC" if metric_type == "simple" else "DERIVED",
        "typeParamsJson": None,
        "ext": ext,
    }

    if metric_type == "simple":
        measure_name = _pick_ref_name(metric_params.get("measure")) or name
        if str(measure_name) not in measures_by_name:
            preview = ", ".join(sorted(measures_by_name.keys())[:10])
            suffix = "" if len(measures_by_name) <= 10 else f", ...(+{len(measures_by_name) - 10})"
            raise RuntimeError(
                "metric 引用的 measure.name 在当前语义模型中不存在："
                f"Unknown measure.name referenced by metric: metric={name!r} measure={str(measure_name)!r} model_id={model_id}; "
                f"known_measures=[{preview}{suffix}]"
            )
        measure = measures_by_name[str(measure_name)]
        agg = _lower(measure.get("agg") or "sum")
        measure_expr = _pick_sql_text(measure.get("expr")) or measure_name
        measure_biz_name = str(measure.get("bizName") or "").strip() or str(measure_name).strip()
        measure_field_name = (
            str(measure.get("fieldName") or "").strip()
            or str(measure.get("expr") or "").strip()
            or str(measure_name).strip()
        )
        measure_alias = str(measure.get("alias") or "").strip() or str(measure_name).strip()
        measure_display_name = str(measure.get("name") or "").strip() or str(measure_name).strip()
        req.update(
            {
                "metricDefineType": "MEASURE",
                "metricDefineByMeasureParams": {
                    # Supersonic 前端“按度量”编辑页会用 expr 在 measures[*].bizName 中做反查；
                    # 因此 expr 必须使用 measures[*].bizName，而不是字段名/SQL 表达式。
                    "expr": measure_biz_name,
                    "filterSql": filter_sql,
                    "measures": [
                        {
                            "name": measure_display_name,
                            "bizName": measure_biz_name,
                            "agg": agg,
                            "expr": measure_expr,
                            "fieldName": measure_field_name,
                            "alias": measure_alias,
                            "description": measure.get("description") or "",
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
        numerator = _pick_ref_name(metric_params.get("numerator"))
        denominator = _pick_ref_name(metric_params.get("denominator"))
        expr = _pick_sql_text(metric_params.get("expr"))
        if numerator and denominator:
            expr = f"{biz_name(numerator)} / {biz_name(denominator)}"
        metrics = metric_params.get("metrics") or []
        metric_refs = []
        if isinstance(metrics, list) and metrics:
            for item in metrics:
                ref_name = _pick_ref_name(item)
                if ref_name:
                    metric_refs.append({"id": None, "bizName": biz_name(ref_name)})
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
        expr = None
        metric_refs: list[dict[str, Any]] = []

        if metric_type == "cumulative":
            cumulative = metric_params.get("cumulative_type_params") or {}
            base_metric = _pick_ref_name(cumulative.get("metric")) or _pick_ref_name(metric_params.get("metric"))
            if base_metric:
                base_metric_biz = biz_name(base_metric)
                expr = base_metric_biz
                metric_refs.append({"id": None, "bizName": base_metric_biz})
        elif metric_type == "conversion":
            conversion = metric_params.get("conversion_type_params") or {}
            calculation = str(conversion.get("calculation") or "conversion_rate")
            base_metric = _pick_ref_name(conversion.get("base_metric"))
            conversion_metric = _pick_ref_name(conversion.get("conversion_metric"))
            base_measure = _pick_ref_name(conversion.get("base_measure"))
            conversion_measure = _pick_ref_name(conversion.get("conversion_measure"))

            if base_metric:
                metric_refs.append({"id": None, "bizName": biz_name(base_metric)})
            if conversion_metric:
                metric_refs.append({"id": None, "bizName": biz_name(conversion_metric)})

            if calculation == "conversions":
                expr = (
                    biz_name(conversion_metric)
                    if conversion_metric
                    else biz_name(conversion_measure)
                    if conversion_measure
                    else biz_name(base_metric)
                    if base_metric
                    else biz_name(base_measure)
                    if base_measure
                    else name
                )
            else:
                numerator = biz_name(conversion_metric) if conversion_metric else biz_name(conversion_measure) if conversion_measure else None
                denominator = biz_name(base_metric) if base_metric else biz_name(base_measure) if base_measure else None
                if numerator and denominator:
                    expr = f"{numerator} / {denominator}"
                else:
                    expr = numerator or denominator or name

        if metric_refs:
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
        elif metric_type == "conversion":
            conversion = metric_params.get("conversion_type_params") or {}
            calculation = str(conversion.get("calculation") or "conversion_rate")
            base_measure = _pick_ref_name(conversion.get("base_measure"))
            conversion_measure = _pick_ref_name(conversion.get("conversion_measure"))
            if calculation == "conversions":
                expr = conversion_measure or base_measure or name
            else:
                if conversion_measure and base_measure:
                    expr = f"{conversion_measure} / {base_measure}"
                else:
                    expr = conversion_measure or base_measure or name

            measures: list[dict[str, Any]] = []
            measure_biz: dict[str, str] = {}
            for measure_name in [conversion_measure, base_measure]:
                if not measure_name:
                    continue
                if str(measure_name) not in measures_by_name:
                    preview = ", ".join(sorted(measures_by_name.keys())[:10])
                    suffix = "" if len(measures_by_name) <= 10 else f", ...(+{len(measures_by_name) - 10})"
                    raise RuntimeError(
                        "metric 引用的 measure.name 在当前语义模型中不存在："
                        f"Unknown measure.name referenced by metric: metric={name!r} measure={str(measure_name)!r} model_id={model_id}; "
                        f"known_measures=[{preview}{suffix}]"
                    )
                measure = measures_by_name[str(measure_name)]
                agg = _lower(measure.get("agg") or "sum")
                measure_expr = _pick_sql_text(measure.get("expr")) or measure_name
                measure_biz_name = (
                    str(measure.get("bizName") or "").strip() or str(measure_name).strip()
                )
                measure_field_name = (
                    str(measure.get("fieldName") or "").strip()
                    or str(measure.get("expr") or "").strip()
                    or str(measure_name).strip()
                )
                measure_alias = str(measure.get("alias") or "").strip() or str(measure_name).strip()
                measure_display_name = str(measure.get("name") or "").strip() or str(measure_name).strip()
                measure_biz[str(measure_name)] = measure_biz_name
                measures.append(
                    {
                        "name": measure_display_name,
                        "bizName": measure_biz_name,
                        "agg": agg,
                        "expr": measure_expr,
                        "fieldName": measure_field_name,
                        "alias": measure_alias,
                        "description": measure.get("description") or "",
                        "isCreateMetric": 0,
                    }
                )

            # expr 中应引用 measures[*].bizName（前端会据此反查 measures 列表）。
            expr_biz = expr or name
            if conversion_measure and base_measure and calculation != "conversions":
                expr_biz = f"{measure_biz.get(conversion_measure, conversion_measure)} / {measure_biz.get(base_measure, base_measure)}"
            elif conversion_measure and calculation == "conversions":
                expr_biz = measure_biz.get(conversion_measure, conversion_measure)
            elif base_measure and calculation == "conversions":
                expr_biz = measure_biz.get(base_measure, base_measure)

            req.update(
                {
                    "metricDefineType": "MEASURE",
                    "metricDefineByMeasureParams": {
                        "expr": expr_biz,
                        "filterSql": filter_sql,
                        "measures": measures,
                    },
                }
            )
        else:
            measure_name = _pick_ref_name(metric_params.get("measure")) or name
            if str(measure_name) not in measures_by_name:
                preview = ", ".join(sorted(measures_by_name.keys())[:10])
                suffix = "" if len(measures_by_name) <= 10 else f", ...(+{len(measures_by_name) - 10})"
                raise RuntimeError(
                    "metric 引用的 measure.name 在当前语义模型中不存在："
                    f"Unknown measure.name referenced by metric: metric={name!r} measure={str(measure_name)!r} model_id={model_id}; "
                    f"known_measures=[{preview}{suffix}]"
                )
            measure = measures_by_name[str(measure_name)]
            measure_biz_name = str(measure.get("bizName") or "").strip() or str(measure_name).strip()
            measure_expr = _pick_sql_text(measure.get("expr")) or measure_name
            measure_field_name = (
                str(measure.get("fieldName") or "").strip()
                or str(measure.get("expr") or "").strip()
                or str(measure_name).strip()
            )
            measure_alias = str(measure.get("alias") or "").strip() or str(measure_name).strip()
            measure_display_name = str(measure.get("name") or "").strip() or str(measure_name).strip()
            req.update(
                {
                    "metricDefineType": "MEASURE",
                    "metricDefineByMeasureParams": {
                        "expr": measure_biz_name,
                        "filterSql": filter_sql,
                        "measures": [
                            {
                                "name": measure_display_name,
                                "bizName": measure_biz_name,
                                "agg": "sum",
                                "expr": measure_expr,
                                "fieldName": measure_field_name,
                                "alias": measure_alias,
                                "description": measure.get("description") or "",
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
