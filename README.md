# mf2s2

将 MetricFlow 指标定义转换并导入 Supersonic 的工具，提供 CLI 与 MCP 服务两种入口。

## 目录结构

```
.
├── .evn.example       # 环境变量示例
├── .env               # 运行时环境变量
├── examples/          # 使用示例
├── metricflow/        # MetricFlow 样例来源（仓库已有）
├── src/mf2s2/         # 代码
└── tests/             # 单元测试
```

## 环境要求

- Python 3.12.9
- pip + venv

## 安装

```bash
python -m venv venv
./venv/Scripts/activate
pip install -e ".[dev]"
```

## 环境变量

程序启动时会自动读取项目根目录的 `.env` 文件，本机环境变量可覆盖 `.env` 中的值。
与 Supersonic 交互时会强制登录，请确保提供用户名和密码。

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `MF2S2_HOST` | MCP 服务绑定地址 | `127.0.0.1` |
| `MF2S2_PORT` | MCP 服务端口 | `8000` |
| `MF2S2_MCP_PATH` | MCP HTTP 路径 | `/mcp` |
| `MF2S2_SUPERSONIC_BASE_URL` | Supersonic API 基地址 | 空 |
| `MF2S2_SUPERSONIC_METRIC_PATH` | 指标 API 路径 | `/api/v1/metric/` |
| `MF2S2_SUPERSONIC_LOGIN_KEY` | 登录密码加密密钥（AES-ECB，前端一致） | `supersonic@2024` |
| `MF2S2_SUPERSONIC_DB_HEX_KEY` | 数据库密码加密密钥（Hex） | `9f86...a08` |
| `MF2S2_DBT_TARGET` | 覆盖 profiles.yml 的 target（可选） | 空 |
| `MF2S2_SUPERSONIC_USERNAME` | Supersonic 登录用户名 | 空 |
| `MF2S2_SUPERSONIC_PASSWORD` | Supersonic 登录密码（明文，代码会按前端规则加密） | 空 |
| `MF2S2_API_KEY` | MCP API Key | 空 |
| `MF2S2_API_KEY_HEADER` | MCP API Key 头名称 | `x-api-key` |
| `MF2S2_TIMEOUT_S` | HTTP 超时秒数 | `30` |
| `MF2S2_DBT_MANIFEST_SCHEMA_PATH` | 本地 manifest schema 路径（可选，用于固定/离线校验） | 空 |
| `MF2S2_TEMP_DIR` | 临时目录（可选） | 空 |
| `MF2S2_INBOX_DIR` | 远程文件归档目录 | `./mf2s2_inbox` |

示例见 `.evn.example`。

## 使用

### CLI

```bash
mf2s2 convert --metricflow-path "metricflow/examples/models/sales_model/metrics.yml"
mf2s2 import --metricflow-path "metricflow/examples/models/sales_model/metrics.yml"
```

### MCP 服务

```bash
mf2s2 serve
```

服务使用 FastMCP 的 `streamable-http` 传输（FastMCP 中对应 `transport="http"`）。鉴权使用 API Key，Header 由 `MF2S2_API_KEY_HEADER` 指定。

#### MCP 工具

##### `ping`
简要介绍: 健康检查，确认 MCP 服务可用。
详细描述: 返回固定的 `{"status": "ok"}` 用于探测连通性与鉴权是否通过。
流程: 1) 通过 API Key 鉴权（如配置） 2) 返回健康状态。
注意事项: 仅用于连通性检查，不包含业务校验。
参数: 无。
示例: `ping`

##### `import_local(manifest_path, semantic_manifest_path)`
简要介绍: 从本地 manifest.json 与 semantic_manifest.json 导入 Supersonic。
详细描述: 读取 manifest.json 与 semantic_manifest.json 后登录 Supersonic，解析语义模型、指标、saved_queries、time_spines 并执行导入，返回导入汇总。
流程: 1) 检查 Supersonic 配置 2) 登录 3) 读取双清单 4) 导入并返回 summary。
注意事项: 仅支持本地文件路径，不支持 URL；会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错；manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。
参数:
- `manifest_path`: manifest.json 文件路径。示例: `target/manifest.json`。
- `semantic_manifest_path`: semantic_manifest.json 文件路径。示例: `target/semantic_manifest.json`。
示例: `import_local` + `manifest_path=target/manifest.json` + `semantic_manifest_path=target/semantic_manifest.json`

##### `import_remote(manifest_url, semantic_manifest_url, design_doc_url)`
简要介绍: 下载 manifest.json、semantic_manifest.json 与指标体系设计文档并导入 Supersonic。
详细描述: 下载并归档双清单与设计文档，解析双清单后登录 Supersonic 执行导入。
流程: 1) 下载并归档 2) 登录并导入。
注意事项: 归档目录可通过 `MF2S2_INBOX_DIR` 指定；会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错；manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）。
参数:
- `manifest_url`: manifest.json 的 URL（http/https）。
- `semantic_manifest_url`: semantic_manifest.json 的 URL（http/https）。
- `design_doc_url`: 指标体系设计文档的 URL（http/https）。
示例: `import_remote` + `manifest_url=https://.../manifest.json` + `semantic_manifest_url=https://.../semantic_manifest.json` + `design_doc_url=https://.../design_doc.pdf`

## MetricFlow 样例

当前样例来源以 `metricflow/examples/...` 为准。
