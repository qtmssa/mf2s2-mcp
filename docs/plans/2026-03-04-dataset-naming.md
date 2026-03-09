# Dataset Naming (Supersonic) 方案说明

**目标**：数据集名称（尤其是 `bizName`）对 Supersonic 大模型生成 SQL 至关重要，因此必须由 MCP 调用方提供语义丰富的命名，而不是由导入器按规则自动命名。

## 两阶段导入协议

1. 调用 `import_local` / `import_remote`（不传 `dataset_naming`）
2. 工具返回：
   - `status=dataset_naming_required`
   - `dataset_plan`: 需要命名的数据集分组列表（每项包含 `root_model_biz_name` 与 `model_biz_names`）
3. 调用方为每个 `root_model_biz_name` 补齐命名后再次调用导入工具：
   - `dataset_naming[].name`: 展示名（语义化）
   - `dataset_naming[].biz_name`: SQL 标识符（合法标识符，推荐英文小写 + 下划线）
   - `dataset_naming[].description`: 可选

## 覆盖导入的引用迁移

覆盖导入时，旧数据集与新数据集的 ID 迁移不再依赖 `dataset.bizName/name` 相同，而改为按“数据集包含的语义模型集合（bizName 集合）签名”匹配 old→new 数据集 ID，避免自定义命名导致迁移失败。

## 相关实现位置
- MCP：`src/mf2s2/mcp_server.py`
- 校验：`src/mf2s2/import_validation.py`
- Supersonic 导入器：`src/mf2s2/supersonic/importer.py`

