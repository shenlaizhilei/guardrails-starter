# -*- coding: utf-8 -*-
"""通用轻量可观测底座（完全解耦，零外部业务依赖）。

包含：
1. 全链路请求追踪号（X-Request-Id）ContextVar 与校验生成器
2. 结构化 JSON / 紧凑文本日志格式化器（敏感键名自动脱敏，兼容 pytest caplog）
3. 慢 SQL 监控与内存环形缓冲（绝不拼接 SQL 绑定参数）
4. 可选 psycopg2 / SQLAlchemy 慢 SQL 透明埋点
5. 纯 ASGI 请求关联与访问日志中间件 RequestObservabilityMiddleware
"""

from __future__ import annotations

from collections import deque
import contextvars
import datetime
import json
import logging
import os
import re
import sys
import threading
import time
from typing import Any
import uuid

current_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "obs_request_id", default=None
)
current_tenant: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "obs_tenant", default=None
)
current_user: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "obs_user", default=None
)

REQUEST_ID_HEADER = "X-Request-Id"
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,64}$")
_WS_RE = re.compile(r"\s+")
_SENSITIVE_KEY_TOKENS = (
    "password",
    "passwd",
    "token",
    "secret",
    "authorization",
    "api_key",
    "apikey",
    "cookie",
    "credential",
    "private_key",
)
_STANDARD_LOG_RECORD_ATTRS: frozenset[str] = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
) | frozenset({"message", "asctime", "obs_extra", "request_id", "tenant", "user"})
_EXTRA_SAFE_KEYS = frozenset(
    {
        "event",
        "method",
        "path",
        "status",
        "duration_ms",
        "threshold_ms",
        "sql_preview",
        "engine",
        "error_type",
        "error_count",
    }
)
_LOW_NOISE_PATHS = frozenset({"/api/health", "/health", "/healthz"})
_OBS_HANDLER_FLAG = "_generic_obs_handler"
_OBS_FILTER_FLAG = "_generic_obs_filter"
_SQLA_HOOK_FLAG = "_generic_slow_sql_installed"

_slow_sql_lock = threading.Lock()
_slow_sql_ring: deque[dict[str, Any]] = deque(maxlen=50)
_slow_sql_total_count: int = 0

_slow_sql_logger = logging.getLogger("db.slow_sql")
_access_logger = logging.getLogger("http.access")


def get_request_id() -> str | None:
    return current_request_id.get()


def resolve_request_id(incoming: str | None) -> str:
    if isinstance(incoming, str):
        candidate = incoming.strip()
        if _SAFE_REQ_ID_RE.match(candidate):
            return candidate
    return uuid.uuid4().hex[:16]


def _redact_value(key: str, value: Any) -> Any:
    low = key.lower()
    if any(tok in low for tok in _SENSITIVE_KEY_TOKENS):
        return "***"
    if isinstance(value, dict):
        return {str(k): _redact_value(str(k), v) for k, v in value.items()}
    return value


class ContextInjectFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = current_request_id.get()
        if not getattr(record, "tenant", None):
            record.tenant = current_tenant.get()
        if not getattr(record, "user", None):
            record.user = current_user.get()
        return True


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.datetime.fromtimestamp(record.created, tz=datetime.timezone.utc).isoformat(
            timespec="milliseconds"
        )
        payload: dict[str, Any] = {
            "ts": ts,
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "tenant": getattr(record, "tenant", None),
            "user": getattr(record, "user", None),
        }
        for key in _EXTRA_SAFE_KEYS:
            if hasattr(record, key):
                val = getattr(record, key)
                if val is not None:
                    payload[key] = _redact_value(key, val)
        for key, val in record.__dict__.items():
            if key in _STANDARD_LOG_RECORD_ATTRS or key in payload or key.startswith("_"):
                continue
            if val is not None:
                payload[key] = _redact_value(key, val)
        extra_dict = getattr(record, "obs_extra", None)
        if isinstance(extra_dict, dict):
            for k, v in extra_dict.items():
                sk = str(k)
                if sk not in payload and v is not None:
                    payload[sk] = _redact_value(sk, v)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextContextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.datetime.fromtimestamp(record.created, tz=datetime.timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        req_id = getattr(record, "request_id", None) or "-"
        tenant = getattr(record, "tenant", None) or "-"
        base = f"{ts} {record.levelname} {record.name} [req={req_id} tenant={tenant}] {record.getMessage()}"
        if record.exc_info:
            return f"{base}\n{self.formatException(record.exc_info)}"
        return base


def resolve_log_format() -> str:
    raw = (os.getenv("LOG_FORMAT") or "").strip().lower()
    if raw in ("json", "text"):
        return raw
    app_env = (os.getenv("APP_ENV") or "").strip().lower()
    if app_env in ("production", "prod"):
        return "json"
    return "text"


def configure_structured_logging(
    *,
    level: str | None = None,
    log_format: str | None = None,
) -> str:
    chosen_format = (log_format or resolve_log_format()).strip().lower()
    if chosen_format not in ("json", "text"):
        chosen_format = "text"
    chosen_level = (level or os.getenv("LOG_LEVEL") or "INFO").strip().upper()
    numeric_level = getattr(logging, chosen_level, logging.INFO)

    formatter: logging.Formatter = (
        JsonLogFormatter() if chosen_format == "json" else TextContextFormatter()
    )

    root = logging.getLogger()
    if root.level == logging.NOTSET or root.level > numeric_level:
        root.setLevel(numeric_level)

    if not any(getattr(f, _OBS_FILTER_FLAG, False) for f in root.filters):
        ctx_filter = ContextInjectFilter()
        setattr(ctx_filter, _OBS_FILTER_FLAG, True)
        root.addFilter(ctx_filter)

    obs_handler = next((h for h in root.handlers if getattr(h, _OBS_HANDLER_FLAG, False)), None)
    if obs_handler is None:
        obs_handler = logging.StreamHandler(sys.stdout)
        setattr(obs_handler, _OBS_HANDLER_FLAG, True)
        ctx_filter = ContextInjectFilter()
        setattr(ctx_filter, _OBS_FILTER_FLAG, True)
        obs_handler.addFilter(ctx_filter)
        root.addHandler(obs_handler)

    obs_handler.setFormatter(formatter)
    obs_handler.setLevel(numeric_level)
    return chosen_format


def get_slow_sql_threshold_ms() -> float:
    raw = (os.getenv("SLOW_SQL_THRESHOLD_MS") or "").strip()
    if not raw:
        return 300.0
    try:
        return float(raw)
    except ValueError:
        return 300.0


def sanitize_sql(sql: Any, max_len: int = 240) -> str:
    if sql is None:
        return ""
    if isinstance(sql, (bytes, bytearray)):
        text = sql.decode("utf-8", errors="replace")
    elif isinstance(sql, str):
        text = sql
    else:
        try:
            text = sql.as_string(None)
        except Exception:
            text = repr(sql)
    compact = _WS_RE.sub(" ", text).strip()
    return compact[: max_len - 3] + "..." if len(compact) > max_len else compact


def record_sql_execution(
    sql: Any,
    duration_ms: float,
    *,
    engine: str = "db",
    error: BaseException | None = None,
) -> bool:
    threshold_ms = get_slow_sql_threshold_ms()
    if threshold_ms <= 0 or duration_ms < threshold_ms:
        return False
    preview = sanitize_sql(sql)
    rounded_ms = round(float(duration_ms), 2)
    err_type = type(error).__name__ if error is not None else None
    entry = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
        "engine": engine,
        "duration_ms": rounded_ms,
        "threshold_ms": threshold_ms,
        "sql_preview": preview,
        "request_id": current_request_id.get(),
        "tenant": current_tenant.get(),
        "user": current_user.get(),
        "error_type": err_type,
    }
    global _slow_sql_total_count
    with _slow_sql_lock:
        _slow_sql_total_count += 1
        _slow_sql_ring.append(entry)

    _slow_sql_logger.warning(
        "Slow SQL detected (%.2fms >= %.0fms) [%s]: %s",
        rounded_ms,
        threshold_ms,
        engine,
        preview,
        extra={
            "event": "slow_sql",
            "engine": engine,
            "duration_ms": rounded_ms,
            "threshold_ms": threshold_ms,
            "sql_preview": preview,
            "error_type": err_type,
        },
    )
    return True


def get_slow_sql_snapshot(limit: int = 20) -> dict[str, Any]:
    safe_limit = max(1, min(int(limit), 50))
    with _slow_sql_lock:
        recent = list(_slow_sql_ring)[-safe_limit:]
        recent.reverse()
        total = _slow_sql_total_count
    return {
        "threshold_ms": get_slow_sql_threshold_ms(),
        "total_slow_count": total,
        "recent_count": len(recent),
        "recent": recent,
    }


def reset_slow_sql_metrics() -> None:
    global _slow_sql_total_count
    with _slow_sql_lock:
        _slow_sql_total_count = 0
        _slow_sql_ring.clear()


# ==================== 可选 psycopg2 慢 SQL 透明埋点类 ====================
try:
    import psycopg2.extensions as _pg_ext
    import psycopg2.extras as _pg_extras

    _HAS_PSYCOPG2 = True
except Exception:  # pragma: no cover
    _pg_ext = None
    _pg_extras = None
    _HAS_PSYCOPG2 = False


if _HAS_PSYCOPG2:
    class _ObservabilityCursorMixin:
        def execute(self, query, vars=None):
            t0 = time.monotonic()
            err: BaseException | None = None
            try:
                return super().execute(query, vars)
            except BaseException as exc:
                err = exc
                raise
            finally:
                record_sql_execution(query, (time.monotonic() - t0) * 1000.0, engine="psycopg2", error=err)

        def executemany(self, query, vars_list):
            t0 = time.monotonic()
            err: BaseException | None = None
            try:
                return super().executemany(query, vars_list)
            except BaseException as exc:
                err = exc
                raise
            finally:
                record_sql_execution(query, (time.monotonic() - t0) * 1000.0, engine="psycopg2", error=err)

    class ObservabilityCursor(_ObservabilityCursorMixin, _pg_ext.cursor):
        """带慢 SQL 耗时的默认 psycopg2 游标。"""

    class ObservabilityDictCursor(_ObservabilityCursorMixin, _pg_extras.DictCursor):
        """带慢 SQL 耗时的 DictCursor。"""

    class ObservabilityRealDictCursor(_ObservabilityCursorMixin, _pg_extras.RealDictCursor):
        """带慢 SQL 耗时的 RealDictCursor。"""

    class ObservabilityConnection(_pg_ext.connection):
        """带慢 SQL 游标分发的 psycopg2 连接。"""

        def cursor(self, *args, **kwargs):
            factory = kwargs.get("cursor_factory")
            if factory is None:
                kwargs["cursor_factory"] = ObservabilityCursor
            elif factory is _pg_extras.DictCursor:
                kwargs["cursor_factory"] = ObservabilityDictCursor
            elif factory is _pg_extras.RealDictCursor:
                kwargs["cursor_factory"] = ObservabilityRealDictCursor
            return super().cursor(*args, **kwargs)

    # 兼容 `type(conn).__module__.startswith("psycopg2")` 方言检测
    for _cls in (
        ObservabilityCursor,
        ObservabilityDictCursor,
        ObservabilityRealDictCursor,
        ObservabilityConnection,
    ):
        _cls.__module__ = "psycopg2._observability"
else:  # pragma: no cover
    ObservabilityCursor = None
    ObservabilityDictCursor = None
    ObservabilityRealDictCursor = None
    ObservabilityConnection = None


def install_sqla_slow_sql_hooks(engine: Any) -> bool:
    """幂等挂载 SQLAlchemy 引擎级慢 SQL 监听钩子。"""
    if engine is None or getattr(engine, _SQLA_HOOK_FLAG, False):
        return False
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute")
    def _obs_before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_obs_sql_starts", []).append(time.monotonic())

    @event.listens_for(engine, "after_cursor_execute")
    def _obs_after(conn, cursor, statement, parameters, context, executemany):
        starts = conn.info.get("_obs_sql_starts")
        if not starts:
            return
        t0 = starts.pop()
        record_sql_execution(statement, (time.monotonic() - t0) * 1000.0, engine="sqlalchemy")

    setattr(engine, _SQLA_HOOK_FLAG, True)
    return True


class RequestObservabilityMiddleware:
    """纯 ASGI 全链路 X-Request-Id 关联与结构化访问日志中间件。"""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        incoming_id: str | None = None
        for k, v in scope.get("headers") or ():
            if k.lower() == b"x-request-id":
                try:
                    incoming_id = v.decode("latin-1")
                except Exception:
                    incoming_id = None
                break

        req_id = resolve_request_id(incoming_id)
        scope.setdefault("state", {})["request_id"] = req_id
        tok = current_request_id.set(req_id)

        method = str(scope.get("method") or "GET")
        path = str(scope.get("path") or "/")
        status_code = 500
        raised_exc: BaseException | None = None
        t0 = time.monotonic()

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                raw_headers = list(message.get("headers") or ())
                filtered = [(hk, hv) for hk, hv in raw_headers if hk.lower() != b"x-request-id"]
                filtered.append((b"x-request-id", req_id.encode("ascii")))
                message["headers"] = filtered
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException as exc:
            raised_exc = exc
            raise
        finally:
            duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
            state = scope.get("state") or {}
            user_obj = state.get("user") if isinstance(state.get("user"), dict) else {}
            tenant = user_obj.get("tenant") or user_obj.get("schema_name") or current_tenant.get()
            user_name = user_obj.get("username") or user_obj.get("sub") or current_user.get()
            err_type = type(raised_exc).__name__ if raised_exc is not None else None

            if raised_exc is not None or status_code >= 500:
                log_level = logging.ERROR
            elif status_code >= 400 or duration_ms >= 1000.0:
                log_level = logging.WARNING
            elif path in _LOW_NOISE_PATHS and status_code < 400 and duration_ms < 500.0:
                log_level = logging.DEBUG
            else:
                log_level = logging.INFO

            _access_logger.log(
                log_level,
                "%s %s -> %d (%.2fms)",
                method,
                path,
                status_code,
                duration_ms,
                extra={
                    "event": "http_access",
                    "method": method,
                    "path": path,
                    "status": status_code,
                    "duration_ms": duration_ms,
                    "tenant": tenant,
                    "user": user_name,
                    "request_id": req_id,
                    "error_type": err_type,
                },
            )
            current_request_id.reset(tok)
