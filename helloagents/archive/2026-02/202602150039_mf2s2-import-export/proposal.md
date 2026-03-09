# 变更提案: mf2s2-import-export

## 元信息
```yaml
类型: 新功能
方案类型: implementation
优先级: P0
状态: 已完成
创建: 2026-02-15
```

---

## 1. 需求

### 背景
MetricFlow 已完整定义语义模型、实体、度量与指标，希望将整套工程文件导入 Supersonic 并保持一致性；同时要求可逆导出以验证结果。

### 目标
提供一个 `streamable-http` MCP 服务，支持 ZIP 上传 MetricFlow 工程并导入 Supersonic；再从 Supersonic 导出为 MetricFlow 配置，与样例一致作为验收。

### 约束条件
```yaml
时间约束: 无硬性限制
性能约束: 样例规模优先正确性与可维护性
兼容性约束: Python 3.12.9
业务约束: 仅使用 Supersonic API（禁止 Superset 登录接口），覆盖式写入
```

### 验收标准
- [x] MCP 支持 ZIP 上传并以临时目录为输入根
- [x] MetricFlow → Supersonic 写入完成（数据库/数据域/模型/度量/维度/指标/数据集等）
- [x] Supersonic → MetricFlow 导出并与样例一致（忽略顺序与空白差异）
- [x] 全流程测试通过（含导入、导出、对比）

---

## 2. 方案

### 技术方案
基于 FastMCP（streamable-http）提供工具：上传 ZIP → 解压 → 解析 MetricFlow → 构建 ProjectGraph → 按顺序写入 Supersonic → 导出并对比。认证采用 Supersonic 自身 JWT（/api/auth/user/login），并使用 Authorization: Bearer <token> + App-Key。

### 影响范围
```yaml
涉及模块:
  - mcp: ZIP 上传、导入/导出工具
  - metricflow: 工程扫描与解析
  - mapping: MetricFlow → Supersonic 概念映射
  - supersonic: API 客户端与认证
  - compare: 导出与一致性对比
预计变更文件: 20-35
```

### 风险评估
| 风险 | 等级 | 应对 |
|------|------|------|
| Supersonic 接口字段不完整或行为不一致 | 中 | 以 OpenAPI 为准并在实现中做最小假设，必要时留扩展位 |
| 认证依赖配置项（启用/禁用）导致行为不同 | 中 | 在客户端中支持启用/禁用并提供清晰报错 |
| MetricFlow ↔ Supersonic 概念映射不完全 | 中 | 先落地核心映射并记录未覆盖字段 |

---

## 3. 技术设计（可选）

> 涉及架构变更、API设计、数据模型变更时填写

### 架构设计
```mermaid
flowchart TD
    MCP[MCP ZIP 上传] --> Parser[MetricFlow Parser]
    Parser --> Graph[ProjectGraph]
    Graph --> Importer[Supersonic Importer]
    Importer --> Supersonic[Supersonic API]
    Supersonic --> Exporter[Supersonic Exporter]
    Exporter --> Compare[Normalize + Compare]
```

### API设计
#### POST /api/auth/user/login
- **请求**: UserReq（name/password/newPassword）
- **响应**: token 字符串

#### POST /api/semantic/domain/createDomain
- **请求**: DomainReq
- **响应**: DomainResp

### 数据模型
| 字段 | 类型 | 说明 |
|------|------|------|
| domainId | int64 | Supersonic 领域 ID |
| modelId | int64 | 模型 ID |
| metricId | int64 | 指标 ID |
| dimensionId | int64 | 维度 ID |
| measureName | string | 度量名称 |

---

## 4. 核心场景

> 执行完成后同步到对应模块文档

### 场景: ZIP 导入并验证
**模块**: mcp / metricflow / mapping / supersonic / compare
**条件**: 上传 ZIP，提供 Supersonic 账号
**行为**: 解压 → 解析 → 写入 → 导出 → 对比
**结果**: 对比一致

---

## 5. 技术决策

> 本方案涉及的技术决策，归档后成为决策的唯一完整记录

### mf2s2-import-export#D001: 采用 ProjectGraph 作为中间层
**日期**: 2026-02-15
**状态**: ✅采纳
**背景**: 需要支持导入与导出的一致性对比
**选项分析**:
| 选项 | 优点 | 缺点 |
|------|------|------|
| A: 直接边解析边写入 | 实现快 | 不利于回写与对比 |
| B: ProjectGraph 中间层 | 支持双向转换 | 需额外结构 |
**决策**: 选择方案 B
**理由**: 满足导入/导出一致性要求
**影响**: mapping / importer / exporter / compare
