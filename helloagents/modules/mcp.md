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

### 工具: import_local(manifest_path: str, semantic_manifest_path: str)
简要介绍: 从本地 manifest.json 与 semantic_manifest.json 导入 Supersonic。
详细描述: 读取双清单后登录 Supersonic，解析语义模型、指标、saved_queries、time_spines 并执行导入。
参数:
- manifest_path: manifest.json 文件路径（仅本地）。
- semantic_manifest_path: semantic_manifest.json 文件路径（仅本地）。
注意事项: 仅支持本地路径，URL 请使用 import_remote。需要配置 MF2S2_SUPERSONIC_BASE_URL 与登录账号密码。会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错。manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。可通过 MF2S2_DBT_MANIFEST_SCHEMA_PATH 指定本地 schema。

### 工具: import_remote(manifest_url: str, semantic_manifest_url: str, design_doc_url: str)
简要介绍: 下载 manifest.json、semantic_manifest.json 与指标体系设计文档并导入 Supersonic。
详细描述: 下载并归档双清单与设计文档，解析双清单后登录 Supersonic 执行导入。
参数:
- manifest_url: manifest.json 的 URL（http/https）。
- semantic_manifest_url: semantic_manifest.json 的 URL（http/https）。
- design_doc_url: 指标体系设计文档的 URL（http/https）。
注意事项: 归档目录可通过 MF2S2_INBOX_DIR 指定。会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错。manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。可通过 MF2S2_DBT_MANIFEST_SCHEMA_PATH 指定本地 schema。

## 行为规范
- 使用 streamable-http 传输（FastMCP 	ransport=http）
- API Key 通过 Header 校验
- ZIP 需安全解压并以临时目录作为输入根
- 工具异常统一转为详细错误信息返回（包含请求/路径/建议）
- 工具 description 采用简要介绍 + 详细描述 + 流程/注意事项/示例分层格式
- 参数说明统一使用 Field(description=...)，保持中文可读性

## 依赖关系
- config
- metricflow
- mapping
- supersonic
- compare
