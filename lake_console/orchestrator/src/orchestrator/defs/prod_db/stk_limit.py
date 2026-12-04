"""Restricted, streamed capture of the five historical Prod fields."""

from datetime import date
from uuid import uuid4

from orchestrator.defs.io.stk_limit import StkLimitInvalid, verify_not_cancelled

FIELDS_SQL = "trade_date, ts_code, pre_close, up_limit, down_limit"
DESCRIPTION = "trade_date DATE, ts_code VARCHAR, pre_close DECIMAL(18,4), up_limit DECIMAL(18,4), down_limit DECIMAL(18,4)"


def capture_prod_stk_limit(
    db,
    resource,
    start,
    end,
    candidate,
    *,
    fetch_size,
    max_rows,
    timeout_ms,
    cancelled,
):
    first, end_exclusive = date.fromisoformat(start), date.fromisoformat(end)
    if not first < end_exclusive or not all(
        n > 0 for n in (fetch_size, max_rows, timeout_ms)
    ):
        raise StkLimitInvalid("Prod 历史批次参数无效")
    db.execute(f"CREATE OR REPLACE TEMP TABLE prod_stk_limit ({DESCRIPTION})")
    count = 0
    verify_not_cancelled(cancelled)
    with resource.connect_readonly_transaction() as connection:
        with connection.cursor() as control:
            control.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            control.execute("SET LOCAL statement_timeout = %s", (timeout_ms,))
        with connection.cursor(name=f"stk_limit_{uuid4().hex}") as cursor:
            cursor.execute(
                f"SELECT {FIELDS_SQL} FROM raw_tushare.stk_limit "
                "WHERE trade_date >= %s AND trade_date < %s ORDER BY trade_date, ts_code",
                (first, end_exclusive),
            )
            while True:
                verify_not_cancelled(cancelled)
                batch = cursor.fetchmany(fetch_size)
                verify_not_cancelled(cancelled)
                if not batch:
                    break
                count += len(batch)
                if count > max_rows:
                    raise StkLimitInvalid("Prod 涨跌停价格超过批准的行数预算")
                names = FIELDS_SQL.split(", ")
                db.execute(
                    f"INSERT INTO prod_stk_limit SELECT r.* FROM "
                    f"(SELECT unnest(?::STRUCT({DESCRIPTION})[]) AS r)",
                    [[dict(zip(names, row, strict=True)) for row in batch]],
                )
    verify_not_cancelled(cancelled)
    db.table("prod_stk_limit").order("trade_date, ts_code").write_parquet(
        str(candidate)
    )
    return count
