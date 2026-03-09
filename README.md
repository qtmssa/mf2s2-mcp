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
`serve` 启动前会先执行 Supersonic 预检：校验登录是否成功，并调用受鉴权 API（`/api/semantic/domain/getDomainList`）验证可访问；任一步骤失败会直接报错退出。
预检过程会在控制台输出阶段日志（连接校验、登录成功、API 校验成功、服务启动地址）。
`serve` 启动前会先执行 Supersonic 预检：校验登录是否成功，并调用受鉴权 API（`/api/semantic/domain/getDomainList`）验证可访问；任一步骤失败会直接报错退出。
预检过程会在控制台输出阶段日志（连接校验、登录成功、API 校验成功、服务启动地址）。

#### MCP 工具

##### `ping`
简要介绍: 健康检查，确认 MCP 服务可用。
详细描述: 返回固定的 `{"status": "ok"}` 用于探测连通性与鉴权是否通过。
流程: 1) 通过 API Key 鉴权（如配置） 2) 返回健康状态。
注意事项: 仅用于连通性检查，不包含业务校验。
参数: 无。
示例: `ping`

##### `health`
简要介绍: 返回 MCP 当前健康状态（包含 Supersonic 关键链路）。
详细描述: 执行 Supersonic 配置完整性、登录、域接口访问、数据库接口访问检查，返回结构化状态。
流程: 1) 检查 Supersonic 必需配置 2) 尝试登录 3) 调用 Domain API 4) 调用 Database API。
注意事项: 该工具会真实访问 Supersonic；任一检查失败时 `status=degraded`。
参数: 无。
示例: `health`

##### `import_local(manifest_path, semantic_manifest_path, dbt_project_zip_path, overwrite_mode="prompt", dataset_naming=None)`
简要介绍: 从本地 manifest.json、semantic_manifest.json 与 dbt 项目 ZIP 导入 Supersonic。
详细描述: 读取双清单与 dbt 项目 ZIP 后登录 Supersonic，从 ZIP 中解析 `dbt_project.yml` 和 `profiles.yml`，并按覆盖模式执行导入。默认两阶段确认：检测已存在项目时先返回 `confirm_required`，需用户显式确认覆盖。
流程: 1) 检查 Supersonic 配置 2) 登录 3) 读取双清单 4) 解析 ZIP 中 `dbt_project.yml/profiles.yml` 5) 分层判定已存在项目（strong/medium/weak） 6) 根据覆盖模式确认/跳过/覆盖导入。
注意事项: 仅支持本地文件路径，不支持 URL；会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错；manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）；导入时会自动清理 Supersonic 不允许的名称字符（如中英文括号）；当进入非常规路径（如 identifier 同名跳过、名称清洗、分层探测回退弱匹配、回退快照宽松解析）会输出“⚠️ 非常规路径”告警；覆盖导入成功后若检测到覆盖前 domain/dataset 的 ID 发生变化，会自动迁移 Supersonic 内对旧 ID 的引用（Agent.dataSetIds、QueryRule.dataSetId、Superset dataset mapping；若 domainId 变化则同步迁移 Canvas/Term/TagObject 的 domainId；dataset 引用迁移优先按“数据集包含的语义模型集合签名”匹配）；任一步骤失败会整体失败退出并尝试回退；导入失败时会自动执行回退（覆盖导入恢复快照、新建导入清理新建域）；覆盖导入前快照会持久化保存到 `MF2S2_INBOX_DIR/_restore_snapshots/<project>/<timestamp>/`；导入完成后会从 Supersonic 导出 manifest.json 与 semantic_manifest.json 并与输入文件逐一对比，若不一致将报错并终止。若未提供 `dataset_naming`，会返回 `status=dataset_naming_required` 与 `dataset_plan`，调用方补齐命名后再次调用。
参数:
- `manifest_path`: manifest.json 文件路径。示例: `target/manifest.json`。
- `semantic_manifest_path`: semantic_manifest.json 文件路径。示例: `target/semantic_manifest.json`。
- `dbt_project_zip_path`: dbt 项目 ZIP 路径（仅本地路径，必须包含 `dbt_project.yml` 与 `profiles.yml`）。
- `overwrite_mode`: 覆盖模式，`prompt|force|skip`。默认 `prompt`。
  - `prompt`: 命中任一候选（strong/medium/weak）时返回确认信息（含候选列表与影响范围）。
  - `force`: 仅在 strong 匹配成立时允许自动覆盖；若仅命中 medium/weak 则拒绝并提示先 `prompt` 确认。
  - `skip`: 命中候选时直接跳过导入。
- `dataset_naming`: 数据集命名（必须由调用方提供）。每项包含 `root_model_biz_name/name/biz_name/description(可选)`。
示例: `import_local` + `manifest_path=target/manifest.json` + `semantic_manifest_path=target/semantic_manifest.json` + `dbt_project_zip_path=target/dbt_project.zip` + `overwrite_mode=prompt`

##### `import_remote(manifest_url, semantic_manifest_url, dbt_project_zip_url, design_doc_url, dataset_naming=None)`
简要介绍: 下载双清单、dbt 项目 ZIP 与指标体系设计文档并导入 Supersonic。
详细描述: 下载并归档双清单、dbt 项目 ZIP 与设计文档，从 ZIP 中解析 `dbt_project.yml` 和 `profiles.yml` 后登录 Supersonic 执行导入。
流程: 1) 下载并归档双清单/ZIP/设计文档 2) 登录并导入。
注意事项: 归档目录可通过 `MF2S2_INBOX_DIR` 指定；会严格校验 manifest.json 与 semantic_manifest.json，未知字段将直接报错；manifest.json 的 metadata.dbt_version 必须为 1.10.19，metadata.dbt_schema_version 必须为 https://schemas.getdbt.com/dbt/manifest/v12.json（dbt-core 1.10.19 对应 schema）；导入完成后会从 Supersonic 导出 manifest.json 与 semantic_manifest.json 并与输入文件逐一对比，若不一致将报错并终止。
参数:
- `manifest_url`: manifest.json 的 URL（http/https）。
- `semantic_manifest_url`: semantic_manifest.json 的 URL（http/https）。
- `dbt_project_zip_url`: dbt 项目 ZIP 的 URL（http/https，ZIP 内必须包含 `dbt_project.yml` 与 `profiles.yml`）。
- `dbt_project_zip_url`: dbt 项目 ZIP 的 URL（http/https，ZIP 内必须包含 `dbt_project.yml` 与 `profiles.yml`）。
- `design_doc_url`: 指标体系设计文档的 URL（http/https）。
- `dataset_naming`: 数据集命名（同 import_local.dataset_naming）。
示例: `import_remote` + `manifest_url=https://.../manifest.json` + `semantic_manifest_url=https://.../semantic_manifest.json` + `dbt_project_zip_url=https://.../dbt_project.zip` + `design_doc_url=https://.../design_doc.pdf`

##### `restore_project(project_name, snapshot_dir="", overwrite_mode="force")`
简要介绍: 使用本地恢复快照恢复某个项目的 Supersonic 配置。
详细描述: 默认按 `project_name` 自动选择最近一次恢复快照（`MF2S2_INBOX_DIR/_restore_snapshots/<project>/<timestamp>/`）并执行导入恢复；也可通过 `snapshot_dir` 指定具体快照目录。
流程: 1) 定位快照目录 2) 校验 manifest.json 与 semantic_manifest.json 3) 调用导入流程恢复。
注意事项: 仅恢复 Supersonic 配置，不回填业务数据库数据；若请求项目名与快照内项目名不一致，会输出“⚠️ 非常规路径”告警并按快照内容继续。
参数:
- `project_name`: 需要恢复的项目名。
- `snapshot_dir`: 快照目录（可选）。
- `overwrite_mode`: 覆盖模式，`prompt|force|skip`，默认 `force`。
示例: `restore_project` + `project_name=adventureworks_sales_analysis`

## MetricFlow 样例

当前样例来源以 `metricflow/examples/...` 为准。
