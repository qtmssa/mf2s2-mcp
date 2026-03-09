from __future__ import annotations

import json
import re
from typing import Any

from .mapping import biz_name, dimension_biz_name, map_profile_to_database, sanitize_supersonic_name
from .mapping import build_project_graph
from .metricflow.manifest import MetricFlowProject
from .supersonic.encrypt_database_password import encrypt_password as encrypt_database_password
from .supersonic.importer import _infer_model_relas_from_metricflow, _resolve_metric_model_map


def _pick_display_text(item: dict[str, Any], fallback: str) -> str:
    for key in ("display_name", "label", "friendly_name", "displayName", "title", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


_VALIDATION_FORBIDDEN_CHARS_RE = re.compile(r"[()（）]")
_VALIDATION_WHITESPACE_RE = re.compile(r"\s+")


def _describe_name_cleaning(original: str, normalized: str) -> dict[str, Any]:
    illegal_chars = sorted(set(_VALIDATION_FORBIDDEN_CHARS_RE.findall(original)))
    whitespace_runs = _VALIDATION_WHITESPACE_RE.findall(original)
    payload: dict[str, Any] = {}
    if illegal_chars:
        payload["illegal_chars"] = illegal_chars
    if whitespace_runs:
        payload["whitespace_runs_count"] = len(whitespace_runs)
    if original != normalized:
        payload["changed"] = True
    return payload


def _add_error(
    errors: list[dict[str, Any]],
    *,
    code: str,
    object_type: str,
    path: str,
    message: str,
    original: str | None = None,
    normalized: str | None = None,
    hint: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "code": code,
        "object_type": object_type,
        "path": path,
        "message": message,
    }
    if original is not None:
        payload["original"] = original
    if normalized is not None:
        payload["normalized"] = normalized
    if hint is not None:
        payload["hint"] = hint
    if meta is not None:
        payload["meta"] = meta
    errors.append(payload)


def validate_project_for_import(project: MetricFlowProject) -> list[dict[str, Any]]:
    """导入前严格预校验，发现任何可能导致信息丢失/导入不全的问题即返回错误清单。"""
    errors: list[dict[str, Any]] = []
    semantic_manifest_file = str(project.root.parent / "semantic_manifest.json")

    model_biz_to_names: dict[str, list[str]] = {}
    metric_biz_to_names: dict[str, list[str]] = {}

    model_sanitized_names: dict[str, list[str]] = {}
    metric_sanitized_names: dict[str, list[str]] = {}

    semantic_models = project.semantic_models
    if not isinstance(semantic_models, list):
        _add_error(
            errors,
            code="E_INVALID_STRUCTURE",
            object_type="project",
            path="semantic_models",
            message="semantic_models 必须为列表。",
            hint="请检查 semantic_manifest.json 的 semantic_models 字段。",
        )
        return errors

    def _join_field(entity: dict[str, Any]) -> str:
        value = entity.get("expr")
        if isinstance(value, str) and value.strip():
            return value.strip()
        value = entity.get("name")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return ""

    def _match_keys(entity: dict[str, Any]) -> list[str]:
        keys: list[str] = []
        for key in ("expr", "name"):
            value = entity.get(key)
            if isinstance(value, str) and value.strip():
                keys.append(value.strip())
        return keys

    plain_identifier_re = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

    primary_by_key: dict[str, list[str]] = {}
    for raw_model in semantic_models:
        if not isinstance(raw_model, dict):
            continue
        model_name = raw_model.get("name")
        if not isinstance(model_name, str) or not model_name.strip():
            continue
        entities = raw_model.get("entities") or []
        if not isinstance(entities, list):
            continue
        for ent in entities:
            if not isinstance(ent, dict):
                continue
            if str(ent.get("type") or "").strip().lower() != "primary":
                continue
            join_field = _join_field(ent)
            if not isinstance(join_field, str) or not join_field.strip():
                continue
            for key in _match_keys(ent):
                primary_by_key.setdefault(key, []).append(model_name.strip())

    for model_idx, raw_model in enumerate(semantic_models):
        if not isinstance(raw_model, dict):
            _add_error(
                errors,
                code="E_INVALID_STRUCTURE",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}]",
                message="semantic_model 必须为对象。",
                meta={"file": semantic_manifest_file},
            )
            continue

        model_name = raw_model.get("name")
        if not isinstance(model_name, str) or not model_name.strip():
            _add_error(
                errors,
                code="E_INVALID_STRUCTURE",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}].name",
                message="semantic_model.name 必须为非空字符串。",
                meta={"file": semantic_manifest_file},
            )
            continue
        model_name = model_name.strip()
        model_ref = raw_model.get("model")
        node_alias = ""
        node_relation = raw_model.get("node_relation")
        if isinstance(node_relation, dict):
            alias = node_relation.get("alias")
            if isinstance(alias, str) and alias.strip():
                node_alias = alias.strip()

        # dbt/MetricFlow 生成的 semantic_manifest.json 在部分版本中不会输出 semantic_model.model，
        # 但会输出 node_relation.alias（dbt model 的 alias）。这里允许以 alias 作为兜底。
        if not isinstance(model_ref, str) or not model_ref.strip():
            if node_alias:
                model_ref = f"ref('{node_alias}')"
            else:
                _add_error(
                    errors,
                    code="E_INVALID_STRUCTURE",
                    object_type="semantic_model",
                    path=f"semantic_models[{model_idx}].model",
                    message="semantic_model.model 必须为非空字符串。",
                    hint="请补充语义模型所对应的 dbt model 引用（ref/source）。如果你的 semantic_manifest.json 使用 node_relation.alias，请确保 alias 非空。",
                    meta={"file": semantic_manifest_file, "model": model_name},
                )
        model_biz = biz_name(model_name)
        model_biz_to_names.setdefault(model_biz, []).append(model_name)

        model_display = _pick_display_text(raw_model, model_name)
        model_sanitized = sanitize_supersonic_name(model_display, model_name)
        model_sanitized_names.setdefault(model_sanitized, []).append(model_name)
        if model_sanitized != model_display:
            _add_error(
                errors,
                code="E_NAME_CLEANING",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}]",
                message="模型名称包含 Supersonic 禁止字符或会被清洗，可能导致信息丢失。",
                original=model_display,
                normalized=model_sanitized,
                hint="请移除中英文括号等不被支持的字符，并避免依赖空白差异。",
                meta={
                    "file": semantic_manifest_file,
                    "model": model_name,
                    **_describe_name_cleaning(model_display, model_sanitized),
                },
            )

        dimensions = raw_model.get("dimensions") or []
        entities = raw_model.get("entities") or []
        measures = raw_model.get("measures") or []
        if not isinstance(dimensions, list) or not isinstance(entities, list) or not isinstance(measures, list):
            _add_error(
                errors,
                code="E_INVALID_STRUCTURE",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}]",
                message="semantic_model.dimensions/entities/measures 必须为列表。",
                meta={"file": semantic_manifest_file, "model": model_name},
            )
            continue

        foreign_declared_keys: set[str] = set()
        for ent in entities:
            if not isinstance(ent, dict):
                continue
            if str(ent.get("type") or "").strip().lower() != "foreign":
                continue
            join_field = _join_field(ent)
            if join_field:
                foreign_declared_keys.add(join_field)
            for key in _match_keys(ent):
                foreign_declared_keys.add(key)

        join_like_fields: set[str] = set()
        for dim in dimensions:
            if not isinstance(dim, dict):
                continue
            raw_name = dim.get("name")
            if isinstance(raw_name, str) and raw_name.strip() and plain_identifier_re.fullmatch(raw_name.strip()):
                join_like_fields.add(raw_name.strip())
            raw_expr = dim.get("expr")
            if isinstance(raw_expr, str) and raw_expr.strip() and plain_identifier_re.fullmatch(raw_expr.strip()):
                join_like_fields.add(raw_expr.strip())

        for field_name in sorted(join_like_fields):
            lowered = field_name.lower()
            if not (lowered.endswith("_key") or lowered.endswith("_id")):
                continue
            candidates = [name for name in primary_by_key.get(field_name, []) if name != model_name]
            uniq = sorted(set(candidates))
            if len(uniq) != 1:
                continue
            if field_name in foreign_declared_keys:
                continue
            _add_error(
                errors,
                code="E_MISSING_FOREIGN_ENTITY",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}].entities",
                message="检测到疑似外键字段可唯一匹配到某维表主键，但当前模型未声明 foreign entity，可能导致外键标记与模型关联关系缺失。",
                original=field_name,
                hint=(
                    "请在该语义模型的 entities 中补充 type=foreign 的实体（推荐使用 expr 指向该字段），"
                    "或在 Supersonic 中手工配置 ModelRela。"
                ),
                meta={
                    "file": semantic_manifest_file,
                    "model": model_name,
                    "field": field_name,
                    "expected_primary_model": uniq[0],
                },
            )

        dimension_raw_names: set[str] = set()
        for dim in dimensions:
            if not isinstance(dim, dict):
                continue
            dim_name = dim.get("name")
            if isinstance(dim_name, str) and dim_name.strip():
                dimension_raw_names.add(dim_name.strip())

        entity_names: set[str] = set()
        for ent in entities:
            if not isinstance(ent, dict):
                continue
            raw_field = ent.get("expr") or ent.get("name") or ""
            if isinstance(raw_field, str) and raw_field.strip():
                entity_names.add(raw_field.strip())

        for conflict_name in sorted(dimension_raw_names & entity_names):
            _add_error(
                errors,
                code="E_IDENTIFIER_DIMENSION_CONFLICT",
                object_type="semantic_model",
                path=f"semantic_models[{model_idx}]",
                message="检测到 entity 与 dimension 同名字段，将导致 identifier 被跳过，可能导致信息丢失。",
                original=conflict_name,
                hint="请修改 entity.expr/name 或对应 dimension.name，避免同名。",
                meta={"file": semantic_manifest_file, "model": model_name},
            )

        dim_biz_to_names: dict[str, list[str]] = {}
        dim_sanitized_names: dict[str, list[str]] = {}
        for dim_idx, dim in enumerate(dimensions):
            if not isinstance(dim, dict):
                continue
            raw_name = dim.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                _add_error(
                    errors,
                    code="E_INVALID_STRUCTURE",
                    object_type="dimension",
                    path=f"semantic_models[{model_idx}].dimensions[{dim_idx}].name",
                    message="dimension.name 必须为非空字符串。",
                    meta={"file": semantic_manifest_file, "model": model_name},
                )
                continue
            raw_name = raw_name.strip()
            dim_biz = dimension_biz_name(model_name, raw_name)
            dim_biz_to_names.setdefault(dim_biz, []).append(raw_name)

            display = _pick_display_text(dim, raw_name)
            sanitized = sanitize_supersonic_name(display, raw_name)
            dim_sanitized_names.setdefault(sanitized, []).append(raw_name)
            if sanitized != display:
                _add_error(
                    errors,
                    code="E_NAME_CLEANING",
                    object_type="dimension",
                    path=f"semantic_models[{model_idx}].dimensions[{dim_idx}]",
                    message="维度显示名包含 Supersonic 禁止字符或会被清洗，可能导致信息丢失。",
                    original=display,
                    normalized=sanitized,
                    hint="请移除中英文括号等不被支持的字符，并避免依赖空白差异。",
                    meta={
                        "file": semantic_manifest_file,
                        "model": model_name,
                        "dimension": raw_name,
                        **_describe_name_cleaning(display, sanitized),
                    },
                )

        for dim_biz, names in dim_biz_to_names.items():
            uniq = sorted(set(names))
            if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_BIZNAME_COLLISION",
                    object_type="dimension",
                    path=f"semantic_models[{model_idx}].dimensions",
                    message="维度 bizName 归一化后发生重名，可能导致信息丢失或覆盖。",
                    original="、".join(uniq),
                    normalized=dim_biz,
                    hint="请调整维度 name，使其在同一模型下归一化后保持唯一。",
                    meta={"file": semantic_manifest_file, "model": model_name, "collisions": uniq},
                )

        for sanitized, names in dim_sanitized_names.items():
            uniq = sorted(set(names))
            if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_NAME_DUPLICATE",
                    object_type="dimension",
                    path=f"semantic_models[{model_idx}].dimensions",
                    message="维度显示名在清洗后发生重名，可能导致信息丢失。",
                    original="、".join(uniq),
                    normalized=sanitized,
                    hint="请调整维度 display_name/label/name 以保持唯一。",
                    meta={"file": semantic_manifest_file, "model": model_name, "collisions": uniq},
                )

        measure_name_to_count: dict[str, int] = {}
        measure_sanitized_names: dict[str, list[str]] = {}
        for meas_idx, meas in enumerate(measures):
            if not isinstance(meas, dict):
                continue
            raw_name = meas.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                _add_error(
                    errors,
                    code="E_INVALID_STRUCTURE",
                    object_type="measure",
                    path=f"semantic_models[{model_idx}].measures[{meas_idx}].name",
                    message="measure.name 必须为非空字符串。",
                    meta={"file": semantic_manifest_file, "model": model_name},
                )
                continue
            raw_name = raw_name.strip()
            measure_name_to_count[raw_name] = measure_name_to_count.get(raw_name, 0) + 1

            display = _pick_display_text(meas, raw_name)
            sanitized = sanitize_supersonic_name(display, raw_name)
            measure_sanitized_names.setdefault(sanitized, []).append(raw_name)
            if sanitized != display:
                _add_error(
                    errors,
                    code="E_NAME_CLEANING",
                    object_type="measure",
                    path=f"semantic_models[{model_idx}].measures[{meas_idx}]",
                    message="度量显示名包含 Supersonic 禁止字符或会被清洗，可能导致信息丢失。",
                    original=display,
                    normalized=sanitized,
                    hint="请移除中英文括号等不被支持的字符，并避免依赖空白差异。",
                    meta={
                        "file": semantic_manifest_file,
                        "model": model_name,
                        "measure": raw_name,
                        **_describe_name_cleaning(display, sanitized),
                    },
                )

        for raw_name, count in measure_name_to_count.items():
            if count > 1:
                _add_error(
                    errors,
                    code="E_BIZNAME_COLLISION",
                    object_type="measure",
                    path=f"semantic_models[{model_idx}].measures",
                    message="检测到度量 name 重名，可能导致覆盖或导入不全。",
                    original=raw_name,
                    hint="请确保同一语义模型内 measures.name 唯一。",
                    meta={"file": semantic_manifest_file, "model": model_name, "count": count},
                )

        for sanitized, names in measure_sanitized_names.items():
            uniq = sorted(set(names))
            if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_NAME_DUPLICATE",
                    object_type="measure",
                    path=f"semantic_models[{model_idx}].measures",
                    message="度量显示名在清洗后发生重名，可能导致信息丢失。",
                    original="、".join(uniq),
                    normalized=sanitized,
                    hint="请调整 measures.display_name/label/name 以保持唯一。",
                    meta={"file": semantic_manifest_file, "model": model_name, "collisions": uniq},
                )

    for metric_idx, metric in enumerate(project.metrics):
        if not isinstance(metric, dict):
            _add_error(
                errors,
                code="E_INVALID_STRUCTURE",
                object_type="metric",
                path=f"metrics[{metric_idx}]",
                message="metric 必须为对象。",
                meta={"file": semantic_manifest_file},
            )
            continue
        raw_name = metric.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            _add_error(
                errors,
                code="E_INVALID_STRUCTURE",
                object_type="metric",
                path=f"metrics[{metric_idx}].name",
                message="metric.name 必须为非空字符串。",
                meta={"file": semantic_manifest_file},
            )
            continue
        raw_name = raw_name.strip()
        metric_biz = biz_name(raw_name)
        metric_biz_to_names.setdefault(metric_biz, []).append(raw_name)

        display = _pick_display_text(metric, raw_name)
        sanitized = sanitize_supersonic_name(display, raw_name)
        metric_sanitized_names.setdefault(sanitized, []).append(raw_name)
        if sanitized != display:
            _add_error(
                errors,
                code="E_NAME_CLEANING",
                object_type="metric",
                path=f"metrics[{metric_idx}]",
                message="指标显示名包含 Supersonic 禁止字符或会被清洗，可能导致信息丢失。",
                original=display,
                normalized=sanitized,
                hint="请移除中英文括号等不被支持的字符，并避免依赖空白差异。",
                meta={
                    "file": semantic_manifest_file,
                    "metric": raw_name,
                    **_describe_name_cleaning(display, sanitized),
                },
            )

    for metric_biz, names in metric_biz_to_names.items():
        uniq = sorted(set(names))
        if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_BIZNAME_COLLISION",
                    object_type="metric",
                    path="metrics",
                    message="指标 bizName 归一化后发生重名，可能导致覆盖或导入不全。",
                    original="、".join(uniq),
                    normalized=metric_biz,
                    hint="请调整指标 name，使其归一化后保持唯一。",
                    meta={"file": semantic_manifest_file, "collisions": uniq},
                )

    for model_biz, names in model_biz_to_names.items():
        uniq = sorted(set(names))
        if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_BIZNAME_COLLISION",
                    object_type="semantic_model",
                    path="semantic_models",
                    message="语义模型 bizName 归一化后发生重名，可能导致覆盖或导入不全。",
                    original="、".join(uniq),
                    normalized=model_biz,
                    hint="请调整语义模型 name，使其归一化后保持唯一。",
                    meta={"file": semantic_manifest_file, "collisions": uniq},
                )

    for sanitized, names in model_sanitized_names.items():
        uniq = sorted(set(names))
        if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_NAME_DUPLICATE",
                    object_type="semantic_model",
                    path="semantic_models",
                    message="语义模型显示名在清洗后发生重名，可能导致信息丢失。",
                    original="、".join(uniq),
                    normalized=sanitized,
                    hint="请调整语义模型 display_name/label/name 以保持唯一。",
                    meta={"file": semantic_manifest_file, "collisions": uniq},
                )

    for sanitized, names in metric_sanitized_names.items():
        uniq = sorted(set(names))
        if len(uniq) > 1:
                _add_error(
                    errors,
                    code="E_NAME_DUPLICATE",
                    object_type="metric",
                    path="metrics",
                    message="指标显示名在清洗后发生重名，可能导致信息丢失。",
                    original="、".join(uniq),
                    normalized=sanitized,
                    hint="请调整指标 display_name/label/name 以保持唯一。",
                    meta={"file": semantic_manifest_file, "collisions": uniq},
                )

    # Supersonic Database 的字段长度限制（常见为 varchar(255)），在落盘前预先阻断。
    # 该校验不访问 Supersonic，仅根据 profiles.yml 生成的 database payload 静态判定。
    if isinstance(project.profiles, dict) and project.profiles:
        try:
            profile_name = None
            if isinstance(project.dbt_project, dict):
                candidate = project.dbt_project.get("profile")
                if isinstance(candidate, str) and candidate.strip():
                    profile_name = candidate.strip()
            db_req = map_profile_to_database(
                project.profiles,
                profile_name=profile_name,
                project_name=project.name,
            )

            max_len = 255
            field_lengths: dict[str, int] = {}
            for key, value in db_req.items():
                if key == "password":
                    continue
                if isinstance(value, str):
                    field_lengths[key] = len(value)

            violations: list[str] = []
            for key in ("name", "description", "type", "url", "host", "port", "database", "schema", "username"):
                value = db_req.get(key)
                if isinstance(value, str) and len(value) > max_len:
                    violations.append(f"{key}={len(value)}")

            raw_password_len = 0
            encrypted_password_len = 0
            raw_password = db_req.get("password")
            if isinstance(raw_password, str) and raw_password:
                raw_password_len = len(raw_password)
                # 仅用于长度估算（AES/PKCS7/Base64 后长度与 key 无关）。
                encrypted_password_len = len(encrypt_database_password(raw_password, hex_key=None))

            config_fields = {
                k: v
                for k, v in db_req.items()
                if k not in ("id", "name", "description", "type", "databaseType")
                and v not in ("", None)
            }
            if "password" in config_fields and raw_password_len:
                # 避免泄露，仅保留长度占位符。
                config_fields["password"] = "x" * encrypted_password_len
            config_json = json.dumps(config_fields, ensure_ascii=False, separators=(",", ":"))
            config_len = len(config_json)
            if config_len > max_len:
                violations.append(f"config_json={config_len}")

            if violations:
                _add_error(
                    errors,
                    code="E_SUPERSONIC_DATABASE_LIMIT",
                    object_type="database",
                    path="profiles.outputs.<target>",
                    message="Supersonic 数据库配置字段过长，可能触发 value too long for type character varying(255)。",
                    original=",".join(violations),
                    hint="请缩短 profiles.yml 中 outputs.<target>.label/description/URL 等字段，或减少连接参数长度后重试。",
                    meta={
                        "file": "profiles.yml",
                        "profile": profile_name or "",
                        "max_len": max_len,
                        "field_lengths": field_lengths,
                        "raw_password_len": raw_password_len,
                        "encrypted_password_len": encrypted_password_len,
                        "config_json_len": config_len,
                    },
                )
        except Exception as exc:
            _add_error(
                errors,
                code="E_PROFILE_INVALID",
                object_type="database",
                path="profiles",
                message="无法从 profiles.yml 推导 Supersonic 数据库连接配置。",
                original=f"{type(exc).__name__}: {exc}",
                hint="请确认 dbt_project.yml 的 profile 字段与 profiles.yml 结构是否匹配。",
                meta={"file": "profiles.yml"},
            )

    # 最后做一次“能否确定指标所属语义模型”的静态判定，避免落盘过程中才失败。
    try:
        graph = build_project_graph(project)
        _resolve_metric_model_map(project, graph, snapshot=None)
    except Exception as exc:
        _add_error(
            errors,
            code="E_METRIC_MODEL_UNRESOLVED",
            object_type="metric",
            path="metrics",
            message="无法静态确定指标所属语义模型，导入可能不全或导入阶段失败。",
            original=str(exc),
            hint="请为指标补充可解析的依赖关系，或在 metric_aggregation_params.semantic_model 中显式声明所属模型。",
            meta={"file": semantic_manifest_file},
        )

    # 预先推断 ModelRela，若 foreign entity 无法唯一匹配 primary entity，则导入后 JOIN 关系将缺失。
    try:
        graph = build_project_graph(project)
        rela_issues: list[dict[str, Any]] = []
        _infer_model_relas_from_metricflow(graph, issues=rela_issues)
        model_meta: dict[str, dict[str, Any]] = {}
        for m in graph.models:
            model_meta[biz_name(m.name)] = {
                "name": m.name,
                "model_ref": m.model_ref,
                "source_path": m.source_path,
            }
        for issue in rela_issues:
            reason = str(issue.get("reason") or "")
            if reason not in {"missing_join_field", "no_primary_match", "ambiguous_primary_match"}:
                continue
            from_biz = str(issue.get("fromModelBizName") or "")
            meta_extra = model_meta.get(from_biz, {})
            _add_error(
                errors,
                code="E_MODEL_RELA_UNRESOLVED",
                object_type="model_rela",
                path="semantic_models[].entities",
                message="无法从 foreign entity 推断唯一的模型关联关系（ModelRela），将导致 JOIN 关系缺失。",
                original=str(issue.get("leftField") or "") or None,
                hint=(
                    "请确保被引用维表的 entities 中存在唯一可匹配的 primary entity，且其 expr/name 与该 foreign entity 的 expr/name 对齐。"
                    "若存在多个候选导致歧义，请调整命名或显式配置 Supersonic ModelRela。"
                ),
                meta={
                    "file": semantic_manifest_file,
                    "from_model_biz": from_biz,
                    **meta_extra,
                    "reason": reason,
                    "issue": issue,
                },
            )
    except Exception as exc:
        _add_error(
            errors,
            code="E_MODEL_RELA_VALIDATION_FAILED",
            object_type="model_rela",
            path="semantic_models",
            message="模型关联关系预校验执行失败（内部错误）。",
            original=f"{type(exc).__name__}: {exc}",
            hint="请将该错误反馈给维护者以修复预校验逻辑。",
            meta={"file": semantic_manifest_file},
        )

    return errors


def format_validation_tool_error(errors: list[dict[str, Any]]) -> str:
    """将预校验错误格式化为 ToolError 文本（包含结构化 JSON 供调用方解析）。"""
    if not errors:
        return ""
    lines: list[str] = []
    lines.append(f"导入前校验失败：检测到 {len(errors)} 个可能导致信息丢失/导入不全的问题。")

    for err in errors[:20]:
        code = err.get("code") or "E_UNKNOWN"
        object_type = err.get("object_type") or ""
        path = err.get("path") or ""
        msg = err.get("message") or ""
        meta = err.get("meta") if isinstance(err.get("meta"), dict) else {}
        file = meta.get("file") if isinstance(meta, dict) else None
        file_text = f" file={file}" if isinstance(file, str) and file else ""
        object_text = f"{object_type} " if object_type else ""
        lines.append(f"- [{code}]{file_text} {object_text}{path}: {msg}")
        original = err.get("original")
        normalized = err.get("normalized")
        if isinstance(original, str):
            lines.append(f"  - original: {original}")
        if isinstance(normalized, str):
            lines.append(f"  - normalized: {normalized}")
        illegal_chars = meta.get("illegal_chars") if isinstance(meta, dict) else None
        if isinstance(illegal_chars, list) and illegal_chars:
            preview = " ".join(str(ch) for ch in illegal_chars[:10])
            lines.append(f"  - illegal_chars: {preview}")
        hint = err.get("hint")
        if isinstance(hint, str) and hint:
            lines.append(f"  - hint: {hint}")
    if len(errors) > 20:
        lines.append(f"... 其余 {len(errors) - 20} 条已省略")
    payload = {"status": "error", "errors": errors}
    lines.append(f"MF2S2_VALIDATION_ERRORS={json.dumps(payload, ensure_ascii=False)}")
    return "\n".join(lines)


_DATASET_BIZNAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DATASET_DESCRIPTION_MIN_LENGTH = 50
_DATASET_DESCRIPTION_CORE_MODELS_RE = re.compile(r"核心语义模型\s*[:：]\s*\S+")
_DATASET_DESCRIPTION_KEY_METRICS_RE = re.compile(r"关键指标\s*[:：]\s*\S+")


def validate_dataset_naming_for_import(
    dataset_plan: list[dict[str, Any]],
    *,
    dataset_naming: Any,
) -> list[dict[str, Any]]:
    """校验 MCP 调用方提供的数据集命名是否完整且可用于 Supersonic/SQL。

    Args:
        dataset_plan: build_dataset_plan() 的输出（每项包含 root_model_biz_name/model_biz_names）。
        dataset_naming: MCP 调用方传入的命名列表。

    Returns:
        校验错误列表（空列表表示通过）。
    """
    errors: list[dict[str, Any]] = []

    plan_roots: list[str] = []
    for idx, item in enumerate(dataset_plan or []):
        if not isinstance(item, dict):
            continue
        root = str(item.get("root_model_biz_name") or "").strip()
        if root and root not in plan_roots:
            plan_roots.append(root)
        if not root:
            _add_error(
                errors,
                code="E_DATASET_PLAN_INVALID",
                object_type="dataset_plan",
                path=f"dataset_plan[{idx}].root_model_biz_name",
                message="dataset_plan 缺少 root_model_biz_name。",
                meta={"file": "mcp_internal"},
            )

    required_roots = set(plan_roots)
    if not required_roots:
        _add_error(
            errors,
            code="E_DATASET_PLAN_EMPTY",
            object_type="dataset_plan",
            path="dataset_plan",
            message="未计算出任何数据集分组计划（dataset_plan 为空）。",
            hint="请检查语义模型是否存在可推断的模型关系，或联系维护者排查分组逻辑。",
            meta={"file": "mcp_internal"},
        )
        return errors

    if dataset_naming is None:
        _add_error(
            errors,
            code="E_DATASET_NAMING_REQUIRED",
            object_type="dataset_naming",
            path="dataset_naming",
            message="缺少 dataset_naming，无法为数据集生成语义化命名。",
            hint="请先根据 dataset_plan 为每个 root_model_biz_name 提供 name、biz_name 与详尽的 description。",
            meta={"file": "mcp_request", "required_roots": sorted(required_roots)},
        )
        return errors

    if not isinstance(dataset_naming, list) or not dataset_naming:
        _add_error(
            errors,
            code="E_DATASET_NAMING_REQUIRED",
            object_type="dataset_naming",
            path="dataset_naming",
            message="dataset_naming 必须为非空列表。",
            hint="请为每个 root_model_biz_name 提供一条命名配置。",
            meta={"file": "mcp_request", "required_roots": sorted(required_roots)},
        )
        return errors

    by_root: dict[str, dict[str, Any]] = {}
    biz_names: dict[str, list[int]] = {}
    provided_roots: list[str] = []

    for idx, item in enumerate(dataset_naming):
        if not isinstance(item, dict):
            _add_error(
                errors,
                code="E_DATASET_NAMING_INVALID",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}]",
                message="dataset_naming 列表项必须为对象。",
                meta={"file": "mcp_request"},
            )
            continue

        root = str(item.get("root_model_biz_name") or item.get("rootModelBizName") or "").strip()
        name = str(item.get("name") or "").strip()
        biz = str(item.get("biz_name") or item.get("bizName") or "").strip()
        description_raw = str(item.get("description") or "").strip()
        description = _VALIDATION_WHITESPACE_RE.sub(" ", description_raw).strip()

        if not root:
            _add_error(
                errors,
                code="E_DATASET_NAMING_INVALID",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}].root_model_biz_name",
                message="缺少 root_model_biz_name。",
                meta={"file": "mcp_request"},
            )
        else:
            provided_roots.append(root)
            if root in by_root:
                _add_error(
                    errors,
                    code="E_DATASET_NAMING_DUPLICATE_ROOT",
                    object_type="dataset_naming",
                    path=f"dataset_naming[{idx}].root_model_biz_name",
                    message="root_model_biz_name 重复。",
                    original=root,
                    meta={"file": "mcp_request"},
                )
            by_root[root] = dict(item)
            if root not in required_roots:
                _add_error(
                    errors,
                    code="E_DATASET_NAMING_UNKNOWN_ROOT",
                    object_type="dataset_naming",
                    path=f"dataset_naming[{idx}].root_model_biz_name",
                    message="root_model_biz_name 不在本次 dataset_plan 中。",
                    original=root,
                    hint="请使用 dataset_plan 返回的 root_model_biz_name 作为键。",
                    meta={"file": "mcp_request", "required_roots": sorted(required_roots)},
                )

        if not name:
            _add_error(
                errors,
                code="E_DATASET_NAMING_INVALID",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}].name",
                message="缺少数据集展示名称 name。",
                meta={"file": "mcp_request"},
            )

        if not biz:
            _add_error(
                errors,
                code="E_DATASET_NAMING_INVALID",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}].biz_name",
                message="缺少数据集 biz_name（用于 SQL/标识符）。",
                meta={"file": "mcp_request"},
            )
        else:
            biz_names.setdefault(biz, []).append(idx)
            normalized = biz_name(biz)
            if not _DATASET_BIZNAME_RE.fullmatch(biz):
                _add_error(
                    errors,
                    code="E_DATASET_BIZNAME_INVALID",
                    object_type="dataset_naming",
                    path=f"dataset_naming[{idx}].biz_name",
                    message="数据集 biz_name 必须为合法 SQL 标识符（仅允许字母/数字/下划线，且不能以数字开头）。",
                    original=biz,
                    normalized=normalized if normalized and normalized != biz else None,
                    hint="建议使用英文小写与下划线，例如 adventureworks_internet_sales。",
                    meta={"file": "mcp_request"},
                )

        if not description:
            _add_error(
                errors,
                code="E_DATASET_DESCRIPTION_REQUIRED",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}].description",
                message="缺少数据集描述 description（用于匹配/选取与大模型理解）。",
                hint=(
                    "请补充该数据集的业务含义、粒度、时间范围、核心语义模型与关键指标等信息。"
                    "建议格式：核心语义模型：...；关键指标：...；补充说明：..."
                ),
                meta={"file": "mcp_request", "min_length": _DATASET_DESCRIPTION_MIN_LENGTH},
            )
        else:
            has_core_models = _DATASET_DESCRIPTION_CORE_MODELS_RE.search(description) is not None
            has_key_metrics = _DATASET_DESCRIPTION_KEY_METRICS_RE.search(description) is not None

        if description and len(description) < _DATASET_DESCRIPTION_MIN_LENGTH and not (has_core_models and has_key_metrics):
            _add_error(
                errors,
                code="E_DATASET_DESCRIPTION_TOO_SHORT",
                object_type="dataset_naming",
                path=f"dataset_naming[{idx}].description",
                message=(
                    "数据集描述不够详尽："
                    f"需至少 {_DATASET_DESCRIPTION_MIN_LENGTH} 字符，"
                    "或同时包含“核心语义模型：...”与“关键指标：...”两项。"
                ),
                original=description_raw,
                hint=(
                    "请补充该数据集的业务含义、粒度、时间范围、核心语义模型与关键指标等信息。"
                    "建议格式：核心语义模型：...；关键指标：...；补充说明：..."
                ),
                meta={
                    "file": "mcp_request",
                    "min_length": _DATASET_DESCRIPTION_MIN_LENGTH,
                    "length": len(description),
                    "has_core_models": has_core_models,
                    "has_key_metrics": has_key_metrics,
                },
            )

    missing_roots = sorted(required_roots - set(provided_roots))
    if missing_roots:
        _add_error(
            errors,
            code="E_DATASET_NAMING_INCOMPLETE",
            object_type="dataset_naming",
            path="dataset_naming",
            message="dataset_naming 未覆盖本次 dataset_plan 的全部 root_model_biz_name。",
            hint="请为每个 root_model_biz_name 提供一条命名配置。",
            meta={"file": "mcp_request", "missing_roots": missing_roots, "required_roots": sorted(required_roots)},
        )

    for biz, idxs in biz_names.items():
        if len(idxs) > 1:
            _add_error(
                errors,
                code="E_DATASET_BIZNAME_DUPLICATE",
                object_type="dataset_naming",
                path="dataset_naming[].biz_name",
                message="多个数据集使用了相同的 biz_name，可能导致 SQL/引用冲突。",
                original=biz,
                meta={"file": "mcp_request", "indices": idxs},
            )

    return errors
