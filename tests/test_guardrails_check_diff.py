# -*- coding: utf-8 -*-
"""通用差异规则防线脚本 check_diff.py 的单元测试。"""

import importlib.util
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    "check_diff", ROOT_DIR / "scripts" / "guardrails" / "check_diff.py"
)
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
sys.modules["check_diff"] = _MOD
_SPEC.loader.exec_module(_MOD)


def test_deleted_tests_error_and_cross_file_move_allowed():
    diff_deleted = """diff --git a/tests/test_sample.py b/tests/test_sample.py
--- a/tests/test_sample.py
+++ b/tests/test_sample.py
@@ -10,4 +10,1 @@
-def test_keep_me():
-    assert True
+def helper():
+    return 1
"""
    res = _MOD.analyze_diff(diff_deleted)
    assert [f.rule for f in res.errors] == ["deleted-tests"]

    diff_moved = """diff --git a/tests/test_old.py b/tests/test_old.py
--- a/tests/test_old.py
+++ b/tests/test_old.py
@@ -1,2 +1,0 @@
-def test_move_me():
-    assert True
diff --git a/tests/test_new.py b/tests/test_new.py
--- a/tests/test_new.py
+++ b/tests/test_new.py
@@ -0,0 +1,2 @@
+def test_move_me():
+    assert True
"""
    res_moved = _MOD.analyze_diff(diff_moved)
    assert res_moved.errors == []


def test_added_test_skip_detected_and_comments_ignored():
    diff = """diff --git a/tests/test_sample.py b/tests/test_sample.py
--- a/tests/test_sample.py
+++ b/tests/test_sample.py
@@ -5,0 +6,3 @@
+# pytest.mark.skip 注释不触发
+@pytest.mark.skip(reason="broken")
+def test_x():
diff --git a/frontend/e2e/login.spec.js b/frontend/e2e/login.spec.js
--- a/frontend/e2e/login.spec.js
+++ b/frontend/e2e/login.spec.js
@@ -1,0 +2,2 @@
+// test.only('comment')
+test.only('focus', async () => {});
"""
    res = _MOD.analyze_diff(diff)
    assert len(res.errors) == 2
    assert all(f.rule == "added-test-skip" for f in res.errors)


def test_temp_or_scratch_file_and_deleted_log_allowed():
    diff_add_temp = """diff --git a/frontend/scratch/tmp.cjs b/frontend/scratch/tmp.cjs
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/frontend/scratch/tmp.cjs
@@ -0,0 +1 @@
+console.log(1);
diff --git a/debug.log b/debug.log
new file mode 100644
--- /dev/null
+++ b/debug.log
diff --git a/old_debug.log b/old_debug.log
deleted file mode 100644
--- a/old_debug.log
+++ /dev/null
@@ -1 +0,0 @@
-old log line
"""
    res = _MOD.analyze_diff(diff_add_temp)
    assert [(f.rule, f.file) for f in res.errors] == [
        ("temp-or-scratch-file", "frontend/scratch/tmp.cjs"),
        ("temp-or-scratch-file", "debug.log"),
    ]


def test_relaxed_eslint_only_flags_eslint_config():
    diff = """diff --git a/frontend/eslint.config.js b/frontend/eslint.config.js
--- a/frontend/eslint.config.js
+++ b/frontend/eslint.config.js
@@ -36,0 +37 @@
+      'no-undef': 'off',
diff --git a/frontend/src/App.jsx b/frontend/src/App.jsx
--- a/frontend/src/App.jsx
+++ b/frontend/src/App.jsx
@@ -1,0 +2 @@
+const status = 'off';
"""
    res = _MOD.analyze_diff(diff)
    assert len(res.errors) == 1
    assert res.errors[0].rule == "relaxed-eslint"


def test_warnings_and_exclusions_for_print_raw_conn_savepoint_and_float():
    diff = """diff --git a/services/payment_service.py b/services/payment_service.py
--- a/services/payment_service.py
+++ b/services/payment_service.py
@@ -1,0 +2,7 @@
+    print("debug")
+    with tx.cursor() as c1:
+        pass
+    with uow.cursor() as c2:
+        pass
+    cur = conn.cursor()
+    cur.execute("SAVEPOINT sp_x")
+    val = float(raw_amt)
diff --git a/db/uow.py b/db/uow.py
--- a/db/uow.py
+++ b/db/uow.py
@@ -1,0 +2,2 @@
+    cur = conn.cursor()
+    cur.execute("SAVEPOINT sp_internal")
"""
    res = _MOD.analyze_diff(diff)
    assert res.errors == []
    assert [f.rule for f in res.warnings] == [
        "added-print",
        "added-raw-db-conn",
        "raw-savepoint-sql",
        "money-float",
    ]


def test_ddl_outside_migrations_error_and_whitelists():
    diff = """diff --git a/services/order_service.py b/services/order_service.py
--- a/services/order_service.py
+++ b/services/order_service.py
@@ -1,0 +2,2 @@
+# CREATE TABLE comment ignored
+    cur.execute("ALTER TABLE orders ADD COLUMN note TEXT")
diff --git a/db/migrations/0001_init.sql b/db/migrations/0001_init.sql
--- /dev/null
+++ b/db/migrations/0001_init.sql
@@ -0,0 +1,1 @@
+CREATE TABLE orders (id INT);
diff --git a/db/migrator.py b/db/migrator.py
--- a/db/migrator.py
+++ b/db/migrator.py
@@ -1,0 +2,1 @@
+    cur.execute("CREATE TABLE IF NOT EXISTS schema_migrations (id INT)")
diff --git a/tests/test_tmp.py b/tests/test_tmp.py
--- a/tests/test_tmp.py
+++ b/tests/test_tmp.py
@@ -1,0 +2,1 @@
+    conn.execute("CREATE TABLE t (id INT)")
"""
    res = _MOD.analyze_diff(diff)
    assert [(f.rule, f.file) for f in res.errors] == [
        ("ddl-outside-migrations", "services/order_service.py"),
    ]


def test_override_marker_and_cli_exit_codes(tmp_path):
    bad = tmp_path / "bad.diff"
    bad.write_text(
        "diff --git a/tests/test_a.py b/tests/test_a.py\n"
        "--- a/tests/test_a.py\n"
        "+++ b/tests/test_a.py\n"
        "@@ -1,0 +2 @@\n"
        "+@pytest.mark.skip\n",
        encoding="utf-8",
    )
    assert _MOD.main(["--diff-file", str(bad)]) == 1
    assert _MOD.main(["--diff-file", str(bad), "--commit-msg", "[guardrail-override: verified]"]) == 0


def test_secret_file_blocked_and_env_example_allowed():
    diff = """diff --git a/.env b/.env
new file mode 100644
--- /dev/null
+++ b/.env
@@ -0,0 +1 @@
+APP_ENV=prod
diff --git a/config/service-account-prod.json b/config/service-account-prod.json
new file mode 100644
--- /dev/null
+++ b/config/service-account-prod.json
@@ -0,0 +1 @@
+{}
diff --git a/certs/server.pem b/certs/server.pem
new file mode 100644
--- /dev/null
+++ b/certs/server.pem
@@ -0,0 +1 @@
+placeholder
diff --git a/.env.example b/.env.example
new file mode 100644
--- /dev/null
+++ b/.env.example
@@ -0,0 +1 @@
+API_KEY=replace_me
"""
    res = _MOD.analyze_diff(diff)
    assert [(f.rule, f.file) for f in res.errors] == [
        ("secret-file", ".env"),
        ("secret-file", "config/service-account-prod.json"),
        ("secret-file", "certs/server.pem"),
    ]


def test_hardcoded_secret_detected_and_overrideable():
    # 通过拼接构造测试样本，避免字面量触发 Push Protection 误报
    fake_gh = "ghp_" + "A" * 36
    fake_aws = "AKIA" + "1" * 16
    fake_pem = "-----BEGIN " + "PRIVATE KEY-----"
    diff = (
        "diff --git a/app/config.py b/app/config.py\n"
        "--- a/app/config.py\n"
        "+++ b/app/config.py\n"
        "@@ -1,0 +2,3 @@\n"
        f'+GITHUB_TOKEN = "{fake_gh}"\n'
        f'+AWS_KEY = "{fake_aws}"\n'
        f'+PEM = "{fake_pem}"\n'
        "diff --git a/.env.example b/.env.example\n"
        "--- a/.env.example\n"
        "+++ b/.env.example\n"
        "@@ -1,0 +2,1 @@\n"
        f'+GITHUB_TOKEN="{fake_gh}"\n'
    )
    res = _MOD.analyze_diff(diff)
    assert [(f.rule, f.file, f.line) for f in res.errors] == [
        ("hardcoded-secret", "app/config.py", 2),
        ("hardcoded-secret", "app/config.py", 3),
        ("hardcoded-secret", "app/config.py", 4),
    ]

    res_override = _MOD.analyze_diff(diff, commit_messages="[guardrail-override: fake test key]")
    assert res_override.errors == []
    assert len([f for f in res_override.warnings if f.rule == "hardcoded-secret"]) == 3


def test_quoted_utf8_path_binary_secret_and_extended_rules():
    # Git C-八进制转义中文路径：credentials_测试.json
    escaped_name = r'"b/credentials_\346\265\213\350\257\225.json"'
    fake_npm = "npm_" + "a" * 36
    fake_gl = "glpat-" + "b" * 22
    diff = (
        f"diff --git a/x.json {escaped_name}\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        f"+++ {escaped_name}\n"
        "@@ -0,0 +1 @@\n"
        "+{}\n"
        "diff --git a/certs/prod.p12 b/certs/prod.p12\n"
        "new file mode 100644\n"
        "Binary files /dev/null and b/certs/prod.p12 differ\n"
        "diff --git a/.eslintrc.json b/.eslintrc.json\n"
        "--- a/.eslintrc.json\n"
        "+++ b/.eslintrc.json\n"
        "@@ -1,0 +2 @@\n"
        '+    "no-unused-vars": "off"\n'
        "diff --git a/frontend/src/Button.test.tsx b/frontend/src/Button.test.tsx\n"
        "--- a/frontend/src/Button.test.tsx\n"
        "+++ b/frontend/src/Button.test.tsx\n"
        "@@ -1,0 +2 @@\n"
        "+it.only('focus', () => {});\n"
        "diff --git a/services/cleanup.py b/services/cleanup.py\n"
        "--- a/services/cleanup.py\n"
        "+++ b/services/cleanup.py\n"
        "@@ -1,0 +2 @@\n"
        '+    cur.execute("DROP TABLE old_orders")\n'
        "diff --git a/app/tokens.py b/app/tokens.py\n"
        "--- a/app/tokens.py\n"
        "+++ b/app/tokens.py\n"
        "@@ -1,0 +2,2 @@\n"
        f'+NPM = "{fake_npm}"\n'
        f'+GL = "{fake_gl}"\n'
    )
    res = _MOD.analyze_diff(diff)
    assert [(f.rule, f.file) for f in res.errors] == [
        ("secret-file", "credentials_测试.json"),
        ("secret-file", "certs/prod.p12"),
        ("relaxed-eslint", ".eslintrc.json"),
        ("added-test-skip", "frontend/src/Button.test.tsx"),
        ("ddl-outside-migrations", "services/cleanup.py"),
        ("hardcoded-secret", "app/tokens.py"),
        ("hardcoded-secret", "app/tokens.py"),
    ]


def test_merge_base_prevents_false_deleted_tests_on_behind_branch(tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()

    def _git(*args):
        subprocess.run(
            ["git", *args],
            cwd=str(repo),
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    _git("init", "-b", "main")
    _git("config", "user.name", "Tester")
    _git("config", "user.email", "tester@example.com")
    tests_dir = repo / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_a.py").write_text("def test_base():\n    assert True\n", encoding="utf-8")
    _git("add", ".")
    _git("commit", "-m", "base")

    # 从 base 切出 feature，仅新增一个业务文件
    _git("checkout", "-b", "feature")
    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git("add", ".")
    _git("commit", "-m", "feat")

    # main 前进并新增了一批测试（feature 分支落后于 main）
    _git("checkout", "main")
    (tests_dir / "test_b.py").write_text("def test_newer_on_main():\n    assert True\n", encoding="utf-8")
    _git("add", ".")
    _git("commit", "-m", "main adds test")

    diff_text, msg_text, _ = _MOD._collect_git_diff_and_messages(
        base="main", head="feature", working=False, cwd=repo
    )
    res = _MOD.analyze_diff(diff_text, commit_messages=msg_text)
    assert res.errors == []
