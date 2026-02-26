from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .metricflow import MetricFlowMetric


@dataclass(frozen=True)
class SupersonicMetricPayload:
    """Supersonic 指标载荷（骨架）。"""

    name: str
    label: str
    expression: str
    description: str | None
    metadata: dict[str, Any]

    def to_dict(self, include_metadata: bool = False) -> dict[str, Any]:
        payload = {
            "name": self.name,
            "label": self.label,
            "expression": self.expression,
            "description": self.description,
        }
        if include_metadata:
            payload["metadata"] = self.metadata
        return payload


def convert_metric(metric: MetricFlowMetric) -> SupersonicMetricPayload:
    """将单个 MetricFlow 指标转换为 Supersonic 载荷骨架。

    Args:
        metric: MetricFlow 指标定义。

    Returns:
        Supersonic 指标载荷。
    """

    metric_type = metric.metric_type.lower()
    expression = metric.name

    if metric_type == "simple":
        expression = str(metric.type_params.get("measure", metric.name))
    elif metric_type == "ratio":
        numerator = metric.type_params.get("numerator", "numerator")
        denominator = metric.type_params.get("denominator", "denominator")
        expression = f"{numerator} / {denominator}"
    elif metric_type == "derived":
        expression = str(metric.type_params.get("expr", metric.name))
    elif metric_type == "cumulative":
        expression = str(metric.type_params.get("measure", metric.name))

    metadata = {
        "metricflow_type": metric.metric_type,
        "type_params": metric.type_params,
        "filter": metric.metric_filter,
    }

    return SupersonicMetricPayload(
        name=metric.name,
        label=metric.label or metric.name,
        expression=expression,
        description=None,
        metadata=metadata,
    )


def convert_metrics(metrics: list[MetricFlowMetric]) -> list[SupersonicMetricPayload]:
    """批量转换 MetricFlow 指标。"""

    return [convert_metric(metric) for metric in metrics]
