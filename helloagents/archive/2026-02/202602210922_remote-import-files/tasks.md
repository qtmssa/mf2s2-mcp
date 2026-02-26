# 任务清单: remote-import-files

> **@status:** completed | 2026-02-21 10:26

目录: `helloagents/plan/202602210922_remote-import-files/`

---

## 任务状态符号说明

| 符号 | 状态 | 说明 |
|------|------|------|
| `[ ]` | pending | 待执行 |
| `[√]` | completed | 已完成 |
| `[X]` | failed | 执行失败 |
| `[-]` | skipped | 已跳过 |
| `[?]` | uncertain | 待确认 |

---

## 执行状态
```yaml
总任务: 7
已完成: 7
完成率: 100%
```

---

## 任务列表

### 1. 配置与核心逻辑

- [√] 1.1 在 `src/mf2s2/config.py` 中新增接收目录配置（`MF2S2_INBOX_DIR`）
  - 验证: `tests/test_config.py` 覆盖新字段默认值与覆盖逻辑

- [√] 1.2 在 `src/mf2s2/mcp_server.py` 中实现下载/归档与共享导入逻辑
  - 验证: 新增单元测试覆盖下载重试与归档路径生成

### 2. 工具重命名与行为调整

- [√] 2.1 将 MCP 工具重命名为 `import_remote` / `import_remote_v`
  - 验证: README 与 MCP 文档同步更新

- [√] 2.2 `import_local` 明确拒绝 URL 输入
  - 验证: 单元测试覆盖 URL 输入异常分支

### 3. 文档同步

- [√] 3.1 更新 `README.md` 与 `helloagents/modules/mcp.md`
  - 验证: 文档描述与代码接口一致

- [√] 3.2 更新 `helloagents/modules/tools.md`，去除对 ZIP 作为远程输入的依赖描述
  - 验证: 模块职责与当前行为一致

### 4. 测试与验证

- [√] 4.1 新增/更新 `tests/` 覆盖下载重试、归档路径、URL 输入校验
  - 验证: `pytest` 通过（如执行）

---

## 执行备注

> 执行过程中的重要记录

| 任务 | 状态 | 备注 |
|------|------|------|
