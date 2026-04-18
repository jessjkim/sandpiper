from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any


class DbError(RuntimeError):
    pass


@dataclass(frozen=True)
class DbConfig:
    database_url: str | None = None

    @staticmethod
    def from_env() -> "DbConfig":
        database_url = os.environ.get("DATABASE_URL") or None
        return DbConfig(database_url=database_url)

def _jsonable(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _require_database_url(config: DbConfig) -> str:
    if not config.database_url:
        raise DbError("DATABASE_URL is not set")
    return config.database_url


def _connect(database_url: str):
    try:
        import psycopg  # type: ignore
        from psycopg.rows import dict_row  # type: ignore
    except Exception as e:
        raise DbError("Missing dependency: install with `python3 -m pip install -r requirements.txt`") from e

    try:
        conn = psycopg.connect(database_url, autocommit=True, row_factory=dict_row)
    except Exception as e:
        raise DbError(f"could not connect to Postgres: {e}") from e
    return conn


def list_customers(search: str, *, limit: int = 200, config: DbConfig | None = None) -> list[dict[str, Any]]:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)
    pattern = f"%{search}%"

    sql = """
SELECT id, name, email, age, account_status, amount_owed, reimbursed, created_at
FROM public.customers
WHERE (%(search)s = '' OR name ILIKE %(pattern)s OR email ILIKE %(pattern)s)
ORDER BY created_at DESC
LIMIT %(limit)s;
""".strip()

    with _connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, {"search": search, "pattern": pattern, "limit": limit})
            rows = cur.fetchall()

    return [{k: _jsonable(v) for k, v in r.items()} for r in rows]


def get_customer(customer_id: int, *, config: DbConfig | None = None) -> dict[str, Any] | None:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)
    sql = """
SELECT id, name, email, age, account_status, amount_owed, reimbursed, created_at
FROM public.customers
WHERE id = %(id)s;
""".strip()

    with _connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, {"id": customer_id})
            row = cur.fetchone()

    if not row:
        return None
    return {k: _jsonable(v) for k, v in row.items()}


def mark_customer_reimbursed(customer_id: int, *, config: DbConfig | None = None) -> dict[str, Any] | None:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)
    sql = """
UPDATE public.customers
SET reimbursed = TRUE
WHERE id = %(id)s
RETURNING id, name, email, age, account_status, amount_owed, reimbursed, created_at;
""".strip()

    with _connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, {"id": customer_id})
            row = cur.fetchone()

    if not row:
        return None
    return {k: _jsonable(v) for k, v in row.items()}


def set_customer_reimbursed(customer_id: int, reimbursed: bool, *, config: DbConfig | None = None) -> dict[str, Any] | None:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)
    sql = """
UPDATE public.customers
SET reimbursed = %(reimbursed)s
WHERE id = %(id)s
RETURNING id, name, email, age, account_status, amount_owed, reimbursed, created_at;
""".strip()

    try:
        with _connect(database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, {"id": customer_id, "reimbursed": reimbursed})
                row = cur.fetchone()
    except DbError:
        raise
    except Exception as e:
        raise DbError(f"database query failed: {e}") from e

    if not row:
        return None
    return {k: _jsonable(v) for k, v in row.items()}


def update_customer_amount_owed(customer_id: int, amount_owed: str, *, config: DbConfig | None = None) -> dict[str, Any] | None:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)
    sql = """
UPDATE public.customers
SET amount_owed = %(amount)s::numeric
WHERE id = %(id)s
RETURNING id, name, email, age, account_status, amount_owed, reimbursed, created_at;
""".strip()

    try:
        with _connect(database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, {"id": customer_id, "amount": amount_owed})
                row = cur.fetchone()
    except DbError:
        raise
    except Exception as e:
        raise DbError(f"database query failed: {e}") from e

    if not row:
        return None
    return {k: _jsonable(v) for k, v in row.items()}


def db_diagnostics(*, config: DbConfig | None = None) -> dict[str, Any]:
    config = config or DbConfig.from_env()
    database_url = _require_database_url(config)

    with _connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database() AS db, current_user AS user;")
            ident = cur.fetchone() or {}

            cur.execute("SELECT to_regclass('public.customers') AS customers_table;")
            table = cur.fetchone() or {}

            customers_table = table.get("customers_table")
            count = None
            if customers_table:
                cur.execute("SELECT COUNT(*) AS c FROM public.customers;")
                row = cur.fetchone() or {}
                count = row.get("c")

    return {
        "database": _jsonable(ident.get("db")),
        "user": _jsonable(ident.get("user")),
        "customers_table": bool(customers_table),
        "customers_count": _jsonable(count),
    }
