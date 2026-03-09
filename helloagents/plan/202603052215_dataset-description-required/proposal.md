# 变更提案: dataset-description-required

## 元信息
```yaml
类型: 变更
方案类型: implementation
优先级: P1
状态: 已完成
创建: 2026-03-05
```
 
> 更新: 已在 2026-03-05 完成实现与测试验证。

---

## 1. 需求

### 背景
Supersonic 需要依赖数据集的名称与描述来做匹配/选取。当前 `import_local/import_remote` 的两阶段闸门仅强制要求 `dataset_naming` 提供 `name/biz_name`，其中 `description` 仍是可选项，容易导致后续匹配效果不稳定。

### 目标
- 当 `import_local/import_remote` 触发“需要补全 dataset_naming”的场景时，明确要求调用方提供：
  - `name`（数据集展示名）
  - `description`（详尽描述，供大模型/匹配逻辑理解）
- `validate_dataset_naming_for_import()` 对 `description` 做必填与“详尽度”校验（避免空/过短）。
- 同步更新工具参数描述与知识库模块文档，确保调用方能按提示补全。

### 验收标准
- [ ] 未提供 `dataset_naming` 时返回的提示信息明确要求提供 `name/biz_name/description`。
- [ ] `dataset_naming` 中任一项缺少 `description` 或 `description` 过短时，导入被阻断并返回结构化错误码。
- [ ] 单测覆盖并通过。

---

## 2. 方案

- 修改 `src/mf2s2/import_validation.py::validate_dataset_naming_for_import`：
  - 新增 `description` 读取与必填校验
  - 新增 `description` 最小长度约束（可配置常量，默认 20 字符）
- 修改 `src/mf2s2/mcp_server.py`：
  - 更新 `dataset_naming` 参数说明与 `dataset_naming_required` 返回信息
- 更新知识库文档：
  - `helloagents/modules/mcp.md`
  - `helloagents/modules/import_validation.md`
- 调整测试：
  - `tests/test_import_validation.py`
