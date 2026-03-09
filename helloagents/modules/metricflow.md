# 模块: metricflow

## 职责
- 读取 MetricFlow YAML 并解析指标定义
- 解析 manifest.json 与 semantic_manifest.json 并构建工程结构
- 严格校验 manifest.json 与 semantic_manifest.json 的 schema

## 接口定义
- `load_metricflow_metrics(path)` 返回 MetricFlow 指标列表
- `build_metricflow_project(manifest_path, semantic_manifest_path)` 返回工程解析结果

## 行为规范
- 仅解析 `metrics` 列表
- 无效条目自动跳过
- 解析 `semantic_manifest.json` 中的 `semantic_models` / `metrics` / `saved_queries` / `time_spines`
- 为每个条目补充 `_source_path` 用于导出还原
- `manifest.json` 仅接受 dbt-core `1.10.19` 生成的结构
- `metadata.dbt_schema_version` 必须为 `https://schemas.getdbt.com/dbt/manifest/v12.json`
- `semantic_manifest.json` 使用 `dbt_semantic_interfaces` 的 schema 校验（默认允许额外字段，即 `additionalProperties=true` 语义）
- 对 Supersonic 语义快照格式（常见特征：`semantic_models[].model` + 维度/度量含 `fieldName/isCreateMetric/bizName`）跳过严格 schema 校验

## 依赖关系
- `pyyaml`
- `jsonschema`
- `httpx`
