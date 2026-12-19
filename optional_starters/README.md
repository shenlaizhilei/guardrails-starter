# 可选 Python / FastAPI 工程底座（按需拷贝）

这两个文件完全独立、零业务依赖，可在新的 Python / FastAPI 项目中按需复制使用：

1. **`leak_guard.py`**（纯标准库）
   - 在连接池借出/归还处调用 `record_borrow(conn, scope=...)` 和 `record_return(conn)`。
   - 在健康检查或管理员诊断接口调用 `inspect_active_borrows()`，及时发现长耗时或泄漏的连接。
   - 环境变量：`DB_CONN_HOLD_WARN_SEC`（默认 `15.0`）、`DB_LEAK_CAPTURE_STACK=1`（开启调用栈捕获）。

2. **`observability.py`**（纯标准库 + 可选 psycopg2 / SQLAlchemy 适配）
   - 全链路请求追踪号 `X-Request-Id`（通过内置 `current_request_id` ContextVar 透传）。
   - 结构化日志：生产环境默认单行 JSON，本地默认紧凑文本，自动脱敏 `password` / `token` / `secret` / `authorization` / `api_key`，且兼容 pytest `caplog`。
   - 慢 SQL 监控（默认阈值 `SLOW_SQL_THRESHOLD_MS=300`，零参数泄漏），支持 `ObservabilityConnection` 与 `install_sqla_slow_sql_hooks(engine)`。
   - 纯 ASGI 中间件 `RequestObservabilityMiddleware`：在 FastAPI 中放在 `CORSMiddleware` 内层，确保跨域请求也能拿到 `X-Request-Id`。
