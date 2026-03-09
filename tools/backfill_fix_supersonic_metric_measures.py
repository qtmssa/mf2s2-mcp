from __future__ import annotations

import argparse
import json
from typing import Any

from mf2s2.config import load_config
from mf2s2.supersonic.client import SupersonicClient
from mf2s2.supersonic.metric_backfill import backfill_metric_define_by_measure


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _pick_domain_id(client: SupersonicClient, domain: str) -> int:
    raw = str(domain or "").strip()
    if raw.isdigit():
        return int(raw)
    for item in client.list_domains():
        if not isinstance(item, dict):
            continue
        if str(item.get("name") or "") == raw or str(item.get("bizName") or "") == raw:
            return int(item.get("id") or 0)
    raise RuntimeError(f"未找到 domain: {domain!r}（支持输入 domainId 或 domain name/bizName）")


def _query_metrics_page(
    client: SupersonicClient,
    *,
    domain_id: int,
    model_id: int,
    current: int,
    page_size: int,
) -> dict[str, Any]:
    payload = {
        "current": current,
        "pageSize": page_size,
        "domainIds": [domain_id],
        "modelIds": [model_id],
    }
    data = client._post("/api/semantic/metric/queryMetric", payload)
    return data if isinstance(data, dict) else {}


def _list_all_model_metrics(
    client: SupersonicClient,
    *,
    domain_id: int,
    model_id: int,
    page_size: int = 200,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    current = 1
    while True:
        page = _query_metrics_page(
            client,
            domain_id=domain_id,
            model_id=model_id,
            current=current,
            page_size=page_size,
        )
        items = _as_dict_list(page.get("list"))
        out.extend(items)
        total = page.get("total")
        if not isinstance(total, int):
            # 兜底：遇到异常结构就停止翻页
            break
        if len(out) >= total:
            break
        if not items:
            break
        current += 1
    return out


def _build_update_payload(metric: dict[str, Any]) -> dict[str, Any]:
    # updateMetric 兼容性优先：尽量使用 MetricReq 字段
    return {
        "id": metric.get("id"),
        "name": metric.get("name"),
        "bizName": metric.get("bizName"),
        "description": metric.get("description") or "",
        "status": metric.get("status"),
        "sensitiveLevel": metric.get("sensitiveLevel"),
        "modelId": metric.get("modelId"),
        "alias": metric.get("alias"),
        "dataFormatType": metric.get("dataFormatType"),
        "dataFormat": metric.get("dataFormat"),
        "classifications": metric.get("classifications") or [],
        "relateDimension": metric.get("relateDimension"),
        "isTag": metric.get("isTag"),
        "ext": metric.get("ext") or {},
        "metricDefineType": metric.get("metricDefineType"),
        "metricDefineByMeasureParams": metric.get("metricDefineByMeasureParams"),
        "metricDefineByFieldParams": metric.get("metricDefineByFieldParams"),
        "metricDefineByMetricParams": metric.get("metricDefineByMetricParams"),
        "metricType": metric.get("metricType") or metric.get("type"),
        "typeParamsJson": metric.get("typeParamsJson"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "回填修复 Supersonic 指标里 metricDefineByMeasureParams 的 measures/expr，"
            "将其对齐到模型真实 measures.bizName（解决“按度量”表达式为空/指标无法展开等问题）。"
        )
    )
    parser.add_argument("--domain", required=True, help="domainId 或 domain name/bizName")
    parser.add_argument("--apply", action="store_true", help="实际执行 updateMetric（默认 dry-run）")
    parser.add_argument("--model-biz", default="", help="仅处理指定 modelBizName（可选）")
    parser.add_argument("--metric-biz", default="", help="仅处理指定 metric bizName（可选）")
    args = parser.parse_args()

    cfg = load_config()
    if not cfg.supersonic_base_url:
        raise RuntimeError("MF2S2_SUPERSONIC_BASE_URL 未配置")
    if not cfg.supersonic_username or not cfg.supersonic_password:
        raise RuntimeError("MF2S2_SUPERSONIC_USERNAME / MF2S2_SUPERSONIC_PASSWORD 未配置")

    client = SupersonicClient(
        base_url=cfg.supersonic_base_url,
        api_key=cfg.api_key,
        api_key_header=cfg.api_key_header,
        metric_path=cfg.supersonic_metric_path,
        login_key=cfg.supersonic_login_key,
        db_hex_key=cfg.supersonic_db_hex_key,
        timeout_s=cfg.timeout_s,
    )
    try:
        client.login(cfg.supersonic_username, cfg.supersonic_password)

        domain_id = _pick_domain_id(client, args.domain)
        models = _as_dict_list(client.list_models(domain_id))
        if args.model_biz:
            models = [m for m in models if str(m.get("bizName") or "") == args.model_biz]

        scanned = 0
        need_change = 0
        updated = 0
        issues: list[dict[str, Any]] = []

        for model in models:
            model_id = model.get("id")
            model_biz = str(model.get("bizName") or "")
            if not isinstance(model_id, int):
                continue

            model_detail = client.get_model_detail(model_id) or {}
            md = model_detail.get("modelDetail") if isinstance(model_detail, dict) else None
            model_measures = _as_dict_list(md.get("measures") if isinstance(md, dict) else None)
            if not model_measures:
                continue

            metrics = _list_all_model_metrics(client, domain_id=domain_id, model_id=model_id)
            for metric in metrics:
                if not isinstance(metric, dict):
                    continue
                # queryMetric 的 modelIds 过滤在不同版本 Supersonic 中可能不生效；这里强制按返回的 modelId 过滤，
                # 避免“每个模型循环处理全域指标”导致重复/误判。
                if metric.get("modelId") != model_id:
                    continue
                if args.metric_biz and str(metric.get("bizName") or "") != args.metric_biz:
                    continue

                scanned += 1
                patched, changed, metric_issues = backfill_metric_define_by_measure(
                    metric,
                    model_measures=model_measures,
                )
                if metric_issues:
                    issues.extend([i.__dict__ for i in metric_issues])
                if not changed:
                    continue

                need_change += 1
                print(
                    "[CHANGE]",
                    f"domain={domain_id}",
                    f"model={model_biz}({model_id})",
                    f"metric={patched.get('bizName')}({patched.get('id')})",
                    f"expr: {metric.get('metricDefineByMeasureParams',{}).get('expr')!r} -> {patched.get('metricDefineByMeasureParams',{}).get('expr')!r}",
                )
                if args.apply:
                    client.update_metric(_build_update_payload(patched))
                    updated += 1

        summary = {
            "domain_id": domain_id,
            "apply": bool(args.apply),
            "metrics_scanned": scanned,
            "metrics_need_change": need_change,
            "metrics_updated": updated,
            "issues": len(issues),
        }
        print("[SUMMARY]", json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        if issues:
            print("[ISSUES]", json.dumps(issues[:50], ensure_ascii=False, separators=(",", ":")))
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
