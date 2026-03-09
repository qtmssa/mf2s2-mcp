# 模块: supersonic

## 职责
- 封装 Supersonic API 调用
- 登录获取 JWT 并注入 Authorization
- 执行覆盖式导入与导出
- 在导入时维护模型关联（ModelRela），供 SQL 生成器拼接 JOIN
- 将 MetricFlow entities 映射到 `modelDetail.identifiers`（`type=primary/foreign`），用于模型编辑页回显“主键/外键”
- 将 `create_metric: true` 透传为 Supersonic `Measure.isCreateMetric`，依赖 Supersonic“快速创建指标”生成同名指标

## 接口定义
- `login(username, password)`
- `list_*` / `create_*` / `update_*` / `delete_*`
- `SupersonicImporter.import_project(project, *, dataset_naming=None)`
- `SupersonicExporter.export_project(output_dir, domain_name=None)`

## 行为规范
- App-Key 通过 Header 传递
- 指标路径可通过环境变量覆盖
- 登录接口使用 `/api/auth/user/login`
- 提供用户密码与数据库密码加密脚本
- 指标导入过程中若 `createMetric/updateMetric` 超时或异常：会按 `bizName/name` 进行幂等确认并有限重试，避免偶发超时导致整体导入失败
- 指标“按度量”回显兼容：对 `metricDefineType=MEASURE` 的指标，在导入时会基于 Supersonic 模型的真实 measures（`get_model_detail(modelId)` 返回）执行回填，确保 `metricDefineByMeasureParams.expr` 可在 `metricDefineByMeasureParams.measures[*].bizName` 中反查命中（Supersonic 前端“指标管理→表达式→按度量”首次进入即可回显）
- 主键/外键维度导入时：仅当实体/维度的 `expr` 为简单列名（如 `product_key`）才会作为“主键/外键”落盘；复合表达式（如拼接）不会被导入为主键/外键
- 模型编辑页“语义类型=主键/外键”的回显基于 `modelDetail.identifiers[]`（`Identify.fieldName` + `Identify.type`）；Supersonic 后端会基于 identifiers 自动生成对应维度（`Dimension.type=primary_key/foreign_key`，`bizName/expr=<列名>`，名称来自 `Identify.name`），因此维度管理也能看到中文名
- ModelRela 校验会调用 `ModelResp.getIdentifyType(joinCondition.leftField/rightField)`，该逻辑按 **Identify.fieldName** 匹配，因此 joinConditions 必须使用物理列名（而不是维度 bizName）
- 覆盖导入时：若 Supersonic 中出现同一模型下维度 `bizName` 重复（会导致接口 500 阻断导入），会按 manifest/semantic_manifest 推断的 expectedExpr 自动保留正确项并删除其余重复项
- 指标所属语义模型推断：优先使用 `metric_aggregation_params.semantic_model` 显式声明；否则按指标依赖的 `measure.name`/下游指标依赖反推，出现歧义或跨模型依赖则直接报错
- 回退恢复使用 Supersonic 导出快照时：优先使用 `supersonic_snapshot.json` 的 `datasets.dataSetModelConfigs` 映射指标→模型
- 数据集（Dataset）导入：按 ModelRela 的**方向性**拆分为多个数据集（允许共享维表，避免多个事实表因共享维表而被误合并到一个“宽表”导致字段对齐失败、甚至生成无 `ON` 的 JOIN）
  - 排除规则：`bizName=time_spine` 的语义模型不参与宽表数据集（time spine 属于 MetricFlow 的时间对齐内部对象，业务模型通常不会与其显式建模关联）
  - 方向性拆分直觉：`a -> b <- c` 不能视为一个可对齐宽表，应拆成 `[a,b]` 与 `[c,b]` 两个数据集（b 可被多个数据集共享）
  - 命名规则：MCP 调用方必须显式提供 `dataset_naming`（展示名 `name` + SQL 标识符 `biz_name` + 详尽 `description`），导入器不会再使用规则自动命名
    - description 约束：至少 50 字符，或同时包含“核心语义模型：...”与“关键指标：...”两项
  - 构建规则：每个数据集的 `dataSetDetail.dataSetModelConfigs[]` 仅包含该分量内的模型；且每个模型 config 只包含该模型自身的 `metrics/dimensions` id 列表（通过 `list_metrics/list_dimensions(modelId)` 获取）
  - 时序：必须在 ModelRela 落盘后再创建/更新数据集，否则无法基于“可连通群落”正确拆分
- ModelRela 导入：从 MetricFlow `entities(type=foreign)` 推断 LEFT JOIN，并与快照中的 `model_relas` 合并去重后落盘（避免快照存在时跳过推断导致 JOIN 缺失）
  - 规则: foreign entity 必须提供简单列名 `expr`；若匹配到多个主键模型（歧义）则阻断导入；若找不到主键模型则跳过该关联（但仍保留外键语义类型落盘）
- 画布关系同步：完成 ModelRela 落盘后，会同步更新 viewInfo 的 `config`，写入与 ModelRela 对应的边（`source/target=DATASOURCE-<modelId>`），确保「模型管理-画布」能展示模型间连线
  - 兼容策略：优先更新“画布当前实际在用”的 viewInfo（若仅 1 条则直接更新该条且不改 type）；支持 `type=modelEdgeRelation`（config 为边数组）与 `type=datasource`（config 为 `{nodes,edges}`）两种 schema
  - 质量策略：同步时会清理历史残留边（避免出现“有线但不可编辑”的幽灵关系）；并为 `modelEdgeRelation` 边补齐 `style.endArrow=true` 等关键字段（优先复用画布手工保存边的模板），确保连线具有方向性且可在界面中编辑

## 依赖关系
- `httpx`
