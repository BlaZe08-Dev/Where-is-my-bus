"""The only module that opens database connections (psycopg 3). See docs/DATA_MODEL.md."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd
import psycopg

from worker.config import settings

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def connect(url: str | None = None, autocommit: bool = False) -> psycopg.Connection:
    """Open a connection to DATABASE_URL (or `url`)."""
    return psycopg.connect(url or settings.DATABASE_URL, autocommit=autocommit)


def init_schema(conn: psycopg.Connection) -> None:
    """Apply db/schema.sql. Idempotent (every statement is IF NOT EXISTS)."""
    sql = SCHEMA_PATH.read_text()
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()


def copy_rows(conn: psycopg.Connection, table: str, columns: Sequence[str], rows: Iterable[Sequence]) -> int:
    """Bulk insert with COPY. Returns the number of rows sent. Caller commits."""
    n = 0
    cols = ", ".join(columns)
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row)
            n += 1
    return n


def read_df(conn: psycopg.Connection, sql: str, params: Sequence | dict | None = None) -> pd.DataFrame:
    """Run a query and return a DataFrame (column names from the cursor)."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description] if cur.description else []
        return pd.DataFrame(cur.fetchall(), columns=cols)


def set_meta(conn: psycopg.Connection, key: str, value: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO meta (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, str(value)),
        )
    conn.commit()


def get_meta(conn: psycopg.Connection, key: str, default: str | None = None) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT value FROM meta WHERE key = %s", (key,))
        row = cur.fetchone()
    return row[0] if row else default


def truncate(conn: psycopg.Connection, *tables: str) -> None:
    """Used by each derived stage before rebuilding (inside the caller's transaction)."""
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(tables)}")
