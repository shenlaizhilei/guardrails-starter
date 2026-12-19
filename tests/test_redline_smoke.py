# -*- coding: utf-8 -*-
"""最小示例红线测试：确保新项目启用第一天 `pytest -m redline` 即可跑通。

接入新项目后，请在 tests/redline_registry.py 中逐步登记真实的权限、金额、事务、数据一致性测试，
随后按需移除本占位测试。
"""

from decimal import Decimal


def test_redline_smoke_decimal_precision():
    # 示例红线：精确十进制加法不得产生浮点误差
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")
