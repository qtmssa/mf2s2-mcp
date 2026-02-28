from __future__ import annotations

from pathlib import Path

from mf2s2.metricflow.manifest import MetricFlowProject
from mf2s2.supersonic.importer import (
    SupersonicImporter,
    _build_dataset_model_configs,
    _extract_dataset_model_config_ids,
    _has_invalid_dataset_model_configs,
)


class _DummyClient:
    pass


def test_match_database_reuses_same_host_port_database() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    expected = {
        "type": "postgresql",
        "host": "127.0.0.1",
        "port": "5432",
        "database": "adventureworks",
        "schema": "public",
        "username": "new_user",
    }
    databases = [
        {
            "id": 101,
            "type": "postgresql",
            "host": "127.0.0.1",
            "port": 5432,
            "database": "adventureworks",
            "schema": "public",
            "username": "old_user",
        }
    ]
    matched = importer._match_database(databases, expected)
    assert matched is not None
    assert matched.get("id") == 101


def test_match_database_reuses_by_name_when_connection_fields_missing() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    expected = {
        "type": "postgresql",
        "name": "mf_tutorial_project",
        "database": "",
        "host": "",
        "port": "",
    }
    databases = [
        {"id": 201, "type": "postgresql", "name": "mf_tutorial_project"},
        {"id": 202, "type": "postgresql", "name": "other"},
    ]
    matched = importer._match_database(databases, expected)
    assert matched is not None
    assert matched.get("id") == 201


def test_build_dataset_model_configs_contains_model_id() -> None:
    configs = _build_dataset_model_configs(
        model_ids=[12, 13],
        metric_ids={101, 102},
        dimension_ids={201},
    )
    assert len(configs) == 2
    assert configs[0]["id"] == 12
    assert configs[1]["id"] == 13
    assert configs[0]["includesAll"] is True
    assert configs[0]["metrics"] == [101, 102]
    assert configs[0]["dimensions"] == [201]


def test_has_invalid_dataset_model_configs_detects_missing_id() -> None:
    dirty = {
        "id": 26,
        "dataSetDetail": {
            "dataSetModelConfigs": [
                {
                    "includesAll": True,
                    "metrics": [1],
                    "dimensions": [2],
                }
            ]
        },
    }
    assert _has_invalid_dataset_model_configs(dirty) is True


def test_extract_dataset_model_config_ids_supports_id_and_model_id() -> None:
    payload = {
        "dataSetDetail": {
            "dataSetModelConfigs": [
                {"id": 10, "includesAll": True},
                {"modelId": "11", "includesAll": True},
                {"id": None, "modelId": None},
            ]
        }
    }
    assert _extract_dataset_model_config_ids(payload) == [10, 11]
    assert _has_invalid_dataset_model_configs(payload) is True


def test_import_project_fails_when_metric_model_unresolved() -> None:
    importer = SupersonicImporter(_DummyClient())  # type: ignore[arg-type]
    project = MetricFlowProject(
        root=Path("."),
        name="demo",
        dbt_project={"name": "demo"},
        profiles={},
        semantic_models=[
            {
                "name": "orders",
                "model": "ref('orders')",
                "entities": [],
                "measures": [],
                "dimensions": [],
                "defaults": {},
            }
        ],
        metrics=[
            {
                "name": "broken_metric",
                "type": "derived",
                "type_params": {"metrics": [{"name": "missing_ref"}]},
            }
        ],
        saved_queries=[],
        time_spines=[],
        source_files=[],
    )

    try:
        importer.import_project(project)
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "broken_metric" in str(exc)
