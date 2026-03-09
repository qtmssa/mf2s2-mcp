# 模块: converter

## 职责
- 将 MetricFlow 指标转换为 Supersonic 载荷骨架

## 接口定义
- `convert_metric(metric)`
- `convert_metrics(metrics)`

## 行为规范
- 优先映射 `SIMPLE`、`ratio`、`derived`、`cumulative` 类型
- 未识别类型使用指标名作为表达式

## 依赖关系
- `metricflow`
