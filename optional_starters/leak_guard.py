# -*- coding: utf-8 -*-
"""通用数据库连接借出与泄漏观测器（纯标准库，仅追踪不干扰连接池归还）。"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import threading
import time
import traceback
from typing import Any

logger = logging.getLogger(__name__)


def _parse_default_warn_sec() -> float:
    raw = (os.getenv("DB_CONN_HOLD_WARN_SEC", "15.0") or "").strip()
    try:
        val = float(raw)
        return val if val > 0 else 15.0
    except ValueError:
        return 15.0


DEFAULT_HOLD_WARN_SEC: float = _parse_default_warn_sec()


@dataclass(frozen=True)
class BorrowRecord:
    conn_id: int
    acquired_at: float
    thread_name: str
    scope: str | None
    stack_hint: str = ""


_LOCK = threading.Lock()
_ACTIVE_BORROWS: dict[int, BorrowRecord] = {}


def record_borrow(
    conn: Any,
    scope: str | None = None,
    *,
    capture_stack: bool | None = None,
) -> None:
    """登记连接借出时间与作用域（内部全兜底，绝不阻断业务）。"""
    if conn is None:
        return
    try:
        need_stack = (
            capture_stack
            if capture_stack is not None
            else (os.getenv("DB_LEAK_CAPTURE_STACK", "").strip() == "1")
        )
        stack_hint = ""
        if need_stack:
            stack_hint = " | ".join(line.strip() for line in traceback.format_stack(limit=6)[:-1])
        rec = BorrowRecord(
            conn_id=id(conn),
            acquired_at=time.monotonic(),
            thread_name=threading.current_thread().name,
            scope=scope,
            stack_hint=stack_hint,
        )
        with _LOCK:
            _ACTIVE_BORROWS[rec.conn_id] = rec
    except Exception as exc:
        logger.debug("[leak_guard] record_borrow ignored error: %s", exc)


def record_return(conn: Any, *, warn_threshold_sec: float | None = None) -> float | None:
    """登记连接归还，返回持有秒数；超龄归还输出告警日志。"""
    if conn is None:
        return None
    try:
        with _LOCK:
            rec = _ACTIVE_BORROWS.pop(id(conn), None)
        if rec is None:
            return None
        held = max(0.0, time.monotonic() - rec.acquired_at)
        threshold = DEFAULT_HOLD_WARN_SEC if warn_threshold_sec is None else float(warn_threshold_sec)
        if held >= threshold:
            logger.warning(
                "[leak_guard] long-held connection returned: conn_id=%s held=%.2fs scope=%s thread=%s stack=%s",
                rec.conn_id,
                held,
                rec.scope,
                rec.thread_name,
                rec.stack_hint or "-",
            )
        return held
    except Exception as exc:
        logger.debug("[leak_guard] record_return ignored error: %s", exc)
        return None


def inspect_active_borrows(warn_after_sec: float | None = None) -> dict[str, Any]:
    """返回当前未归还连接数及超龄列表，适合挂载到诊断/健康检查接口。"""
    threshold = DEFAULT_HOLD_WARN_SEC if warn_after_sec is None else float(warn_after_sec)
    now = time.monotonic()
    with _LOCK:
        records = list(_ACTIVE_BORROWS.values())

    stale_records: list[dict[str, Any]] = []
    for rec in records:
        held = max(0.0, now - rec.acquired_at)
        if held >= threshold:
            stale_records.append(
                {
                    "conn_id": rec.conn_id,
                    "held_sec": round(held, 3),
                    "scope": rec.scope,
                    "thread_name": rec.thread_name,
                    "stack_hint": rec.stack_hint,
                }
            )
    return {
        "active_count": len(records),
        "stale_count": len(stale_records),
        "warn_after_sec": threshold,
        "stale_records": stale_records,
    }


def reset_borrow_tracker() -> None:
    """清空追踪表（仅供单元测试使用）。"""
    with _LOCK:
        _ACTIVE_BORROWS.clear()
