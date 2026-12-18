"""Durable queue and reports for stateless web and worker deployments."""

from __future__ import annotations

import threading
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, LiteralString, cast

import psycopg
from psycopg.rows import dict_row

from plumb.server.jobs import SCHEMA, JobStore, Rows

# Use a dedicated schema and a stable sequence for equal timestamps. Keep
# timestamps in the same UTC ISO representation as the SQLite implementation.
_DDL = SCHEMA.replace("id TEXT PRIMARY KEY", "rowid BIGSERIAL UNIQUE, id TEXT PRIMARY KEY")


class PostgresStore(JobStore):
    backend = "postgresql"
    _claim_lock = " FOR UPDATE SKIP LOCKED"

    def __init__(self, url: str) -> None:
        self._url = url
        self._lock = threading.RLock()
        self._conn = self._connect()
        try:
            with self._conn.transaction():
                self._conn.execute("SELECT pg_advisory_xact_lock(73164251)")
                self._conn.execute("CREATE SCHEMA IF NOT EXISTS plumb")
                self._conn.execute(_DDL)
        except BaseException:
            self.close()
            raise

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        connection = psycopg.Connection[dict[str, Any]].connect(
            self._url,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=10,
            prepare_threshold=None,
        )
        connection.execute("SET search_path TO plumb")
        connection.execute("SET statement_timeout TO '30s'")
        return connection

    def _ensure(self) -> None:
        if self._conn.closed:
            self._conn = self._connect()

    def _run(self, sql: str, args: tuple[object, ...] = ()) -> Rows:
        # Only static JobStore statements go through this adapter. User
        # values stay separate bound parameters in both drivers.
        statement = cast(LiteralString, sql.replace("%", "%%").replace("?", "%s"))
        with self._lock:
            self._ensure()
            cursor = self._conn.execute(statement, args)
            return Rows(cursor.fetchall() if cursor.description else [])

    @contextmanager
    def admission(self) -> Generator[None]:
        with self._lock:
            self._ensure()
            with self._conn.transaction():
                self._conn.execute("SELECT pg_advisory_xact_lock(73164252)")
                yield

    def close(self) -> None:
        self._conn.close()
