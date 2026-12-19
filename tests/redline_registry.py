# -*- coding: utf-8 -*-
"""核心红线测试注册表（请按新项目的核心业务不变量维护）。

由 tests/conftest.py 自动读取并打上对应 redline_* 及汇总 redline 标记。
"""

from __future__ import annotations

REDLINE_CATEGORIES: tuple[str, ...] = (
    "redline_auth",
    "redline_money",
    "redline_txn",
    "redline_data",
)

REDLINE_TEST_FILES: dict[str, tuple[str, ...]] = {
    "redline_auth": (
        "test_redline_smoke.py",
    ),
    "redline_money": (
        "test_redline_smoke.py",
    ),
    "redline_txn": (
        "test_redline_smoke.py",
    ),
    "redline_data": (
        "test_redline_smoke.py",
    ),
}


def _build_reverse_index() -> dict[str, tuple[str, ...]]:
    mapping: dict[str, list[str]] = {}
    for marker_name, filenames in REDLINE_TEST_FILES.items():
        for fname in filenames:
            mapping.setdefault(fname, []).append(marker_name)
    return {fname: tuple(markers) for fname, markers in mapping.items()}


_FILE_TO_MARKERS: dict[str, tuple[str, ...]] = _build_reverse_index()


def get_redline_markers_for_filename(filename: str) -> tuple[str, ...]:
    """返回测试文件名命中的所有 redline_* 标记（未命中返回空元组）。"""
    return _FILE_TO_MARKERS.get(filename, ())
