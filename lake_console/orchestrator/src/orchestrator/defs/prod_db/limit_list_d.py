"""Read only the 18 comparable Prod columns in one bounded calendar month."""

from datetime import timedelta
from uuid import uuid4

from orchestrator.defs.io.limit_list_d import LimitListError, check_cancelled
from orchestrator.defs.run_contracts.limit_list_d import FIELDS, RAW_TYPES

PROD_FIELDS = FIELDS[:-1]
PROD_TYPES = ("DATE", *RAW_TYPES[1:-1])
PROD_COLUMNS = ", ".join(f'"{field}"' for field in PROD_FIELDS)
PROD_SCHEMA = ", ".join(
    f'"{field}" {kind}' for field, kind in zip(PROD_FIELDS, PROD_TYPES, strict=True)
)
_FILTER = "FROM raw_tushare.limit_list WHERE trade_date >= %s AND trade_date < %s"
_FETCH_ROWS = 10_000


def capture_prod_month(
    db, resource, start, end, path, *, max_rows, timeout_ms, cancelled
):
    last = end - timedelta(days=1)
    if start >= end or start.replace(day=1) != last.replace(day=1):
        raise LimitListError("Prod 每日涨跌停名单只允许捕获一个自然月的区间")
    check_cancelled(cancelled)
    db.execute(f"CREATE OR REPLACE TEMP TABLE prod_limit_list_d ({PROD_SCHEMA})")
    fetches = 0
    read_rows = 0
    with resource.connect_readonly_transaction() as connection:
        with connection.cursor() as control:
            control.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            control.execute("SET LOCAL statement_timeout = %s", (timeout_ms,))
            control.execute(
                f'SELECT trade_date, "limit", count(*) {_FILTER} GROUP BY 1, 2 ORDER BY 1, 2',
                (start, end),
            )
            expected = control.fetchmany(31 * 3 + 1)
            if control.fetchmany(1) or len(expected) > 31 * 3:
                raise LimitListError(
                    "Prod 每日涨跌停名单分组结果超出月度日期与分类边界"
                )
        total = sum(row[2] for row in expected)
        if total > max_rows:
            raise LimitListError("Prod 每日涨跌停名单月度行数超过批准预算")
        if total:
            with connection.cursor(name=f"limit_list_d_{uuid4().hex}") as cursor:
                cursor.execute(
                    f'SELECT {PROD_COLUMNS} {_FILTER} ORDER BY trade_date, ts_code, "limit"',
                    (start, end),
                )
                while True:
                    check_cancelled(cancelled)
                    batch = cursor.fetchmany(min(total, _FETCH_ROWS))
                    fetches += 1
                    check_cancelled(cancelled)
                    if not batch:
                        break
                    read_rows += len(batch)
                    if read_rows > total:
                        raise LimitListError(
                            "Prod 每日涨跌停名单月度读取超出同事务计数"
                        )
                    db.execute(
                        f"INSERT INTO prod_limit_list_d SELECT r.* FROM (SELECT unnest(?::STRUCT({PROD_SCHEMA})[]) AS r)",
                        [[dict(zip(PROD_FIELDS, row, strict=True)) for row in batch]],
                    )
    checked = db.execute(
        'SELECT trade_date, "limit", count(*) FROM prod_limit_list_d GROUP BY 1, 2 ORDER BY 1, 2'
    ).fetchall()
    if checked != expected or read_rows != total:
        raise LimitListError("Prod 每日涨跌停名单读取与同事务分类计数不一致")
    invalid = db.execute(
        """SELECT count(*), count(DISTINCT (trade_date, ts_code, "limit"))
        FROM prod_limit_list_d WHERE trade_date >= ? AND trade_date < ?
        AND ts_code IS NOT NULL AND trim(ts_code) <> '' AND "limit" IN ('U', 'D', 'Z')""",
        [start, end],
    ).fetchone()
    if invalid != (total, total):
        raise LimitListError("Prod 每日涨跌停名单日期、分类或事件键不符")
    check_cancelled(cancelled)
    db.table("prod_limit_list_d").order('trade_date, ts_code, "limit"').write_parquet(
        str(path)
    )
    return {
        "rows": total,
        "fetches": fetches,
        "counts": [[day.isoformat(), event, n] for day, event, n in expected],
    }
