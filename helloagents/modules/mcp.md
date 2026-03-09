# 模块: mcp

## 职责
- 提供 FastMCP 服务
- 对工具调用进行 API Key 鉴权
- 提供清晰的 MCP 工具描述与参数说明

## 接口定义

### 工具: ping
简要介绍: 健康检查，确认 MCP 服务可用。
详细描述: 返回固定的 { status: ok} 用于探测连通性与鉴权是否通过。
参数: 无。
返回: {status: ok}。

### 工具: health
简要介绍: 返回 MCP 当前健康状态（包含 Supersonic 关键链路）。
详细描述: 执行 Supersonic 配置完整性、登录、域接口访问、数据库接口访问检查，返回结构化状态。
参数: 无。
返回:
- status: ok/degraded。
- checks.supersonic_login: Supersonic 登录状态。
- checks.supersonic_domain_api: Domain API 可访问性。
- checks.supersonic_database_access: 数据库接口可访问性。

### 工具: import_local(manifest_path: str, semantic_manifest_path: str, dbt_project_zip_path: str, overwrite_mode: str = "prompt", dataset_naming: list[dict] | None = None)
简要介绍: 从本地双清单与 dbt 项目 ZIP 导入 Supersonic。
详细描述: 读取双清单后，从 ZIP 中解析 `dbt_project.yml` 与 `profiles.yml`，然后登录 Supersonic 并导入。
参数:
- manifest_path: manifest.json 文件路径（仅本地）。
- semantic_manifest_path: semantic_manifest.json 文件路径（仅本地）。
- dbt_project_zip_path: dbt 项目 ZIP 文件路径（仅本地，需包含 `dbt_project.yml` 与 `profiles.yml`）。
- overwrite_mode: 覆盖模式（prompt/force/skip）。
- dataset_naming: 数据集命名（必须由调用方提供）。每项包含：
  - root_model_biz_name: 与 `dataset_plan[].root_model_biz_name` 一致
  - name: 数据集展示名（语义化，供大模型理解）
  - biz_name: 数据集 bizName（SQL 标识符，供大模型写 SQL）
  - description: 可选
注意事项: 仅支持本地路径，URL 请使用 import_remote。需要配置 MF2S2_SUPERSONIC_BASE_URL 与登录账号密码。会严格校验 manifest.json（dbt manifest，未知字段将直接报错）与 semantic_manifest.json（默认允许额外字段）。manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。可通过 MF2S2_DBT_MANIFEST_SCHEMA_PATH 指定本地 schema。落盘前会执行导入前严格预校验（阻断重名、名称清洗、identifier 跳过、指标归属不确定等可能导致信息丢失/导入不全的问题）；预校验失败会直接报错退出，错误文本会包含具体的 `file/path/original/normalized/illegal_chars/hint` 信息，并在 ToolError 末尾附带 `MF2S2_VALIDATION_ERRORS=...` 的结构化 JSON 供调用方大模型修正输入。覆盖写入成功后若检测到覆盖前 domain/dataset ID 发生变化，会自动迁移 Supersonic 内对旧 ID 的引用（Agent.dataSetIds、QueryRule.dataSetId、Superset dataset mapping；若 domainId 变化则同步迁移 Canvas/Term/TagObject 的 domainId）；任一步骤失败会整体失败退出并尝试回退（回退快照可能不是 dbt manifest，将自动使用宽松解析恢复）。导入完成后会从 Supersonic 导出 manifest.json 与 semantic_manifest.json 并逐一对比，若不一致将报错并终止。
补充: 若 `dataset_naming` 缺失或为空，会返回 `status=dataset_naming_required` 与 `dataset_plan`（包含 root_model_biz_name 与该数据集包含的模型列表），调用方需补齐命名后再次调用。

### 工具: import_remote(manifest_url: str, semantic_manifest_url: str, dbt_project_zip_url: str, design_doc_url: str, dataset_naming: list[dict] | None = None)
简要介绍: 下载双清单、dbt 项目 ZIP 与指标体系设计文档并导入 Supersonic。
详细描述: 下载并归档双清单、dbt 项目 ZIP 与设计文档，解析 ZIP 后登录 Supersonic 执行导入。
参数:
- manifest_url: manifest.json 的 URL（http/https）。
- semantic_manifest_url: semantic_manifest.json 的 URL（http/https）。
- dbt_project_zip_url: dbt 项目 ZIP 的 URL（http/https，需包含 `dbt_project.yml` 与 `profiles.yml`）。
- dbt_project_zip_url: dbt 项目 ZIP 的 URL（http/https，需包含 `dbt_project.yml` 与 `profiles.yml`）。
- design_doc_url: 指标体系设计文档的 URL（http/https）。
- dataset_naming: 数据集命名（同 import_local.dataset_naming）。
注意事项: 归档目录可通过 MF2S2_INBOX_DIR 指定。会严格校验 manifest.json（dbt manifest，未知字段将直接报错）与 semantic_manifest.json（默认允许额外字段）。manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。可通过 MF2S2_DBT_MANIFEST_SCHEMA_PATH 指定本地 schema。落盘前会执行导入前严格预校验（阻断重名、名称清洗、identifier 跳过、指标归属不确定等可能导致信息丢失/导入不全的问题）；预校验失败会直接报错退出，错误文本会包含具体的 `file/path/original/normalized/illegal_chars/hint` 信息，并在 ToolError 末尾附带 `MF2S2_VALIDATION_ERRORS=...` 的结构化 JSON 供调用方大模型修正输入。导入完成后会从 Supersonic 导出 manifest.json 与 semantic_manifest.json 并逐一对比，若不一致将报错并终止。

## 行为规范
- 使用 streamable-http 传输（FastMCP 	ransport=http）
- API Key 通过 Header 校验
- ZIP 需安全解压并以临时目录作为输入根
- 工具异常统一转为详细错误信息返回（包含请求/路径/建议）
- import_local/import_remote 失败时附带 Supersonic 健康快照（config/login/domain/database）
- import_local/import_remote 失败时附带 Supersonic 健康快照（config/login/domain/database）
- 工具 description 采用简要介绍 + 详细描述 + 流程/注意事项/示例分层格式
- 参数说明统一使用 Field(description=...)，保持中文可读性

## 依赖关系
- config
- metricflow
- mapping
- supersonic
- compare
