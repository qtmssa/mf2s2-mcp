# 变更提案: fix_metric_measure_expr_backfill

## 元信息
```yaml
类型: 修复
方案类型: implementation
优先级: P1
状态: 已确认
创建: 2026-03-05
```

---

## 1. 需求

### 背景
Supersonic 指标管理的“表达式”页存在回显问题：首次进入时，若指标定义为“按度量”（`metricDefineType=MEASURE`），页面可能出现“按度量”不回显（多选列表未选中、表达式编辑框为空）；切换到“按字段”再切回后才恢复正常。

结合现网行为与已有注释/回填逻辑，根因通常是：指标的 `metricDefineByMeasureParams.expr` 与 `metricDefineByMeasureParams.measures[*].bizName`（以及模型 measures 的真实 `bizName`）不一致，导致前端无法完成反查回显。

### 目标
在 mf2s2 导入 Supersonic 时，确保所有 `metricDefineType=MEASURE` 的指标在写入/更新前完成“按度量”引用回填：
- `metricDefineByMeasureParams.measures[*].bizName` 指向模型 measures 的真实 `bizName`（可能包含模型前缀）。
- `metricDefineByMeasureParams.expr` 使用可反查的 measure `bizName`（单 measure 时强制为该 `bizName`；多 measure 表达式按边界替换）。

从而使 Supersonic 前端“表达式 → 按度量”在首次进入时即可正确回显。

### 约束条件
```yaml
时间约束: 无
性能约束: 不显著增加导入耗时（每个模型最多 1 次 getModel 拉取 measures）
兼容性约束: 保持对测试用 FakeClient 的兼容（缺失 get_model_detail 时回退为旧行为）
业务约束: 不修改 Supersonic 前端/服务端，仅通过导入载荷修复回显
```

### 验收标准
- [ ] 导入后，`metricDefineType=MEASURE` 的指标满足：`metricDefineByMeasureParams.expr` 可在 `measures[*].bizName` 中反查命中（首次进入“按度量”可回显）。
- [ ] 单元测试覆盖“模型 measures.bizName 被 Supersonic 前缀化”的场景，验证导入请求会自动回填为前缀化 `bizName`。

---

## 2. 方案

### 技术方案
在 `SupersonicImporter.import_project()` 的指标 upsert 流程中：
1) 每个模型完成创建/更新后，调用 `get_model_detail(model_id)` 读取 Supersonic 中该模型的真实 measures 列表（若客户端不支持该方法则跳过）。
2) 对每个待创建/更新的指标请求（`metric_req`），在发送 API 前调用 `backfill_metric_define_by_measure(metric_req, model_measures=...)` 进行回填；若回填发现无法定位/存在歧义，则以明确错误中断导入，避免写入会导致前端回显异常的指标定义。

### 影响范围
```yaml
涉及模块:
  - mf2s2.supersonic.importer: 在 upsert metric 前做“按度量”回填
  - tests: 补充导入示例用例，模拟 Supersonic 对 measure.bizName 前缀化
预计变更文件: 2
```

### 风险评估
| 风险 | 等级 | 应对 |
|------|------|------|
| `get_model_detail` 不可用/失败导致无法回填 | 低 | 捕获异常并回退旧行为（不阻断导入）；但会在测试覆盖的正常链路下生效 |
| measure 名称匹配歧义导致导入失败 | 中 | 以明确错误中断并提示歧义原因，避免生成不可回显的指标（需要用户先清理/修复模型 measures） |

---

## 3. 技术设计（可选）

> 涉及架构变更、API设计、数据模型变更时填写

### 架构设计
```mermaid
flowchart TD
    A[组件A] --> B[组件B]
```

### API设计
#### {METHOD} {路径}
- **请求**: {结构}
- **响应**: {结构}

### 数据模型
| 字段 | 类型 | 说明 |
|------|------|------|
| {字段} | {类型} | {说明} |

---

## 4. 核心场景

> 执行完成后同步到对应模块文档

### 场景: {场景名称}
**模块**: {所属模块}
**条件**: {前置条件}
**行为**: {操作描述}
**结果**: {预期结果}

---

## 5. 技术决策

> 本方案涉及的技术决策，归档后成为决策的唯一完整记录

### fix_metric_measure_expr_backfill#D001: 在导入阶段执行“按度量”引用回填
**日期**: 2026-03-05
**状态**: ✅采纳
**背景**: 仅靠 `map_metric_req()` 无法保证度量引用与 Supersonic 持久化后的模型 measures.bizName 一致（Supersonic 可能重写/前缀化 bizName）。需要在导入阶段基于 Supersonic 实际模型数据回填。
**选项分析**:
| 选项 | 优点 | 缺点 |
|------|------|------|
| A: 修改 `map_model_req()` 强制前缀化 measures.bizName | 可能一次性解决一致性 | 影响面大，可能破坏既有命名与引用，风险更高 |
| B: 导入时读取 Supersonic 模型 measures 并回填 metricDefineByMeasureParams | 影响面小、兼容性好、与 Supersonic 实际存储对齐 | 需要额外一次 getModel 调用；匹配歧义时会中断导入 |
**决策**: 选择方案 B
**理由**: 本问题本质是“写入时与实际存储不一致”，在导入阶段对齐是最小风险且最直接的修复。
**影响**: mf2s2.supersonic.importer 导入流程；新增/调整测试用例覆盖。
