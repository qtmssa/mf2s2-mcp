from __future__ import annotations

from typing import Any

import pytest

from mf2s2.supersonic.ref_migration import (
    ReferenceRollbackState,
    migrate_supersonic_references,
)


class DummySupersonic:
    def __init__(self) -> None:
        self.agents: list[dict[str, Any]] = []
        self.updated_agents: list[dict[str, Any]] = []

        self.query_rules: list[dict[str, Any]] = []
        self.updated_rules: list[dict[str, Any]] = []

        self.canvases_by_domain: dict[int, list[dict[str, Any]]] = {}
        self.updated_canvases: list[dict[str, Any]] = []

        self.terms: list[dict[str, Any]] = []
        self.saved_terms: list[dict[str, Any]] = []

        self.tag_objects_by_domain: dict[int, list[dict[str, Any]]] = {}
        self.updated_tag_objects: list[dict[str, Any]] = []

        self.superset_items_by_dataset: dict[int, list[dict[str, Any]]] = {}
        self.deleted_superset_ids: list[int] = []
        self.synced: int = 0

    def list_agents(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.agents]

    def update_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.updated_agents.append(dict(payload))
        return dict(payload)

    def query_query_rules(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        wanted = set(int(v) for v in (payload.get("dataSetIds") or []))
        return [dict(item) for item in self.query_rules if int(item.get("dataSetId") or 0) in wanted]

    def update_query_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.updated_rules.append(dict(payload))
        return dict(payload)

    def query_superset_datasets(self, payload: dict[str, Any]) -> dict[str, Any]:
        ds_id = int(payload.get("dataSetId") or 0)
        items = [dict(item) for item in self.superset_items_by_dataset.get(ds_id, [])]
        return {"list": items, "total": len(items)}

    def delete_superset_dataset(self, item_id: int) -> None:
        self.deleted_superset_ids.append(int(item_id))
        for ds_id, items in list(self.superset_items_by_dataset.items()):
            self.superset_items_by_dataset[ds_id] = [item for item in items if int(item.get("id") or 0) != item_id]

    def sync_superset_datasets(self) -> dict[str, Any]:
        self.synced += 1
        return {"success": True}

    def list_canvases(self, domain_id: int) -> list[dict[str, Any]]:
        return [dict(item) for item in self.canvases_by_domain.get(int(domain_id), [])]

    def create_or_update_canvas(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.updated_canvases.append(dict(payload))
        return dict(payload)

    def list_terms(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.terms]

    def save_or_update_term(self, payload: dict[str, Any]) -> bool:
        self.saved_terms.append(dict(payload))
        return True

    def query_tag_objects(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        domain_id = int(payload.get("domainId") or 0)
        return [dict(item) for item in self.tag_objects_by_domain.get(domain_id, [])]

    def update_tag_object(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.updated_tag_objects.append(dict(payload))
        return dict(payload)


def test_migrate_updates_agents_and_query_rules() -> None:
    client = DummySupersonic()
    client.agents = [{"id": 1, "name": "a1", "dataSetIds": [11, 22]}]
    client.query_rules = [{"id": 10, "name": "r1", "dataSetId": 11}]

    state = ReferenceRollbackState()
    result = migrate_supersonic_references(  # type: ignore[arg-type]
        client,
        old_domain_id=100,
        new_domain_id=100,
        old_domain_dataset_ids={11, 22},
        dataset_id_map={11: 111, 22: 22},
        rollback_state=state,
    )

    assert result["agents_updated"] == 1
    assert client.updated_agents[0]["dataSetIds"] == [111, 22]
    assert result["query_rules_updated"] == 1
    assert client.updated_rules[0]["dataSetId"] == 111
    assert state.agents and state.query_rules


def test_migrate_updates_domain_references() -> None:
    client = DummySupersonic()
    client.canvases_by_domain = {10: [{"id": 7, "domainId": 10, "type": "X", "config": {"k": "v"}}]}
    client.terms = [{"id": 1, "domainId": 10, "name": "t1"}]
    client.tag_objects_by_domain = {10: [{"id": 2, "domainId": 10, "name": "o1"}]}

    state = ReferenceRollbackState()
    result = migrate_supersonic_references(  # type: ignore[arg-type]
        client,
        old_domain_id=10,
        new_domain_id=20,
        old_domain_dataset_ids=set(),
        dataset_id_map={},
        rollback_state=state,
    )

    assert result["canvases_updated"] == 1
    assert client.updated_canvases[0]["domainId"] == 20
    assert result["terms_updated"] == 1
    assert client.saved_terms[0]["domainId"] == 20
    assert result["tag_objects_updated"] == 1
    assert client.updated_tag_objects[0]["domainId"] == 20


def test_migrate_fails_when_agent_references_unmapped_old_dataset() -> None:
    client = DummySupersonic()
    client.agents = [{"id": 1, "name": "a1", "dataSetIds": [11]}]

    state = ReferenceRollbackState()
    with pytest.raises(RuntimeError):
        migrate_supersonic_references(  # type: ignore[arg-type]
            client,
            old_domain_id=1,
            new_domain_id=1,
            old_domain_dataset_ids={11},
            dataset_id_map={},
            rollback_state=state,
        )

