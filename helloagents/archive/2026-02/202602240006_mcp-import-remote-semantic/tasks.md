# 任务清单: mcp-import-remote-semantic

> **@status:** completed | 2026-02-24 00:41

目录: `helloagents/plan/202602240006_mcp-import-remote-semantic/`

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
总任务: 11
已完成: 11
完成率: 100%
```

---

## 任务列表

### 1. 设计与范围确认

- [√] 1.1 确认 `import_remote_v` 需要移除的代码与文档位置
验证: `rg "import_remote_v"` 仅保留历史归档/CHANGELOG

### 2. MCP 远程导入改造

- [√] 2.1 在 `src/mf2s2/mcp_server.py` 更新 `_build_inbox_paths` 增加 `semantic_manifest` 目录
验证: `test_build_inbox_paths` 覆盖新目录结构

- [√] 2.2 在 `src/mf2s2/mcp_server.py` 更新 `_prepare_remote_files` 支持 `semantic_manifest_url`
验证: 诊断信息包含语义清单路径且返回三路径

- [√] 2.3 在 `src/mf2s2/mcp_server.py` 调整 `import_remote` 签名并调用 `import_local`
验证: 远程导入仅负责下载与转交

- [√] 2.4 在 `src/mf2s2/mcp_server.py` 移除 `import_remote_v`
验证: MCP 工具列表仅保留 `import_remote`

### 3. MetricFlow 工程加载移除

- [√] 3.1 移除 `src/mf2s2/metricflow/project.py` 与相关导入/引用
验证: 运行测试无未引用符号

### 4. 本地导入流程

- [√] 4.1 在 `src/mf2s2/mcp_server.py` 调整 `import_local` 接收 manifest 与 semantic_manifest
验证: import_local 使用两个文件完成导入

- [√] 4.2 在 `src/mf2s2` 内补充双清单解析与导入逻辑（不依赖 `load_metricflow_project`）
验证: 解析结果包含模型与语义信息并可导入

### 5. 测试与文档

- [√] 5.1 更新测试用例，移除 `load_metricflow_project` 相关测试并补充双清单解析验证
验证: 相关测试通过

- [√] 5.2 更新 `README.md` 与 `helloagents/modules/mcp.md` 的工具签名与示例
验证: 文档参数与代码一致

- [√] 5.3 运行局部测试 `pytest tests/test_mcp_remote_import.py tests/test_metricflow_project.py`
验证: 测试通过或记录失败原因
> 备注: 通过升级 `mcp` 到 1.26.0 修复 fastmcp 依赖；与 `dbt-mcp` 的版本约束存在冲突需关注。

---

## 执行备注

> 执行过程中的重要记录

| 任务 | 状态 | 备注 |
|------|------|------|
