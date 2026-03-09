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
- `agg_time_dimension` 写入 Supersonic Metric 的 `ext`（用于指标侧透传与持久化）
- bizName 统一使用 `biz_name()` 规范化
- 显示名（维度/度量/指标）会将空格压缩为 `_`，避免生成中间 SQL 时因空格导致语法错误
- 对 Supersonic 导出快照（measure 含 `fieldName/isCreateMetric/bizName` 等字段）的 semantic_model：在构建 ProjectGraph 时优先使用 `semantic_model.model`（modelBizName）作为稳定标识，避免展示名（含中文）导致回退恢复不一致

## 依赖关系
- `metricflow.manifest`
