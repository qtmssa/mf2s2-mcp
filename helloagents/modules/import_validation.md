# 模块: import_validation

## 职责
- 在导入 Supersonic 落盘前执行严格预校验（纯本地、无副作用）
- 阻断任何可能导致信息丢失/导入不全的问题，并给出结构化错误便于调用方大模型修正输入

## 接口定义
- `validate_project_for_import(project) -> list[dict]`
- `validate_dataset_naming_for_import(dataset_plan, *, dataset_naming) -> list[dict]`
- `format_validation_tool_error(errors) -> str`（包含 `MF2S2_VALIDATION_ERRORS=...` JSON）

## 行为规范
- 仅做静态检查：不访问 Supersonic、不写入 Supersonic
- 发现问题即返回错误清单，交由 MCP 工具层统一转为 `ToolError` 报错退出
- 典型阻断项：
  - 名称清洗（括号/空白等）会改变显示名
  - entity 与 dimension 同名导致 identifier 跳过
  - bizName 归一化后重名（模型/指标/维度等）
  - 指标无法静态确定所属语义模型（例如引用的 measure 在多个语义模型中同名导致歧义）
  - 指标归属推断严格只使用 `measure.name`（不会用 `expr/fieldName` 兜底）
  - 疑似外键字段能唯一匹配到某维表主键，但当前模型未声明 `foreign entity`（会导致外键标记与 ModelRela 缺失）
  - foreign entity 无法唯一匹配到 primary entity（ModelRela 推断失败，导入后 JOIN 关系缺失）
  - profiles.yml 推导的 Supersonic Database 配置字段超长（常见 varchar(255)）导致落盘失败
  - MCP 调用方提供的 `dataset_naming` 不完整或不合法（缺 root/name/biz_name/description、biz_name 非法、biz_name 重复、description 过短等）

## dataset_naming 相关错误码（节选）
- `E_DATASET_NAMING_REQUIRED`: 缺少 dataset_naming（或为空）
- `E_DATASET_NAMING_INCOMPLETE`: 未覆盖全部 root_model_biz_name
- `E_DATASET_NAMING_UNKNOWN_ROOT`: root_model_biz_name 不在本次 dataset_plan 中
- `E_DATASET_NAMING_DUPLICATE_ROOT`: root_model_biz_name 重复
- `E_DATASET_BIZNAME_INVALID`: biz_name 非法（不满足 SQL 标识符约束）
- `E_DATASET_BIZNAME_DUPLICATE`: biz_name 重复
- `E_DATASET_DESCRIPTION_REQUIRED`: description 缺失
- `E_DATASET_DESCRIPTION_TOO_SHORT`: description 不够详尽（至少 50 字符，或需同时包含“核心语义模型：...”与“关键指标：...”两项）

## 依赖关系
- `mapping`
- `supersonic.importer`（仅复用静态归属判定逻辑）
