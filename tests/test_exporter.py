import json
from pathlib import Path

from mf2s2.supersonic.exporter import SupersonicExporter


class DummyClient:
    def list_domains(self) -> list[dict]:
        return [{"id": 1, "name": "demo", "bizName": "demo"}]

    def list_models(self, domain_id: int) -> list[dict]:
        semantic_model = {
            "name": "transactions",
            "description": "Transactions",
            "model": "ref('transactions')",
            "entities": [],
            "measures": [],
            "dimensions": [],
            "defaults": {},
            "_source_path": "models/sales_model/transactions.yml",
        }
        project_ext = {
            "dbt_project": {"name": "demo"},
            "profiles": {"demo": {"target": "dev", "outputs": {}}},
            "saved_queries": [
                {"name": "q1", "_source_path": "models/sales_model/saved_queries.yml"}
            ],
            "time_spines": [
                {
                    "name": "time_spine",
                    "time_spine": {"start": "2020-01-01", "end": "2020-01-02"},
                    "_source_path": "models/_models.yml",
                }
            ],
        }
        return [
            {
                "id": 10,
                "name": "transactions",
                "bizName": "transactions",
                "description": "Transactions",
                "ext": {
                    "metricflow": {"semantic_model": semantic_model},
                    "metricflow_project": project_ext,
                },
                "modelDetail": {"measures": [], "dimensions": []},
            }
        ]

    def list_metrics(self, model_id: int) -> list[dict]:
        payload = {
            "name": "transactions",
            "type": "simple",
            "type_params": {"measure": "transactions"},
            "_source_path": "models/sales_model/metrics.yml",
        }
        return [
            {
                "id": 501,
                "name": "交易数",
                "bizName": "transactions",
                "typeParamsJson": json.dumps(payload, ensure_ascii=False),
            }
        ]

    def list_dimensions(self, model_id: int) -> list[dict]:
        return [{"id": 701, "name": "日期", "bizName": "transactions__date_day"}]

    def list_datasets(self, domain_id: int) -> list[dict]:
        return [
            {
                "name": "demo_dataset",
                "bizName": "demo_dataset",
                "description": "demo",
                "alias": "demo_dataset",
                "queryConfig": {"detailTypeDefaultConfig": {}},
                "dataSetDetail": {
                    "dataSetModelConfigs": [
                        {
                            "id": 10,
                            "includesAll": True,
                            "metrics": [501],
                            "dimensions": [701],
                        }
                    ]
                },
            }
        ]

    def list_model_relas(self, domain_id: int) -> list[dict]:
        return [
            {
                "fromModelId": 10,
                "toModelId": 10,
                "joinType": "LEFT",
                "joinConditions": [
                    {
                        "leftField": "order_id",
                        "operator": "=",
                        "rightField": "order_id",
                    }
                ],
            }
        ]


def test_exporter_respects_source_paths(tmp_path: Path) -> None:
    exporter = SupersonicExporter(DummyClient())
    result = exporter.export_project(tmp_path)

    manifest_path = tmp_path / "manifest.json"
    semantic_path = tmp_path / "semantic_manifest.json"
    snapshot_path = tmp_path / "supersonic_snapshot.json"
    assert manifest_path.exists()
    assert semantic_path.exists()
    assert snapshot_path.exists()
    assert manifest_path in result.files
    assert semantic_path in result.files
    assert snapshot_path in result.files

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    semantic_payload = json.loads(semantic_path.read_text(encoding="utf-8"))
    semantic_models = payload.get("semantic_models") or []
    metrics = payload.get("metrics") or []
    saved_queries = payload.get("saved_queries") or []
    time_spines = payload.get("project_configuration", {}).get("time_spines") or []

    assert semantic_models
    assert metrics
    assert saved_queries
    assert time_spines

    assert all("_source_path" not in model for model in semantic_models)
    assert all("_source_path" not in metric for metric in metrics)
    assert all("_source_path" not in query for query in saved_queries)
    assert all("_source_path" not in item for item in time_spines)

    snapshot_payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert snapshot_payload.get("version") == 1
    assert snapshot_payload.get("datasets")
    assert snapshot_payload.get("model_relas")

    semantic_models = semantic_payload.get("semantic_models") or []
    metrics = semantic_payload.get("metrics") or []
    saved_queries = semantic_payload.get("saved_queries") or []
    time_spines = semantic_payload.get("project_configuration", {}).get("time_spines") or []

    assert semantic_models
    assert metrics
    assert saved_queries
    assert time_spines

    assert all("_source_path" not in model for model in semantic_models)
    assert all("_source_path" not in metric for metric in metrics)
    assert all("_source_path" not in query for query in saved_queries)
    assert all("_source_path" not in item for item in time_spines)
