# 变更日志

## [Unreleased]

### 变更
- **[MetricFlow]**: 严格校验 manifest.json 与 semantic_manifest.json，未知字段直接报错并支持本地 schema 覆盖
  - 影响: `src/mf2s2/metricflow/validation.py`, `src/mf2s2/metricflow/manifest.py`, `src/mf2s2/metricflow/loader.py`, `src/mf2s2/metricflow/schemas/dbt/manifest/v12.json`, `pyproject.toml`, `README.md`, `.env`, `.evn.example`, `tests/test_metricflow_project.py`
- **[MetricFlow]**: 补齐 dbt manifest 与 semantic_manifest 严格校验的兼容字段（metric_aggregation_params、cumulative.metric、可空字段）
  - 影响: `src/mf2s2/metricflow/validation.py`
- **[MCP]**: import_local/import_remote 导入后导出 manifest.json 与 semantic_manifest.json 并逐一对比，确保导入完整性
  - 影响: `src/mf2s2/mcp_server.py`, `src/mf2s2/compare.py`, `src/mf2s2/supersonic/exporter.py`, `tests/test_exporter.py`, `README.md`, `helloagents/modules/mcp.md`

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
- **[MCP]**: 新增 `health` 工具，返回 Supersonic 登录、Domain API、Database API 健康状态
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mcp_server.py`, `tests/test_mcp_health.py`, `README.md`, `helloagents/modules/mcp.md`
- **[CLI]**: `serve` 启动前新增 Supersonic 预检（登录 + API 可访问性），校验失败直接退出
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/cli.py`, `tests/test_cli.py`, `README.md`, `helloagents/modules/cli.md`
- **[数据库]**: 创建/更新数据库配置时加密密码并增强去重匹配（schema 缺失时按 host/user/db 复用）
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/client.py`, `src/mf2s2/supersonic/importer.py`, `src/mf2s2/mcp_server.py`, `src/mf2s2/cli.py`
- **[配置]**: 支持通过 MF2S2_DBT_TARGET 覆盖 profiles.yml 的 target
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/config.py`, `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/client.py`, `src/mf2s2/supersonic/importer.py`, `.env`, `.evn.example`, `README.md`
- **[映射]**: 模型载荷补齐数据库名/表名/默认下钻维度并支持显示名优先策略
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/mapping.py`, `src/mf2s2/supersonic/importer.py`, `_tmp_create_models.py`, `_tmp_debug_metrics.py`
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
- **[Supersonic]**: 统一处理 API code 非 200 的错误响应
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/client.py`
- **[依赖]**: 添加 pycryptodome 以支持 Crypto.Cipher 导入
  - 类型: 微调（无方案包）
  - 文件: `pyproject.toml:11-15`
- **[导入导出]**: 规避空 measure 名称导致的类型不匹配
  - 类型: 微调（无方案包）
  - 文件: `src/mf2s2/supersonic/importer.py:201-204`

### 微调
- **[配置]**: 调整环境变量样例与运行时文件位置
  - 类型: 微调（无方案包）
  - 文件: .evn.example:1-8, .env:1-8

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

