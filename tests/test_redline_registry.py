# -*- coding: utf-8 -*-
"""校验红线测试注册表与文件映射有效性。"""

import importlib.util
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location("redline_registry", TESTS_DIR / "redline_registry.py")
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(_MOD)


def test_all_redline_categories_defined_and_non_empty():
    assert len(_MOD.REDLINE_CATEGORIES) >= 1
    assert set(_MOD.REDLINE_TEST_FILES.keys()) == set(_MOD.REDLINE_CATEGORIES)
    for category, filenames in _MOD.REDLINE_TEST_FILES.items():
        assert len(filenames) >= 1, f"{category} 至少需要登记 1 个测试文件"


def test_all_registered_redline_test_files_exist_and_unique():
    for category, filenames in _MOD.REDLINE_TEST_FILES.items():
        assert len(filenames) == len(set(filenames)), f"{category} 存在重复文件名"
        for fname in filenames:
            fpath = TESTS_DIR / fname
            assert fpath.is_file() and fpath.stat().st_size > 0, f"{category} 文件不存在或为空: {fname}"


def test_reverse_lookup_returns_markers_or_empty():
    assert set(_MOD.get_redline_markers_for_filename("test_redline_smoke.py")) == set(
        _MOD.REDLINE_CATEGORIES
    )
    assert _MOD.get_redline_markers_for_filename("test_unregistered.py") == ()
