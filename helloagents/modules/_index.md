# 模块索引

> 通过此文件快速定位模块文档

## 模块清单

| 模块 | 职责 | 状态 | 文档 |
|------|------|------|------|
| cli | CLI 命令入口 | 🚧 | [cli.md](./cli.md) |
| config | 环境变量配置 | 🚧 | [config.md](./config.md) |
| mcp | MCP 服务 | 🚧 | [mcp.md](./mcp.md) |
| metricflow | MetricFlow YAML 读取 | 🚧 | [metricflow.md](./metricflow.md) |
| mapping | MetricFlow → Supersonic 概念映射 | 🚧 | [mapping.md](./mapping.md) |
| import_validation | 导入前严格预校验 | 🚧 | [import_validation.md](./import_validation.md) |
| converter | 指标转换 | 🚧 | [converter.md](./converter.md) |
| supersonic | Supersonic API 客户端 | 🚧 | [supersonic.md](./supersonic.md) |
| compare | 导出结果对比 | 🚧 | [compare.md](./compare.md) |
| tools | 客户端 ZIP 打包/解压工具 | 🚧 | [tools.md](./tools.md) |

## 模块依赖关系

```
cli → config
cli → metricflow → converter → supersonic
mcp → config
mcp → import_validation
mcp → metricflow → mapping → supersonic
mcp → supersonic → compare
```

## 状态说明
- ✅ 稳定
- 🚧 开发中
- 📝 规划中
