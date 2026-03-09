from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any


@dataclass(frozen=True)
class MetricBackfillIssue:
    reason: str
    metric_id: int | None
    metric_biz_name: str
    model_id: int | None
    detail: dict[str, Any]


def _norm_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _index_model_measures(model_measures: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """按可用于反查的 key 建索引。

    Supersonic 模型 measures 里：
    - bizName: 前端“按度量”列表真正使用的唯一 key（可能带模型前缀）
    - alias: 通常保留原始字段名/MetricFlow measure.name（如 sales_amount）
    """

    index: dict[str, list[dict[str, Any]]] = {}
    for measure in _as_dict_list(model_measures):
        for key in ("bizName", "alias"):
            value = _norm_text(measure.get(key))
            if not value:
                continue
            index.setdefault(value, []).append(measure)
    return index


def _pick_unique(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    return candidates[0] if len(candidates) == 1 else None


_SIMPLE_IDENTIFIER = re.compile(r"[A-Za-z0-9_]+$")


def _rewrite_expr(expr: str, replacements: dict[str, str]) -> str:
    """将表达式中的 measure 引用重写为对应的 measure.bizName。

    - 如果 expr 是单个标识符：直接替换。
    - 否则：按“单词边界”替换（避免把 longer_name 的子串替换掉）。
    """

    src = expr.strip()
    if not src or not replacements:
        return expr

    if _SIMPLE_IDENTIFIER.fullmatch(src):
        return replacements.get(src, src)

    # 先长后短替换，避免 a_b 先替换导致 a_b_c 断裂
    out = src
    for old in sorted(replacements.keys(), key=len, reverse=True):
        new = replacements[old]
        if old == new:
            continue
        out = re.sub(rf"\\b{re.escape(old)}\\b", new, out)
    return out


def backfill_metric_define_by_measure(
    metric: dict[str, Any],
    *,
    model_measures: list[dict[str, Any]],
) -> tuple[dict[str, Any], bool, list[MetricBackfillIssue]]:
    """回填修复 Supersonic 指标（metricDefineType=MEASURE）的度量引用。

    目标：
    1) metricDefineByMeasureParams.measures[*].bizName 指向模型真实 measures.bizName（可能带模型前缀）
    2) metricDefineByMeasureParams.expr 使用 measure.bizName（前端“按度量”页依赖该字段反查）
    3) 同步回填 measures[*].alias/fieldName/expr/agg/name 等，使之与模型 measure 一致
    """

    issues: list[MetricBackfillIssue] = []
    if not isinstance(metric, dict):
        return metric, False, issues
    if _norm_text(metric.get("metricDefineType")).upper() != "MEASURE":
        return metric, False, issues

    params = metric.get("metricDefineByMeasureParams")
    if not isinstance(params, dict):
        return metric, False, issues

    refs = _as_dict_list(params.get("measures"))
    if not refs:
        return metric, False, issues

    idx = _index_model_measures(model_measures)
    metric_id = metric.get("id")
    metric_biz = _norm_text(metric.get("bizName"))
    model_id = metric.get("modelId")

    patched_refs: list[dict[str, Any]] = []
    replacements: dict[str, str] = {}
    changed = False

    for ref in refs:
        # 现网历史数据中 ref.bizName 常被写成 alias/字段名（如 sales_amount）
        ref_key = _norm_text(ref.get("bizName")) or _norm_text(ref.get("alias")) or _norm_text(ref.get("name"))
        if not ref_key:
            issues.append(
                MetricBackfillIssue(
                    reason="measure_ref_missing_key",
                    metric_id=int(metric_id) if str(metric_id).isdigit() else None,
                    metric_biz_name=metric_biz,
                    model_id=int(model_id) if str(model_id).isdigit() else None,
                    detail={"measure_ref": dict(ref)},
                )
            )
            return metric, False, issues

        candidates = idx.get(ref_key) or []
        chosen = _pick_unique(candidates)
        if chosen is None:
            issues.append(
                MetricBackfillIssue(
                    reason="measure_ref_not_found_or_ambiguous",
                    metric_id=int(metric_id) if str(metric_id).isdigit() else None,
                    metric_biz_name=metric_biz,
                    model_id=int(model_id) if str(model_id).isdigit() else None,
                    detail={
                        "ref_key": ref_key,
                        "measure_ref": dict(ref),
                        "candidate_count": len(candidates),
                        "candidates_preview": [
                            {
                                "name": m.get("name"),
                                "bizName": m.get("bizName"),
                                "alias": m.get("alias"),
                                "fieldName": m.get("fieldName"),
                                "expr": m.get("expr"),
                                "agg": m.get("agg"),
                            }
                            for m in candidates[:5]
                        ],
                    },
                )
            )
            return metric, False, issues

        chosen_biz = _norm_text(chosen.get("bizName"))
        if chosen_biz:
            # 将历史 key（常为 alias）替换成真正 bizName
            replacements.setdefault(ref_key, chosen_biz)
            alias = _norm_text(chosen.get("alias"))
            if alias:
                replacements.setdefault(alias, chosen_biz)

        patched = dict(ref)
        for k in ("name", "bizName", "agg", "expr", "fieldName", "alias", "constraint"):
            value = chosen.get(k)
            if value is None:
                continue
            if patched.get(k) != value:
                patched[k] = value
                changed = True
        # isCreateMetric 在指标引用里固定 0（不触发模型快速创建）
        if patched.get("isCreateMetric") != 0:
            patched["isCreateMetric"] = 0
            changed = True

        patched_refs.append(patched)

    patched_params = dict(params)
    patched_params["measures"] = patched_refs

    expr = _norm_text(params.get("expr"))
    if len(patched_refs) == 1:
        # Supersonic 前端“按度量”页会用 expr 在 measures[*].bizName 中做反查；
        # 对于单 measure 指标，expr 必须就是 measure.bizName（而不是字段名/alias）。
        only_biz = _norm_text(patched_refs[0].get("bizName"))
        if only_biz and (not expr or _SIMPLE_IDENTIFIER.fullmatch(expr)) and expr != only_biz:
            patched_params["expr"] = only_biz
            changed = True
    elif expr:
        new_expr = _rewrite_expr(expr, replacements)
        if new_expr != expr:
            patched_params["expr"] = new_expr
            changed = True

    if not changed:
        return metric, False, issues

    patched_metric = dict(metric)
    patched_metric["metricDefineByMeasureParams"] = patched_params
    return patched_metric, True, issues
