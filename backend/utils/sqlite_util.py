"""Thread-local SQLite connections for concurrent pipeline workers."""

from __future__ import annotations

import sqlite3
import threading

_local = threading.local()


def get_sqlite_connection(db_path: str) -> sqlite3.Connection:
    """
    Return a per-thread SQLite connection (check_same_thread=False).

    Avoids connect()/close() overhead on hot cache paths used from ThreadPoolExecutor.
    """
    key = f"conn:{db_path}"
    conn = getattr(_local, key, None)
    if conn is None:
        conn = sqlite3.connect(db_path, check_same_thread=False)
        setattr(_local, key, conn)
    return conn
