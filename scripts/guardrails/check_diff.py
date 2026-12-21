# -*- coding: utf-8 -*-
"""通用差异规则防线检查脚本（Diff Guardrails）。

基于 git diff 检查是否存在禁止或高风险变更：
- error:
  - deleted-tests: 测试定义净减少
  - added-test-skip: 新增 skip/xfail/only/fixme 跳过或独占标记
  - temp-or-scratch-file: 提交日志/临时/scratch 文件
  - secret-file: 提交 .env / 私钥 / 凭证等敏感文件
  - hardcoded-secret: 新增高置信度明文密钥（私钥头 / Token / API Key）
  - relaxed-eslint: 在 eslint 配置中新增 'off' 放宽规则
  - ddl-outside-migrations: 在迁移目录外新增 ALTER/CREATE/DROP/TRUNCATE TABLE
- warning:
  - added-print: 后端新增 print()
  - added-raw-db-conn: 数据访问层外新增裸 get_connection() / .cursor()（自动排除 tx.cursor / uow.cursor）
  - raw-savepoint-sql: 数据访问层外手写 SAVEPOINT SQL
  - money-float: 资金/计费域服务新增 float()

如需在紧急情况下合法豁免 error，请在提交说明中注明：
    [guardrail-override: 清晰的原因]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import fnmatch
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

# ==================== 按新项目定制的配置区 ====================
FRONTEND_DIRS: tuple[str, ...] = ("frontend", "frontend_app", "web")
SKIP_NON_BACKEND_TOP_DIRS: frozenset[str] = frozenset({"tests", "scripts", "optional_starters"})
DB_LAYER_FILES: frozenset[str] = frozenset({"database.py", "db_sqlalchemy.py"})
DB_LAYER_PREFIXES: tuple[str, ...] = ("db/",)
MIGRATIONS_PREFIXES: tuple[str, ...] = ("db/migrations/", "migrations/", "alembic/versions/")
MIGRATIONS_EXEMPT_FILES: frozenset[str] = frozenset({"db/migrator.py"})
TEMP_DIR_NAMES: frozenset[str] = frozenset({"scratch", "temp_uploads", "temp_exports"})
MONEY_DOMAIN_TOKENS: tuple[str, ...] = ("payment", "billing", "finance", "invoice", "ledger", "order")
# ================================================================

EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
ZERO_SHA_RE = re.compile(r"^0+$")
OVERRIDE_RE = re.compile(r"\[guardrail-override:\s*([^\]]+)\]")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

PY_TEST_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+test_\w*\s*\(")
JS_TEST_DEF_RE = re.compile(r"^\s*(?:test|it)(?:\.[a-zA-Z]+)?\s*\(")

SKIP_PATTERNS = (
    "pytest.mark.skip",
    "pytest.mark.skipif",
    "pytest.mark.xfail",
    "pytest.skip(",
    "test.skip(",
    "test.only(",
    "test.fixme(",
    "it.skip(",
    "it.only(",
    "it.fixme(",
    "describe.skip(",
    "describe.only(",
)
RELAX_ESLINT_RE = re.compile(r"(?::\s*|\[\s*)['\"]off['\"]")
PRINT_RE = re.compile(r"\bprint\s*\(")
RAW_CONN_RE = re.compile(r"(?:\bget_connection\s*\(|(?<!\btx)(?<!\buow)\.cursor\s*\()")
RAW_SAVEPOINT_RE = re.compile(r"\bSAVEPOINT\s+[A-Za-z_{]", re.IGNORECASE)
DDL_TABLE_RE = re.compile(r"\b(?:ALTER|CREATE|DROP|TRUNCATE)\s+TABLE\b", re.IGNORECASE)
FLOAT_RE = re.compile(r"\bfloat\s*\(")

_SAFE_ENV_SUFFIXES = (".example", ".sample", ".template")
_SECRET_FILE_EXTS = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".secret", ".secret.enc")
_SECRET_EXACT_NAMES = frozenset({"id_rsa", "id_ed25519"})
SECRET_VALUE_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"
    r"|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{40,}\b"
    r"|\bglpat-[A-Za-z0-9_-]{20,}\b"
    r"|\bnpm_[A-Za-z0-9]{36}\b"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|\bsk-(?:proj-|ant-|[A-Za-z0-9]{20,})[A-Za-z0-9_-]{16,}\b"
    r"|\bxox[baprs]-[0-9A-Za-z-]{20,}\b"
    r"|\bAIza[0-9A-Za-z_-]{35}\b"
)
_BINARY_FILES_RE = re.compile(r"^Binary files (.+) and (.+) differ$")
_JS_TEST_FILE_RE = re.compile(r"\.(?:test|spec)\.(?:[cm]?js|jsx|[cm]?ts|tsx)$", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    level: str  # "error" | "warning"
    rule: str
    file: str
    line: int
    message: str


@dataclass
class CheckResult:
    findings: list[Finding] = field(default_factory=list)
    override_reason: str | None = None

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "warning"]


_SIMPLE_GIT_ESCAPES = {
    "a": 0x07,
    "b": 0x08,
    "t": 0x09,
    "n": 0x0A,
    "v": 0x0B,
    "f": 0x0C,
    "r": 0x0D,
    '"': 0x22,
    "\\": 0x5C,
}


def _unescape_git_quoted_path(raw: str) -> str:
    """解码 Git C-风格双引号转义路径（含 \\ooo 八进制 UTF-8 字节序列）。"""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if i + 3 < n and all(c in "01234567" for c in raw[i + 1 : i + 4]):
                out.append(int(raw[i + 1 : i + 4], 8))
                i += 4
                continue
            if nxt in _SIMPLE_GIT_ESCAPES:
                out.append(_SIMPLE_GIT_ESCAPES[nxt])
                i += 2
                continue
        out.extend(ch.encode("utf-8"))
        i += 1
    return out.decode("utf-8", errors="replace")


def _normalize_path(raw: str) -> str:
    p = raw.strip()
    if len(p) >= 2 and p.startswith('"') and p.endswith('"'):
        p = _unescape_git_quoted_path(p[1:-1])
    if p.startswith("a/") or p.startswith("b/"):
        p = p[2:]
    return p.replace("\\", "/")


def _is_comment_line(path: str, code_line: str) -> bool:
    stripped = code_line.lstrip()
    if not stripped:
        return True
    if path.endswith(".py"):
        return stripped.startswith("#")
    if path.endswith((".js", ".jsx", ".mjs", ".ts", ".tsx")):
        return stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*")
    return False


def _is_test_count_target(path: str) -> bool:
    if path == "tests/test_guardrails_check_diff.py":
        return False
    if path.startswith("tests/") and path.endswith(".py"):
        return True
    if any(path.startswith(f"{fe}/") for fe in FRONTEND_DIRS) and _JS_TEST_FILE_RE.search(path):
        return True
    if path.startswith("tests/") and _JS_TEST_FILE_RE.search(path):
        return True
    return False


def _is_skip_check_target(path: str) -> bool:
    if path == "tests/test_guardrails_check_diff.py":
        return False
    prefixes = ("tests/",) + tuple(f"{fe}/e2e/" for fe in FRONTEND_DIRS) + tuple(f"{fe}/tests/" for fe in FRONTEND_DIRS)
    if path.startswith(prefixes):
        return True
    if any(path.startswith(f"{fe}/") for fe in FRONTEND_DIRS) and _JS_TEST_FILE_RE.search(path):
        return True
    return False


def _is_eslint_config(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name.startswith("eslint.config.") or name.startswith(".eslintrc")


def _is_temp_or_scratch(path: str) -> bool:
    posix = PurePosixPath(path)
    if any(seg in TEMP_DIR_NAMES for seg in posix.parts):
        return True
    name = posix.name
    if name.endswith(".log"):
        return True
    if fnmatch.fnmatch(name, "*_diff*.txt"):
        return True
    if name in ("eslint_output.txt", "playwright_logs.txt"):
        return True
    return False


def _is_example_file(path: str) -> bool:
    return PurePosixPath(path).name.lower().endswith(_SAFE_ENV_SUFFIXES)


def _is_secret_file(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    if _is_example_file(path):
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    if name in _SECRET_EXACT_NAMES:
        return True
    if any(name.endswith(ext) for ext in _SECRET_FILE_EXTS):
        return True
    if fnmatch.fnmatch(name, "*credentials*.json") or fnmatch.fnmatch(name, "service-account*.json"):
        return True
    return False


def _is_secret_scan_target(path: str) -> bool:
    if path == "tests/test_guardrails_check_diff.py":
        return False
    return not _is_example_file(path)


def _is_backend_py(path: str) -> bool:
    if not path.endswith(".py"):
        return False
    posix = PurePosixPath(path)
    if posix.parts and posix.parts[0] in SKIP_NON_BACKEND_TOP_DIRS:
        return False
    if posix.parts and posix.parts[0] in FRONTEND_DIRS:
        return False
    return True


def _is_money_service(path: str) -> bool:
    if not path.startswith("services/") or not path.endswith(".py"):
        return False
    name = PurePosixPath(path).name.lower()
    return any(tok in name for tok in MONEY_DOMAIN_TOKENS)


def analyze_diff(diff_text: str, commit_messages: str = "") -> CheckResult:
    findings: list[Finding] = []
    override_reason: str | None = None
    if commit_messages:
        m = OVERRIDE_RE.search(commit_messages)
        if m and m.group(1).strip():
            override_reason = m.group(1).strip()

    current_file: str | None = None
    old_file: str | None = None
    old_line = 0
    new_line = 0
    in_hunk = False
    reported_temp_files: set[str] = set()
    reported_secret_files: set[str] = set()

    deleted_tests_total = 0
    added_tests_total = 0
    files_with_deleted_tests: list[tuple[str, int]] = []

    def _record_temp_if_needed(path: str) -> None:
        if path and path != "/dev/null":
            if path not in reported_temp_files and _is_temp_or_scratch(path):
                reported_temp_files.add(path)
                findings.append(
                    Finding(
                        level="error",
                        rule="temp-or-scratch-file",
                        file=path,
                        line=1,
                        message=f"禁止提交临时/日志/scratch 文件: {path}",
                    )
                )
            if path not in reported_secret_files and _is_secret_file(path):
                reported_secret_files.add(path)
                findings.append(
                    Finding(
                        level="error",
                        rule="secret-file",
                        file=path,
                        line=1,
                        message=f"禁止提交敏感凭证/环境/私钥文件: {path}",
                    )
                )

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("diff --git "):
            in_hunk = False
            current_file = None
            old_file = None
            parts = raw_line.split(" b/", 1)
            if len(parts) == 2:
                current_file = _normalize_path(parts[1])
            continue

        if raw_line.startswith("--- "):
            raw_old = raw_line[4:].strip()
            old_file = "/dev/null" if raw_old == "/dev/null" else _normalize_path(raw_old)
            continue

        if raw_line.startswith("+++ "):
            raw_new = raw_line[4:].strip()
            if raw_new == "/dev/null":
                current_file = None
            else:
                current_file = _normalize_path(raw_new)
                _record_temp_if_needed(current_file)
            in_hunk = False
            continue

        if raw_line.startswith("rename to ") or raw_line.startswith("copy to "):
            prefix = "rename to " if raw_line.startswith("rename to ") else "copy to "
            target = _normalize_path(raw_line[len(prefix):])
            current_file = target
            _record_temp_if_needed(target)
            continue

        if raw_line.startswith("Binary files "):
            bm = _BINARY_FILES_RE.match(raw_line)
            if bm:
                raw_new = bm.group(2).strip()
                if raw_new != "/dev/null":
                    target = _normalize_path(raw_new)
                    current_file = target
                    _record_temp_if_needed(target)
            in_hunk = False
            continue

        if raw_line.startswith("new file mode ") and current_file:
            _record_temp_if_needed(current_file)
            continue

        if raw_line.startswith("@@ "):
            hm = HUNK_RE.match(raw_line)
            if hm:
                old_line = int(hm.group(1))
                new_line = int(hm.group(2))
                in_hunk = True
            continue

        if not in_hunk or raw_line.startswith("\\"):
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            content = raw_line[1:]
            if current_file:
                if _is_test_count_target(current_file):
                    test_re = PY_TEST_DEF_RE if current_file.endswith(".py") else JS_TEST_DEF_RE
                    if test_re.match(content):
                        added_tests_total += 1

                if not _is_comment_line(current_file, content):
                    if _is_secret_scan_target(current_file) and SECRET_VALUE_RE.search(content):
                        findings.append(
                            Finding(
                                level="error",
                                rule="hardcoded-secret",
                                file=current_file,
                                line=new_line,
                                message="检测到疑似硬编码密钥/私钥/Token，请改用环境变量注入",
                            )
                        )
                    if _is_skip_check_target(current_file):
                        for pat in SKIP_PATTERNS:
                            if pat in content:
                                findings.append(
                                    Finding(
                                        level="error",
                                        rule="added-test-skip",
                                        file=current_file,
                                        line=new_line,
                                        message=f"禁止在测试中新增跳过/独占标记 `{pat}`",
                                    )
                                )
                                break

                    if _is_eslint_config(current_file) and RELAX_ESLINT_RE.search(content):
                        findings.append(
                            Finding(
                                level="error",
                                rule="relaxed-eslint",
                                file=current_file,
                                line=new_line,
                                message="禁止在 ESLint 配置中新增 'off' 放宽规则",
                            )
                        )

                    if _is_backend_py(current_file):
                        if PRINT_RE.search(content):
                            findings.append(
                                Finding(
                                    level="warning",
                                    rule="added-print",
                                    file=current_file,
                                    line=new_line,
                                    message="建议改用 logger 替代新增 print()",
                                )
                            )
                        name = PurePosixPath(current_file).name
                        in_db_layer = name in DB_LAYER_FILES or current_file.startswith(DB_LAYER_PREFIXES)
                        if not in_db_layer and RAW_CONN_RE.search(content):
                            findings.append(
                                Finding(
                                    level="warning",
                                    rule="added-raw-db-conn",
                                    file=current_file,
                                    line=new_line,
                                    message="建议复用统一数据访问层，避免新增裸 get_connection/cursor",
                                )
                            )
                        if not in_db_layer and RAW_SAVEPOINT_RE.search(content):
                            findings.append(
                                Finding(
                                    level="warning",
                                    rule="raw-savepoint-sql",
                                    file=current_file,
                                    line=new_line,
                                    message="建议改用统一的 savepoint 上下文管理器，避免手写 SAVEPOINT 漏释放",
                                )
                            )
                        in_migrations = (
                            current_file.startswith(MIGRATIONS_PREFIXES)
                            or current_file in MIGRATIONS_EXEMPT_FILES
                        )
                        if not in_migrations and DDL_TABLE_RE.search(content):
                            findings.append(
                                Finding(
                                    level="error",
                                    rule="ddl-outside-migrations",
                                    file=current_file,
                                    line=new_line,
                                    message="禁止在迁移目录外新增 ALTER/CREATE/DROP/TRUNCATE TABLE；请新增版本化迁移脚本",
                                )
                            )
                        if _is_money_service(current_file) and FLOAT_RE.search(content):
                            findings.append(
                                Finding(
                                    level="warning",
                                    rule="money-float",
                                    file=current_file,
                                    line=new_line,
                                    message="资金/计费域服务新增 float()，请确认未用于金额精度计算",
                                )
                            )
            new_line += 1
        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            content = raw_line[1:]
            del_path = current_file or (old_file if old_file != "/dev/null" else None)
            if del_path and _is_test_count_target(del_path):
                test_re = PY_TEST_DEF_RE if del_path.endswith(".py") else JS_TEST_DEF_RE
                if test_re.match(content):
                    deleted_tests_total += 1
                    files_with_deleted_tests.append((del_path, old_line))
            old_line += 1
        else:
            old_line += 1
            new_line += 1

    if deleted_tests_total > added_tests_total:
        first_file, first_line = files_with_deleted_tests[0]
        findings.append(
            Finding(
                level="error",
                rule="deleted-tests",
                file=first_file,
                line=first_line,
                message=(
                    f"测试定义数量净减少（删除 {deleted_tests_total} 条，新增 {added_tests_total} 条），"
                    "禁止通过删除测试让检查通过"
                ),
            )
        )

    if override_reason:
        findings = [
            Finding(
                level="warning" if f.level == "error" else f.level,
                rule=f.rule,
                file=f.file,
                line=f.line,
                message=f"[overridden] {f.message}",
            )
            for f in findings
        ]

    return CheckResult(findings=findings, override_reason=override_reason)


def _run_git(args: list[str], cwd: Path | None = None) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return proc.returncode, proc.stdout


def _rev_parse(ref: str, cwd: Path | None = None) -> str | None:
    rc, out = _run_git(["rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=cwd)
    if rc == 0:
        return out.strip()
    return None


def _resolve_base_ref(base: str | None, head_sha: str, cwd: Path | None = None) -> str:
    if base and not ZERO_SHA_RE.match(base.strip()):
        sha = _rev_parse(base.strip(), cwd=cwd)
        if sha:
            return sha

    for candidate in ("origin/main", "origin/master"):
        ref_sha = _rev_parse(candidate, cwd=cwd)
        if ref_sha and ref_sha != head_sha:
            return ref_sha

    prev_sha = _rev_parse(f"{head_sha}~1", cwd=cwd)
    if prev_sha:
        return prev_sha

    return EMPTY_TREE_SHA


def _collect_git_diff_and_messages(
    base: str | None, head: str, working: bool, cwd: Path | None = None
) -> tuple[str, str, str]:
    if working:
        _, diff_out = _run_git(["diff", "--unified=0", "HEAD"], cwd=cwd)
        return diff_out, "", "HEAD..WORKING"

    head_sha = _rev_parse(head, cwd=cwd)
    if not head_sha:
        _, diff_unstaged = _run_git(["diff", "--unified=0"], cwd=cwd)
        _, diff_staged = _run_git(["diff", "--cached", "--unified=0"], cwd=cwd)
        combined = "\n".join(part for part in (diff_unstaged, diff_staged) if part)
        return combined, "", "WORKING"

    base_sha = _resolve_base_ref(base, head_sha, cwd=cwd)
    effective_base = base_sha
    if base_sha != EMPTY_TREE_SHA:
        mb_rc, mb_out = _run_git(["merge-base", base_sha, head_sha], cwd=cwd)
        if mb_rc == 0 and mb_out.strip():
            effective_base = mb_out.strip()

    if effective_base == head_sha:
        if base and not ZERO_SHA_RE.match(base.strip()):
            return "", "", f"{effective_base[:8]}..{head_sha[:8]}"
        _, diff_out = _run_git(["diff", "--unified=0", "HEAD"], cwd=cwd)
        return diff_out, "", "HEAD..WORKING"

    _, diff_out = _run_git(["diff", "--unified=0", f"{effective_base}..{head_sha}"], cwd=cwd)
    if effective_base == EMPTY_TREE_SHA:
        _, msg_out = _run_git(["log", "--format=%B", head_sha], cwd=cwd)
    else:
        _, msg_out = _run_git(["log", "--format=%B", f"{effective_base}..{head_sha}"], cwd=cwd)
    return diff_out, msg_out, f"{effective_base[:8]}..{head_sha[:8]}"


def format_report(result: CheckResult, scope_label: str) -> str:
    lines: list[str] = [f"[check_diff] 检查范围: {scope_label}"]
    if result.override_reason:
        lines.append(f"[GUARDRAIL OVERRIDE] 已将 error 降级为 warning，豁免原因: {result.override_reason}")
    for f in result.findings:
        tag = "[ERROR]" if f.level == "error" else "[WARN] "
        lines.append(f"{tag} {f.file}:{f.line} [{f.rule}] {f.message}")
    lines.append(f"[check_diff] 汇总: {len(result.errors)} error(s), {len(result.warnings)} warning(s)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="检查 Git diff 是否违反变更安全防线规则")
    parser.add_argument("--base", default=None, help="基准 commit 或分支（默认自动解析 origin/main 或 HEAD~1）")
    parser.add_argument("--head", default="HEAD", help="目标 commit（默认 HEAD）")
    parser.add_argument("--working", action="store_true", help="直接检查工作区相对 HEAD 的未提交改动")
    parser.add_argument("--diff-file", default=None, help="从文件读取 unified diff（用于离线/单元测试）")
    parser.add_argument("--commit-msg", default="", help="配合 --diff-file 传入提交说明")
    args = parser.parse_args(argv)

    if args.diff_file:
        diff_text = Path(args.diff_file).read_text(encoding="utf-8", errors="replace")
        commit_messages = args.commit_msg
        scope_label = f"file:{args.diff_file}"
    else:
        diff_text, commit_messages, scope_label = _collect_git_diff_and_messages(
            base=args.base,
            head=args.head,
            working=args.working,
        )

    result = analyze_diff(diff_text, commit_messages=commit_messages)
    print(format_report(result, scope_label))
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
