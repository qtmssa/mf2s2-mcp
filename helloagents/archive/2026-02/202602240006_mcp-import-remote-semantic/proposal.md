# 变更提案: mcp-import-remote-semantic

## 元信息
```yaml
类型: 重构
方案类型: implementation
优先级: P1
状态: 草稿
创建: 2026-02-24
```

---

## 1. 需求

### 背景
当前 MCP 工具 `import_remote` 仅接收 `manifest.json` 与设计文档 URL，且 `import_local`
仍以单一 manifest 作为入口。示例工程已拆分为 `manifest.json` 与 `semantic_manifest.json`，
且需要在本地导入流程中对两者进行解析，再通过 Supersonic API 实现模型层与语义层对齐。
同时存在 `import_remote_v` 工具用于导出对比，本次需求要求移除该工具并统一为单一入口。

### 目标
- `import_remote` 必填接收 `manifest_url`、`semantic_manifest_url`、`design_doc_url`，通过 URL 下载并归档。
- `import_remote` 调用 `import_local` 完成导入逻辑，远程导入仅负责下载与参数整理。
- `import_local` 必填接收 `manifest.json` + `semantic_manifest.json` 两个文件并解析。
- 通过解析结果调用 Supersonic API，实现 dbt/MetricFlow 与 Supersonic 的模型层与语义层对齐。
- 删除 `import_remote_v` 及相关依赖、文档与测试描述。

### 约束条件
```yaml
时间约束: 无
性能约束: 维持当前导入流程时长，不引入额外对比步骤
兼容性约束: import_local 签名发生变更但保持清晰报错；移除 load_metricflow_project 及其引用
业务约束: 三个 URL 参数均为必填
```

### 验收标准
- [ ] `import_remote_v` 从 MCP 服务、README 与模块文档中移除。
- [ ] `import_remote` 新签名包含 `semantic_manifest_url` 且能下载/归档三类文件。
- [ ] `import_local` 接收 `manifest.json` 与 `semantic_manifest.json` 并完成导入。
- [ ] `load_metricflow_project` 与相关调用被移除，导入流程改为直接解析双清单。
- [ ] 相关测试更新并通过（至少覆盖新的语义清单输入）。

---

## 2. 方案

### 技术方案
- 移除 `load_metricflow_project`，在导入流程中直接解析 manifest 与 semantic_manifest。
- 更新 `_build_inbox_paths` 与 `_prepare_remote_files` 以归档 `semantic_manifest.json`。
- 调整 `import_local` 签名为接收 manifest 与 semantic_manifest，两者解析后统一导入流程。
- 调整 `import_remote` 工具签名与实现，下载完成后调用 `import_local`，移除 `import_remote_v` 与 compare 依赖。
- 同步 README 与知识库模块文档，更新测试与新 fixture。

### 影响范围
```yaml
涉及模块:
  - mcp: MCP 工具签名、远程导入与本地导入流程调整
  - metricflow: 移除工程加载器，导入流程改为双清单解析
  - tests/docs: 用例与文档更新
预计变更文件: 6-8
```

### 风险评估
| 风险 | 等级 | 应对 |
|------|------|------|
| `import_remote` 签名变更导致调用方不兼容 | 中 | 在文档中明确新参数并更新示例 |
| 语义清单格式不合法导致导入失败 | 低 | 依赖现有 JSON 解析错误提示并在诊断中暴露路径 |
