from __future__ import annotations

from dataclasses import dataclass
import json
import re
import time
from typing import Any

import httpx

from ..mapping import (
    ProjectGraph,
    biz_name,
    build_project_graph,
    dimension_biz_name,
    dimension_biz_name,
    map_domain_req,
    map_metric_req,
    map_model_req,
    map_profile_to_dataset_meta,
    map_profile_to_database,
    normalize_db_type,
    sanitize_supersonic_name,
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


_SIMPLE_FIELD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _maybe_field_name(expr: str) -> str | None:
    value = str(expr or "").strip()
    if not value:
        return None
    if _SIMPLE_FIELD_RE.fullmatch(value):
        return value
    return None


def _dedupe_dimensions_by_biz_name(
    client: SupersonicClient,
    model_id: int,
    dim_list: list[dict[str, Any]],
    *,
    expected_expr_by_biz: dict[str, str],
) -> list[dict[str, Any]]:
    """删除同一模型下 bizName 重复的维度（Supersonic 会因域内唯一性报 500）。

    仅删除带有 ext.metricflow 的维度，避免误删人工维护维度。
    """

    by_biz: dict[str, list[dict[str, Any]]] = {}
    for dim in dim_list:
        if not isinstance(dim, dict):
            continue
        biz = dim.get("bizName") or dim.get("name")
        if isinstance(biz, str) and biz.strip():
            by_biz.setdefault(biz.strip(), []).append(dim)

    deleted_any = False
    for biz, items in by_biz.items():
        if len(items) <= 1:
            continue

        expected_expr = expected_expr_by_biz.get(biz)
        keep: dict[str, Any] | None = None
        if isinstance(expected_expr, str) and expected_expr.strip():
            for item in items:
                if str(item.get("expr") or "").strip() == expected_expr.strip():
                    keep = item
                    break

        if keep is None:
            # 当存在明确期望 expr 但未命中时，不做自动删除，避免误删。
            if isinstance(expected_expr, str) and expected_expr.strip():
                preview = [
                    {
                        "id": _extract_id(it),
                        "name": it.get("name"),
                        "bizName": it.get("bizName"),
                        "expr": it.get("expr"),
                        "type": it.get("type"),
                    }
                    for it in items
                    if isinstance(it, dict)
                ]
                raise RuntimeError(
                    "Supersonic 中发现同一模型下维度 bizName 重复，但未找到 expr 匹配期望值的维度，"
                    "无法自动决策保留项。请手工清理后重试。\n"
                    f"modelId={model_id}, bizName={biz}, expectedExpr={expected_expr!r}, items={preview}"
                )
            non_biz_expr = [item for item in items if str(item.get("expr") or "").strip() != biz]
            keep = non_biz_expr[0] if non_biz_expr else items[0]

        keep_id = _extract_id(keep) if keep else None
        keep_expr = str(keep.get("expr") or "") if keep else ""

        for item in items:
            item_id = _extract_id(item)
            if keep_id and item_id and int(item_id) == int(keep_id):
                continue
            if keep is item:
                continue

            # 若已知期望 expr（来自 manifest/semantic_manifest），说明这些维度属于本次导入的管理范围。
            # 在 bizName 已经重复（Supersonic 会直接报 500）时，优先按 expectedExpr 保留，删除其它项以恢复可导入状态。
            #
            # 若没有 expectedExpr，则仅在带 ext.metricflow 时自动删除，避免误删人工维护维度。
            if not (isinstance(expected_expr, str) and expected_expr.strip()):
                ext = item.get("ext") if isinstance(item, dict) else None
                has_metricflow = isinstance(ext, dict) and isinstance(ext.get("metricflow"), dict)
                if not has_metricflow:
                    preview = [
                        {
                            "id": _extract_id(it),
                            "name": it.get("name"),
                            "bizName": it.get("bizName"),
                            "expr": it.get("expr"),
                            "type": it.get("type"),
                        }
                        for it in items
                        if isinstance(it, dict)
                    ]
                    raise RuntimeError(
                        "Supersonic 中发现同一模型下维度 bizName 重复，但缺少 expectedExpr 且包含无法判定归属的维度，"
                        "无法自动删除。请手工清理后重试。\n"
                        f"modelId={model_id}, bizName={biz}, keepId={keep_id}, keepExpr={keep_expr!r}, items={preview}"
                    )

            if item_id:
                client.delete_dimension(int(item_id))
                deleted_any = True

    if deleted_any:
        return client.list_dimensions(model_id)
    return dim_list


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


def _collect_ref_names(value: Any) -> list[str]:
    names: list[str] = []
    if isinstance(value, str) and value.strip():
        names.append(value.strip())
    elif isinstance(value, dict):
        for key in ("name", "bizName", "alias"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                names.append(candidate.strip())
    # 去重但保持顺序
    out: list[str] = []
    seen: set[str] = set()
    for item in names:
        if item not in seen:
            out.append(item)
            seen.add(item)
    return out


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


def _build_dataset_model_configs_by_model(
    client: SupersonicClient,
    model_ids: list[int],
) -> list[dict[str, Any]]:
    """按模型构建 dataSetModelConfigs（每个模型只包含自身的 metric/dimension id）。"""

    out: list[dict[str, Any]] = []
    for model_id in sorted({mid for mid in model_ids if isinstance(mid, int)}):
        metric_ids = sorted(
            {
                _extract_id(item)
                for item in client.list_metrics(model_id)
                if isinstance(item, dict) and _extract_id(item) is not None
            }
        )
        dim_ids = sorted(
            {
                _extract_id(item)
                for item in client.list_dimensions(model_id)
                if isinstance(item, dict) and _extract_id(item) is not None
            }
        )
        out.append(
            {
                "id": model_id,
                "includesAll": True,
                "metrics": [mid for mid in metric_ids if mid is not None],
                "dimensions": [did for did in dim_ids if did is not None],
            }
        )
    return out


def _split_models_by_connected_components(
    model_ids: list[int],
    model_relas: list[dict[str, Any]],
) -> list[list[int]]:
    """按 ModelRela 连通分量拆分模型列表（无向连通）。"""

    allowed = {mid for mid in model_ids if isinstance(mid, int)}
    if not allowed:
        return []

    adj: dict[int, set[int]] = {mid: set() for mid in allowed}
    for rela in model_relas:
        if not isinstance(rela, dict):
            continue
        a = _to_int(rela.get("fromModelId"))
        b = _to_int(rela.get("toModelId"))
        if a is None or b is None:
            continue
        if a not in allowed or b not in allowed:
            continue
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)

    components: list[list[int]] = []
    visited: set[int] = set()
    for start in sorted(allowed):
        if start in visited:
            continue
        stack = [start]
        visited.add(start)
        comp: list[int] = []
        while stack:
            node = stack.pop()
            comp.append(node)
            for nxt in sorted(adj.get(node, set())):
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        components.append(sorted(comp))

    # 稳定排序：先按大小降序，再按成员升序
    components.sort(key=lambda items: (-len(items), items))
    return components


def _split_models_by_directional_groups(
    model_ids: list[int],
    model_relas: list[dict[str, Any]],
    *,
    root_model_ids: list[int] | None = None,
) -> list[tuple[int, list[int]]]:
    """按 ModelRela 的方向性拆分模型群落（允许共享维表，避免多事实表被合并到一个宽表 dataset）。

    规则直觉：a -> b <- c 不能视为一个可对齐宽表，应拆成 [a,b] 和 [c,b] 两个 dataset。
    """

    allowed = [mid for mid in model_ids if isinstance(mid, int)]
    allowed_set = set(allowed)
    if not allowed_set:
        return []

    outgoing: dict[int, set[int]] = {mid: set() for mid in allowed_set}
    sources: set[int] = set()
    for rela in model_relas:
        if not isinstance(rela, dict):
            continue
        a = _to_int(rela.get("fromModelId"))
        b = _to_int(rela.get("toModelId"))
        if a is None or b is None:
            continue
        if a not in allowed_set or b not in allowed_set:
            continue
        outgoing.setdefault(a, set()).add(b)
        sources.add(a)

    # roots 优先使用调用方传入（保持顺序），否则使用“有出边”的模型；再否则退化为每个模型一个 dataset。
    if root_model_ids:
        roots = [mid for mid in root_model_ids if mid in allowed_set]
    elif sources:
        roots = [mid for mid in allowed if mid in sources]
    else:
        roots = list(allowed)

    # root 去重（保持顺序）
    seen_root: set[int] = set()
    ordered_roots: list[int] = []
    for mid in roots:
        if mid not in seen_root:
            seen_root.add(mid)
            ordered_roots.append(mid)

    root_set = set(ordered_roots)
    groups: list[tuple[int, list[int]]] = []
    for root in ordered_roots:
        visited: set[int] = {root}
        stack = [root]
        while stack:
            node = stack.pop()
            for nxt in sorted(outgoing.get(node, set())):
                # 不跨入其它 root（典型是事实表之间通过维表间接相连），避免宽表把多个事实表合并。
                if nxt in root_set and nxt != root:
                    continue
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        groups.append((root, sorted(visited)))

    return groups


def _upsert_datasets_by_model_components(
    client: SupersonicClient,
    project: MetricFlowProject,
    domain_id: int,
    *,
    profile_name: str | None,
    model_ids: list[int],
    model_relas: list[dict[str, Any]],
    root_model_ids: list[int] | None = None,
    dataset_naming: list[dict[str, Any]] | None = None,
    overwrite: bool = False,
) -> list[int]:
    """按“可连通模型群落”创建/更新数据集（dataset）。"""

    existing_models = client.list_models(domain_id)
    biz_by_id: dict[int, str] = {}
    excluded_ids: set[int] = set()
    for model in existing_models:
        if not isinstance(model, dict):
            continue
        mid = _extract_id(model)
        if mid is None:
            continue
        biz = str(model.get("bizName") or "")
        if biz:
            biz_by_id[mid] = biz
        # dbt/MetricFlow 的 time_spine 语义模型是特殊对象：不参与业务 join 群落，且应避免进入宽表数据集。
        if biz == "time_spine":
            excluded_ids.add(mid)

    filtered_model_ids = [mid for mid in model_ids if mid not in excluded_ids]
    filtered_root_ids = (
        [mid for mid in root_model_ids if mid not in excluded_ids] if root_model_ids else None
    )
    groups = _split_models_by_directional_groups(
        filtered_model_ids,
        model_relas,
        root_model_ids=filtered_root_ids,
    )
    if not groups:
        return []

    naming_by_root_biz: dict[str, dict[str, Any]] = {}
    if isinstance(dataset_naming, list):
        for item in dataset_naming:
            if not isinstance(item, dict):
                continue
            root_key = str(item.get("root_model_biz_name") or item.get("rootModelBizName") or "").strip()
            if root_key:
                naming_by_root_biz[root_key] = dict(item)

    base_dataset_name = f"{project.name}_dataset"
    base_display_name, base_description = map_profile_to_dataset_meta(
        project.profiles,
        profile_name=profile_name,
        fallback_name=base_dataset_name,
        fallback_description=f"MetricFlow dataset for {project.name}",
    )

    # 先确定本次要维护的数据集列表，便于 overwrite 模式下清理旧数据集。
    dataset_specs: list[dict[str, Any]] = []
    used_biz: set[str] = set()
    for idx, (root_id, comp) in enumerate(groups):
        root_biz = biz_by_id.get(root_id) or f"component_{idx+1}"
        override = naming_by_root_biz.get(root_biz)
        if override:
            display_name = str(override.get("name") or "").strip()
            biz = str(override.get("biz_name") or override.get("bizName") or "").strip()
            description = str(override.get("description") or base_description or "").strip()
            if not display_name or not biz:
                raise RuntimeError(
                    "dataset_naming 缺少 name/biz_name，无法创建数据集: "
                    f"root_model_biz_name={root_biz!r}"
                )
            if biz in used_biz:
                raise RuntimeError(f"dataset_naming 存在重复 biz_name: {biz!r}")
            used_biz.add(biz)
            dataset_specs.append(
                {"biz": biz, "name": display_name, "description": description, "models": comp}
            )
            continue

        # 兼容旧行为：未提供 dataset_naming 时回退规则命名（仅用于历史兼容/单测）。
        if len(groups) == 1:
            data_set_name = base_dataset_name
            display_name = base_display_name
        elif idx == 0:
            data_set_name = base_dataset_name
            display_name = sanitize_supersonic_name(
                f"{base_display_name}_{root_biz}",
                base_display_name,
            )
        else:
            data_set_name = f"{project.name}_{root_biz}_dataset"
            display_name = sanitize_supersonic_name(
                f"{base_display_name}_{root_biz}",
                base_display_name,
            )

        biz = biz_name(data_set_name)
        # 极端情况下（anchor 重复/空），确保 bizName 唯一
        if biz in used_biz:
            biz = f"{biz}_{idx+1}"
        used_biz.add(biz)
        dataset_specs.append(
            {"biz": biz, "name": display_name, "description": base_description, "models": comp}
        )

    existing_datasets = client.list_datasets(domain_id)
    if overwrite:
        desired_biz = {spec["biz"] for spec in dataset_specs}
        for existing in existing_datasets:
            if not isinstance(existing, dict):
                continue
            existing_id = _extract_id(existing)
            if not existing_id:
                continue
            existing_biz = str(existing.get("bizName") or "")
            if existing_biz and existing_biz in desired_biz:
                continue
            description = str(existing.get("description") or "")
            if description.startswith("MetricFlow dataset") or _has_invalid_dataset_model_configs(existing):
                client.delete_dataset(existing_id)
        existing_datasets = client.list_datasets(domain_id)

    dataset_index = _index_by(existing_datasets, ["bizName", "name"])

    restored_ids: list[int] = []
    for spec in dataset_specs:
        biz = str(spec.get("biz") or "")
        display_name = str(spec.get("name") or "")
        comp = list(spec.get("models") or [])

        model_configs = _build_dataset_model_configs_by_model(client, comp)
        if not model_configs:
            continue

        data_set_req = {
            "name": display_name,
            "bizName": biz,
            "description": str(spec.get("description") or base_description or ""),
            "domainId": domain_id,
            "dataSetDetail": {"dataSetModelConfigs": model_configs},
        }
        existing = dataset_index.get(biz) or dataset_index.get(display_name)
        if existing and _has_invalid_dataset_model_configs(existing):
            existing_id = _extract_id(existing)
            if existing_id:
                client.delete_dataset(existing_id)
            existing = None
        if existing:
            data_set_req["id"] = existing.get("id")
            resp = client.update_dataset(data_set_req)
        else:
            resp = client.create_dataset(data_set_req)
        ds_id = _extract_id(resp) or _extract_id(existing)
        if ds_id:
            restored_ids.append(ds_id)

    return restored_ids


def _build_drill_down_dimensions(
    model_name: str,
    model: Any,
    dimensions_by_name: dict[str, int],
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


def _upsert_domain_canvas_from_model_relas(
    client: SupersonicClient,
    domain_id: int,
    model_relas: list[dict[str, Any]],
) -> None:
    """将模型关联关系同步到「模型管理-画布」配置中。

    Supersonic 前端画布的连线渲染依赖 viewInfo(type=datasource) 的 config(nodes/edges)。
    若只写入 ModelRela（JOIN 规则），画布可能看不到任何边。
    """

    # 画布里的节点/边 ID 规则来自 Supersonic 前端的 SemanticNodeType.DATASOURCE + modelId
    # 实测：你当前版本的画布会将“边配置”写入 viewInfo(type=modelEdgeRelation) 的 config(JSON数组)。
    # 为兼容不同版本，我们按“已有 viewInfo 的 config 形态”选择写入策略（list 或 dict）。

    edge_by_sig: dict[tuple[str, str], dict[str, Any]] = {}
    for rela in model_relas:
        if not isinstance(rela, dict):
            continue
        from_id = _to_int(rela.get("fromModelId"))
        to_id = _to_int(rela.get("toModelId"))
        if not from_id or not to_id:
            continue
        source = f"DATASOURCE-{from_id}"
        target = f"DATASOURCE-{to_id}"
        sig = (source, target)
        if sig in edge_by_sig:
            continue
        edge_by_sig[sig] = {
            "source": source,
            "target": target,
            # 与你手工提交的边保持一致的最小字段集
            "type": "cubic-horizontal",
            "label": "模型关系编辑",
            "id": f"edge-{source}-{target}",
        }

    if not edge_by_sig:
        return

    list_canvases = getattr(client, "list_canvases", None)
    create_or_update_canvas = getattr(client, "create_or_update_canvas", None)
    if not callable(list_canvases) or not callable(create_or_update_canvas):
        return

    existing_views = list_canvases(domain_id)

    # 选中“最可能被画布读取”的那条 viewInfo：
    # - 若只有一条：直接更新它（不改 type），避免前端只读取最新一条时选错类型
    # - 若多条：优先 modelEdgeRelation（你的版本），其次 datasource（上游 master）
    target_view: dict[str, Any] | None = None
    if len(existing_views) == 1 and isinstance(existing_views[0], dict):
        target_view = existing_views[0]
    else:
        for candidate_type in ("modelEdgeRelation", "datasource"):
            for view in existing_views:
                if isinstance(view, dict) and str(view.get("type") or "").strip() == candidate_type:
                    target_view = view
                    break
            if target_view is not None:
                break

    view_id = _extract_id(target_view) if isinstance(target_view, dict) else None
    view_type = str(target_view.get("type") or "").strip() if isinstance(target_view, dict) else ""
    raw_config = target_view.get("config") if isinstance(target_view, dict) else None

    parsed: Any = None
    if isinstance(raw_config, str) and raw_config.strip():
        try:
            parsed = json.loads(raw_config)
        except Exception:
            parsed = None

    # 写入策略 A：config 为 list（你当前版本：modelEdgeRelation）
    if view_type == "modelEdgeRelation" or isinstance(parsed, list):
        existing_edges: list[dict[str, Any]] = []
        if isinstance(parsed, list):
            existing_edges = [item for item in parsed if isinstance(item, dict)]

        existing_by_sig: dict[tuple[str, str], dict[str, Any]] = {}
        for e in existing_edges:
            sig = (str(e.get("source") or ""), str(e.get("target") or ""))
            if sig[0] and sig[1] and sig not in existing_by_sig:
                existing_by_sig[sig] = e

        # 从“用户在画布上手动创建并保存”的边中提取一个模板，用于补齐 endArrow 等字段；
        # 否则导入边虽然能渲染，但会表现为“无方向/不可编辑”（缺少 style 等字段）。
        template_edge: dict[str, Any] | None = None
        for e in existing_edges:
            style = e.get("style")
            if isinstance(style, dict) and style:
                template_edge = e
                break

        def _apply_template(edge: dict[str, Any]) -> dict[str, Any]:
            out = dict(edge)
            if template_edge is None:
                # 兜底：至少补齐 endArrow，让画布展示方向性（箭头）
                out.setdefault("curvePosition", [0.5, 0.5])
                out.setdefault("minCurveOffset", [0, 0])
                out.setdefault("sourceAnchor", 2)
                out.setdefault("targetAnchor", 1)
                out.setdefault("style", {"endArrow": True, "stroke": "#296df3"})
                style = out.get("style")
                if isinstance(style, dict):
                    style.setdefault("endArrow", True)
                return out

            # 复制“画布真实写入”的关键字段（避免前端将导入边视为不完整的边配置）
            for key in ("curvePosition", "minCurveOffset", "sourceAnchor", "targetAnchor", "style"):
                if key in template_edge and key not in out:
                    out[key] = template_edge.get(key)
            style = out.get("style")
            if isinstance(style, dict):
                style.setdefault("endArrow", True)
            return out

        # 仅保留当前 ModelRela 对应的边；清理历史残留边（否则画布会出现“有线但不可编辑”的幽灵关系）。
        desired: list[dict[str, Any]] = []
        for sig, base_edge in edge_by_sig.items():
            existing = existing_by_sig.get(sig)
            if existing:
                merged_edge = dict(existing)
                merged_edge.update(
                    {
                        "source": base_edge.get("source"),
                        "target": base_edge.get("target"),
                        "type": base_edge.get("type"),
                        "label": base_edge.get("label"),
                    }
                )
            else:
                merged_edge = dict(base_edge)
            desired.append(_apply_template(merged_edge))

        # 稳定排序，减少 config 抖动
        desired.sort(key=lambda e: (str(e.get("source") or ""), str(e.get("target") or "")))

        payload: dict[str, Any] = {
            "domainId": domain_id,
            "type": view_type or "modelEdgeRelation",
            "config": json.dumps(desired, ensure_ascii=False, separators=(",", ":")),
        }
        if view_id is not None:
            payload["id"] = view_id
        create_or_update_canvas(payload)
        return

    # 写入策略 B：config 为 dict(nodes/edges)（上游 master：datasource）
    if view_type == "datasource" or isinstance(parsed, dict) or parsed is None:
        base_config: dict[str, Any] = dict(parsed) if isinstance(parsed, dict) else {}

        nodes_val = base_config.get("nodes")
        if isinstance(nodes_val, list):
            base_config["nodes"] = [item for item in nodes_val if isinstance(item, dict)]
        else:
            base_config["nodes"] = []

        # edges 只写最小字段集，让前端可 merge；不写入坐标等布局字段
        base_config["edges"] = [
            {
                "id": e.get("id"),
                "source": e.get("source"),
                "target": e.get("target"),
                "sourcePortId": f"{e.get('source')}-output-1",
                "targetPortId": f"{e.get('target')}-input-1",
                "sourceNodeData": {"id": e.get("source")},
                "targetNodeData": {"id": e.get("target")},
            }
            for e in edge_by_sig.values()
        ]

        payload = {
            "domainId": domain_id,
            "type": view_type or "datasource",
            "config": json.dumps(base_config, ensure_ascii=False, separators=(",", ":")),
        }
        if view_id is not None:
            payload["id"] = view_id
        create_or_update_canvas(payload)


def _infer_model_relas_from_metricflow(
    graph: ProjectGraph,
    *,
    issues: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    def _entity_primary_field(entity: dict[str, Any]) -> str:
        expr = entity.get("expr")
        if isinstance(expr, str) and expr.strip():
            candidate = expr.strip()
        else:
            candidate = str(entity.get("name") or "").strip()
        return _maybe_field_name(candidate) or ""

    def _entity_foreign_field(entity: dict[str, Any]) -> str:
        expr = entity.get("expr")
        candidate = expr.strip() if isinstance(expr, str) else ""
        return _maybe_field_name(candidate) or ""

    primary_by_key: dict[str, list[tuple[str, str]]] = {}
    for model in graph.models:
        model_biz = biz_name(model.name)
        for entity in model.entities:
            if not isinstance(entity, dict):
                continue
            if str(entity.get("type") or "").strip().lower() != "primary":
                continue
            join_field = _entity_primary_field(entity)
            if not join_field:
                continue
            primary_by_key.setdefault(join_field, []).append((model_biz, join_field))

    relas: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for model in graph.models:
        from_model_biz = biz_name(model.name)
        for entity in model.entities:
            if not isinstance(entity, dict):
                continue
            if str(entity.get("type") or "").strip().lower() != "foreign":
                continue
            left_field = _entity_foreign_field(entity)
            if not left_field:
                if issues is not None:
                    issues.append(
                        {
                            "reason": "missing_join_field",
                            "fromModelBizName": from_model_biz,
                            "entity": dict(entity),
                        }
                    )
                continue
            targets = primary_by_key.get(left_field) or []
            if len(targets) != 1:
                if issues is not None:
                    issues.append(
                        {
                            "reason": "no_primary_match" if len(targets) == 0 else "ambiguous_primary_match",
                            "fromModelBizName": from_model_biz,
                            "entity": dict(entity),
                            "leftField": left_field,
                            "candidates": [
                                {"toModelBizName": cand[0], "rightField": cand[1]}
                                for cand in targets
                            ],
                        }
                    )
                continue
            to_model_biz, right_field = targets[0]
            if not to_model_biz or to_model_biz == from_model_biz:
                if issues is not None and to_model_biz == from_model_biz:
                    issues.append(
                        {
                            "reason": "self_target",
                            "fromModelBizName": from_model_biz,
                            "entity": dict(entity),
                            "leftField": left_field,
                            "toModelBizName": to_model_biz,
                            "rightField": right_field,
                        }
                    )
                continue
            signature = (from_model_biz, to_model_biz, left_field, right_field)
            if signature in seen:
                continue
            seen.add(signature)
            relas.append(
                {
                    "fromModelBizName": from_model_biz,
                    "toModelBizName": to_model_biz,
                    "joinType": "LEFT",
                    "joinConditions": [
                        {"leftField": left_field, "operator": "=", "rightField": right_field}
                    ],
                }
            )

    relas.sort(
        key=lambda item: (
            str(item.get("fromModelBizName") or ""),
            str(item.get("toModelBizName") or ""),
            str(item.get("joinType") or ""),
        )
    )
    return relas


def _split_model_biz_names_by_directional_groups(
    model_biz_names: list[str],
    model_relas: list[dict[str, Any]],
    *,
    root_model_biz_names: list[str] | None = None,
) -> list[tuple[str, list[str]]]:
    """按 ModelRela 的方向性拆分模型群落（bizName 版本）。

    规则直觉：a -> b <- c 不能视为一个可对齐宽表，应拆成 [a,b] 和 [c,b] 两个 dataset。
    """
    allowed = [
        str(name).strip()
        for name in model_biz_names
        if isinstance(name, str) and str(name).strip()
    ]
    allowed_set = set(allowed)
    if not allowed_set:
        return []

    outgoing: dict[str, set[str]] = {name: set() for name in allowed_set}
    sources: set[str] = set()
    for rela in model_relas:
        if not isinstance(rela, dict):
            continue
        a = str(rela.get("fromModelBizName") or "").strip()
        b = str(rela.get("toModelBizName") or "").strip()
        if not a or not b:
            continue
        if a not in allowed_set or b not in allowed_set:
            continue
        outgoing.setdefault(a, set()).add(b)
        sources.add(a)

    # roots 优先使用调用方传入（保持顺序），否则使用“有出边”的模型；再否则退化为每个模型一个 dataset。
    if root_model_biz_names:
        roots = [biz for biz in root_model_biz_names if biz in allowed_set]
    elif sources:
        roots = [biz for biz in allowed if biz in sources]
    else:
        roots = list(allowed)

    # root 去重（保持顺序）
    seen_root: set[str] = set()
    ordered_roots: list[str] = []
    for biz in roots:
        if biz not in seen_root:
            seen_root.add(biz)
            ordered_roots.append(biz)

    root_set = set(ordered_roots)
    groups: list[tuple[str, list[str]]] = []
    for root in ordered_roots:
        visited: set[str] = {root}
        stack = [root]
        while stack:
            node = stack.pop()
            for nxt in sorted(outgoing.get(node, set())):
                # 不跨入其它 root（典型是事实表之间通过维表间接相连），避免宽表把多个事实表合并。
                if nxt in root_set and nxt != root:
                    continue
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        groups.append((root, sorted(visited)))

    return groups


def build_dataset_plan(project: MetricFlowProject) -> list[dict[str, Any]]:
    """基于 MetricFlow 语义模型与推断的 ModelRela，计算数据集（dataset）分组计划。

    该函数是纯计算：不依赖 Supersonic API，不产生任何落盘副作用。
    """
    graph = build_project_graph(project)

    allowed: list[str] = []
    roots: list[str] = []
    seen: set[str] = set()
    for model in graph.models:
        model_biz = biz_name(model.name)
        if not model_biz:
            continue
        # dbt/MetricFlow 的 time_spine 语义模型是特殊对象：不参与业务 join 群落，且应避免进入宽表数据集。
        if model_biz == "time_spine":
            continue
        if model_biz not in seen:
            seen.add(model_biz)
            allowed.append(model_biz)
        if getattr(model, "measures", None):
            if model_biz not in roots:
                roots.append(model_biz)

    relas = _infer_model_relas_from_metricflow(graph)
    groups = _split_model_biz_names_by_directional_groups(
        allowed,
        relas,
        root_model_biz_names=roots or None,
    )

    plan: list[dict[str, Any]] = []
    for root_biz, comp in groups:
        ordered = [root_biz] + sorted([item for item in comp if item != root_biz])
        plan.append(
            {
                "root_model_biz_name": root_biz,
                "model_biz_names": ordered,
            }
        )
    return plan


def _collect_metric_dependency_names(metric: dict[str, Any]) -> list[str]:
    type_params = metric.get("type_params") or {}
    if not isinstance(type_params, dict):
        type_params = {}
    candidates: list[str] = []

    for key in ("numerator", "denominator", "measure"):
        for ref_name in _collect_ref_names(type_params.get(key)):
            candidates.append(ref_name)

    input_measures = type_params.get("input_measures") or []
    if isinstance(input_measures, list):
        for item in input_measures:
            for ref_name in _collect_ref_names(item):
                candidates.append(ref_name)

    metrics_list = type_params.get("metrics") or []
    if isinstance(metrics_list, list):
        for item in metrics_list:
            for ref_name in _collect_ref_names(item):
                candidates.append(ref_name)

    cumulative = type_params.get("cumulative_type_params") or {}
    if isinstance(cumulative, dict):
        for ref_name in _collect_ref_names(cumulative.get("metric")):
            candidates.append(ref_name)
    for ref_name in _collect_ref_names(type_params.get("metric")):
        candidates.append(ref_name)

    conversion = type_params.get("conversion_type_params") or {}
    if isinstance(conversion, dict):
        for key in ("base_metric", "conversion_metric", "base_measure", "conversion_measure"):
            for ref_name in _collect_ref_names(conversion.get(key)):
                candidates.append(ref_name)

    return candidates


def _resolve_metric_model_map(
    project: MetricFlowProject,
    graph: ProjectGraph,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, str]:
    metric_model_map: dict[str, str] = {}
    unresolved_metrics: list[dict[str, Any]] = []
    snapshot_metric_to_model: dict[str, str] = {}
    measure_to_models: dict[str, set[str]] = {}

    def _add_measure_key(key: str, model_name: str) -> None:
        if not key:
            return
        measure_to_models.setdefault(key, set()).add(model_name)

    def _lookup_measure_model(key: str) -> str | None:
        if not key:
            return None
        models = measure_to_models.get(key)
        if not models or len(models) != 1:
            return None
        return next(iter(models))

    model_key_to_name: dict[str, str] = {}
    for model in graph.models:
        model_key_to_name[model.name] = model.name
        model_key_to_name[biz_name(model.name)] = model.name

    if isinstance(snapshot, dict):
        for dataset in _as_dict_list(snapshot.get("datasets")):
            configs = dataset.get("dataSetModelConfigs")
            for config in _as_dict_list(configs if isinstance(configs, list) else []):
                model_biz = str(config.get("modelBizName") or "").strip()
                if not model_biz:
                    continue
                target_model_name = model_key_to_name.get(model_biz) or model_key_to_name.get(biz_name(model_biz))
                if not target_model_name:
                    continue
                for metric_ref in _as_dict_list(config.get("metrics")):
                    for raw_key in (metric_ref.get("bizName"), metric_ref.get("name")):
                        if not isinstance(raw_key, str):
                            continue
                        key = raw_key.strip()
                        if not key:
                            continue
                        snapshot_metric_to_model[key] = target_model_name
                        snapshot_metric_to_model[biz_name(key)] = target_model_name

    for model in graph.models:
        for measure in model.measures:
            if not isinstance(measure, dict):
                continue
            # 归属推断严格只使用 measure.name（MetricFlow 中 measure.name 才是稳定唯一标识）。
            _add_measure_key(str(measure.get("name") or ""), model.name)

    for metric in project.metrics:
        if not isinstance(metric, dict):
            continue
        name = str(metric.get("name") or "")
        metric_type = str(metric.get("type") or "").lower()
        type_params = metric.get("type_params") or {}
        if not isinstance(type_params, dict):
            type_params = {}

        target_model = None
        agg_params = type_params.get("metric_aggregation_params")
        if isinstance(agg_params, dict):
            declared = agg_params.get("semantic_model")
            if isinstance(declared, str) and declared.strip():
                declared = declared.strip()
                resolved = model_key_to_name.get(declared) or model_key_to_name.get(biz_name(declared))
                if not resolved:
                    raise RuntimeError(
                        "指标声明了 metric_aggregation_params.semantic_model，但未匹配任何语义模型: "
                        f"metric={name or '<unknown>'} semantic_model={declared!r}"
                    )
                target_model = resolved
        if not target_model:
            target_model = snapshot_metric_to_model.get(name) or snapshot_metric_to_model.get(biz_name(name))
        if not target_model and metric_type == "simple":
            measure_candidates = _collect_ref_names(type_params.get("measure"))
            candidate_models: set[str] = set()
            ambiguous = False
            missing = False
            for candidate in measure_candidates:
                models = measure_to_models.get(candidate) or set()
                if not models:
                    missing = True
                elif len(models) == 1:
                    candidate_models.add(next(iter(models)))
                elif len(models) > 1:
                    ambiguous = True
            # measure 引用中出现多个候选 key 时，要求“要么都能解析并指向同一模型”，要么直接视为不一致。
            inconsistent = bool(measure_candidates) and missing and (candidate_models or ambiguous)
            if len(candidate_models) == 1 and not ambiguous and not inconsistent and not missing:
                target_model = next(iter(candidate_models))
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
            candidates = _collect_metric_dependency_names(metric)
            candidate_models: set[str] = set()
            ambiguous_candidates: dict[str, set[str]] = {}
            for candidate in candidates:
                if candidate in metric_model_map:
                    candidate_models.add(metric_model_map[candidate])
                    continue
                snapshot_model = snapshot_metric_to_model.get(candidate) or snapshot_metric_to_model.get(
                    biz_name(candidate)
                )
                if snapshot_model:
                    candidate_models.add(snapshot_model)
                    continue
                measure_models = measure_to_models.get(candidate) or set()
                if len(measure_models) == 1:
                    candidate_models.add(next(iter(measure_models)))
                elif len(measure_models) > 1:
                    ambiguous_candidates[candidate] = measure_models

            # 候选依赖可解析且唯一归属 → 归属可确定；否则保留到最后统一报错。
            if len(candidate_models) == 1 and not ambiguous_candidates:
                metric_model_map[name] = next(iter(candidate_models))
                changed = True
            else:
                remaining.append(metric)
        unresolved_metrics = remaining

    if unresolved_metrics:
        lines: list[str] = []

        def _describe_candidate(candidate: str) -> str | None:
            if not candidate:
                return None
            if candidate in metric_model_map:
                return f"{candidate}(metric) -> {metric_model_map[candidate]}"
            snapshot_model = snapshot_metric_to_model.get(candidate) or snapshot_metric_to_model.get(
                biz_name(candidate)
            )
            if snapshot_model:
                return f"{candidate}(snapshot) -> {snapshot_model}"
            models = measure_to_models.get(candidate) or set()
            if not models:
                return None
            if len(models) == 1:
                return f"{candidate}(measure) -> {next(iter(models))}"
            return f"{candidate}(measure) -> ambiguous({', '.join(sorted(models))})"

        for metric in unresolved_metrics:
            if not isinstance(metric, dict):
                continue
            metric_name = str(metric.get("name") or "").strip()
            if not metric_name:
                continue
            metric_type = str(metric.get("type") or "").strip()
            type_params = metric.get("type_params") or {}
            if not isinstance(type_params, dict):
                type_params = {}
            measure_name = _pick_ref_name(type_params.get("measure"))

            candidates = _collect_metric_dependency_names(metric)
            reasons = [text for text in (_describe_candidate(c) for c in candidates) if text]

            # 判断失败原因：跨模型依赖（多个 measure 属于不同模型）vs measure 重名歧义 vs 未解析
            candidate_models: set[str] = set()
            for candidate in candidates:
                if candidate in metric_model_map:
                    candidate_models.add(metric_model_map[candidate])
                    continue
                snapshot_model = snapshot_metric_to_model.get(candidate) or snapshot_metric_to_model.get(
                    biz_name(candidate)
                )
                if snapshot_model:
                    candidate_models.add(snapshot_model)
                    continue
                models = measure_to_models.get(candidate) or set()
                if len(models) == 1:
                    candidate_models.add(next(iter(models)))

            reason_label = "unresolved"
            if len(candidate_models) > 1:
                reason_label = "conflict"
            elif any(
                (measure_to_models.get(candidate) or set()) and len((measure_to_models.get(candidate) or set())) > 1
                for candidate in candidates
            ):
                reason_label = "ambiguous"

            extra = ""
            if reasons:
                extra = f"; candidates={'; '.join(reasons)}"
            elif measure_name:
                models = measure_to_models.get(measure_name) or set()
                if models:
                    extra = (
                        f"; measure={measure_name}; candidates={measure_name} -> ambiguous({', '.join(sorted(models))})"
                    )
                else:
                    extra = f"; measure={measure_name}"

            lines.append(f"- {metric_name} (type={metric_type}; reason={reason_label}){extra}")

        preview = "\n".join(lines[:10]) if lines else "- unknown"
        if len(lines) > 10:
            preview = f"{preview}\n... 其余 {len(lines) - 10} 个指标已省略"
        raise RuntimeError(
            "无法确定以下指标所属语义模型（可能是 measure 重名歧义，或指标依赖跨多个语义模型）。\n"
            f"{preview}\n"
            "请在 metric_aggregation_params.semantic_model 中显式声明所属模型后重试。"
        )

    return metric_model_map


def _fetch_metric_by_name(
    client: SupersonicClient,
    model_id: int,
    *,
    name: str,
    biz_name_value: str,
) -> dict[str, Any] | None:
    metric_list = client.list_metrics(model_id)
    metric_index = _index_by(metric_list, ["bizName", "name"])
    return metric_index.get(biz_name_value) or metric_index.get(name)


def _create_or_update_metric_with_verify(
    client: SupersonicClient,
    model_id: int,
    metric_req: dict[str, Any],
    existing_metric: dict[str, Any] | None,
    *,
    attempts: int = 3,
    sleep_s: float = 1.0,
) -> dict[str, Any]:
    metric_name = str(metric_req.get("name") or "")
    metric_biz = str(metric_req.get("bizName") or "")
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            if existing_metric:
                req = dict(metric_req)
                req["id"] = existing_metric.get("id")
                return client.update_metric(req)
            return client.create_metric_req(metric_req)
        except Exception as exc:
            last_exc = exc
            # createMetric 超时/异常时，Supersonic 侧可能已创建成功；用 bizName/name 做幂等确认。
            for verify_delay in (0.0, sleep_s * 2, sleep_s * 5, sleep_s * 10):
                if verify_delay:
                    time.sleep(verify_delay)
                found = _fetch_metric_by_name(
                    client,
                    model_id,
                    name=metric_name,
                    biz_name_value=metric_biz,
                )
                if found:
                    return found
            if attempt < attempts and isinstance(exc, httpx.HTTPError):
                time.sleep(sleep_s * attempt)
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("createMetric 未返回且未能在 Supersonic 中确认指标已创建。")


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
        *,
        dataset_naming: list[dict[str, Any]] | None = None,
    ) -> ImportSummary:
        graph = build_project_graph(project)
        overwrite = True
        snapshot_payload = snapshot if isinstance(snapshot, dict) else {}
        snapshot_datasets = _as_dict_list(snapshot_payload.get("datasets"))
        snapshot_model_relas = _as_dict_list(snapshot_payload.get("model_relas"))
        metric_model_map = _resolve_metric_model_map(project, graph, snapshot=snapshot_payload)
        profile_name = None
        if isinstance(project.dbt_project, dict):
            candidate = project.dbt_project.get("profile")
            if isinstance(candidate, str) and candidate.strip():
                profile_name = candidate.strip()
        profile_map = map_profile_to_database(
            project.profiles,
            profile_name=profile_name,
            project_name=project.name,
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
        root_model_ids: list[int] = []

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
            if getattr(model, "measures", None):
                root_model_ids.append(model_id)

            dim_list = self._client.list_dimensions(model_id)
            primary_entity_fields: set[str] = set()
            foreign_entity_fields: set[str] = set()
            entity_by_field: dict[str, dict[str, Any]] = {}
            for entity in model.entities:
                if not isinstance(entity, dict):
                    continue
                entity_type = str(entity.get("type") or "").strip().lower()
                expr_name = str(entity.get("expr") or "").strip()
                raw_name = str(entity.get("name") or "").strip()
                if entity_type == "primary":
                    field_name = expr_name or raw_name
                    field_name = _maybe_field_name(field_name) or ""
                    if field_name:
                        primary_entity_fields.add(field_name)
                        entity_by_field[field_name] = entity
                elif entity_type == "foreign":
                    # foreign entity 的 name 常为逻辑名（如 customer），不一定是物理字段；
                    # 仅当 expr 是合法列名时才参与外键推断与落盘。
                    field_name = _maybe_field_name(expr_name) or ""
                    if field_name:
                        foreign_entity_fields.add(field_name)
                        entity_by_field[field_name] = entity

            expected_expr_by_biz: dict[str, str] = {}
            for dimension in model.dimensions:
                if not isinstance(dimension, dict):
                    continue
                raw_dim_name = str(dimension.get("name") or "").strip()
                if not raw_dim_name:
                    continue
                dim_biz = dimension_biz_name(model.name, raw_dim_name)
                expr_value = str(dimension.get("expr") or raw_dim_name).strip()
                if dim_biz and expr_value:
                    expected_expr_by_biz[dim_biz] = expr_value
            for field_name in primary_entity_fields | foreign_entity_fields:
                dim_biz = dimension_biz_name(model.name, field_name)
                if dim_biz:
                    expected_expr_by_biz.setdefault(dim_biz, field_name)

            dim_list = _dedupe_dimensions_by_biz_name(
                self._client,
                model_id,
                dim_list,
                expected_expr_by_biz=expected_expr_by_biz,
            )
            desired_dims = {
                dimension_biz_name(model.name, str(dimension.get("name") or ""))
                dimension_biz_name(model.name, str(dimension.get("name") or ""))
                for dimension in model.dimensions
                if isinstance(dimension, dict) and str(dimension.get("name") or "")
                if isinstance(dimension, dict) and str(dimension.get("name") or "")
            }
            for field_name in primary_entity_fields | foreign_entity_fields:
                desired_dims.add(dimension_biz_name(model.name, field_name))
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
                dim_list = _dedupe_dimensions_by_biz_name(
                    self._client,
                    model_id,
                    dim_list,
                    expected_expr_by_biz=expected_expr_by_biz,
                )
            dim_index = _index_by(dim_list, ["bizName", "name", "expr", "fieldName"])
            agg_time = None
            if isinstance(model.defaults, dict):
                agg_time = model.defaults.get("agg_time_dimension")
            for dimension in model.dimensions:
                raw_name = str(dimension.get("name") or "")
                if not raw_name:
                    continue
                dim_key = dimension_biz_name(model.name, raw_name)
                expr_value = str(dimension.get("expr") or raw_name)
                display_source = dimension
                entity_field = raw_name
                if expr_value in (primary_entity_fields | foreign_entity_fields):
                    entity_field = expr_value
                if entity_field in entity_by_field:
                    display_source = entity_by_field[entity_field]
                display_name = sanitize_supersonic_name(_pick_display_name(display_source, raw_name), raw_name)
                description = _pick_description(display_source, display_name)
                owner = _pick_owner(display_source)
                if owner and owner not in description:
                    description = f"{description}（负责人：{owner}）"
                dim_type = dimension.get("type")
                sup_type = "categorical"
                semantic_type = "CATEGORY"
                type_params = None
                if raw_name in primary_entity_fields or expr_value in primary_entity_fields:
                    sup_type = "primary_key"
                    semantic_type = "ID"
                    type_params = None
                elif raw_name in foreign_entity_fields or expr_value in foreign_entity_fields:
                    sup_type = "foreign_key"
                    semantic_type = "ID"
                    type_params = None
                if dim_type == "time":
                    if sup_type not in ("primary_key", "foreign_key"):
                        semantic_type = "DATE"
                        time_params = dimension.get("type_params") or {}
                        time_granularity = None
                        if isinstance(time_params, dict):
                            time_granularity = time_params.get("time_granularity") or time_params.get("timeGranularity")
                        if not isinstance(time_granularity, str) or not time_granularity.strip():
                            time_granularity = "day"
                        is_primary = str(raw_name) == str(agg_time) if agg_time else False
                        sup_type = "partition_time" if is_primary else "time"
                        type_params = {
                            "isPrimary": "true" if is_primary else "false",
                            "timeGranularity": time_granularity,
                        }
                dim_req = {
                    "name": display_name,
                    "bizName": dim_key,
                    "bizName": dim_key,
                    "description": description,
                    "modelId": model_id,
                    "type": sup_type,
                    "expr": expr_value,
                    "fieldName": _maybe_field_name(expr_value),
                    "semanticType": semantic_type,
                    "typeParams": type_params,
                    "ext": {"metricflow": dimension},
                }
                existing_dim = dim_index.get(dim_req["bizName"]) or dim_index.get(
                    raw_name
                ) or dim_index.get(
                    raw_name
                ) or dim_index.get(
                    dim_req["name"]
                ) or dim_index.get(
                    dim_req["expr"]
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
                    dimensions_by_name[expr_value] = dim_id
                    all_dimension_ids.add(dim_id)
                if isinstance(dim_resp, dict):
                    for key in ("bizName", "name", "expr", "fieldName"):
                        value = dim_resp.get(key)
                        if isinstance(value, str) and value:
                            dim_index[value] = dim_resp

            refreshed_dims = self._client.list_dimensions(model_id)
            for dim_item in refreshed_dims:
                dim_id = _extract_id(dim_item)
                if dim_id:
                    all_dimension_ids.add(dim_id)

            drill_down = _build_drill_down_dimensions(model.name, model, dimensions_by_name)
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
                # MetricFlow 标准：measure.name；Supersonic 导出快照：measure.expr/fieldName/bizName。
                raw_name = measure.get("name")
                if not isinstance(raw_name, str):
                    continue
                normalized = raw_name.strip()
                if not normalized:
                    continue
                if normalized in measures_by_name:
                    existing = measures_by_name[normalized]
                    raise RuntimeError(
                        "Duplicate measure.name in the same semantic model; cannot safely import metrics: "
                        f"model={model.name!r} measure.name={normalized!r} "
                        f"existing={existing!r} incoming={measure!r}"
                    )
                measures_by_name[normalized] = measure

            metric_list = self._client.list_metrics(model_id)
            desired_metrics = {
                biz_name(str(metric.get("name") or ""))
                for metric in project.metrics
                if isinstance(metric, dict) and metric_model_map.get(str(metric.get("name") or "")) in (model.name, "")
            }
            for measure in model.measures:
                if not isinstance(measure, dict):
                    continue
                if measure.get("create_metric") is not True:
                    continue
                measure_name = str(measure.get("name") or "").strip()
                if not measure_name:
                    continue
                # Supersonic 的“快速创建指标”可能以原始名称或归一化后的 bizName 保存，保守起见两者都保留。
                desired_metrics.add(measure_name)
                desired_metrics.add(biz_name(measure_name))
            if overwrite:
                for existing_metric in metric_list:
                    existing_name = existing_metric.get("bizName") or existing_metric.get("name")
                    if existing_name and existing_name not in desired_metrics:
                        existing_id = _extract_id(existing_metric)
                        if existing_id:
                            self._client.delete_metric(existing_id)
                metric_list = self._client.list_metrics(model_id)
            metric_index = _index_by(metric_list, ["bizName", "name"])

            def _upsert_metric(metric_payload: dict[str, Any]) -> None:
                metric_req = map_metric_req(
                    metric_payload,
                    model_id,
                    measures_by_name,
                    agg_time_dimension=agg_time,
                )
                existing_metric = metric_index.get(metric_req["bizName"]) or metric_index.get(
                    metric_req["name"]
                )
                metric_resp = _create_or_update_metric_with_verify(
                    self._client,
                    model_id,
                    metric_req,
                    existing_metric,
                )
                metric_id = _extract_id(metric_resp) or _extract_id(existing_metric)
                if metric_id:
                    metric_ids.append(metric_id)
                    metrics_by_name[metric_req["bizName"]] = metric_id
                    all_metric_ids.add(metric_id)

            for metric in project.metrics:
                if not isinstance(metric, dict):
                    continue
                metric_name = str(metric.get("name") or "")
                if metric_model_map.get(metric_name) not in (model.name, ""):
                    continue
                _upsert_metric(metric)

        if domain_id:
            model_biz_to_id = _build_model_biz_to_id(self._client.list_models(domain_id))
            model_relas_after_apply = self._client.list_model_relas(domain_id)

            if snapshot_model_relas:
                model_relas_to_apply = list(snapshot_model_relas)
            else:
                model_relas_to_apply = []

            model_rela_issues: list[dict[str, Any]] = []
            inferred_model_relas = _infer_model_relas_from_metricflow(
                graph,
                issues=model_rela_issues,
            )
            blocking_issues = [
                item
                for item in model_rela_issues
                if isinstance(item, dict)
                and item.get("reason")
                in (
                    "missing_join_field",
                    "ambiguous_primary_match",
                    "self_target",
                )
            ]
            if blocking_issues:
                raise RuntimeError(
                    "无法从 MetricFlow semantic_manifest 推断 Supersonic 模型关联关系，请先修复 dbt 语义模型实体定义后重试。\n"
                    + json.dumps(
                        blocking_issues,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            if inferred_model_relas:
                model_relas_to_apply.extend(inferred_model_relas)

            if model_relas_to_apply:
                seen_rela: set[str] = set()
                deduped: list[dict[str, Any]] = []
                for item in model_relas_to_apply:
                    if not isinstance(item, dict):
                        continue
                    signature = json.dumps(
                        {
                            "from": item.get("fromModelBizName"),
                            "to": item.get("toModelBizName"),
                            "joinType": item.get("joinType"),
                            "joinConditions": item.get("joinConditions"),
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    if signature in seen_rela:
                        continue
                    seen_rela.add(signature)
                    deduped.append(item)
                if deduped:
                    _restore_model_relas_from_snapshot(
                        self._client,
                        domain_id,
                        deduped,
                        model_biz_to_id,
                    )
                    model_relas_after_apply = self._client.list_model_relas(domain_id)
                    _upsert_domain_canvas_from_model_relas(
                        self._client,
                        domain_id,
                        model_relas_after_apply,
                    )
            else:
                model_relas_after_apply = self._client.list_model_relas(domain_id)

            restored_dataset_ids: list[int] = []
            # 仅在“恢复快照”场景下使用快照数据集；当 MCP 调用方显式提供 dataset_naming 时，
            # 以 dataset_naming + 关系分组结果为准创建数据集，避免快照名称覆盖调用方语义命名。
            if snapshot_datasets and dataset_naming is None:
                restored_dataset_ids = _restore_datasets_from_snapshot(
                    self._client,
                    domain_id,
                    snapshot_datasets,
                    model_biz_to_id,
                )
                dataset_ids.extend(restored_dataset_ids)
            if not restored_dataset_ids:
                dataset_ids.extend(
                    _upsert_datasets_by_model_components(
                        self._client,
                        project,
                        domain_id,
                        profile_name=profile_name,
                        model_ids=model_ids,
                        model_relas=model_relas_after_apply,
                        root_model_ids=root_model_ids,
                        dataset_naming=dataset_naming,
                        overwrite=overwrite,
                    )
                )

            if snapshot_model_relas:
                _restore_model_relas_from_snapshot(
                    self._client,
                    domain_id,
                    snapshot_model_relas,
                    model_biz_to_id,
                )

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
