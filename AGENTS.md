# 本仓库代理工作规则

- 沟通语言：默认使用简体中文进行回复、注释与验证汇报。

完整原则见 `docs/engineering/change-safety-principles.md`，以下为必须遵守的要点。

## 动手前
- 先判定变更等级：
  - `L0`：纯样式、文案、文档
  - `L1`：单域业务逻辑、单个接口或脚本
  - `L2`：跨域改动、共享工具、事务处理、核心计算
  - `L3`：表结构迁移、认证授权/RBAC、数据隔离、核心资金/结算口径
  - 拿不准时按高一级处理。
- 先用 grep/搜索找出调用方，列出影响面。
- 修 bug 先写能复现问题的失败测试；重构先写锁定现有行为的特征测试。

## 红线（按新项目实际定制，触及即至少 L2）
- 认证授权与数据隔离（默认拒绝，禁止越权）
- 金额/关键数值精度（使用 `Decimal` / `decimal.js`，禁止用 `float` 做财务计算）
- 事务原子性（多表写入在同一事务中，部分失败全部回滚）
- 数据一致性与状态流转（唯一性约束、合法状态迁移）

## 改动时
- 一次只改一件事：重构、功能、样式分开提交。
- 只改任务范围内的代码，不顺手修无关问题（记录下来即可）。
- 大文件精确定位后编辑，禁止整文件重写或未经校验的批量正则替换。
- 兼容式演进：数据库按“扩展 → 迁移 → 收缩”分步推进；接口字段只增不删；搬迁的旧函数保留转发层。
- 禁止删除、跳过或放宽测试来让检查通过；禁止提交 scratch、调试和日志文件。
- 提交说明正文须注明 `等级: Lx`（L2 及以上附影响面清单）。
- 严禁使用 `git push --no-verify` 或 `git commit --no-verify` 绕过本地防线钩子。

## 完成前必须验证（按等级执行）
- 首次克隆/拉取本仓库后激活本地推送门禁：
  - Windows：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/install_hooks.ps1`
  - macOS/Linux：`bash scripts/guardrails/install_hooks.sh`
- 一键按级验证：
  - Windows：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/verify.ps1 -Level Lx`
  - macOS/Linux：`bash scripts/guardrails/verify.sh --level Lx`
- 常用单项检查：
  - `ruff check .`
  - `python -m pytest -m "redline and not integration" -q`
  - `python -m pytest -m "not integration" -q`
  - `python scripts/guardrails/check_diff.py`
- 汇报时附上执行的命令和关键输出；没有证据不算完成。

## 必须停下来询问的情况
需要放宽或删除测试、改动红线相关逻辑、执行 L3 变更、发现任务范围之外的严重问题。
