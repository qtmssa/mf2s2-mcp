# 变更提案: bootstrap-mf2s2

## 元信息
```yaml
类型: 新功能
方案类型: implementation
优先级: P1
状态: 草稿
创建: 2026-02-14
```

---

## 1. 需求

### 背景
MetricFlow 的指标定义需要转换并导入 Supersonic。当前项目仅有样例与 OpenAPI 文档，缺少可执行的 Python 工程骨架与入口。样例来源以 `metricflow/examples/...` 为准。

### 目标
建立可运行的基础工程结构，包含 CLI 与 MCP 服务入口、最小配置与转换链路骨架，为后续功能迭代打底。

### 约束条件
```yaml
时间约束: 无明确硬期限
性能约束: 初期以正确性与可维护性为主
兼容性约束: Python 3.12.9
业务约束: 使用 FastMCP + streamable-http，host/port 由环境变量提供，API Key 认证
```

### 验收标准
- [ ] 生成基础 Python 项目结构（`src/`、`tests/`、`configs/`、`examples/`、`docs/`）
- [ ] CLI 命令 `mf2s2` 可运行并校验配置
- [ ] MCP 服务可在配置的 host/port 启动（streamable-http）
- [ ] 具备 MetricFlow YAML 读取与 Supersonic API 调用的最小骨架
- [ ] README 与基础使用说明完成

---

## 2. 方案

### 技术方案
采用 `src/` 结构的 Python 包，核心模块拆分为配置、CLI、MCP 服务、转换与 API 客户端。使用 `fastmcp` 提供 MCP 服务（streamable-http），`httpx` 访问 Supersonic API，`pyyaml` 读取 MetricFlow YAML。

### 影响范围
```yaml
涉及模块:
  - cli: 命令行入口与参数解析
  - config: 环境变量与运行配置
  - mcp: MCP 服务与鉴权
  - metricflow: YAML 读取与解析
  - converter: 指标映射骨架
  - supersonic: API 客户端
预计变更文件: 15-25
```

### 风险评估
| 风险 | 等级 | 应对 |
|------|------|------|
| MetricFlow 样例路径与描述不一致 | 中 | 以当前仓库实际结构为准，并在 README 标注 |
| Supersonic API 的实际可用端点不明确 | 中 | 先实现最小客户端与占位方法，后续按 OpenAPI 精化 |
| fastmcp 版本或接口变化 | 低 | 依赖固定版本并在 README 标注 |

---

## 3. 技术设计（可选）

> 涉及架构变更、API设计、数据模型变更时填写

### 架构设计
```mermaid
flowchart TD
    CLI[CLI: mf2s2] --> Core[Core: loader + converter]
    MCP[MCP Server] --> Core
    Core --> Client[Supersonic API Client]
```

### API设计
#### POST /api/v1/metrics (示意)
- **请求**: Metric Payload（由 converter 生成）
- **响应**: 创建结果/错误信息

### 数据模型
| 字段 | 类型 | 说明 |
|------|------|------|
| name | string | 指标名称 |
| expression | string | 指标表达式 |
| description | string | 指标说明 |

---

## 4. 核心场景

> 执行完成后同步到对应模块文档

### 场景: 从 MetricFlow 导入 Supersonic
**模块**: cli / converter / supersonic
**条件**: 提供 MetricFlow YAML 路径与 API Key
**行为**: 读取 YAML → 转换为 Supersonic payload → 调用 API 创建/更新
**结果**: Supersonic 中出现对应指标，CLI 输出摘要

---

## 5. 技术决策

> 本方案涉及的技术决策，归档后成为决策的唯一完整记录

### bootstrap-mf2s2#D001: 采用 FastMCP + streamable-http 作为 MCP 框架
**日期**: 2026-02-14
**状态**: ✅采纳
**背景**: 需要统一 MCP 服务框架并支持 HTTP 传输
**选项分析**:
| 选项 | 优点 | 缺点 |
|------|------|------|
| A: FastMCP + streamable-http | 社区生态、与需求一致 | 依赖版本需固定 |
| B: 自研 HTTP 服务 | 可控性高 | 实现成本高 |
**决策**: 选择方案 A
**理由**: 满足需求且成本低
**影响**: mcp 服务与配置模块
