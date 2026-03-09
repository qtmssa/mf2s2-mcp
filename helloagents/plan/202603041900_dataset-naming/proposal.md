# 变更提案: dataset-naming

## 元信息
```yaml
类型: 变更
方案类型: implementation
优先级: P1
状态: 已完成
创建: 2026-03-04
```

---

## 1. 需求

### 背景
Supersonic 的数据集 `bizName` 会被后续大模型用于生成 SQL（例如 `FROM <dataset.bizName>`）。因此数据集命名必须由 MCP 调用方提供语义丰富的名称，而不能由导入器按规则自动拼接。

同时，数据集的数量取决于导入后模型关系的“方向性分组”，导入前无法直接得知具体会拆分出多少个数据集。

### 目标
- `import_local/import_remote` 在导入时强制要求调用方提供 `dataset_naming`（即使只生成 1 个数据集）。
- 若未提供命名：返回 `status=dataset_naming_required` 与 `dataset_plan`（root + 模型列表），由调用方补全后再次调用。
- 真实落盘时：按 `dataset_naming` 覆盖数据集 `name/bizName/description`。
- 覆盖导入后迁移旧引用时：不再依赖 dataset.bizName 相同，而改为按“数据集所含模型集合（bizName 集合）签名”进行 old→new dataset id 映射。

### 验收标准
- [ ] 未提供 `dataset_naming` 时，工具返回 `dataset_naming_required` 与 `dataset_plan`，且不落盘。
- [ ] 提供 `dataset_naming` 后落盘的数据集 `name/bizName` 与输入一致。
- [ ] 覆盖导入时引用迁移不因数据集 bizName 变化而失败。
- [ ] 单测覆盖并通过。

---

## 2. 方案

### 两阶段命名协议
1) 计算 `dataset_plan`（纯本地、无副作用）
2) 调用方提供 `dataset_naming` 后再执行真实导入与数据集落盘

### 数据集指纹（signature）
- 指纹定义：数据集 `dataSetDetail.dataSetModelConfigs` 中涉及的语义模型 `bizName` 集合（排序后）。
- 用途：覆盖导入后 old/new 数据集 ID 映射，避免依赖 dataset.bizName/name 稳定。

### 影响范围
```yaml
涉及模块:
  - mcp: 工具签名与导入前命名闸门
  - import_validation: dataset_naming 校验与错误码
  - supersonic: 数据集 upsert 使用调用方命名
  - 引用迁移: dataset id 映射策略更新
涉及文件:
  - src/mf2s2/mcp_server.py
  - src/mf2s2/import_validation.py
  - src/mf2s2/supersonic/importer.py
  - tests/*
```

