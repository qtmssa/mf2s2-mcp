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
        return [{"typeParamsJson": json.dumps(payload, ensure_ascii=False)}]


def test_exporter_respects_source_paths(tmp_path: Path) -> None:
    exporter = SupersonicExporter(DummyClient())
    result = exporter.export_project(tmp_path)

    manifest_path = tmp_path / "manifest.json"
    assert manifest_path.exists()
    assert manifest_path in result.files

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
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
