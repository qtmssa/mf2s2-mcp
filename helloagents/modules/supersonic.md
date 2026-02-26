# 模块: supersonic

## 职责
- 封装 Supersonic API 调用
- 登录获取 JWT 并注入 Authorization
- 执行覆盖式导入与导出

## 接口定义
- `login(username, password)`
- `list_*` / `create_*` / `update_*` / `delete_*`
- `SupersonicImporter.import_project(project)`
- `SupersonicExporter.export_project(output_dir, domain_name=None)`

## 行为规范
- App-Key 通过 Header 传递
- 指标路径可通过环境变量覆盖
- 登录接口使用 `/api/auth/user/login`
- 提供用户密码与数据库密码加密脚本

## 依赖关系
- `httpx`
