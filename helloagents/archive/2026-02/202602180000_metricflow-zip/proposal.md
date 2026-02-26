# 变更提案: metricflow-zip

## 元信息
```yaml
类型: 新功能
方案类型: implementation
优先级: P1
状态: 草稿
创建: 2026-02-18
```

---

## 1. 需求

### 背景
需要在 mf2s2 MCP 客户端侧生成可被 `import_remote_zip` 识别的 MetricFlow ZIP。
当前缺少统一的打包模块与解压校验逻辑，导致客户端侧打包格式不稳定。

### 目标
- 在 `tools/` 中提供可复用打包模块，输出符合 `import_remote_zip` 要求的 ZIP。
- 提供 `main` 入口供 Claude Code skill scripts 调用。
- 支持安全解压校验（自有解压逻辑）。
- 排除 `logs/` 目录并保证 ZIP < 1GB。
- 提供自动化测试验证打包与解压流程。

### 约束条件
```yaml
时间约束: 无
性能约束: ZIP 文件需小于 1GB
兼容性约束: Windows / Linux / 国产化平台可用；与 import_remote_zip 解压逻辑兼容
业务约束: MetricFlow 工程需包含 dbt_project.yml、profiles.yml、models/
```

### 验收标准
- [ ] 生成的 ZIP 可被 `import_remote_zip` 成功解压并识别工程根目录
- [ ] ZIP 中不包含任何 `logs/` 目录内容，且大小 < 1GB
- [ ] 自动化测试覆盖正常、边界（排除 logs）、异常（缺失必需文件/超限）场景

---

## 2. 方案

### 技术方案
- 新增 `tools/metricflow_zip.py`，提供：
  - 工程校验（必需文件存在）
  - 打包 ZIP（排除 logs/）
  - base64 输出（与 import_remote_zip 输入一致）
  - `main` CLI 入口用于 scripts 调用
- 新增 `tools/metricflow_unzip.py`，提供：
  - 安全解压（路径穿越防护）
  - 根目录解析（单一顶层目录自动下钻）
  - 解压后工程校验复用
- 新增 `tests/tools/test_metricflow_zip.py`，使用指定 MetricFlow 工程路径验证打包与解压。

### 影响范围
```yaml
涉及模块:
  - tools/metricflow_zip.py: 新增客户端打包模块
  - tools/metricflow_unzip.py: 新增客户端解压模块
  - tests/tools/test_metricflow_zip.py: 新增测试
预计变更文件: 3-4
```

### 风险评估
| 风险 | 等级 | 应对 |
|------|------|------|
| ZIP 过大导致失败 | 中 | 打包后校验大小并在超限时提示 |
| 路径遍历风险 | 低 | 解压时进行安全路径校验 |

---

## 3. 技术设计（可选）

> 涉及架构变更、API设计、数据模型变更时填写

### 架构设计
本次不涉及架构变更。

### API设计
不涉及对外 API 变更。

### 数据模型
不涉及数据模型变更。

---

## 4. 核心场景

> 执行完成后同步到对应模块文档

### 场景: 打包并导入 MetricFlow 工程
**模块**: tools/metricflow_zip.py
**条件**: 指定 MetricFlow 工程根目录（含 dbt_project.yml、profiles.yml、models/）
**行为**: 生成 ZIP → 输出 base64 → 通过 import_remote_zip 导入
**结果**: 导入成功且无 logs/ 内容被打包

---

## 5. 技术决策

> 本方案涉及的技术决策，归档后成为决策的唯一完整记录

本次无需要记录的技术决策。
