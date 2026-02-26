# 任务清单: mf2s2-import-export

目录: `helloagents/archive/2026-02/202602150039_mf2s2-import-export/`

---

## 任务状态符号说明

| 符号 | 状态 | 说明 |
|------|------|------|
| `[ ]` | pending | 待执行 |
| `[√]` | completed | 已完成 |
| `[X]` | failed | 执行失败 |
| `[-]` | skipped | 已跳过 |
| `[?]` | uncertain | 待确认 |

---

## 执行状态
```yaml
总任务: 16
已完成: 16
完成率: 100%
```

---

## 任务列表

### 1. 配置与约定

- [√] 1.1 更新 `src/mf2s2/config.py`，补充 Supersonic 登录与 ZIP/临时目录配置项
  - 验证: 单测覆盖默认值与缺失处理

- [√] 1.2 更新 `README.md` 与 `.evn.example`，补充登录与导入/导出说明

### 2. MetricFlow 工程解析

- [√] 2.1 实现工程扫描与加载（dbt_project.yml、profiles.yml、models/**、metrics.yml、saved_queries.yml）
  - 验证: 能完整解析 `metricflow/examples` 样例

- [√] 2.2 构建 `ProjectGraph` 中间结构（domain/model/entity/measure/metric/dimension/time）
  - 依赖: 2.1

### 3. Supersonic API 客户端与认证

- [√] 3.1 实现 `/api/auth/user/login` 登录获取 JWT（必要时复用 password 为 newPassword）
  - 验证: 生成 Authorization: Bearer <token> + App-Key 头

- [√] 3.2 实现数据库、数据域、模型、维度、指标、数据集的覆盖式 upsert
  - 验证: 已存在时可更新或删除重建

- [√] 3.3 实现导出所需查询 API（domain/model/dimension/metric/dataset 列表与详情）
  - 依赖: 3.2

### 4. 概念映射与导入

- [√] 4.1 semantic_model → Supersonic ModelReq/ModelDetail（entities→dimension type, measures→Measure）
  - 依赖: 2.2

- [√] 4.2 metrics.yml → Supersonic MetricReq（SIMPLE/ratio/derived/cumulative）
  - 依赖: 4.1

- [√] 4.3 生成 DataSetReq（按 Model 聚合 metrics/dimensions）
  - 依赖: 4.2

### 5. MCP 接口

- [√] 5.1 添加 ZIP 上传导入工具（解压到临时目录→导入→返回摘要）
  - 依赖: 4.3

- [√] 5.2 添加导出与对比工具（导出 → 规范化 → 对比 → 返回差异）
  - 依赖: 6.2

### 6. 导出与对比

- [√] 6.1 实现 Supersonic → MetricFlow 导出器（生成 YAML 文件）
  - 依赖: 3.3

- [√] 6.2 实现规范化与对比（排序、去空白、忽略派生字段）
  - 依赖: 6.1

### 7. 测试

- [√] 7.1 添加解析与映射单测（使用 `metricflow/examples`）
  - 依赖: 2.2, 4.2

- [√] 7.2 添加导入/导出对比测试（HTTP Mock）
  - 依赖: 5.2

---

## 执行备注

> 执行过程中的重要记录

| 任务 | 状态 | 备注 |
|------|------|------|
| 7.1/7.2 | completed | pytest 7 passed (2026-02-15) |
