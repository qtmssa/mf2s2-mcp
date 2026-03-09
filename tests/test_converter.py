from pathlib import Path

from mf2s2.converter import convert_metrics
from mf2s2.metricflow import load_metricflow_metrics


def test_convert_metrics() -> None:
    fixture_path = Path(__file__).parent / "fixtures" / "metricflow_sample.yml"
    metrics = load_metricflow_metrics(fixture_path)
    payloads = convert_metrics(metrics)

    assert len(payloads) == 2
    assert payloads[0].name == "orders"
    assert payloads[0].expression == "orders"
    assert payloads[1].expression == "orders / visits"
