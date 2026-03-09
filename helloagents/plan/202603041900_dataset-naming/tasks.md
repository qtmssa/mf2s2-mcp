# 任务清单: dataset-naming

> **@status:** completed | 2026-03-04

目录: `helloagents/plan/202603041900_dataset-naming/`

---

## 执行状态
```yaml
总任务: 8
已完成: 8
完成率: 100%
```

---

## 任务列表

### 1. 计划计算（无副作用）

- [√] 1.1 在 `src/mf2s2/supersonic/importer.py` 新增 `build_dataset_plan(project)`，基于 ModelRela 推断与方向性分组输出 `dataset_plan`
验证: `tests/test_importer.py::test_build_dataset_plan_splits_directional_groups_and_excludes_time_spine`

### 2. dataset_naming 校验

- [√] 2.1 在 `src/mf2s2/import_validation.py` 新增 `validate_dataset_naming_for_import(dataset_plan, *, dataset_naming)` 与错误码
验证: `tests/test_import_validation.py::test_validate_dataset_naming_*`

### 3. MCP 两阶段闸门

- [√] 3.1 在 `src/mf2s2/mcp_server.py` 为 `import_local/import_remote` 增加 `dataset_naming` 参数
验证: 单测导入模块可被 import；工具签名与文档同步

- [√] 3.2 未提供 `dataset_naming` 时返回 `status=dataset_naming_required` + `dataset_plan`
验证: `tests/test_mcp_remote_import.py::test_require_dataset_naming_returns_plan_when_missing`

### 4. 数据集落盘命名覆盖

- [√] 4.1 `_upsert_datasets_by_model_components()` 支持 `dataset_naming` 覆盖数据集 `name/bizName/description`
验证: `tests/test_importer.py::test_upsert_datasets_uses_caller_provided_dataset_naming`

- [√] 4.2 `SupersonicImporter.import_project()` 透传 `dataset_naming` 并在该场景下跳过快照数据集恢复
验证: 运行 `pytest`

### 5. 覆盖导入引用迁移映射

- [√] 5.1 覆盖导入后 old/new dataset id 映射改为按“模型集合签名”匹配，必要时回退到 bizName/name 匹配
验证: `tests/test_mcp_remote_import.py::test_build_dataset_id_map_by_signature_matches_by_model_set`

### 6. 回归测试

- [√] 6.1 运行全量测试
验证: `pytest` 通过

