# CURRENT_STATE.md

## 项目定位
- `mf2s2-mcp` 负责将 MetricFlow/dbt 产物转换并导入 Supersonic，既提供 `mf2s2` CLI，也提供 FastMCP 服务作为桥接入口。（状态: 已验证，来源: mf2s2-mcp/README.md；mf2s2-mcp/pr/00-项目基线.md）
- 项目同时维护 `metricflow/` 样例输入、`mf2s2_inbox/` 导入落地目录与恢复快照，用于支撑转换、导入和失败回退流程。（状态: 已验证，来源: 目录实际结构；mf2s2-mcp/README.md）

## 当前主要目标
- 完成 Python 项目骨架、CLI、FastMCP 服务与 API Key 鉴权能力，保证 `mf2s2` / `mf2s2 serve` 启动链路可用。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）
- 把导入主链路收敛到 `manifest.json`、`semantic_manifest.json` 与 dbt ZIP 的组合输入，统一导入、导出、覆盖与错误提示策略。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）
- 强化 Supersonic 登录与预检、ZIP 解压与恢复快照、执行入口与虚拟环境迁移、依赖与测试兼容性。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）

## 当前重点
- 持续打磨 `manifest` / `semantic_manifest` 的解析与导入导出主链路，确保错误提示、字段校验和覆盖策略一致。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）
- 要求 Supersonic 登录与 Domain/Database 预检在服务启动前通过，任何失败都立即报错并阻断导入。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）
- 让 ZIP 结构、解压逻辑与 `_restore_snapshots` 回退点保持一致，同时修复 launcher 指向旧虚拟环境、Crypto 依赖与 dbt 兼容问题。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）

## 最近一次可用的最小验证方式
- `bash scripts/doctor.sh`（状态: 已验证，来源: mf2s2-mcp/RUNBOOK.md；2026-03-17 当前环境执行通过）
- `bash scripts/smoke.sh`（状态: 未验证，来源: mf2s2-mcp/RUNBOOK.md）
- `mf2s2`（状态: 未验证，来源: mf2s2-mcp/README.md）
- `mf2s2 serve`（状态: 未验证，来源: mf2s2-mcp/README.md）
- `mf2s2 convert --metricflow-path ...`（状态: 未验证，来源: mf2s2-mcp/README.md）
- `mf2s2 import --metricflow-path ...`（状态: 未验证，来源: mf2s2-mcp/README.md）
- `pytest`（状态: 未验证，来源: mf2s2-mcp/pyproject.toml）

## 已知阻塞/高风险区域
- `src/mf2s2/` 承载转换、导入、恢复与服务主逻辑，是当前项目的最高风险实现区域。（状态: 已验证，来源: 目录实际结构）
- `metricflow/` 样例输入会直接参与转换与导入流程，修改后容易破坏桥接链路基准。（状态: 已验证，来源: 目录实际结构；project-map.yaml）
- `mf2s2_inbox/` 下的 ZIP、调试导出与 `_restore_snapshots/` 是失败回退基础设施，错误调整会放大导入回滚风险。（状态: 已验证，来源: 目录实际结构）
- Supersonic 登录/预检、ZIP 恢复、launcher/虚拟环境迁移、依赖与测试兼容问题相互耦合，仍是当前推进主线上的高频风险。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）

## 当前不建议碰的区域
- 在没有明确需求与样例回归验证的情况下，不建议先改 `metricflow/` 样例项目与 `mf2s2_inbox/_restore_snapshots/` 回退资产。（状态: 已验证，来源: 目录实际结构）
- `src/mf2s2/` 的导入、恢复和映射逻辑目前仍处于主线需求推进期，非必要不要顺手重构。（状态: 已验证，来源: mf2s2-mcp/pr/01-当前有效需求索引.md）

## 首读顺序
1. `mf2s2-mcp/README.md`（状态: 已验证，来源: 文件存在）
2. `mf2s2-mcp/RUNBOOK.md`（状态: 已验证，来源: 文件存在）
3. `mf2s2-mcp/pr/01-当前有效需求索引.md`（状态: 已验证，来源: 文件存在）
4. `mf2s2-mcp/pr/00-项目基线.md`（状态: 已验证，来源: 文件存在）
5. `mf2s2-mcp/pr/04-问题与修复索引.md`（状态: 已验证，来源: 文件存在）
6. `mf2s2-mcp/src/mf2s2/`（状态: 已验证，来源: 目录存在）
7. `mf2s2-mcp/RUN.md`（状态: 已验证，来源: 文件存在）

## 备注
- 该项目高度依赖 Supersonic 可用性与导入基准样例；新增事实应先回填 `README`、`pr/` 或根目录治理文档，再更新本文件。（状态: 已验证，来源: AI_CONVENTIONS.md）
- 当前阶段新增了 `RUNBOOK.md` 与最小 `doctor/smoke` 入口，默认排障应先验证本地配置链，再放大到真实 Supersonic 导入链路。（状态: 已验证，来源: 本次第 3 阶段落地结果）
