# 模块: compare

## 职责
- 对比导出的 MetricFlow YAML 与输入样例

## 接口定义
- `compare_directories(expected_root, actual_root)`

## 行为规范
- 仅比较 `.yml` 文件
- 规范化排序后比较内容
- 记录缺失或多余文件

## 依赖关系
- `pyyaml`
