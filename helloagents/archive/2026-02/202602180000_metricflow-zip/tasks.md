# 任务清单: metricflow-zip

> **@status:** completed | 2026-02-18 00:35

目录: `helloagents/plan/{YYYYMMDDHHMM}_metricflow-zip/`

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
总任务: 6
已完成: 6
完成率: 100%
```

---

## 任务列表

### 1. 打包模块

- [√] 1.1 新增 `tools/metricflow_zip.py`，实现打包、base64 输出
  - 验证: 可生成 ZIP，且解压后包含 dbt_project.yml、profiles.yml、models/

- [√] 1.2 新增 `tools/metricflow_unzip.py`，实现安全解压与根目录解析
  - 验证: 解压结果可通过工程校验，且无路径穿越风险

- [√] 1.3 视需要新增 `tools/__init__.py` 以便测试导入

### 2. 自动化测试

- [√] 2.1 新增 `tests/tools/test_metricflow_zip.py`，使用 `D:\vsx\ichina\metricsys_ai\metricflow\adventureworks_metrics_v2` 验证正常打包/解压
  - 验证: ZIP 不包含 logs/，大小 < 1GB

- [√] 2.2 增加异常/边界测试：缺失必需文件、大小超限

### 3. 验证

- [√] 3.1 运行 `pytest tests/tools/test_metricflow_zip.py`
  - 验证: 用例全部通过

---

## 执行备注

> 执行过程中的重要记录

| 任务 | 状态 | 备注 |
|------|------|------|
| 3.1 | completed | 通过（3 passed） |
