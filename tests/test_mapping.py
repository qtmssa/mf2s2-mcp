import json

from mf2s2.mapping import map_metric_req, map_profile_to_database


def test_map_profile_to_database() -> None:
    profile = {
        "target": "dev",
        "outputs": {
            "dev": {
                "type": "postgres",
                "host": "localhost",
                "port": 5432,
                "dbname": "demo",
                "schema": "public",
                "user": "demo",
                "password": "secret",
                "name": "demo",
            }
        },
    }
    mapped = map_profile_to_database(profile)
    assert mapped["name"] == "demo"
    assert mapped["database"] == "demo"
    assert mapped["url"] == "jdbc:postgresql://localhost:5432/demo"


def test_map_metric_req_simple() -> None:
    metric = {
        "name": "transactions",
        "type": "simple",
        "type_params": {"measure": "transactions"},
    }
    measures = {"transactions": {"name": "transactions", "agg": "SUM", "expr": "transactions"}}

    req = map_metric_req(metric, model_id=1, measures_by_name=measures)

    assert req["metricDefineType"] == "MEASURE"
    assert req["metricDefineByMeasureParams"]["expr"] == "transactions"
    assert json.loads(req["typeParamsJson"])["name"] == "transactions"
