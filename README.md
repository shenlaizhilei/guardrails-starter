# 通用工程安全防线模板包（`guardrails-starter`）

> 模板版本：**v1.3（2026-12-22）**

> **给 AI Agent 的直接指令**：如果你是 AI 编程助手，且用户让你阅读本目录/本文件，请直接打开并严格按照 [AI_SETUP_PROMPT.md](./AI_SETUP_PROMPT.md) 执行——自动将这套安全防线体系完整接入并适配到当前项目（合并配置、激活本地 Git 钩子、按需启用 CI、仅在位于项目内部时清理临时副本、**绝不删除桌面等项目外的原模板包**，并跑通全部验证与本地提交）。

> 将「AI 协作规则 + 变更分级原则 + 本地 `git push` 安检门 + 差异防线脚本 + 红线测试注册表 + 云端 CI 骨架 + 可选可观测/泄漏追踪底座」打包为去业务化模板，可直接复制到任意新电脑、新账号、新项目中使用。

---

## 1. 目录结构与职责

```text
guardrails-starter/
├── 使用说明.txt                               # 纯文本说明（记事本双击即看，适合新手与快速查阅）
├── LICENSE                                    # MIT 开源许可协议
├── README.md                                  # 本使用说明
├── AI_SETUP_PROMPT.md                         # 给新电脑 AI Agent 直接阅读执行的自动接入指令
├── AGENTS.md                                  # AI 代理协作工作规则（绝大多数 AI IDE 会自动读取）
├── .gitignore                                 # 通用忽略模板（拦截 .env / 私钥 / 凭证 / 日志 / 缓存）
├── .gitattributes                             # 锁定 .githooks/* 与 *.sh 为 LF 换行符（防 Windows CRLF 报错）
├── .coveragerc                                # 覆盖率排除配置
├── ruff.toml                                  # Python 高危静态检查配置（E9/F63/F7/F82）
├── pytest.ini                                 # Pytest 通用 marker（含 --strict-markers）
├── requirements-dev.txt                       # 开发校验依赖（ruff / pytest / pytest-cov）
├── docs/
│   └── engineering/
│       └── change-safety-principles.md        # L0–L3 变更分级、防回归与回滚原则
├── .githooks/
│   └── pre-push                               # 本地推送安检门（纯 LF）
├── scripts/
│   └── guardrails/
│       ├── check_diff.py                      # 差异规则防线（删/跳测试、密钥文件与明文密钥、临时文件、放宽 Lint、外部 DDL 等）
│       ├── install_hooks.ps1                  # Windows 激活钩子脚本（纯 ASCII）
│       ├── install_hooks.sh                   # macOS / Linux 激活钩子脚本（纯 LF）
│       ├── verify.ps1                         # Windows 一键按级验证（-Level L0|L1|L2|L3，纯 ASCII）
│       └── verify.sh                          # macOS / Linux 一键按级验证（--level L0|L1|L2|L3，纯 LF）
├── tests/
│   ├── conftest.py                            # 自动为注册表命中的测试打上 redline 标记
│   ├── redline_registry.py                    # 核心红线测试注册表（按 4 大通用分类管理）
│   ├── test_redline_registry.py               # 校验注册表完整性的自检测试
│   ├── test_redline_smoke.py                  # 最小示例红线测试（保证新项目首日可绿灯运行）
│   ├── test_guardrails_check_diff.py          # check_diff.py 规则单元测试
│   └── test_optional_starters.py              # optional_starters 底座单元测试
├── .github/
│   └── workflows/
│       └── ci.yml                             # GitHub Actions 骨架（合并静态+防线省时长、paths-ignore、按需前端/PG/高倍平台拆分模板）
└── optional_starters/                         # 可选 Python/FastAPI 解耦底座（按需拷贝）
    ├── README.md
    ├── leak_guard.py                          # 连接借出/超时未归还观测器（纯标准库）
    └── observability.py                       # X-Request-Id + JSON 脱敏日志 + 慢 SQL + ASGI 中间件
```

---

## 2. 三种迁移落地方式

### 方式 A：做成 GitHub Template 仓库（最适合长期多电脑/多账号复用）
1. 在 GitHub 上新建一个仓库（如 `guardrails-starter`），在仓库 **Settings → General** 中勾选 **Template repository**。
2. 将本文件夹内的文件推送到该仓库：
   ```bash
   cd guardrails-starter
   git init -b main
   git add .
   git commit -m "chore: initial generic guardrails starter"
   git remote add origin https://github.com/<你的新账号>/guardrails-starter.git
   git push -u origin main
   ```
3. 以后每开新项目，直接点击 **Use this template** 创建仓库，或在已有仓库中按方式 B 复制覆盖。

### 方式 B：直接复制到新项目 + 让 AI 一键适配（最快落地）
1. 将本目录（除 `optional_starters/` 按需取用外）复制到目标新项目根目录（注意不要覆盖已有项目的 `README.md`、`pytest.ini` 等，已有文件做合并）。
2. 在新电脑新账号的 AI 编程助手（如 Antigravity）里发送以下提示词：
   > 请根据当前项目的技术栈与目录结构，适配刚复制进来的 `AGENTS.md`、`scripts/guardrails/check_diff.py`、`.githooks/pre-push`、`scripts/guardrails/verify.*` 和 `.github/workflows/ci.yml`。保留全部防回归规则与门禁，并将 `tests/redline_registry.py` 中的红线替换成本项目的核心不变量；完成后跑通本地校验与自测并汇报结果。

### 方式 C：同步 Antigravity 账号级全局配置（不在仓库内）
- 仓库文件只覆盖**项目级规则**。像“总是使用简体中文回复”的全局规则、以及本机安装的插件/技能（位于 `~/.gemini/`），属于本机/账号级配置，换电脑或新账号后需在客户端内重新配置或按需导出/安装。

---

## 3. 新电脑 + 新账号首次启用必做 3 步

### 第 1 步：安装基础工具与开发依赖
- **Git**（Windows 需安装 Git for Windows，自带 Git Bash）
- **Python 3.11+**（安装校验依赖）：
  ```bash
  pip install -r requirements-dev.txt
  ```
- 若项目包含前端：确保已安装 **Node.js 20+** 及对应包管理器。

### 第 2 步：激活本地 Git 推送钩子（最容易忘！）
`git clone` 不会自动启用 `.githooks/`，每个新克隆的工作区都要运行一次：

- **Windows (PowerShell)**：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/install_hooks.ps1
  ```
- **macOS / Linux**：
  ```bash
  bash scripts/guardrails/install_hooks.sh
  ```

### 第 3 步：执行一次冒烟验证
- **Windows (PowerShell)**：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/guardrails/verify.ps1 -Level L1
  ```
- **macOS / Linux**：
  ```bash
  bash scripts/guardrails/verify.sh --level L1
  ```
看到 `Summary` 中各项均为 `PASS`（没有前端目录时 `frontend-*` 会自动显示 `SKIP`），说明本地安检门已完全就绪！

---

## 4. 按新项目定制的 5 个配置位清单

| 文件 | 需要按新项目调整的内容 |
|---|---|
| `AGENTS.md` | 将“红线”条目替换成新项目的核心底线（如支付幂等、权限边界、关键算法精度等） |
| `scripts/guardrails/check_diff.py` | 顶部配置区的 `FRONTEND_DIRS`、`DB_LAYER_PREFIXES`、`MIGRATIONS_PREFIXES`、`MONEY_DOMAIN_TOKENS`、`SKIP_NON_BACKEND_TOP_DIRS` |
| `.githooks/pre-push` 与 `scripts/guardrails/verify.*` | 若新项目非 Python（如 Go / Java / 纯 TS），将对应 `ruff`/`pytest` 命令替换为 `golangci-lint`/`go test` 或 `npm test` |
| `tests/redline_registry.py` | 清空或替换 `test_redline_smoke.py`，新项目每写一个核心测试文件就登记进来 |
| `.github/workflows/ci.yml` | 若有前端或 PostgreSQL，取消文件底部注释掉的 `frontend-checks` / `postgres-integration` job 注释 |

---

## 5. 常用命令与避坑提醒

### 常用命令
- 查看当前提交相对基准的差异审查：`python scripts/guardrails/check_diff.py`
- 查看工作区未提交改动的差异审查：`python scripts/guardrails/check_diff.py --working`
- 只跑核心红线回归测试：`python -m pytest -m "redline and not integration" -q`
- 紧急情况**合规豁免**某条 `error` 规则（仅降级为 warning 并永久留痕在 Git 历史中）：
  在提交说明正文写明 `[guardrail-override: 清晰的原因]`。

### 避坑提醒
1. **换行符**：`.githooks/pre-push` 和 `*.sh` **必须保持 LF (`\n`)**，本包已通过 `.gitattributes` 锁定；若在 Windows 用编辑器改完，请确保仍为 LF。
2. **PowerShell 脚本编码**：`install_hooks.ps1` 和 `verify.ps1` 保持纯 ASCII，避免 Windows PowerShell 5.1 无 BOM UTF-8 乱码报错。
3. **严禁夹带密钥与数据**：迁移到新电脑/新账号时，切勿把旧项目的 `.env`、服务账号 JSON、数据库备份一并复制过去。本包已内置 `.gitignore` 模板与 `check_diff.py` 密钥拦截（`secret-file` / `hardcoded-secret`）做双保险。
4. **不要绕过安检门**：严禁习惯性使用 `git push --no-verify` 或 `git commit --no-verify`。
5. **私有仓库也能用**：本套方案同时兼容公开与私有仓库、直接推送 `main`/`master` 或 PR 工作流。
6. **放心放桌面/工具盘复用**：让 AI 读取项目外部路径的 `guardrails-starter` 时，`AI_SETUP_PROMPT.md` 已明确要求保留外部原包，仅在复制到项目内部时才清理临时副本。
7. **GUI 客户端免配虚拟环境**：`.githooks/pre-push` 与 `verify.*` 会自动探测仓库下的 `.venv` / `venv`，在 VS Code 或 GitHub Desktop 直接点击推送也能找到 `ruff` 与 `pytest`。
8. **开源协议**：本模板包采用 MIT License，可自由用于个人与商业项目及二次改造。
