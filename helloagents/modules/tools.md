# 模块: tools

## 职责
- 提供 MetricFlow 工程的 ZIP 打包与解压工具（用于离线传输/调试）
- 输出可复用的 ZIP 文件（不再作为 MCP 远程导入输入）
- 提供安全解压与工程根目录解析能力

## 接口定义

### 函数: build_metricflow_zip(project_root, output_zip, exclude_dirs=("logs",), size_limit_bytes=1GB)
简要介绍: 打包 MetricFlow 工程并输出 base64 字符串。
参数:
- project_root: MetricFlow 工程根目录（必须包含 dbt_project.yml、profiles.yml、models/）。
- output_zip: 输出 ZIP 路径。
- exclude_dirs: 排除目录名（默认排除 logs/）。
- size_limit_bytes: ZIP 最大字节数（默认 1GB）。
返回: ZipResult(zip_path, size_bytes, base64_str)。

### 函数: unzip_metricflow_zip(zip_path, extract_root)
简要介绍: 安全解压 ZIP 并解析 MetricFlow 工程根目录。
参数:
- zip_path: ZIP 文件路径。
- extract_root: 解压输出目录。
返回: UnzipResult(extract_root, project_root)。

### CLI: tools/metricflow_zip.py
用法: `python tools/metricflow_zip.py --project <path> --output <zip>`
输出: base64 字符串（无 data URL 前缀）。

### CLI: tools/metricflow_unzip.py
用法: `python tools/metricflow_unzip.py --zip <zip> --output <dir>`
输出: 解析后的工程根目录路径。

## 行为规范
- ZIP 必须包含 dbt_project.yml、profiles.yml、models/。
- 排除 logs/ 目录及其子内容。
- ZIP 解压使用安全路径校验，防止路径穿越。
- 若 ZIP 仅包含单一顶层目录，自动下钻识别工程根目录。
- ZIP 大小超过 1GB 时直接失败并删除输出文件。

## 依赖关系
- 无（仅使用标准库）
