from contextlib import contextmanager
from datetime import date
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
                (DATE '2024-02-01', 'SSE', true)) AS t(trade_date, exchange, is_open)""").write_parquet(
            str(calendar)
        )
        plan = plan_history(db, store, DAY, "2024-01-04", max_days=2)
        yield store, db, plan


def capture(history, reference=REFERENCE, cancelled=lambda: False):
    store, db, plan = history
    resource = ProdReference(reference)
    path, evidence = capture_month(
        db,
        store,
        "history",
        plan,
        MONTH,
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
