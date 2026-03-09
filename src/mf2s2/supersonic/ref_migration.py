from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .client import SupersonicClient, _extract_list


@dataclass
class ReferenceRollbackState:
    """Supersonic 引用迁移的回滚快照。

    保存“更新前”的对象载荷，便于在迁移失败时尽可能回退到原始状态。
    """

    agents: list[dict[str, Any]] = field(default_factory=list)
    query_rules: list[dict[str, Any]] = field(default_factory=list)
    canvases: list[dict[str, Any]] = field(default_factory=list)
    terms: list[dict[str, Any]] = field(default_factory=list)
    tag_objects: list[dict[str, Any]] = field(default_factory=list)
    superset_sync_needed: bool = False


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _replace_id_list(values: Any, id_map: dict[int, int]) -> list[int]:
    raw = values if isinstance(values, list) else []
    out: list[int] = []
    seen: set[int] = set()
    for item in raw:
        old_id = _to_int(item)
        if old_id is None:
            continue
        new_id = id_map.get(old_id, old_id)
        if new_id in seen:
            continue
        out.append(new_id)
        seen.add(new_id)
    return out


def rollback_supersonic_references(client: SupersonicClient, state: ReferenceRollbackState) -> None:
    """回滚 Supersonic 引用迁移的副作用（best-effort）。

    Args:
        client: SupersonicClient 实例（已登录）。
        state: 迁移期间记录的回滚快照。

    Returns:
        None.
    """

    for agent in state.agents:
        if isinstance(agent, dict):
            client.update_agent(agent)
    for rule in state.query_rules:
        if isinstance(rule, dict):
            client.update_query_rule(rule)
    for canvas in state.canvases:
        if not isinstance(canvas, dict):
            continue
        payload = {
            "id": canvas.get("id"),
            "domainId": canvas.get("domainId"),
            "type": canvas.get("type"),
            "config": canvas.get("config"),
        }
        client.create_or_update_canvas(payload)
    for term in state.terms:
        if isinstance(term, dict):
            client.save_or_update_term(term)
    for tag_object in state.tag_objects:
        if isinstance(tag_object, dict):
            client.update_tag_object(tag_object)
    if state.superset_sync_needed:
        client.sync_superset_datasets()


def migrate_supersonic_references(
    client: SupersonicClient,
    *,
    old_domain_id: int,
    new_domain_id: int,
    old_domain_dataset_ids: set[int],
    dataset_id_map: dict[int, int],
    rollback_state: ReferenceRollbackState,
) -> dict[str, Any]:
    """迁移 Supersonic 内对旧 domain/dataset ID 的引用（覆盖写入场景）。

    迁移目标（按当前 OpenAPI 与项目需求）：
    - Chat Agent: Agent.dataSetIds
    - QueryRule: QueryRuleReq.dataSetId
    - Superset dataset mapping: SupersetDatasetResp.dataSetId（无 update API 时通过 delete+sync 处理）
    - 其他 domainId 引用（当 domainId 发生变化时）：
      - Canvas: CanvasDO.domainId
      - Term: TermResp.domainId
      - TagObject: TagObjectResp.domainId

    约束：
    - 若发现引用了 old_domain_dataset_ids 中的旧 ID，但 dataset_id_map 无法提供映射，则直接失败退出。

    Args:
        client: SupersonicClient 实例（已登录）。
        old_domain_id: 覆盖前 domain_id。
        new_domain_id: 覆盖后 domain_id。
        old_domain_dataset_ids: 覆盖前 domain 下的 dataset_id 集合。
        dataset_id_map: old_dataset_id -> new_dataset_id（包含“未变更”的恒等映射）。
        rollback_state: 回滚快照容器（会被就地填充）。

    Returns:
        迁移摘要（用于诊断输出）。
    """

    summary: dict[str, Any] = {
        "agents_scanned": 0,
        "agents_updated": 0,
        "query_rules_scanned": 0,
        "query_rules_updated": 0,
        "superset_mappings_deleted": 0,
        "canvases_updated": 0,
        "terms_updated": 0,
        "tag_objects_updated": 0,
    }

    # 1) Agent.dataSetIds
    agents = client.list_agents()
    summary["agents_scanned"] = len(agents)
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        ids = agent.get("dataSetIds")
        before = _replace_id_list(ids, {})
        referenced = set(before) & set(old_domain_dataset_ids)
        missing = referenced - set(dataset_id_map.keys())
        if missing:
            raise RuntimeError(f"Agent 引用旧 dataSetIds 无映射，无法迁移: {sorted(missing)}")
        after = _replace_id_list(ids, dataset_id_map)
        if before != after:
            rollback_state.agents.append(dict(agent))
            payload = dict(agent)
            payload["dataSetIds"] = after
            client.update_agent(payload)
            summary["agents_updated"] += 1

    # 2) QueryRule.dataSetId
    if old_domain_dataset_ids:
        rules = client.query_query_rules({"dataSetIds": sorted(old_domain_dataset_ids)})
    else:
        rules = []
    summary["query_rules_scanned"] = len(rules)
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        data_set_id = _to_int(rule.get("dataSetId"))
        if data_set_id is None or data_set_id not in old_domain_dataset_ids:
            continue
        new_id = dataset_id_map.get(data_set_id)
        if new_id is None:
            raise RuntimeError(f"QueryRule 引用旧 dataSetId={data_set_id} 无映射，无法迁移")
        if new_id == data_set_id:
            continue
        rollback_state.query_rules.append(dict(rule))
        payload = dict(rule)
        payload["dataSetId"] = new_id
        client.update_query_rule(payload)
        summary["query_rules_updated"] += 1

    # 3) Superset dataset mapping（无 update API：delete + sync）
    deleted = 0
    for old_id in sorted(old_domain_dataset_ids):
        page = client.query_superset_datasets({"dataSetId": old_id, "pageSize": 2000, "current": 1})
        items = _extract_list(page.get("list") if isinstance(page, dict) else None)
        for item in items:
            item_id = _to_int(item.get("id")) if isinstance(item, dict) else None
            if item_id is None:
                continue
            rollback_state.superset_sync_needed = True
            client.delete_superset_dataset(item_id)
            deleted += 1
    if deleted:
        client.sync_superset_datasets()
    # 再次确认旧 dataSetId 不再出现
    for old_id in sorted(old_domain_dataset_ids):
        page = client.query_superset_datasets({"dataSetId": old_id, "pageSize": 1, "current": 1})
        items = _extract_list(page.get("list") if isinstance(page, dict) else None)
        if items:
            raise RuntimeError(f"Superset dataset mapping 仍引用旧 dataSetId={old_id}，迁移失败")
    summary["superset_mappings_deleted"] = deleted

    # 4) domainId 迁移
    if old_domain_id != new_domain_id:
        canvases = client.list_canvases(old_domain_id)
        for canvas in canvases:
            if not isinstance(canvas, dict):
                continue
            rollback_state.canvases.append(dict(canvas))
            payload = {
                "id": canvas.get("id"),
                "domainId": new_domain_id,
                "type": canvas.get("type"),
                "config": canvas.get("config"),
            }
            client.create_or_update_canvas(payload)
            summary["canvases_updated"] += 1

        terms = client.list_terms()
        for term in terms:
            if not isinstance(term, dict):
                continue
            if _to_int(term.get("domainId")) != old_domain_id:
                continue
            rollback_state.terms.append(dict(term))
            payload = dict(term)
            payload["domainId"] = new_domain_id
            client.save_or_update_term(payload)
            summary["terms_updated"] += 1

        tag_objects = client.query_tag_objects({"domainId": old_domain_id})
        for tag_object in tag_objects:
            if not isinstance(tag_object, dict):
                continue
            rollback_state.tag_objects.append(dict(tag_object))
            payload = dict(tag_object)
            payload["domainId"] = new_domain_id
            client.update_tag_object(payload)
            summary["tag_objects_updated"] += 1

    return summary

