# RUNBOOK.md

## 适用范围
- `mf2s2-mcp` 是将 MetricFlow/dbt 产物转换并导入 Supersonic 的桥接项目，既提供 CLI，也提供 FastMCP 服务。（状态: 已验证，来源: mf2s2-mcp/README.md；mf2s2-mcp/CURRENT_STATE.md）
- 本手册只覆盖本地最小排障与自检路径，不替代导入链路的业务说明与需求索引。（状态: 已验证，来源: AI_CONVENTIONS.md）

## 关键入口
- `bash scripts/doctor.sh`：检查 Python、`uv`、关键目录、`.evn.example` 和 Supersonic 相关环境变量提示。（状态: 已验证，来源: 本次第 3 阶段新增脚本；2026-03-17 当前环境执行通过）
- `bash scripts/smoke.sh`：默认通过 `uv` 携带开发依赖执行 `tests/test_config.py`，确认配置装配链最小可用。（状态: 已验证，来源: 本次第 3 阶段新增脚本；2026-03-17 当前环境执行通过，`2 passed`）
- `mf2s2` / `mf2s2 serve`：启动 FastMCP 服务，并在启动前做 Supersonic 预检。（状态: 未验证，来源: mf2s2-mcp/README.md）
- `mf2s2 convert ...` / `mf2s2 import ...`：执行转换与导入。（状态: 未验证，来源: mf2s2-mcp/README.md）

## 最小排障顺序
1. 先执行 `bash scripts/doctor.sh`，确认 Python、关键目录与 `.evn.example` 存在。
2. 执行 `bash scripts/smoke.sh`，先验证配置装配逻辑，不直接连接 Supersonic。
3. 如果 `smoke` 通过，再准备 `.env` 和 Supersonic 账号信息，继续跑 `mf2s2 serve` 或 `mf2s2 import ...`。
4. 如果导入失败，优先检查 `.env`、Supersonic 登录预检、`mf2s2_inbox/` 和 `_restore_snapshots/`。

## Doctor 重点检查
- `python` 是否可执行。
- `.evn.example`、`src/mf2s2/`、`metricflow/`、`tests/test_config.py`、`mf2s2_inbox/` 是否存在。
- `MF2S2_SUPERSONIC_BASE_URL`、`MF2S2_SUPERSONIC_USERNAME`、`MF2S2_SUPERSONIC_PASSWORD` 是否已设置；它们不是默认 `smoke` 的阻断项，但对真实服务和导入链路是关键输入。

## Smoke 默认做什么
- 默认执行 `uv run --extra dev python -m pytest tests/test_config.py -q`。（状态: 已验证，来源: `mf2s2-mcp/tests/test_config.py`；2026-03-17 当前环境执行通过，`2 passed`）
- 该文件只验证配置默认值和环境变量覆盖逻辑，不需要外部 Supersonic 服务，适合作为默认 `smoke`。
- 如果改动涉及 ZIP 打包工具，可进一步跑 `uv run --extra dev python -m pytest tests/tools/test_metricflow_zip.py -q`。

## 常见失败与判断
- `.evn.example` 或 `.env` 缺失：配置链路会变得难以判断，先补环境变量，再排查代码。
- `doctor` 通过但 `smoke` 失败：优先怀疑配置对象或路径解析回归，而不是 Supersonic 登录问题。
- `serve` / `import` 失败：先看 Supersonic 预检、登录参数、`mf2s2_inbox/` 和恢复快照，而不是先改导入映射逻辑。
- 如果改动碰到 `metricflow/` 样例项目或 `src/mf2s2/` 核心逻辑，应补做更深的导入验证。（状态: 已验证，来源: mf2s2-mcp/CURRENT_STATE.md）

## 外部依赖与升级验证建议
- 默认 `smoke` 不访问 Supersonic，也不验证真实导入流程；它只覆盖桥接项目最小本地配置闭环。
- 涉及 `serve`、`import`、恢复快照、Supersonic 登录或 ZIP 导入时，默认 `smoke` 之后应追加一次真实链路验证。
- 新的导入故障经验应优先回填到公共文档，而不是只记在临时命令或私有目录里。（状态: 已验证，来源: AI_CONVENTIONS.md）
