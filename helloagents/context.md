# 项目上下文

## 1. 基本信息

```yaml
名称: mf2s2
描述: 将 MetricFlow 指标定义转换并导入 Supersonic 的工具
类型: CLI 工具 / MCP 服务
状态: 开发中
```

## 2. 技术上下文

```yaml
语言: Python 3.12.9
框架: FastMCP
包管理器: pip + venv
构建工具: setuptools/pyproject
```

### 主要依赖
| 依赖 | 版本 | 用途 |
|------|------|------|
| fastmcp | 未固定 | MCP 服务框架 |
| httpx | 未固定 | Supersonic API 调用 |
| pyyaml | 未固定 | MetricFlow YAML 解析 |
| pytest | 未固定 | 单元测试 |

## 3. 项目概述

### 核心功能
- 解析 MetricFlow 工程（dbt_project、profiles、semantic_models、metrics、saved_queries、time_spines）
- ZIP 上传导入 Supersonic（数据库、数据域、模型、维度、指标、数据集）
- Supersonic 导出回 MetricFlow 并对比一致性

### 项目边界
```yaml
范围内:
  - MetricFlow → Supersonic 概念映射与覆盖导入
  - Supersonic → MetricFlow 导出与一致性比对
范围外:
  - 不包含 Superset 登录流程
  - 不负责 Supersonic 全量配置管理
```

## 4. 开发约定

### 代码规范
```yaml
命名风格: snake_case
文件命名: src/mf2s2 为主包，tests/ 对应结构
目录组织: src/mf2s2 为主包，tests/ 对应结构，examples/ 与 metricflow/ 放置示例与样例工程
```

### 错误处理
```yaml
错误码格式: 以异常类型区分
日志级别: INFO/WARN/ERROR
```

### 测试要求
```yaml
测试框架: pytest
覆盖率要求: 未约定
测试文件位置: tests/
```

### Git规范
```yaml
分支策略: 未约定
提交格式: 未约定
```

## 5. 当前约束（源自历史决策）

> 这些是当前生效的技术约束，详细决策过程见对应方案包

| 约束 | 原因 | 决策来源 |
|------|------|---------|
| API Key 认证 + host/port 环境变量 | 接入 Supersonic API 的安全与部署约束 | [bootstrap-mf2s2#D001](archive/2026-02/202602142146_bootstrap-mf2s2/proposal.md#D001) |
| Supersonic 登录与 App-Key 认证 | 避免使用 Superset 登录接口 | [mf2s2-import-export#D001](archive/2026-02/202602150039_mf2s2-import-export/proposal.md#D001) |

## 6. 已知技术债务（可选）

> 主动识别的需要未来处理的技术问题

| 债务描述 | 优先级 | 来源 | 建议处理时机 |
|---------|--------|------|-------------|
| 暂无 | P0/P1/P2 | 暂无 | 暂无 |

