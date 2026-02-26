# 模块: mapping

## 职责
- 构建 MetricFlow 工程的 ProjectGraph 中间层
- 将 MetricFlow 概念映射为 Supersonic API 所需载荷

## 接口定义
- `build_project_graph(project)`
- `map_profile_to_database(profile)`
- `map_domain_req(project)`
- `map_model_req(...)`
- `map_metric_req(...)`

## 行为规范
- 基于 `semantic_models` 聚合 entities/measures/dimensions
- `metricflow_project` 与 `semantic_model` 通过 `ext` 保存以支持导出还原
- bizName 统一使用 `biz_name()` 规范化

## 依赖关系
- `metricflow.manifest`
