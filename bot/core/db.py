"""
db.py — Supabase client wrapper chuẩn cho backend (bot).

Thiết kế:
- Lazy init: client chỉ tạo khi thực sự dùng (tránh crash lúc import nếu thiếu env).
- SELECT có retry/backoff; mutation không retry mù khi kết quả chưa rõ.
- Timeout PostgREST được cấu hình trên client.
- Structured logging không lộ credential.
- Helper trả (data, error); storage/config truyền lỗi thay vì default giả.

Runtime dùng async_execute; sync helper chỉ dành cho scripts ngoài event loop.
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from typing import Any, Callable, Optional, TypeVar

try:
    from supabase import Client, ClientOptions, create_client
    from postgrest import SyncMaybeSingleRequestBuilder
except ImportError:
    Client = Any  # type: ignore
    create_client = None  # type: ignore
    ClientOptions = None  # type: ignore
    SyncMaybeSingleRequestBuilder = ()  # type: ignore
from .config import SUPABASE_URL, SUPABASE_KEY

logger = logging.getLogger("bot.db")

DEFAULT_RETRIES = 3
DEFAULT_BACKOFF = 0.5  # giây, nhân đôi mỗi lần
DEFAULT_TIMEOUT = 10.0  # giây

T = TypeVar("T")


class DBError(Exception):
    """Lỗi tầng DB (sau khi đã retry hết số lần)."""


_client: Optional[Client] = None
_initialized = False

_client_lock = threading.Lock()
_thread_local = threading.local()

_TRANSPORT_ERROR_MARKERS = (
    "resource temporarily unavailable",
    "remoteprotocolerror",
    "readerror",
    "connecterror",
    "server disconnected",
    "connectionreseterror",
    "broken pipe",
    "eof occurred",
)


def _is_transport_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in text for marker in _TRANSPORT_ERROR_MARKERS)


def _error_message(error: Any) -> str:
    message = str(error)
    if SUPABASE_KEY:
        message = message.replace(SUPABASE_KEY, "[redacted]")
    return re.sub(r"(postgres(?:ql)?://)[^@\s]+@", r"\1[redacted]@", message)


def _reset_thread_client() -> None:
    """Đóng và hủy Supabase client riêng của thread hiện tại khi socket lỗi."""
    client = getattr(_thread_local, "client", None)
    _thread_local.client = None
    _thread_local.initialized = False
    if client is not None:
        try:
            postgrest = getattr(client, "postgrest", None)
            session = getattr(postgrest, "session", None)
            if session is not None and hasattr(session, "close"):
                session.close()
        except Exception:
            pass


def _create_client_instance() -> Optional[Client]:
    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.warning("SUPABASE_URL/KEY chưa cấu hình — DB bị disable.")
        return None
    if create_client is None:
        logger.error("Thiếu thư viện supabase.")
        return None
    try:
        options = ClientOptions(postgrest_client_timeout=DEFAULT_TIMEOUT)
        return create_client(SUPABASE_URL, SUPABASE_KEY, options=options)
    except Exception as exc:
        logger.error("Không thể khởi tạo Supabase client: %s", _error_message(exc))
        return None


def get_client() -> Optional[Client]:
    """Trả về Supabase client an toàn đa luồng (mỗi worker thread 1 client riêng).

    httpx/h2 đồng bộ trong supabase-py không an toàn khi nhiều worker thread
    (asyncio.to_thread) dùng chung 1 connection pool → hay nổ [Errno 11]
    Resource temporarily unavailable. Dùng threading.local() triệt tiêu hoàn
    toàn xung đột socket mà vẫn không cần lock chờ nhau giữa các query.
    """
    if _client is not None:
        return _client
    if getattr(_thread_local, "initialized", False):
        return getattr(_thread_local, "client", None)
    client = _create_client_instance()
    _thread_local.client = client
    _thread_local.initialized = True
    return client


def _with_retry(fn: Callable[[], T], *, retries: int = DEFAULT_RETRIES,
               backoff: float = DEFAULT_BACKOFF) -> T:
    """Chạy fn, tự retry nếu raise. Raise DBError sau khi hết retries."""
    if retries < 1:
        raise ValueError("retries phải là số lần thử >= 1")
    last_exc: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if _is_transport_error(exc):
                _reset_thread_client()
            if attempt < retries:
                wait = backoff * (2 ** (attempt - 1))
                logger.warning(
                    "DB call thất bại (lần %d/%d): %s — retry sau %.2fs",
                    attempt, retries, _error_message(exc), wait,
                )
                time.sleep(wait)
            else:
                logger.warning(
                    "DB call thất bại (lần %d/%d): %s",
                    attempt, retries, _error_message(exc),
                )
    raise DBError(f"DB call failed after {retries} attempts: {_error_message(last_exc)}")


# ── High-level helpers ──────────────────────────────────────────────────────

def safe_select(table: str, *, columns: str = "*",
                filters: Optional[dict] = None,
                single: bool = False) -> tuple[Optional[Any], Optional[str]]:
    """SELECT an toàn. Trả (data, error_msg). error_msg=None nếu OK."""
    if get_client() is None:
        return (None, "client_unavailable")

    def _run():
        client = get_client()
        if client is None:
            raise DBError("client_unavailable")
        query = client.table(table).select(columns)
        for k, v in (filters or {}).items():
            query = query.eq(k, v)
        if single:
            query = query.maybe_single()
        return query.execute()

    try:
        res = _with_retry(_run)
        if res is None:
            return (None, None) if single else (None, "query_returned_none")
        if getattr(res, "error", None):
            return (None, _error_message(res.error))
        return (res.data, None)
    except DBError as e:
        return (None, _error_message(e))
    except Exception as e:
        logger.error("safe_select: %s", _error_message(e))
        return (None, _error_message(e))


def safe_upsert(table: str, row: dict, *,
                on_conflict: Optional[str] = None) -> Optional[str]:
    """UPSERT an toàn. Trả error_msg (None nếu OK)."""
    client = get_client()
    if client is None:
        return "client_unavailable"
    try:
        query = client.table(table).upsert(row, on_conflict=on_conflict or "")
        res = query.execute()
        if res is None:
            return "query_returned_none"
        if getattr(res, "error", None):
            return _error_message(res.error)
        return None
    except Exception as e:
        if _is_transport_error(e):
            _reset_thread_client()
        logger.error("safe_upsert: %s", _error_message(e))
        return _error_message(e)


def safe_insert(table: str, row: dict) -> Optional[str]:
    client = get_client()
    if client is None:
        return "client_unavailable"
    try:
        res = client.table(table).insert(row).execute()
        if res is None:
            return "query_returned_none"
        if getattr(res, "error", None):
            return _error_message(res.error)
        return None
    except Exception as e:
        if _is_transport_error(e):
            _reset_thread_client()
        logger.error("safe_insert: %s", _error_message(e))
        return _error_message(e)


def safe_update(table: str, row: dict, *,
                filters: dict) -> Optional[str]:
    client = get_client()
    if client is None:
        return "client_unavailable"
    try:
        query = client.table(table).update(row)
        for k, v in filters.items():
            query = query.eq(k, v)
        res = query.execute()
        if res is None:
            return "query_returned_none"
        if getattr(res, "error", None):
            return _error_message(res.error)
        return None
    except Exception as e:
        if _is_transport_error(e):
            _reset_thread_client()
        logger.error("safe_update: %s", _error_message(e))
        return _error_message(e)


def execute(query_builder: Callable[[Client], Any], *,
            retries: int = 1) -> tuple[Optional[Any], Optional[str]]:
    """Execute một query chưa gửi; không retry mutation mặc định."""
    if get_client() is None:
        return (None, "client_unavailable")
    last_query: Any = None

    def _run():
        nonlocal last_query
        client = get_client()
        if client is None:
            raise DBError("client_unavailable")
        last_query = query_builder(client)
        return last_query.execute()

    try:
        res = _with_retry(_run, retries=retries)
        if res is None:
            return (None, None) if isinstance(last_query, SyncMaybeSingleRequestBuilder) else (None, "query_returned_none")
        if getattr(res, "error", None):
            return (None, _error_message(res.error))
        return (res, None)
    except Exception as exc:
        return (None, _error_message(exc))


async def async_execute(query_builder: Callable[[Client], Any], *,
                        retries: int = 1) -> tuple[Optional[Any], Optional[str]]:
    """Chạy query trong worker thread, không giữ event loop Discord."""
    return await asyncio.to_thread(execute, query_builder, retries=retries)

