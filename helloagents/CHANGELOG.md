# 变更日志

## [Unreleased]

### 变更
- **[MetricFlow]**: 严格校验 manifest.json 与 semantic_manifest.json，并支持本地 schema 覆盖（manifest.json 未知字段直接报错；semantic_manifest.json 默认允许额外字段）
  - 影响: `src/mf2s2/metricflow/validation.py`, `src/mf2s2/metricflow/manifest.py`, `src/mf2s2/metricflow/loader.py`, `src/mf2s2/metricflow/schemas/dbt/manifest/v12.json`, `pyproject.toml`, `README.md`, `.env`, `.evn.example`, `tests/test_metricflow_project.py`
- **[MetricFlow]**: 补齐 dbt manifest 与 semantic_manifest 严格校验的兼容字段（metric_aggregation_params、cumulative.metric、可空字段）
  - 影响: `src/mf2s2/metricflow/validation.py`
- **[MCP]**: import_local/import_remote 导入后导出 manifest.json 与 semantic_manifest.json 并逐一对比，确保导入完整性
  - 影响: `src/mf2s2/mcp_server.py`, `src/mf2s2/compare.py`, `src/mf2s2/supersonic/exporter.py`, `tests/test_exporter.py`, `README.md`, `helloagents/modules/mcp.md`
- **[MCP]**: import_local 覆盖写入后自动迁移 Supersonic 内对旧 domain/dataset ID 的引用（Agent/QueryRule/Superset mapping 等），迁移失败则整体失败并回退
  - 影响: `src/mf2s2/mcp_server.py`, `src/mf2s2/supersonic/client.py`, `src/mf2s2/supersonic/ref_migration.py`, `tests/test_supersonic_ref_migration.py`, `README.md`, `helloagents/modules/mcp.md`
- **[MCP]**: import_local/import_remote 强制要求调用方提供 `dataset_naming`（即使只生成 1 个数据集），缺失时返回 `status=dataset_naming_required` + `dataset_plan`（两阶段命名）；覆盖导入的 dataset 引用迁移改为按“数据集模型集合签名”映射，避免自定义 dataset.bizName 导致迁移失败
  - 影响: `src/mf2s2/mcp_server.py`, `src/mf2s2/import_validation.py`, `src/mf2s2/supersonic/importer.py`, `tests/test_mcp_remote_import.py`, `tests/test_import_validation.py`, `tests/test_importer.py`, `helloagents/modules/mcp.md`, `helloagents/modules/supersonic.md`, `helloagents/modules/import_validation.md`
- **[MCP]**: import_local/import_remote 的 `dataset_naming` 进一步强制要求提供详尽的 `description`（至少 50 字符，或包含“核心语义模型/关键指标”两项，用于后续匹配/选取与大模型理解）
  - 影响: `src/mf2s2/mcp_server.py`, `src/mf2s2/import_validation.py`, `tests/test_import_validation.py`, `helloagents/modules/mcp.md`, `helloagents/modules/import_validation.md`

### 修复
- **[Supersonic]**: createMetric 超时/异常后按 bizName/name 幂等确认并重试，降低偶发 ReadTimeout 导致的导入失败率
  - 影响: `src/mf2s2/supersonic/importer.py`
- **[Supersonic]**: 导入时基于 Supersonic 模型真实 measures 回填 `metricDefineType=MEASURE` 指标的 `expr/measures.bizName`，修复「指标管理→表达式→按度量」首次进入不回显
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_import_examples.py`, `helloagents/modules/supersonic.md`
- **[Supersonic]**: ModelRela 落盘改为“快照 + MetricFlow 推断”合并去重，避免快照存在时跳过推断导致 JOIN 关系缺失
  - 影响: `src/mf2s2/supersonic/importer.py`
- **[Supersonic]**: 主键/外键与 ModelRela 推断仅处理“简单列名”实体；foreign entity 必须提供 `expr`，且出现歧义匹配时直接阻断导入（避免将逻辑名误当物理字段、或把复合表达式误判为主键）
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_import_examples.py`
- **[MetricFlow]**: `build_metricflow_project` 合成 profiles 时自动写回 `dbt_project.profile`，避免仅提供 manifest.json/semantic_manifest.json 时导入器无法选中 profile
  - 影响: `src/mf2s2/metricflow/manifest.py`, `tests/test_import_examples.py`
- **[映射]**: 主键/外键语义类型通过 `modelDetail.identifiers` 导入（`bizName/fieldName`=物理列名，`name` 优先取 `label`），让模型编辑页可正确回显“主键/外键”，并触发 Supersonic 后端自动生成 `primary_key/foreign_key` 维度
  - 影响: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[导入]**: 覆盖导入前自动清理同一模型下重复的维度 `bizName`（按 manifest/semantic_manifest 推断 expectedExpr 保留项），修复 Supersonic 报 500 阻断导入
  - 影响: `src/mf2s2/supersonic/importer.py`
- **[Supersonic]**: 停止“手工创建主键/外键维度”（改由 `updateModel` 基于 `identifiers` 自动生成），避免把外键误落为普通维度导致模型编辑页无法显示“外键/主键”下拉选项
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`, `tests/test_import_examples.py`
- **[Supersonic]**: 导入 ModelRela 后同步更新「模型管理-画布」(viewInfo) 的 `type=datasource` 配置，自动生成模型之间的连线（nodes/edges），避免“关系已落盘但画布无边”
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_import_examples.py`
- **[Supersonic]**: 数据集导入改为按 ModelRela **方向性**拆分（允许共享维表，避免多个事实表因共享维表而误合并到一个宽表），并排除 `time_spine`；每个模型 config 仅包含该模型自身的维度/指标 ID，避免生成无 `ON` 的 JOIN
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`, `helloagents/modules/supersonic.md`
- **[Supersonic]**: 画布(viewInfo)关系同步改为“以 ModelRela 为准替换边配置 + 补齐 endArrow/style 模板”，修复导入关系在画布中“无方向/不可编辑”的问题
  - 影响: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`, `helloagents/modules/supersonic.md`
- **[回退恢复]**: 支持 Supersonic 导出快照的语义模型/度量字段（modelBizName、measure.expr/fieldName/bizName），确保覆盖导入失败时能最大化强一致回退
  - 影响: `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`
- **[MCP]**: import_local/import_remote 落盘前新增严格预校验，阻断重名/名称清洗/identifier 跳过/指标归属不确定等可能导致信息丢失或导入不全的问题，并返回 `MF2S2_VALIDATION_ERRORS` 结构化错误
  - 影响: `src/mf2s2/import_validation.py`, `src/mf2s2/mcp_server.py`, `tests/test_import_validation.py`, `helloagents/modules/mcp.md`, `helloagents/modules/import_validation.md`, `helloagents/modules/_index.md`
- **[import_validation]**: 新增外键声明与 ModelRela 推断预校验（`E_MISSING_FOREIGN_ENTITY` / `E_MODEL_RELA_UNRESOLVED`），让“未导入模型关联”问题在落盘前直接暴露给调用方
  - 影响: `src/mf2s2/import_validation.py`, `tests/test_import_validation.py`, `helloagents/modules/import_validation.md`

### 新增
- **[导入导出]**: 支持 MetricFlow ZIP 导入、Supersonic 覆盖写入与导出比对
  - 方案: [202602150039_mf2s2-import-export](archive/2026-02/202602150039_mf2s2-import-export/)
  - 影响: `src/mf2s2/metricflow/project.py`, `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `src/mf2s2/supersonic/exporter.py`, `src/mf2s2/compare.py`, `src/mf2s2/mcp_server.py`

### 微调
- **[MCP]**: import_local/import_remote 参数新增 dbt 项目 ZIP（本地路径/远程 URL），并从 ZIP 读取 `dbt_project.yml` 与 `profiles.yml` 注入数据库配置
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`, `tests/test_mcp_remote_import.py`, `README.md`, `helloagents/modules/mcp.md`
- **[MCP]**: import_local/import_remote 失败信息增加 Supersonic 健康快照（config/login/domain/database）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`, `helloagents/modules/mcp.md`
- **[CLI]**: `serve` 预检阶段增加控制台日志，显示 Supersonic 登录/API 校验与 MCP 启动地址
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/cli.py`, `tests/test_cli.py`, `README.md`, `helloagents/modules/cli.md`
- **[CLI]**: `serve` 支持 Ctrl+C 优雅退出（捕获 KeyboardInterrupt 并正常返回）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/cli.py`, `tests/test_cli.py`, `RUN.md`
- **[MCP]**: 新增 `health` 工具，返回 Supersonic 登录、Domain API、Database API 健康状态
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`, `tests/test_mcp_health.py`, `README.md`, `helloagents/modules/mcp.md`
- **[CLI]**: `serve` 启动前新增 Supersonic 预检（登录 + API 可访问性），校验失败直接退出
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/cli.py`, `tests/test_cli.py`, `README.md`, `helloagents/modules/cli.md`
- **[数据库]**: 创建/更新数据库配置时加密密码并增强去重匹配（schema 缺失时按 host/user/db 复用）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/client.py`, `src/mf2s2/supersonic/importer.py`, `src/mf2s2/mcp_server.py`, `src/mf2s2/cli.py`
- **[配置]**: 移除 `MF2S2_DBT_TARGET` 覆盖逻辑，完全遵从 dbt 项目（profiles.yml）中的 target
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/config.py`, `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/client.py`, `src/mf2s2/supersonic/importer.py`, `.env`, `.evn.example`, `README.md`
- **[映射]**: profiles.yml 支持多 profile：按 `dbt_project.yml` 的 `profile` 字段选择；数据库连接只读取 `outputs.<target>`，数据集名称/描述读取所选 profile 的 `label/description`
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `tests/test_mapping.py`
- **[映射]**: 模型载荷补齐数据库名/表名/默认下钻维度并支持显示名优先策略
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `_tmp_create_models.py`, `_tmp_debug_metrics.py`
- **[映射]**: 修复模型显示名变量复用导致 model.name 被最后一个字段 label 覆盖（导入后“产品维度表”误显示为“尺寸”）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[映射]**: 导入语义模型时优先使用 `node_relation.schema_name` 与 `node_relation.alias` 生成 Supersonic 的 schema/table（修复 public.dim_product 误指向）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[导入导出]**: `mf2s2_project` 扩展字段补齐 `project_configuration`，compare/export 支持对比与回写完整 project_configuration
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/metricflow/manifest.py`, `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/exporter.py`, `src/mf2s2/compare.py`, `tests/test_exporter.py`, `tests/test_compare.py`
- **[导入]**: dimension 的 `typeParams` 按 Supersonic 规范映射 `timeGranularity/isPrimary` 并对主时间维度使用 `partition_time`
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py`
- **[映射]**: 指标映射补齐 `cumulative`/`conversion` 的 METRIC 定义（保留原始 MetricFlow 载荷于 `typeParamsJson` 用于回写）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[导入]**: 指标归属语义模型解析补齐 cumulative/conversion 依赖解析（避免无法归属导致导入中止）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`
- **[MCP]**: 修复 import_local 注入 dbt ZIP 配置后构建 MetricFlowProject 缺少 project_configuration 导致导入直接失败
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`
- **[映射]**: Domain 显示名/描述支持从 `dbt_project.yml` 的 `vars.label/description`（并兼容 `vars.project_label/project_description`）读取
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[映射]**: Database 显示名/描述增加回退：当 output 缺失时使用 profiles.yml 顶层 `label/description`
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`
- **[配置]**: 移除 Supersonic App-Key 相关配置项
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/config.py`, `src/mf2s2/supersonic/client.py`, `src/mf2s2/cli.py`, `src/mf2s2/mcp_server.py`, `.env`, `.evn.example`, `README.md`
- **[MetricFlow]**: 接入官方解析器并对旧格式进行兼容性校验
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/metricflow/project.py`, `src/mf2s2/metricflow/loader.py`, `src/metricflow_semantic_interfaces`, `src/msi_pydantic_shim.py`, `pyproject.toml`
- **[MCP]**: 增强工具错误信息与输入校验
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`
- **[Supersonic]**: 增加用户密码加密脚本
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/encrypt_user_password.py`
- **[导出]**: 兼容模型缺失 modelDetail 的导出场景
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/exporter.py`
- **[对比]**: CompareIssue 路径序列化为字符串以便 JSON 输出
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/compare.py`
- **[MCP]**: 导出时按项目名选择 Domain 以避免误选默认域
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`
- **[导入]**: 模型创建后回查以补齐 model_id
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py`
- **[tools]**: 新增示例文件一键导入脚本（覆盖同名 domain）
  - 类型: 微调（无方案包）
  - 文件: `tools/import_examples_to_supersonic.py`
- **[Supersonic]**: 统一处理 API code 非 200 的错误响应
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/client.py`
- **[依赖]**: 添加 pycryptodome 以支持 Crypto.Cipher 导入
  - 类型: 微调（无方案包）
  - 文件: `pyproject.toml:11-15`
- **[导入导出]**: 规避空 measure 名称导致的类型不匹配
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py:201-204`
- **[映射]**: 将语义模型的 `agg_time_dimension` 透传并持久化到 Supersonic 指标的 `ext`
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `tests/test_mapping.py`, `helloagents/modules/mapping.md`

### 微调
- **[配置]**: 调整环境变量样例与运行时文件位置
  - 类型: 微调（无方案包）
  - 文件: .evn.example:1-8, .env:1-8
- **[导入]**: 导入主键/外键维度、推断创建模型关联（ModelRela），并保留 Supersonic“快速创建指标”生成的指标不被覆盖删除
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`, `helloagents/modules/supersonic.md`
  - 备注: 当同名字段同时存在于 dimensions 与 entities 时，主键/外键维度优先使用 entity 的 `label/display_name` 作为中文名
- **[映射]**: 维度/度量/指标显示名将空格压缩为 `_`，避免中间 SQL 生成失败
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `tests/test_mapping.py`, `helloagents/modules/mapping.md`
- **[校验]**: 导入前预校验错误输出补齐 file/字段路径/原始值/清洗后值/非法字符等细节，便于大模型定位修复
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/import_validation.py`, `tests/test_import_validation.py`, `helloagents/modules/mcp.md`
- **[MetricFlow]**: semantic_manifest.json 遇到 Supersonic 语义快照格式时跳过严格 schema 校验，避免 `model` 等字段被判定为未知
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/metricflow/validation.py`, `tests/test_metricflow_validation.py`, `helloagents/modules/metricflow.md`
- **[Supersonic]**: 指标所属语义模型推断仅使用 `measure.name`，并在歧义/跨模型依赖/引用不一致时直接报错提示调用方补充声明
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py`, `tests/test_importer.py`, `helloagents/modules/supersonic.md`
- **[MCP]**: 覆盖导入失败触发回退时，若回退快照不是 dbt manifest 则自动采用宽松解析恢复，避免误导性 dbt_version 告警
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`, `tests/test_mcp_remote_import.py`
- **[校验]**: 导入前新增 Supersonic Database 配置长度预校验（varchar(255)）并在落盘失败时输出字段长度摘要
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/import_validation.py`, `src/mf2s2/supersonic/client.py`, `tests/test_import_validation.py`, `helloagents/modules/import_validation.md`

## [1.0.0] - 2026-02-24

### 变更
- **[MCP]**: import_local/import_remote 改为双清单输入并统一导入流程
  - 方案: [202602240006_mcp-import-remote-semantic](archive/2026-02/202602240006_mcp-import-remote-semantic/)

### 移除
- **[MetricFlow]**: 移除 load_metricflow_project，改为双清单解析入口
  - 方案: [202602240006_mcp-import-remote-semantic](archive/2026-02/202602240006_mcp-import-remote-semantic/)

## [0.3.0] - 2026-02-21

### 变更
- **[MCP]**: 远程导入改为 URL 直下文件，新增归档目录并重命名工具为 import_remote/import_remote_v
  - 方案: [202602210922_remote-import-files](archive/2026-02/202602210922_remote-import-files/)
  - 决策: remote-import-files#D001(归档目录与项目/版本提取策略)

## [0.2.0] - 2026-02-18

### 新增
- **[tools]**: 新增 MetricFlow ZIP 打包与安全解压工具，供客户端生成可导入的 base64 ZIP
  - 方案: [202602180000_metricflow-zip](archive/2026-02/202602180000_metricflow-zip/)

## [0.1.1] - 2026-02-17

### 变更
- **[MCP]**: 补充 MCP 工具分层中文说明与参数描述，并同步文档
  - 方案: [202602170812_mcp-tool-docs](archive/2026-02/202602170812_mcp-tool-docs/)

## [0.1.0] - 2026-02-14

### 新增
- **[项目骨架]**: 初始化 mf2s2 Python 项目结构与 MCP/CLI 骨架
  - 方案: [202602142146_bootstrap-mf2s2](archive/2026-02/202602142146_bootstrap-mf2s2/)
  - 决策: bootstrap-mf2s2#D001(采用 FastMCP + streamable-http)

## [X.Y.Z] - YYYY-MM-DD

### 新增
- **[{模块名}]**: {变更描述}
  - 方案: [{YYYYMMDDHHMM}_{feature}](archive/{YYYY-MM}/{YYYYMMDDHHMM}_{feature}/)
  - 决策: {feature}#D001({决策摘要})

### 修复
- **[{模块名}]**: {修复描述}
  - 方案: [{YYYYMMDDHHMM}_{fix}](archive/{YYYY-MM}/{YYYYMMDDHHMM}_{fix}/)

### 微调
- **[{模块名}]**: {微调描述}
  - 类型: 微调（无方案包）
  - 文件: {文件路径}:{行号范围}

### 回滚
- **[{模块名}]**: 回滚至 {版本/提交}
  - 原因: {回滚原因}
  - 方案: [{原方案包}](archive/{YYYY-MM}/{原方案包}/)

