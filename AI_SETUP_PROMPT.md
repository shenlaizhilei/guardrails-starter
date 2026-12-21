# 给 AI Agent 的自动接入指令

> **如果你是 AI 编程助手，且用户让你阅读本文件或整个 `guardrails-starter` 目录**：
> 请直接把这套通用工程安全防线体系完整接入并适配到**当前目标项目**，按以下 7 步一次完成，尽量少打扰用户。

---

## 执行步骤

1. **探测目标项目现状**
   - **防误操作确认**：先判断当前工作区是不是 `guardrails-starter` 模板包本身（例如工作区根目录直接存在 `AI_SETUP_PROMPT.md` 且无业务代码）。如果是，**先向用户询问目标项目目录路径**，绝不要原地修改或删除模板包本身！
   - 若目标项目目录尚未初始化 Git 仓库（无 `.git/`），先询问用户是否需要执行 `git init -b main` 再继续。
   - 检查目标项目的根目录结构、语言/框架、包管理器、现有测试与 Lint 工具、以及是否已有 `AGENTS.md`、`.gitignore`、`.gitattributes`、`.githooks/`、`.github/workflows/`、`pytest.ini`、`ruff.toml`、`.coveragerc`、`requirements-dev.txt`。
   - **严禁粗暴覆盖**已有配置文件；已有文件必须做合并。
   - 若当前目录是一个**全新空项目**且看不出技术栈，或无法判断核心业务底线，先一次性只追问 2 个简短问题再继续：
     1. 计划使用什么技术栈（例如：Python + React / Go / Next.js）？
     2. 最怕改坏的 1~3 条业务底线是什么（例如：不能重复扣款、用户数据不能互串）？

2. **接入通用防线文件**
   - 从本目录复制/合并以下内容到目标项目：
     - `AGENTS.md`
     - `docs/engineering/change-safety-principles.md`
     - `.gitignore`（与目标项目原有忽略规则合并，务必保留密钥与临时文件条目）
     - `.gitattributes`
     - `.githooks/pre-push`
     - `scripts/guardrails/check_diff.py`
     - `scripts/guardrails/install_hooks.ps1` 与 `scripts/guardrails/install_hooks.sh`
     - `scripts/guardrails/verify.ps1` 与 `scripts/guardrails/verify.sh`
     - `.github/workflows/ci.yml`
   - 若目标项目包含 **Python**：同时合并/接入 `ruff.toml`、`pytest.ini`、`requirements-dev.txt`、`.coveragerc`、`tests/conftest.py`、`tests/redline_registry.py`、`tests/test_redline_registry.py`、`tests/test_guardrails_check_diff.py`（若尚无真实红线测试，先保留 `tests/test_redline_smoke.py`）。
   - `optional_starters/`（`leak_guard.py`、`observability.py`）仅在目标项目为 **Python / FastAPI** 且确实需要时按需接入，否则跳过。

3. **按目标项目适配配置**
   - **`scripts/guardrails/check_diff.py`**：按实际目录更新顶部的 `FRONTEND_DIRS`、`SKIP_NON_BACKEND_TOP_DIRS`、`DB_LAYER_FILES`、`DB_LAYER_PREFIXES`、`MIGRATIONS_PREFIXES`、`TEMP_DIR_NAMES`、`MONEY_DOMAIN_TOKENS`。
   - **`.githooks/pre-push` 与 `scripts/guardrails/verify.*`**：若目标项目非 Python（如 TypeScript / Go / Java），将 `ruff`/`pytest` 替换为对应语言的 linter 与 test runner，保留同样的分层门禁与退出码语义。
   - **`.github/workflows/ci.yml`**：保留合并后的 `static-and-guardrails`（静态检查 + 差异防线）与单元测试/红线汇总；保持 `cancel-in-progress` 仅对 `pull_request` 生效；若项目有前端、PostgreSQL 或多倍计费平台（Windows/macOS）专项测试，按文件底部注释模板启用或拆分为独立 `paths` 触发 workflow。

4. **定制核心红线**
   - 将 `AGENTS.md` 和 `docs/engineering/change-safety-principles.md` 中的占位红线替换为目标项目的真实核心不变量。
   - Python 项目把已有的核心测试文件登记进 `tests/redline_registry.py`（在确认存在真实红线测试后可移除占位 `test_redline_smoke.py`）。
   - 如果是已有代码的项目，先基于代码库自行推断初版红线，在最终汇报中列给用户确认即可，无需中途反复打断。

5. **安装依赖并激活本地 Git 钩子**
   - 保持 `.githooks/pre-push` 与 `*.sh` 为 **纯 LF (`\n`)** 换行符；保持 `install_hooks.ps1` 与 `verify.ps1` 为 **纯 ASCII**（兼容 Windows PowerShell 5.1）。
   - Python 项目安装校验依赖：`pip install -r requirements-dev.txt`（使用项目既有的虚拟环境，若有）。
   - 若目标项目已是 Git 仓库，按当前系统激活钩子并写入跨平台可执行权限：
     - Windows：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/install_hooks.ps1`
     - macOS / Linux：`bash scripts/guardrails/install_hooks.sh`
     - 将钩子与脚本加入 Git 索引后执行：
       `git update-index --chmod=+x .githooks/pre-push scripts/guardrails/install_hooks.sh scripts/guardrails/verify.sh`
       确保从 Windows 推送后在 macOS / Linux 检出仍保持可执行权限。

6. **安全清理临时副本（严禁误删外部原模板包！）**
   - **仅当** `guardrails-starter/` 是放在**目标项目目录内部**的临时子目录（例如 `<目标项目>/guardrails-starter/`）时，才在完成复制与适配后删除该子目录（含其中 `AI_SETUP_PROMPT.md`）。
   - 如果用户让你读取的是**目标项目外部**的路径（例如桌面、下载目录或共享盘里的 `guardrails-starter`），**严禁删除或修改外部原模板包**，保留供以后其他项目继续复用！
   - 如果用户明确说“本仓库本身就是用来做 Template 模板仓库的”，则保留全部文件、不要删除。

7. **执行验证、本地提交并汇报**
   - 跑一遍完整本地验证：
     - Windows：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/verify.ps1 -Level L1`
     - macOS / Linux：`bash scripts/guardrails/verify.sh --level L1`
   - 至少验证 `check_diff.py` 单元测试、静态检查与红线测试全部通过（若修改了 shell 脚本，顺手跑 `bash -n`）。
   - 在目标项目为 Git 仓库且验证全绿的前提下，**在本地创建一次干净提交**（例如 `git commit -m "chore(guardrails): 接入通用工程安全防线体系" -m "等级: L1"`），**默认不要自动 `git push`**，除非用户明确要求推送，方便用户随时审阅或回退。
   - 最终用简体中文向用户汇报：
     1. 接入/合并了哪些文件、做了哪些项目专属适配；
     2. 写入了哪些初版红线（请用户确认或增删）；
     3. 实际执行的验证命令与关键输出（全部通过才算完成）；
     4. 提醒用户切勿提交任何 `.env` / 密钥文件，也不要使用 `--no-verify` 绕过本地推送门禁。
