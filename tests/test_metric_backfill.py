from __future__ import annotations

from mf2s2.supersonic.metric_backfill import backfill_metric_define_by_measure


def test_backfill_metric_define_by_measure_updates_expr_and_measure_biz_name() -> None:
    model_measures = [
        {
            "name": "销售金额总和",
            "bizName": "fact_internet_sales_sales_amount",
            "alias": "sales_amount",
            "fieldName": "sales_amount",
            "expr": "sales_amount",
            "agg": "sum",
            "isCreateMetric": 0,
        }
    ]
    metric = {
        "id": 1944,
        "bizName": "total_sales_amount",
        "modelId": 467,
        "metricDefineType": "MEASURE",
        "metricDefineByMeasureParams": {
            "expr": "sales_amount",
            "measures": [
                {
                    "name": "sales_amount",
                    "bizName": "sales_amount",
                    "agg": "sum",
                    "expr": "sales_amount",
                    "alias": None,
                    "fieldName": "sales_amount",
                    "isCreateMetric": 0,
                }
            ],
        },
    }

    patched, changed, issues = backfill_metric_define_by_measure(metric, model_measures=model_measures)
    assert issues == []
    assert changed is True
    params = patched["metricDefineByMeasureParams"]
    assert params["expr"] == "fact_internet_sales_sales_amount"
    assert params["measures"][0]["bizName"] == "fact_internet_sales_sales_amount"
    assert params["measures"][0]["alias"] == "sales_amount"


def test_backfill_metric_define_by_measure_forces_single_measure_expr_to_biz_name() -> None:
    model_measures = [
        {
            "name": "平均单价",
            "bizName": "fact_internet_sales_unit_price_avg",
            "alias": "unit_price_avg",
            "fieldName": "unit_price",
            "expr": "unit_price",
            "agg": "average",
            "isCreateMetric": 0,
        }
    ]
    metric = {
        "id": 1950,
        "bizName": "average_unit_price",
        "modelId": 467,
        "metricDefineType": "MEASURE",
        "metricDefineByMeasureParams": {
            # 历史错误：expr 写成字段名 unit_price，而不是 measure.bizName
            "expr": "unit_price",
            "measures": [
                {
                    "name": "unit_price_avg",
                    "bizName": "unit_price_avg",
                    "agg": "average",
                    "expr": "unit_price",
                    "fieldName": "unit_price",
                    "alias": None,
                    "isCreateMetric": 0,
                }
            ],
        },
    }

    patched, changed, issues = backfill_metric_define_by_measure(metric, model_measures=model_measures)
    assert issues == []
    assert changed is True
    params = patched["metricDefineByMeasureParams"]
    assert params["expr"] == "fact_internet_sales_unit_price_avg"
    assert params["measures"][0]["bizName"] == "fact_internet_sales_unit_price_avg"
