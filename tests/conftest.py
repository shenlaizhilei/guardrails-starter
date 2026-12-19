# -*- coding: utf-8 -*-
"""通用 Pytest 配置：自动按 tests/redline_registry.py 为核心测试打上 redline 标记。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

_rl_spec = importlib.util.spec_from_file_location(
    "redline_registry", Path(__file__).resolve().parent / "redline_registry.py"
)
_rl_mod = importlib.util.module_from_spec(_rl_spec)
assert _rl_spec and _rl_spec.loader
_rl_spec.loader.exec_module(_rl_mod)


def pytest_collection_modifyitems(items):
    for item in items:
        fname = Path(str(item.path)).name
        markers = _rl_mod.get_redline_markers_for_filename(fname)
        if markers:
            item.add_marker(pytest.mark.redline)
            for marker_name in markers:
                item.add_marker(getattr(pytest.mark, marker_name))
