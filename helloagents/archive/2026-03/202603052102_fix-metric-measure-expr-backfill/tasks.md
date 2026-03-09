# 任务清单: fix_metric_measure_expr_backfill

> **@status:** completed | 2026-03-05 21:16

```yaml
@feature: fix_metric_measure_expr_backfill
@created: 2026-03-05
@status: completed
@mode: R2
```

<!-- LIVE_STATUS_BEGIN -->
状态: completed | 进度: 4/4 (100%) | 更新: 2026-03-05 21:10:15
当前: 已完成
<!-- LIVE_STATUS_END -->

## 进度概览

| 完成 | 失败 | 跳过 | 总数 |
|------|------|------|------|
| 4 | 0 | 0 | 4 |

---

## 任务列表

### 1. 导入回填修复

- [√] 1.1 在 `src/mf2s2/supersonic/importer.py` 中获取 Supersonic 模型 measures 并在 upsert metric 前执行 `backfill_metric_define_by_measure()` 回填
- [√] 1.2 在 `tests/test_import_examples.py` 中为 `_FakeSupersonicClient` 增加 `get_model_detail()` 并模拟 measures.bizName 前缀化
  - 依赖: 1.1
- [√] 1.3 在 `tests/test_import_examples.py` 增加断言：导入生成的 `metricDefineByMeasureParams.expr` 与 `measures[*].bizName` 使用前缀化 bizName（首次进入“按度量”可回显）
  - 依赖: 1.2

### 2. 验证

- [√] 2.1 运行 `python -m pytest` 验证通过
  - 依赖: 1.3

---

## 执行日志

| 时间 | 任务 | 状态 | 备注 |
|------|------|------|------|
| 2026-03-05 21:06:30 | 1.1 | completed | 导入阶段拉取 model measures 并回填 metricDefineByMeasureParams |
| 2026-03-05 21:08:10 | 1.2 | completed | FakeClient 增加 get_model_detail + measures.bizName 前缀化仿真 |
| 2026-03-05 21:08:45 | 1.3 | completed | 新增断言：单 measure 指标 expr 与 measures[0].bizName 一致且带前缀 |
| 2026-03-05 21:10:15 | 2.1 | completed | pytest: 115 passed |

---

## 执行备注

> 记录执行过程中的重要说明、决策变更、风险提示等
