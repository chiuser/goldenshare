from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import limit_list_d_history as historical_io
from orchestrator.defs.bootstrap.limit_list_d_history import (
    audit_history,
    capture_month,
    deliver_day,
    plan_history,
)
from orchestrator.defs.bootstrap.limit_list_d_history_events import reconcile_events
from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListPending,
    LimitListStore,
    fingerprint,
    read_partition,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from tests.test_limit_list_d_contract import FIELDS, event

DAY = "2024-01-02"
MONTH = "2024-01"
# Confirmed discrepancy from the LLD. Unrelated nullable columns are synthetic.
SOURCE = dict(zip(FIELDS, event("688525.SH", "D"), strict=True))
SOURCE["trade_date"] = "20240102"
REFERENCE = {
    **SOURCE,
    "trade_date": date(2024, 1, 2),
    "limit_amount": Decimal(3383224881),
}


class ProdReference:
    def __init__(self, reference):
        self.calls = []
        self.reference = reference

    @contextmanager
    def connect_readonly_transaction(self):
        self.calls.append(("readonly_connection", None))
        yield self

    @contextmanager
    def cursor(self, name=None):
        queued = []

        def execute(sql, params=None):
            self.calls.append((sql, params))
            if sql.startswith('SELECT trade_date, "limit", count(*)'):
                queued.append(
                    (self.reference["trade_date"], self.reference["limit"], 1)
                )
            elif sql.startswith('SELECT "trade_date"'):
                assert "swing" not in sql and "raw_payload" not in sql and name
                queued.append(tuple(self.reference[field] for field in FIELDS[:-1]))

        def fetch(n):
            result = queued[:n]
            del queued[:n]
            return result

        yield SimpleNamespace(execute=execute, fetchmany=fetch)


@pytest.fixture()
def history(tmp_path):
    store = LimitListStore((tmp_path / "lake").resolve())
    with store.connect("history") as db:
        calendar = silver_trade_calendar_path(store.root)
        calendar.parent.mkdir(parents=True)
        db.sql("""SELECT * FROM (VALUES
                (DATE '2024-01-01', 'SSE', false), (DATE '2024-01-02', 'SSE', true),
                (DATE '2024-02-01', 'SSE', true), (DATE '2026-04-23', 'SSE', true),
                (DATE '2026-04-24', 'SSE', true), (DATE '2026-04-27', 'SSE', true),
                (DATE '2026-04-28', 'SSE', true), (DATE '2026-05-13', 'SSE', true),
                (DATE '2026-05-14', 'SSE', true), (DATE '2026-05-21', 'SSE', true),
                (DATE '2026-05-22', 'SSE', true), (DATE '2026-09-11', 'SSE', true),
                (DATE '2026-09-14', 'SSE', true), (DATE '2026-10-08', 'SSE', true))
                AS t(trade_date, exchange, is_open)""").write_parquet(str(calendar))
        plan = plan_history(db, store, DAY, "2024-01-04", max_days=2)
        yield store, db, plan


def capture(
    history,
    reference=REFERENCE,
    cancelled=lambda: False,
    *,
    month=MONTH,
    operation="history",
):
    store, db, plan = history
    resource = ProdReference(reference)
    path, evidence = capture_month(
        db,
        store,
        operation,
        plan,
        month,
        resource,
        max_rows=2,
        max_bytes=1_000_000,
        timeout_ms=1000,
        cancelled=cancelled,
    )
    return resource, path, evidence


def download(*_, **__):
    return [SOURCE], SimpleNamespace(request_count=1, retry_count=0)


def test_unsealed_month_is_recaptured(history, monkeypatch):
    store, _, _ = history
    replace_file = historical_io.replace_file

    def interrupt(*args):
        raise InterruptedError("synthetic stop before monthly seal")

    monkeypatch.setattr(historical_io, "replace_file", interrupt)
    with pytest.raises(InterruptedError):
        capture(history)
    month = store.operation("history") / "prod" / MONTH
    assert not (month / "capture.json").exists()
    monkeypatch.setattr(historical_io, "replace_file", replace_file)
    resource, _, _ = capture(history)
    assert [sql for sql, _ in resource.calls].count("readonly_connection") == 1
    assert capture(history)[0].calls == []


def test_month_capture_as_readonly_and_daily_resumes_without_download(
    history, monkeypatch
):
    store, db, plan = history
    assert plan["months"] == {MONTH: {"start": DAY, "end": "2024-01-04", "days": [DAY]}}
    monthly_plan = plan_history(db, store, DAY, "2024-02-02", max_days=2)
    assert monthly_plan["months"][MONTH]["end"] == "2024-02-01"
    assert monthly_plan["months"]["2024-02"] == {
        "start": "2024-02-01",
        "end": "2024-02-02",
        "days": ["2024-02-01"],
    }
    source, prod, capture_record = capture(history)
    assert source.calls[1] == (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY",
        None,
    )
    assert [params for sql, params in source.calls if sql.startswith("SELECT")] == [
        (date(2024, 1, 2), date(2024, 1, 4))
    ] * 2
    assert capture(history)[0].calls == []
    publish = store.publish

    def interrupt(*args, **kwargs):
        if args[-1] == "silver":
            raise InterruptedError("synthetic stop after Raw")
        return publish(*args, **kwargs)

    monkeypatch.setattr(store, "publish", interrupt)
    with pytest.raises(InterruptedError, match="synthetic"):
        deliver_day(
            db,
            store,
            "history",
            plan,
            prod,
            capture_record,
            DAY,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=download,
        )
    assert read_partition(db, store.target(DAY, "raw")).project(
        "limit_amount"
    ).fetchone() == (None,)
    assert not store.target(DAY, "silver").exists()
    assert audit_history(db, store, "history", plan)["missing_days"] == [DAY]
    monkeypatch.setattr(store, "publish", publish)
    deliver_day(
        db,
        store,
        "history",
        plan,
        prod,
        capture_record,
        DAY,
        max_bytes=1_000_000,
        cancelled=lambda: False,
        downloader=lambda *_, **__: pytest.fail("必须复用已验收的日源数据"),
    )
    evidence = store.operation("history") / DAY / "differences.parquet"
    assert read_partition(db, evidence).project(
        "field, tushare_value, prod_value, status"
    ).fetchone() == (
        "limit_amount",
        None,
        "3383224881.0000",
        "accepted_source_null",
    )
    assert read_partition(db, store.target(DAY, "silver")).project(
        "limit_amount"
    ).fetchone() == (None,)
    assert audit_history(db, store, "history", plan) == {
        "ready": True,
        "days": 1,
        "rows": {"raw": 1, "silver": 1},
    }


@pytest.mark.parametrize(
    "change", [{"close": Decimal("1.23")}, {"ts_code": "688526.SH"}]
)
def test_unexplained_prod_differences_are_logged_and_block_publication(history, change):
    store, db, plan = history
    _, prod, capture_record = capture(history, {**REFERENCE, **change})
    with pytest.raises(LimitListError, match="对账尚未通过"):
        deliver_day(
            db,
            store,
            "history",
            plan,
            prod,
            capture_record,
            DAY,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=download,
        )
    assert not store.target(DAY, "raw").exists()
    assert (store.operation("history") / DAY / "differences.parquet").is_file()


@pytest.mark.parametrize(
    ("approved_day", "code", "kind", "source_values", "approved_values"),
    [
        (
            "2026-04-23",
            "002448.SZ",
            "U",
            (Decimal("7981015405.68"), Decimal("15.76")),
            (Decimal("10170526580.16"), Decimal("12.36")),
        ),
        (
            "2026-05-13",
            "002034.SZ",
            "U",
            (Decimal("10763125914.70"), Decimal("9.77")),
            (Decimal("10872779323.65"), Decimal("9.67")),
        ),
        (
            "2026-05-21",
            "000050.SZ",
            "Z",
            (Decimal("18678736873.60"), Decimal("3.91")),
            (Decimal("18511749202.40"), Decimal("3.95")),
        ),
    ],
)
@pytest.mark.parametrize(
    "case",
    [
        "approved",
        "other_date",
        "other_code",
        "other_kind",
        "other_source_value",
        "other_prod_value",
        "missing_difference",
        "unexpected_difference",
    ],
)
def test_historical_prod_correction(
    history,
    monkeypatch,
    approved_day,
    code,
    kind,
    source_values,
    approved_values,
    case,
):
    store, db, _ = history
    # Event keys and values come from the independently checked LLD §12, §16 and §18.
    # Other fields use the synthetic event fixture.
    day = date.fromisoformat(approved_day)
    trade_date = day + timedelta(days=1) if case == "other_date" else day
    day = trade_date.isoformat()
    source = {
        **dict(zip(FIELDS, event(code, kind), strict=True)),
        "trade_date": trade_date.strftime("%Y%m%d"),
        "float_mv": source_values[0],
        "turnover_ratio": source_values[1],
        **{
            "other_code": {"ts_code": "002449.SZ"},
            "other_kind": {"limit": "D"},
            "other_source_value": {"float_mv": source_values[0] - Decimal("0.01")},
        }.get(case, {}),
    }
    plan = plan_history(
        db, store, day, (trade_date + timedelta(days=1)).isoformat(), max_days=1
    )
    reference = {
        **source,
        "trade_date": trade_date,
        "float_mv": approved_values[0],
        "turnover_ratio": approved_values[1],
        **{
            "other_prod_value": {
                "turnover_ratio": approved_values[1] + Decimal("0.01")
            },
            "missing_difference": {"turnover_ratio": source_values[1]},
            "unexpected_difference": {"close": Decimal("1.23")},
        }.get(case, {}),
    }
    _, prod, capture_record = capture((store, db, plan), reference, month=day[:7])
    args = (db, store, "history", plan, prod, capture_record, day)
    options = {"max_bytes": 1_000_000, "cancelled": lambda: False}

    def download_case(*_, **__):
        return [source], SimpleNamespace(request_count=1, retry_count=0)

    if case != "approved":
        with pytest.raises(LimitListError, match="尚未通过|两项批准差异"):
            deliver_day(*args, **options, downloader=download_case)
        assert not store.target(day, "raw").exists()
        assert not store.target(day, "silver").exists()
        return

    publish = store.publish

    def interrupt(*args, **kwargs):
        if args[-1] == "silver":
            raise InterruptedError("synthetic stop after corrected Raw")
        return publish(*args, **kwargs)

    monkeypatch.setattr(store, "publish", interrupt)
    with pytest.raises(InterruptedError, match="after corrected Raw"):
        deliver_day(*args, **options, downloader=download_case)
    raw = store.target(day, "raw")
    before = (fingerprint(raw), raw.stat().st_ino)
    monkeypatch.setattr(store, "publish", publish)
    deliver_day(
        *args,
        **options,
        downloader=lambda *_, **__: pytest.fail("续跑必须复用原始捕获和修正候选"),
    )
    assert before == (fingerprint(raw), raw.stat().st_ino)
    stage = store.operation("history") / day
    captured = read_partition(db, stage / "source.parquet")
    assert captured.project("float_mv, turnover_ratio").fetchone() == source_values
    assert read_partition(db, stage / "differences.parquet").project(
        "field, status"
    ).order("field").fetchall() == [
        ("float_mv", "accepted_prod_value"),
        ("turnover_ratio", "accepted_prod_value"),
    ]
    for layer in ("raw", "silver"):
        delivered = read_partition(db, store.target(day, layer))
        assert (
            delivered.project("float_mv, turnover_ratio").fetchone() == approved_values
        )
    assert audit_history(db, store, "history", plan) == {
        "ready": True,
        "days": 1,
        "rows": {"raw": 1, "silver": 1},
    }


@pytest.mark.parametrize(
    "case",
    [
        "approved",
        "other_date",
        "other_code",
        "other_kind",
        "other_close",
        "other_change",
        "prod_present",
        "another_source_only",
    ],
)
def test_historical_prod_absence_excludes_only_approved_event(history, case):
    store, db, _ = history
    # The date, event key, prices and Prod absence come from the audited event in LLD §13.
    # The other event and unrelated fields are synthetic.
    excluded = {
        **dict(zip(FIELDS, event("603959.SH", "D"), strict=True)),
        "trade_date": "20260427",
        "close": Decimal(0),
        "pct_chg": Decimal(-100),
        **{
            "other_date": {"trade_date": "20260428"},
            "other_code": {"ts_code": "603958.SH"},
            "other_kind": {"limit": "U"},
            "other_close": {"close": Decimal("0.01")},
            "other_change": {"pct_chg": Decimal("-99.99")},
        }.get(case, {}),
    }
    trade_date = date.fromisoformat(excluded["trade_date"])
    day = trade_date.isoformat()
    plan = plan_history(
        db, store, day, (trade_date + timedelta(days=1)).isoformat(), max_days=1
    )
    kept = {
        **dict(zip(FIELDS, event("000001.SZ", "U"), strict=True)),
        "trade_date": excluded["trade_date"],
    }
    if case == "prod_present":
        rows, reference = [excluded], {**excluded, "trade_date": trade_date}
    else:
        rows, reference = [kept, excluded], {**kept, "trade_date": trade_date}
    if case == "another_source_only":
        rows.append({**excluded, "ts_code": "603958.SH"})
    _, prod, capture_record = capture((store, db, plan), reference, month="2026-04")

    def publish():
        return deliver_day(
            db,
            store,
            "history",
            plan,
            prod,
            capture_record,
            day,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=lambda *_, **__: (
                rows,
                SimpleNamespace(request_count=1, retry_count=0),
            ),
        )

    if case != "approved":
        with pytest.raises(LimitListError, match="尚未通过|排除记录与已批准证据不一致"):
            publish()
        assert not any(store.target(day, layer).exists() for layer in ("raw", "silver"))
        return

    publish()
    stage = store.operation("history") / day
    original = read_partition(db, stage / "source.parquet")
    assert original.filter("ts_code = '603959.SH'").project(
        "close, pct_chg"
    ).fetchall() == [(Decimal(0), Decimal(-100))]
    assert read_partition(db, stage / "differences.parquet").project(
        "ts_code, status"
    ).fetchall() == [("603959.SH", "accepted_prod_absence")]
    for layer in ("raw", "silver"):
        assert read_partition(db, store.target(day, layer)).project(
            "ts_code"
        ).fetchall() == [("000001.SZ",)]
    assert audit_history(db, store, "history", plan) == {
        "ready": True,
        "days": 1,
        "rows": {"raw": 1, "silver": 1},
    }


@pytest.mark.parametrize(
    "case",
    [
        "approved_zero",
        "approved_null",
        "no_difference",
        "other_operation",
        "before_cutoff",
        "other_key",
        "wrong_price",
        "wrong_change",
        "missing_value",
        "blank_value",
        "negative_value",
    ],
)
def test_prod_value_preference_reconciles_and_publishes_by_scope(history, case):
    store, db, _ = history
    operation = (
        "other"
        if case == "other_operation"
        else "limit-list-d-history-20240103-20261204-v1"
    )
    day = "2026-05-14" if case == "before_cutoff" else "2026-05-22"
    trade_date = date.fromisoformat(day)
    plan = plan_history(
        db, store, day, (trade_date + timedelta(days=1)).isoformat(), max_days=1
    )
    # The confirmed 2026-05-22 利仁科技 transaction provides the amount and event key.
    # Other fields and the negative variants use synthetic inputs.
    source_amount = None if case == "approved_null" else Decimal(0)
    source = {
        **dict(zip(FIELDS, event("001259.SZ", "D"), strict=True)),
        "trade_date": trade_date.strftime("%Y%m%d"),
        "industry": "小家电",
        "close": Decimal("79.2"),
        "pct_chg": Decimal(-10),
        "limit_amount": source_amount,
    }
    prod_amount = source_amount if case == "no_difference" else Decimal(634178160)
    reference = {
        **source,
        "trade_date": trade_date,
        "limit_amount": prod_amount,
        **{
            "other_key": {"ts_code": "001258.SZ"},
            "wrong_price": {"close": Decimal("79.21")},
            "wrong_change": {"pct_chg": Decimal("-9.99")},
            "missing_value": {"limit_amount": None},
            "blank_value": {"industry": " "},
            "negative_value": {"limit_amount": Decimal(-1)},
        }.get(case, {}),
    }
    _, prod, capture_record = capture(
        (store, db, plan), reference, month="2026-05", operation=operation
    )

    def publish():
        return deliver_day(
            db,
            store,
            operation,
            plan,
            prod,
            capture_record,
            day,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=lambda *_, **__: (
                [source],
                SimpleNamespace(request_count=1, retry_count=0),
            ),
        )

    if case not in ("approved_zero", "approved_null", "no_difference"):
        with pytest.raises(LimitListError, match="尚未通过"):
            publish()
        assert not any(store.target(day, layer).exists() for layer in ("raw", "silver"))
        return

    delivered = publish()
    stage = store.operation(operation) / day
    assert read_partition(db, stage / "source.parquet").project(
        "limit_amount"
    ).fetchall() == [(source_amount,)]
    assert read_partition(db, stage / "differences.parquet").project(
        "field, status"
    ).fetchall() == (
        [] if case == "no_difference" else [("limit_amount", "accepted_prod_value")]
    )
    for layer in ("raw", "silver"):
        assert delivered[layer]["metadata"]["value_policy"] == "prod"
        assert read_partition(db, store.target(day, layer)).project(
            "limit_amount, swing"
        ).fetchall() == [(prod_amount, source["swing"])]
    assert audit_history(db, store, operation, plan)["ready"]


@pytest.mark.parametrize(
    "case",
    [
        "approved",
        "other_date",
        "other_operation",
        "different_source",
        "different_prod",
        "unapproved_kind",
        "unapproved_field",
    ],
)
def test_prod_null_exception_applies_only_to_approved_capture(
    history, monkeypatch, tmp_path, case
):
    store, db, _ = history
    day = "2026-09-14" if case == "other_date" else "2026-09-11"
    operation = (
        "other"
        if case == "other_operation"
        else "limit-list-d-history-20240103-20261204-v1"
    )
    trade_date = date.fromisoformat(day)
    plan = plan_history(
        db, store, day, (trade_date + timedelta(days=1)).isoformat(), max_days=1
    )
    # Exact event values from the 2026-09-11 confirmation. Other fields are synthetic.
    kind = "U" if case == "unapproved_kind" else "D"
    source = {
        **dict(zip(FIELDS, event("000017.SZ", kind), strict=True)),
        "trade_date": trade_date.strftime("%Y%m%d"),
        "fd_amount": Decimal(18847845),
        "last_time": "140106",
        "limit_amount": Decimal(7),
        "industry": "元件",
    }
    reference = {
        **source,
        "trade_date": trade_date,
        "fd_amount": None,
        "last_time": None,
        "industry": "通用设备",
    }
    if case == "unapproved_field":
        reference["limit_amount"] = None
    _, prod, captured = capture(
        (store, db, plan), reference, month="2026-09", operation=operation
    )
    source_file = tmp_path / "expected-source.parquet"
    historical_io.write_source(db, [source], source_file)
    monkeypatch.setattr(
        historical_io,
        "SOURCE_VALUE_EXCEPTION_HASHES",
        (
            "unexpected source"
            if case == "different_source"
            else fingerprint(source_file),
            "unexpected prod" if case == "different_prod" else captured["sha"],
        ),
    )

    def publish():
        return deliver_day(
            db,
            store,
            operation,
            plan,
            prod,
            captured,
            day,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=lambda *_, **__: (
                [source],
                SimpleNamespace(request_count=1, retry_count=0),
            ),
        )

    if case != "approved":
        with pytest.raises(LimitListError, match="尚未通过|批准保留源值的证据不符"):
            publish()
        assert not any(store.target(day, layer).exists() for layer in ("raw", "silver"))
        return

    publish()
    for layer in ("raw", "silver"):
        output = read_partition(db, store.target(day, layer))
        assert output.project("fd_amount, last_time, industry").fetchall() == [
            (Decimal(18847845), "140106", "通用设备")
        ]
    step = store.operation(operation) / day
    assert fingerprint(step / "source.parquet") == fingerprint(source_file)
    assert read_partition(db, step / "differences.parquet").project(
        "field, status"
    ).fetchall() == [
        ("fd_amount", "accepted_source_value"),
        ("industry", "accepted_prod_value"),
        ("last_time", "accepted_source_value"),
    ]
    assert audit_history(db, store, operation, plan)["ready"]


@pytest.mark.parametrize(
    ("field", "source_value", "prod_value", "chosen"),
    [
        ("fd_amount", Decimal(2060856), None, "tushare"),
        ("last_time", "142400", " ", "tushare"),
        ("fd_amount", Decimal(2060856), Decimal(-1), "tushare"),
        ("close", Decimal("29.61"), Decimal(0), "tushare"),
        ("pct_chg", Decimal(-10), Decimal(-101), "tushare"),
        ("limit_amount", Decimal(7), Decimal(0), "prod"),
        ("pct_chg", Decimal(-101), Decimal(-10), "prod"),
        ("last_time", None, " ", "tushare"),
        ("close", Decimal("29.61"), Decimal("29.62"), "stop"),
        ("fd_amount", Decimal(-2), Decimal(-1), "stop"),
        ("ts_code", "000513.SZ", "000514.SZ", "stop"),
    ],
)
def test_prod_invalid_value_fallback_in_remaining_history(
    history, field, source_value, prod_value, chosen
):
    store, db, _ = history
    operation = "limit-list-d-history-20240103-20261204-v1"
    day = "2026-10-08"
    trade_date = date.fromisoformat(day)
    plan = plan_history(db, store, day, "2026-10-09", max_days=1)
    # The date, event, source amount and time are from the confirmed 2026-10-08 case.
    # The remaining variants isolate the independently specified business rules in LLD §21.
    source = {
        **dict(zip(FIELDS, event("000513.SZ", "D"), strict=True)),
        "trade_date": "20261008",
        "close": Decimal("29.61"),
        "pct_chg": Decimal(-10),
        field: source_value,
    }
    reference = {**source, "trade_date": trade_date, field: prod_value}
    _, prod, captured = capture(
        (store, db, plan), reference, month="2026-10", operation=operation
    )

    def publish():
        return deliver_day(
            db,
            store,
            operation,
            plan,
            prod,
            captured,
            day,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=lambda *_, **__: (
                [source],
                SimpleNamespace(request_count=1, retry_count=0),
            ),
        )

    if chosen == "stop":
        with pytest.raises(LimitListError, match="尚未通过"):
            publish()
        assert not any(store.target(day, layer).exists() for layer in ("raw", "silver"))
        return

    publish()
    expected, status = (
        (source_value, "accepted_source_value")
        if chosen == "tushare"
        else (prod_value, "accepted_prod_value")
    )
    for layer in ("raw", "silver"):
        published = read_partition(db, store.target(day, layer))
        assert published.project(field).fetchall() == [(expected,)]
    stage = store.operation(operation) / day
    assert read_partition(db, stage / "source.parquet").project(field).fetchall() == [
        (source_value,)
    ]
    assert read_partition(db, stage / "differences.parquet").project(
        "field, status"
    ).fetchall() == [(field, status)]
    assert audit_history(db, store, operation, plan)["ready"]


def test_pending_day_is_not_publishable_and_can_retry(history):
    store, db, plan = history
    _, prod, capture_record = capture(history)

    def pending(*_, **__):
        raise LimitListPending("待发布")

    with pytest.raises(LimitListPending, match="待发布"):
        deliver_day(
            db,
            store,
            "history",
            plan,
            prod,
            capture_record,
            DAY,
            max_bytes=1_000_000,
            cancelled=lambda: False,
            downloader=pending,
        )
    assert not store.target(DAY, "raw").exists()
    assert not (store.operation("history") / DAY / "source.parquet").exists()
    instance = SimpleNamespace(get_dynamic_partitions=lambda _: [DAY])
    with pytest.raises(LimitListError, match="对账尚未通过"):
        reconcile_events(db, instance, store, "history", plan, [DAY])
    deliver_day(
        db,
        store,
        "history",
        plan,
        prod,
        capture_record,
        DAY,
        max_bytes=1_000_000,
        cancelled=lambda: False,
        downloader=download,
    )
    assert store.target(DAY, "silver").is_file()


def test_event_preview_and_resume_use_current_materialization(history):
    store, db, plan = history
    _, prod, capture_record = capture(history)
    deliver_day(
        db,
        store,
        "history",
        plan,
        prod,
        capture_record,
        DAY,
        max_bytes=1_000_000,
        cancelled=lambda: False,
        downloader=download,
    )
    mats, checks, written = {}, {}, []

    def materializations(filters, *, limit):
        return SimpleNamespace(
            records=[
                record
                for record in mats.values()
                if record.storage_id in filters.storage_ids
            ][:limit]
        )

    def write(event):
        written.append(event)
        name = event.asset_key
        if isinstance(event, dg.AssetMaterialization):
            mats[name] = SimpleNamespace(
                storage_id=len(written),
                partition_key=DAY,
                asset_materialization=event,
                event_log_entry=SimpleNamespace(run_id="", timestamp=1.0),
            )
        else:
            checks[name] = SimpleNamespace(
                partition_key=DAY,
                latest_execution_status=SimpleNamespace(value="SUCCEEDED"),
                latest_target_materialization_storage_id=event.target_materialization_data.storage_id,
            )

    instance = SimpleNamespace(
        get_dynamic_partitions=lambda _: [DAY],
        fetch_materializations=materializations,
        report_runless_asset_event=write,
        event_log_storage=SimpleNamespace(
            get_latest_storage_id_by_partition=lambda key, *_args, **_kw: (
                {DAY: mats[key].storage_id} if key in mats else {}
            ),
            get_asset_check_partition_info=lambda keys, **_: [
                checks[key.asset_key] for key in keys if key.asset_key in checks
            ],
        ),
    )
    preview = reconcile_events(db, instance, store, "history", plan, [DAY])
    assert preview == {
        layer: {"materializations": [DAY], "checks": [DAY]}
        for layer in ("raw", "silver")
    }
    assert not written
    with pytest.raises(LimitListError, match="dry-run"):
        reconcile_events(db, instance, store, "history", plan, [DAY], apply=True)
    assert not written
    with pytest.raises(InterruptedError):
        reconcile_events(
            db,
            instance,
            store,
            "history",
            plan,
            [DAY],
            apply=True,
            approved=preview,
            cancelled=lambda: len(written) == 1,
        )
    assert reconcile_events(db, instance, store, "history", plan, [DAY])["raw"] == {
        "materializations": [],
        "checks": [DAY],
    }
    reconcile_events(
        db, instance, store, "history", plan, [DAY], apply=True, approved=preview
    )
    assert len(written) == 4 and all(
        not items
        for layer in reconcile_events(
            db, instance, store, "history", plan, [DAY]
        ).values()
        for items in layer.values()
    )
