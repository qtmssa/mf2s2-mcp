# 模块: cli

## 职责
- 提供 `mf2s2` 命令行入口
- 统一参数解析与命令分发

## 接口定义
- 命令入口: `mf2s2`
  - `serve`: 启动 MCP 服务
  - `convert`: 读取 MetricFlow YAML 并输出转换结果
  - `import`: 调用 Supersonic API 导入指标

## 行为规范
- 缺失关键环境变量时直接终止并提示
- `serve` 启动前执行 Supersonic 预检（登录 + API 可访问性），失败直接退出
- `serve` 预检阶段输出控制台日志（校验开始、登录结果、API 结果、服务地址）
- `dry-run` 仅输出载荷，不调用 API

## 依赖关系
- `config`
- `metricflow`
- `converter`
- `supersonic`
- `mcp`
