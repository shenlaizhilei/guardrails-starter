# -*- coding: utf-8 -*-
"""optional_starters（leak_guard.py / observability.py）单元测试。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
from pathlib import Path
import re
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
OPT_DIR = ROOT_DIR / "optional_starters"


def _load_opt_module(name: str):
    spec = importlib.util.spec_from_file_location(f"opt_{name}", OPT_DIR / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"opt_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


leak_guard = _load_opt_module("leak_guard")
obs = _load_opt_module("observability")


def test_leak_guard_tracks_stale_borrows_and_return(caplog):
    leak_guard.reset_borrow_tracker()
    dummy_conn = object()
    leak_guard.record_borrow(dummy_conn, scope="tenant_demo", capture_stack=True)

    snap = leak_guard.inspect_active_borrows(warn_after_sec=0.0)
    assert snap["active_count"] == 1
    assert snap["stale_count"] == 1
    assert snap["stale_records"][0]["scope"] == "tenant_demo"
    assert snap["stale_records"][0]["stack_hint"] != ""

    with caplog.at_level(logging.WARNING, logger=leak_guard.logger.name):
        held = leak_guard.record_return(dummy_conn, warn_threshold_sec=0.0)
    assert held is not None and held >= 0.0
    assert "long-held connection returned" in caplog.text
    assert leak_guard.inspect_active_borrows()["active_count"] == 0


def test_observability_request_id_and_json_extra_redaction():
    assert obs.resolve_request_id("trace-001.ok") == "trace-001.ok"
    generated = obs.resolve_request_id("bad id!")
    assert re.fullmatch(r"[0-9a-f]{16}", generated)

    t1 = obs.current_request_id.set("req-test-001")
    t2 = obs.current_tenant.set("t_alpha")
    t3 = obs.current_user.set("tester")
    try:
        rec = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="order created",
            args=(),
            exc_info=None,
        )
        rec.order_id = 42
        rec.api_key = "should-hide"
        rec.session_cookie = "c=1"
        rec.nested = {"passwd": "p1", "ok": "yes"}
        obs.ContextInjectFilter().filter(rec)

        data = json.loads(obs.JsonLogFormatter().format(rec))
        assert data["request_id"] == "req-test-001"
        assert data["tenant"] == "t_alpha"
        assert data["user"] == "tester"
        assert data["order_id"] == 42
        assert data["api_key"] == "***"
        assert data["session_cookie"] == "***"
        assert data["nested"] == {"passwd": "***", "ok": "yes"}

        text = obs.TextContextFormatter().format(rec)
        assert "[req=req-test-001 tenant=t_alpha]" in text
    finally:
        obs.current_user.reset(t3)
        obs.current_tenant.reset(t2)
        obs.current_request_id.reset(t1)


def test_observability_logging_caplog_and_slow_sql(monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    assert obs.resolve_log_format() == "json"

    assert obs.configure_structured_logging(level="INFO", log_format="json") == "json"
    assert obs.configure_structured_logging(level="INFO", log_format="json") == "json"
    root = logging.getLogger()
    assert len([h for h in root.handlers if getattr(h, "_generic_obs_handler", False)]) == 1

    with caplog.at_level(logging.INFO, logger="test.obs_caplog"):
        logging.getLogger("test.obs_caplog").info("caplog alive")
    assert "caplog alive" in caplog.text

    obs.reset_slow_sql_metrics()
    monkeypatch.setenv("SLOW_SQL_THRESHOLD_MS", "20")
    assert obs.record_sql_execution("SELECT 1", 5.0) is False
    assert obs.record_sql_execution("SELECT * FROM items\nWHERE id = %s", 45.2) is True
    snap = obs.get_slow_sql_snapshot(limit=5)
    assert snap["total_slow_count"] == 1
    assert snap["recent"][0]["sql_preview"] == "SELECT * FROM items WHERE id = %s"

    if obs._HAS_PSYCOPG2:
        import psycopg2.extensions

        assert issubclass(obs.ObservabilityConnection, psycopg2.extensions.connection)
        assert obs.ObservabilityConnection.__module__.startswith("psycopg2")


def test_request_observability_middleware_injects_request_id():
    sent: list[dict] = []

    async def dummy_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def dummy_receive():
        return {"type": "http.request", "body": b""}

    async def dummy_send(msg):
        sent.append(msg)

    mw = obs.RequestObservabilityMiddleware(dummy_app)
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/ping",
        "headers": [(b"x-request-id", b"trace-mw-001")],
        "state": {},
    }
    asyncio.run(mw(scope, dummy_receive, dummy_send))
    start_msg = next(m for m in sent if m["type"] == "http.response.start")
    hdrs = dict(start_msg["headers"])
    assert hdrs[b"x-request-id"] == b"trace-mw-001"
    assert scope["state"]["request_id"] == "trace-mw-001"

    # 非 HTTP 作用域直通
    ws_called = []

    async def ws_app(scope, receive, send):
        ws_called.append(scope["type"])

    asyncio.run(obs.RequestObservabilityMiddleware(ws_app)({"type": "websocket"}, dummy_receive, dummy_send))
    assert ws_called == ["websocket"]
