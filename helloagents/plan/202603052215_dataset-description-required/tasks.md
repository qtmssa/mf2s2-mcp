# 任务清单: dataset-description-required

> **@status:** completed | 2026-03-05

目录: `helloagents/plan/202603052215_dataset-description-required/`

---

## 执行状态
```yaml
总任务: 5
已完成: 5
完成率: 100%
```

---

## 任务列表

- [√] 1. 更新 `import_local/import_remote` 的 dataset_naming 参数描述，明确要求提供 `name/biz_name/description`
- [√] 2. 强制 `validate_dataset_naming_for_import()` 校验 `description` 必填且足够详尽（最小长度）
- [√] 3. 同步更新知识库文档（mcp/import_validation）
- [√] 4. 更新单测用例并补充 `description` 过短的覆盖
- [√] 5. 运行最相关测试（至少 `pytest tests/test_import_validation.py`）
