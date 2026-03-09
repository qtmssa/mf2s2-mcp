# Import Prevalidation（导入前严格校验）Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在 `import_local/import_remote` 写入 Supersonic 前执行严格预校验；发现任何可能导致信息丢失/导入不全的问题立即失败并返回结构化错误；校验通过才进入落盘导入；落盘失败按既有回退链路处理并反馈。

**Architecture:** 新增纯本地校验模块 `mf2s2.import_validation`，对 MetricFlowProject 做静态检查并产出错误清单；`mcp_server._import_from_manifest_paths` 在 S3.1 解析完成后调用校验，失败则抛出 `ToolError`（附 `MF2S2_VALIDATION_ERRORS=...` JSON 便于大模型解析）。

**Tech Stack:** Python 3.12、pytest、现有 `mf2s2.mapping`、`mf2s2.supersonic.importer`（仅复用 `_resolve_metric_model_map` 进行静态判定，不触发 Supersonic 写入）。

---

### Task 1: 添加预校验测试（RED）

**Files:**
- Create: `tests/test_import_validation.py`

**Step 1: Write the failing test**

```python
from mf2s2.import_validation import validate_project_for_import

def test_validate_blocks_name_cleaning_and_identifier_conflict():
    ...
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_import_validation.py`
Expected: FAIL（模块/函数不存在或行为未实现）。

---

### Task 2: 实现纯本地预校验模块（GREEN）

**Files:**
- Create: `src/mf2s2/import_validation.py`

**Step 1: Write minimal implementation**

```python
def validate_project_for_import(project):  # returns list[dict]
    return []
```

**Step 2: Run tests**

Run: `python -m pytest -q tests/test_import_validation.py`
Expected: FAIL（逐条补齐实现直到 PASS）。

---

### Task 3: MCP 导入流程接入预校验（GREEN）

**Files:**
- Modify: `src/mf2s2/mcp_server.py`
- Test: `tests/test_import_validation.py`

**Step 1: 修改导入流程**

在 `_import_from_manifest_paths` 的 S3.1 解析完成后调用 `validate_project_for_import(project)`：
- 有错误：抛 `ToolError`，消息包含人类可读摘要 + `MF2S2_VALIDATION_ERRORS=...` JSON（单行）。
- 无错误：继续原有 S3.2/S4…流程。

**Step 2: Run tests**

Run: `python -m pytest -q`
Expected: PASS。

---

### Task 4: 文档与变更记录同步

**Files:**
- Modify: `helloagents/modules/mcp.md`
- Modify: `helloagents/CHANGELOG.md`

**Step 1: Update docs**
- 在 `mcp.md` 的 import_* 注意事项中补充“导入前严格预校验（阻断可能导致信息丢失的问题）”与结构化错误说明。
- 在 `CHANGELOG.md` 的 Unreleased 中追加一条（修复/变更）记录。

**Step 2: Run tests**

Run: `python -m pytest -q`
Expected: PASS。

