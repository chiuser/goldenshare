"""ETF doc 408 and the LLD source samples define the fixture shape and nullability."""

import fcntl
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import dagster as dg
import pytest
from dagster._core.event_api import PartitionKeyFilter

from orchestrator.defs.assets import etf_share_size as asset
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.etf_share_size_checks import etf_share_size_raw_checks
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import etf_share_size_raw as raw
from orchestrator.defs.io.etf_share_size_delivery import etf_share_size_delivery_states
from orchestrator.defs.jobs.etf_share_size_update import (
    raw_tushare_etf_share_size_update_job,
)
from orchestrator.defs.paths import (
    etf_share_size_staging_root,
    raw_etf_share_size_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.tushare_download import (
    DownloadMode,
    DownloadTask,
    TimeRange,
    TushareDownloader,
)
from orchestrator.tushare_download.configuration import ConfigurationSnapshot
from orchestrator.tushare_download.contract_registry import (
    ContractRegistry,
    content_digest,
)
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_api import _build_downloader
from orchestrator.tushare_download.download_errors import DownloadErrorCode
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests.tushare_download.fixtures import FakeClock, ScriptTransport

ASSET = "raw_tushare_etf_share_size"
JOB = "raw_tushare_etf_share_size_update_job"
PARTITIONS = "cn_a_etf_share_size_trade_days"
CHECKS = (
    "raw_tushare_etf_share_size_source_contract_check",
    "raw_tushare_etf_share_size_partition_coverage_check",
)
FIELDS = (
    "trade_date",
    "ts_code",
    "etf_name",
    "total_share",
    "total_size",
    "nav",
    "close",
    "exchange",
)
TYPES = (
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "DECIMAL(24,6)",
    "DECIMAL(24,6)",
    "DECIMAL(18,8)",
    "DECIMAL(18,8)",
    "VARCHAR",
)
DAY = "2026-12-01"
OTHER = "2026-12-02"
CLOSED = "2026-12-05"
HISTORY = "2026-11-30"
PRIOR_OPEN = "2026-11-27"


def row(day="20261201", code="510300.SH"):
    # Synthetic decimal boundaries and nullable fields, independent of the writer.
    return (
        day,
        code,
        "沪深300ETF",
        Decimal("123456789012345678.123456"),
        None,
        Decimal("0.12345678"),
        7,
        "SSE",
    )


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


@pytest.fixture
def isolated(tmp_path):
    lake = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    database = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    calendar = silver_trade_calendar_path(lake)
    calendar.parent.mkdir(parents=True)
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT * FROM (VALUES
               ('SSE', DATE '2026-11-27', true), ('SSE', DATE '2026-11-28', false),
               ('SSE', DATE '2026-11-30', true), ('SSE', DATE '2026-12-01', true),
               ('SSE', DATE '2026-12-02', true), ('SSE', DATE '2026-12-05', false)
               ) t(exchange, trade_date, is_open)""",
                calendar,
            )
        )
    definitions = dg.Definitions(
        assets=[
            asset.raw_tushare_etf_share_size,
            dg.AssetSpec("silver_trade_calendar"),
        ],
        jobs=[raw_tushare_etf_share_size_update_job],
        asset_checks=[etf_share_size_raw_checks],
        resources={
            "lake_root": LakeRootResource(root_path=str(lake)),
            "duckdb": database,
        },
    )
    with dg.DagsterInstance.ephemeral() as instance:
        instance.add_dynamic_partitions(
            PARTITIONS, [DAY, OTHER, CLOSED, HISTORY, PRIOR_OPEN]
        )
        yield lake, database, definitions.resolve_job_def(JOB), instance


@pytest.fixture
def install_source(monkeypatch):
    def install(answer, fields=FIELDS):
        calls = []

        def response(request, attempt):
            result = answer(dict(request.params), attempt)
            if isinstance(result, AttemptFailure):
                return result
            return SourcePage(
                fields, tuple(SourceRecord(fields, record, 0) for record in result)
            )

        def downloader():
            clock = FakeClock()
            return _build_downloader(
                ConfigurationSnapshot("isolated", "http://127.0.0.1:1"),
                ContractRegistry(CONTRACTS),
                DatasetTransportMapping(BINDINGS),
                lambda *_: ScriptTransport(response, calls),
                clock,
                clock.sleep,
            )

        monkeypatch.setattr(TushareDownloader, "load", staticmethod(downloader))
        return calls

    return install


def run_day(isolated, day=DAY, *, batch=None, parent=None, correction=None):
    _, _, job, instance = isolated
    config = {"history_batch_id": batch}
    if correction is not None:
        config["correction"] = correction
    return job.execute_in_process(
        partition_key=day,
        instance=instance,
        run_config={"ops": {ASSET: {"config": config}}},
        tags={"dagster/parent_run_id": parent} if parent else {},
        raise_on_error=False,
    )


def assert_checks(result, isolated, day):
    assert result.success, [
        event.event_specific_data.error.to_string()
        for event in result.get_step_failure_events()
    ]
    _, _, _, instance = isolated
    (materialization,) = result.get_asset_materialization_events()
    assert materialization.asset_key == dg.AssetKey(ASSET)
    (latest,) = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(ASSET), asset_partitions=[day]),
        limit=1,
    ).records
    evaluations = result.get_asset_check_evaluations()
    assert {event.check_name for event in evaluations} == set(CHECKS)
    for evaluation in evaluations:
        assert evaluation.passed and evaluation.partition == day
        assert evaluation.target_materialization_data.storage_id == latest.storage_id
        assert evaluation.target_materialization_data.run_id == result.run_id
        (record,) = instance.event_log_storage.get_asset_check_execution_history(
            dg.AssetCheckKey(dg.AssetKey(ASSET), evaluation.check_name),
            limit=1,
            partition_filter=PartitionKeyFilter(key=day),
        )
        assert record.partition == day
    return materialization.event_specific_data.materialization.metadata


def test_catalog_and_dagster_job_contract(isolated):
    _, _, job, _ = isolated
    definition = asset.raw_tushare_etf_share_size
    catalog = get_lake_asset_catalog_entry(ASSET)
    assert catalog.dataset_id == "etf_share_size"
    assert catalog.partition_model.value == "trade_date_partition_raw_etf_share_size"
    assert [(column.name, column.type) for column in catalog.column_schema] == list(
        zip(FIELDS, TYPES)
    )
    assert definition.partitions_def.name == PARTITIONS
    assert definition.asset_deps[dg.AssetKey(ASSET)] == {
        dg.AssetKey("silver_trade_calendar")
    }
    assert set(job.asset_layer.selected_asset_keys) == {dg.AssetKey(ASSET)}
    assert {spec.name for spec in etf_share_size_raw_checks.check_specs} == set(CHECKS)
    assert all(
        spec.blocking and spec.partitions_def == definition.partitions_def
        for spec in etf_share_size_raw_checks.check_specs
    )
    assert str(raw_etf_share_size_path(Path("/Volumes/datasource/data_lake"), DAY)) == (
        "/Volumes/datasource/data_lake/raw/tushare/etf_share_size/"
        "trade_date=2026-12-01/part-000.parquet"
    )


def test_single_day_golden_readback_and_valid_field_order(isolated, install_source):
    lake, database, _, _ = isolated
    second = ("20261201", "159919.SZ", None, None, 9, None, None, "SZSE")
    calls = install_source(
        lambda *_: [tuple(reversed(row())), tuple(reversed(second))],
        fields=tuple(reversed(FIELDS)),
    )
    result = run_day(isolated)
    metadata = assert_checks(result, isolated, DAY)
    assert len(calls) == 1
    request = calls[0]
    assert request.api_name == "etf_share_size"
    assert request.fields == FIELDS
    assert dict(request.params) == {
        "trade_date": "20261201",
        "limit": 5000,
        "offset": 0,
    }
    source = metadata["goldenshare/source"].value
    assert source["pages"] == [[0, 2]] and source["termination"] == "short"
    assert metadata["dagster/row_count"].value == 2
    target = raw_etf_share_size_path(lake, DAY)
    with database.connect() as connection:
        cursor = connection.execute(
            f"SELECT * FROM {read_parquet(target, hive_partitioning=False)} ORDER BY ts_code"
        )
        assert [(column[0], str(column[1])) for column in cursor.description] == list(
            zip(FIELDS, TYPES)
        )
        assert cursor.fetchall() == [second, row()]
    assert (
        metadata["goldenshare/file_sha256"].value
        == hashlib.sha256(target.read_bytes()).hexdigest()
    )
    expected_digest = hashlib.sha256(
        (
            """["20261201","159919.SZ",null,null,"9.000000",null,null,"SZSE"]\n"""
            """["20261201","510300.SH","沪深300ETF","123456789012345678.123456",null,"0.12345678","7.00000000","SSE"]\n"""
        ).encode()
    ).hexdigest()
    assert source["source_digest"] == expected_digest


def test_range_uses_public_pagination_past_three_pages(tmp_path, install_source):
    def answer(params, attempt):
        offset = params["offset"]
        if offset == 5000 and attempt == 1:
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        if offset == 15000:
            return []
        return [
            row("20261127" if offset == 0 else "20261130", f"{i:06d}.SH")
            for i in range(offset, offset + 5000)
        ]

    calls = install_source(answer)
    days = (PRIOR_OPEN, HISTORY)
    rows, receipt = raw.download_etf_share_size_unit(
        DownloadTask(
            "etf_share_size", DownloadMode.BY_RANGE, time_range=TimeRange(*days)
        ),
        days,
        diagnostics=tmp_path / "failure.json",
    )
    assert len(rows) == 15000
    assert receipt["pages"] == [[0, 5000], [5000, 5000], [10000, 5000], [15000, 0]]
    assert receipt["request_count"] == 5 and receipt["retry_count"] == 1
    for request, offset in zip(calls, (0, 5000, 5000, 10000, 15000), strict=True):
        assert dict(request.params) == {
            "start_date": "20261127",
            "end_date": "20261130",
            "limit": 5000,
            "offset": offset,
        }


def test_invalid_range_is_rejected_before_sending(tmp_path, install_source):
    calls = install_source(lambda *_: pytest.fail("invalid date scope sent to Tushare"))
    with pytest.raises(raw.EtfShareSizeError, match="开市日清单"):
        raw.download_etf_share_size_unit(
            DownloadTask(
                "etf_share_size",
                DownloadMode.BY_RANGE,
                time_range=TimeRange(PRIOR_OPEN, OTHER),
            ),
            (PRIOR_OPEN, HISTORY),
            diagnostics=tmp_path / "failure.json",
        )
    assert not calls


@pytest.mark.parametrize("protocol_error", [False, True])
def test_range_failure_has_offset_or_duplicate_evidence(
    tmp_path, install_source, protocol_error
):
    def answer(params, _):
        if params["offset"] == 0:
            return [row("20261127", f"{index:06d}.SH") for index in range(5000)]
        if protocol_error:
            return AttemptFailure(DownloadErrorCode.SOURCE_PROTOCOL)
        return [row("20261127", "000000.SH")]

    calls = install_source(answer)
    days = (PRIOR_OPEN, HISTORY)
    diagnostic = tmp_path / "failure.json"
    with pytest.raises(raw.DownloadError if protocol_error else raw.EtfShareSizeError):
        raw.download_etf_share_size_unit(
            DownloadTask(
                "etf_share_size", DownloadMode.BY_RANGE, time_range=TimeRange(*days)
            ),
            days,
            diagnostics=diagnostic,
        )
    evidence = json.loads(diagnostic.read_text(encoding="utf-8"))
    assert len(calls) == evidence["request_count"] == 2
    if protocol_error:
        assert (
            evidence["failed_offset"] == 5000
            and "SOURCE_PROTOCOL" in evidence["reason"]
        )
    else:
        assert evidence["pages"] == [[0, 5000], [5000, 1]]
        assert "业务键重复" in evidence["reason"] and "000000.SH" in evidence["reason"]
    assert {path.name for path in tmp_path.iterdir()} == {"failure.json"}


@pytest.mark.parametrize(
    "problem",
    [
        "empty",
        "wrong_day",
        "duplicate",
        "precision",
        "range",
        "missing_col",
        "empty_key",
    ],
)
def test_invalid_source_never_creates_candidate(isolated, install_source, problem):
    lake, _, _, _ = isolated
    original = row()
    rows = {
        "empty": [],
        "wrong_day": [row("20261202")],
        "duplicate": [original, original],
        "precision": [original[:5] + (Decimal("0.123456789"),) + original[6:]],
        "range": [
            original[:3] + (Decimal("999999999999999999.9999999"),) + original[4:]
        ],
        "missing_col": [original[:-1]],
        "empty_key": [row(code="  ")],
    }[problem]
    install_source(
        lambda *_: rows, fields=FIELDS[:-1] if problem == "missing_col" else FIELDS
    )
    result = run_day(isolated)
    assert not result.success and not result.get_asset_materialization_events()
    assert not raw_etf_share_size_path(lake, DAY).exists()
    directory = (
        etf_share_size_staging_root(lake) / "runs" / result.run_id / f"trade_date={DAY}"
    )
    assert (directory / "failure.json").is_file()
    assert not (directory / "part-000.parquet").exists()


def test_repeat_and_conflict_keep_exact_existing_file(isolated, install_source):
    lake, _, _, _ = isolated
    install_source(lambda *_: [row()])
    assert_checks(run_day(isolated), isolated, DAY)
    target = raw_etf_share_size_path(lake, DAY)
    initial = target.stat().st_ino, target.read_bytes()
    assert_checks(run_day(isolated), isolated, DAY)
    install_source(lambda *_: [row()[:5] + (Decimal("0.12345679"),) + row()[6:]])
    assert not run_day(isolated).success
    assert (target.stat().st_ino, target.read_bytes()) == initial


def test_correction_only_fills_one_etf_and_resumes_after_promotion(
    isolated, install_source, monkeypatch
):
    lake, database, _, instance = isolated
    previous = row()[:4] + (None, None) + row()[6:]
    other = (previous[0], "588080.SH", *previous[2:])
    install_source(lambda *_: [previous, other])
    original = run_day(isolated)
    original_metadata = assert_checks(original, isolated, DAY)
    corrected = (
        *previous[:4],
        Decimal("8981183.4464"),
        Decimal("1.3795"),
        *previous[6:],
    )
    other_updated = (*other[:4], Decimal(100), Decimal(2), *other[6:])
    calls = install_source(lambda *_: [corrected, other_updated])
    approval = {
        "original_run_id": original.run_id,
        "ts_code": previous[1],
        "nav": "1.3795",
        "total_size": "8981183.4464",
    }

    write_json = raw._write_json

    def interrupt_checkpoint(path, value):
        if path.name == "checkpoint.json":
            raise OSError("interrupted after atomic promotion")
        return write_json(path, value)

    monkeypatch.setattr(raw, "_write_json", interrupt_checkpoint)
    interrupted = run_day(isolated, correction=approval)
    assert (
        not interrupted.success and not interrupted.get_asset_materialization_events()
    )
    assert len(calls) == 1
    assert etf_share_size_delivery_states(instance, lake, [DAY]) == {DAY: "conflict"}
    target = raw_etf_share_size_path(lake, DAY)
    with database.connect() as connection:
        assert connection.execute(
            f"SELECT * FROM {read_parquet(target, hive_partitioning=False)} ORDER BY ts_code"
        ).fetchall() == [corrected, other]
    assert not run_day(
        isolated, correction={**approval, "nav": "1.2"}, parent=interrupted.run_id
    ).success
    monkeypatch.setattr(raw, "_write_json", write_json)
    denied = install_source(lambda *_: pytest.fail("resume must not request Tushare"))
    resumed = run_day(isolated, correction=approval, parent=interrupted.run_id)
    metadata = assert_checks(resumed, isolated, DAY)
    assert not denied
    assert (
        metadata["goldenshare/source"].value
        == original_metadata["goldenshare/source"].value
    )
    assert metadata["goldenshare/source_correction"].value["ts_code"] == previous[1]
    assert etf_share_size_delivery_states(instance, lake, [DAY]) == {DAY: "ready"}


@pytest.mark.parametrize("problem", ["source_value", "original_file", "non_null"])
def test_correction_mismatch_leaves_published_partition_unchanged(
    isolated, install_source, problem
):
    lake, _, _, _ = isolated
    value = row() if problem == "non_null" else row()[:4] + (None, None) + row()[6:]
    install_source(lambda *_: [value])
    originally_published = run_day(isolated)
    metadata = assert_checks(originally_published, isolated, DAY)
    run_id = originally_published.run_id
    if problem == "original_file":
        initial_delivery = (
            etf_share_size_staging_root(lake)
            / "runs"
            / run_id
            / f"trade_date={DAY}"
            / "delivery.json"
        )
        delivery = json.loads(initial_delivery.read_text())
        delivery["file_sha256"] = "0" * 64
        initial_delivery.write_text(json.dumps(delivery))
    calls = install_source(lambda *_: [(*value[:4], 10, Decimal("1.7"), *value[6:])])
    result = run_day(
        isolated,
        correction={
            "original_run_id": run_id,
            "ts_code": value[1],
            "nav": "1.3795",
            "total_size": "10",
        },
    )
    assert not result.success and not result.get_asset_materialization_events()
    assert len(calls) == (1 if problem == "source_value" else 0)
    target = raw_etf_share_size_path(lake, DAY)
    assert (
        raw.etf_share_size_file_sha256(target)
        == metadata["goldenshare/file_sha256"].value
    )


def test_partition_guards_and_same_day_lock_run_before_source(isolated, install_source):
    lake, _, _, _ = isolated
    calls = install_source(lambda *_: [row()])
    assert not run_day(isolated, HISTORY).success
    assert not run_day(isolated, CLOSED).success
    lock = etf_share_size_staging_root(lake) / "locks" / f"{DAY}.lock"
    with lock.open("a") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        assert not run_day(isolated).success
    assert not calls
    assert not raw_etf_share_size_path(lake, DAY).exists()


def history_candidate(isolated):
    lake, database, _, _ = isolated
    plan = {
        "start_date": PRIOR_OPEN,
        "end_date": HISTORY,
        "previous_end": None,
        "contract_version": "1",
        "windows": {"w1": {"days": [PRIOR_OPEN, HISTORY], "targets": [HISTORY]}},
    }
    batch_id = content_digest(plan)
    batch = etf_share_size_staging_root(lake) / "history" / batch_id
    directory = batch / f"trade_date={HISTORY}"
    directory.mkdir(parents=True)
    candidate = directory / "part-000.parquet"
    # Independent literal sealed file, as would be supplied by the later history preparation stage.
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT '20261130' AS trade_date, '510300.SH' AS ts_code,
                      '沪深300ETF' AS etf_name, 20.123456::DECIMAL(24,6) AS total_share,
                      NULL::DECIMAL(24,6) AS total_size, NULL::DECIMAL(18,8) AS nav,
                      7.00000000::DECIMAL(18,8) AS close, 'SSE' AS exchange""",
                candidate,
            )
        )
    delivery = {
        "day": HISTORY,
        "history_batch_id": batch_id,
        "window_id": "w1",
        "file_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
        "source": {
            "contract": "etf_share_size",
            "version": "1",
            "mode": "BY_RANGE",
            "days": [PRIOR_OPEN, HISTORY],
            "params": {"start_date": "20261127", "end_date": "20261130"},
            "pages": [[0, 2]],
            "termination": "short",
            "request_count": 1,
            "retry_count": 0,
            "window_row_count": 2,
            "received_at": "2026-12-01T04:00:00+00:00",
            "download_id": "snapshot",
            "source_row_count": 1,
            "source_digest": hashlib.sha256(
                '["20261130","510300.SH","沪深300ETF","20.123456",null,null,"7.00000000","SSE"]\n'.encode()
            ).hexdigest(),
        },
    }
    (batch / "windows").mkdir()
    (batch / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (directory / "delivery.json").write_text(json.dumps(delivery), encoding="utf-8")
    marker = batch / "windows/w1.json"
    marker.write_text(
        json.dumps(
            {
                "history_batch_id": batch_id,
                "window_id": "w1",
                "day_evidence": {HISTORY: content_digest(delivery)},
            }
        ),
        encoding="utf-8",
    )
    return batch_id, marker


def test_sealed_history_and_recovery_after_rename_emit_no_source_requests(
    isolated, install_source, monkeypatch
):
    calls = install_source(
        lambda *_: pytest.fail("history publication fetched Tushare")
    )
    batch, _ = history_candidate(isolated)
    write_json = raw._write_json

    def missing_event(path, value):
        if path.name == "checkpoint.json":
            raise OSError("interrupted after rename before materialization")
        return write_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(raw, "_write_json", missing_event)
        failed = run_day(isolated, HISTORY, batch=batch)
    assert not failed.success and not failed.get_asset_materialization_events()
    assert raw_etf_share_size_path(isolated[0], HISTORY).is_file()
    metadata = assert_checks(run_day(isolated, HISTORY, batch=batch), isolated, HISTORY)
    assert metadata["goldenshare/history_batch_id"].value == batch
    assert not calls


def test_missing_completed_window_cannot_publish(isolated, install_source):
    calls = install_source(
        lambda *_: pytest.fail("history publication fetched Tushare")
    )
    batch, marker = history_candidate(isolated)
    marker.unlink()
    assert not run_day(isolated, HISTORY, batch=batch).success
    assert not raw_etf_share_size_path(isolated[0], HISTORY).exists()
    assert not calls


@pytest.mark.parametrize("interrupt_at", ["before_replace", "after_replace"])
def test_daily_reexecution_reuses_sealed_evidence(
    isolated, install_source, monkeypatch, interrupt_at
):
    calls = install_source(lambda *_: [row()])
    target = raw_etf_share_size_path(isolated[0], DAY)
    with monkeypatch.context() as patch:
        if interrupt_at == "before_replace":
            replace = raw.os.replace

            def fail_replace(source, destination):
                if destination == target:
                    raise OSError("interrupted before rename")
                return replace(source, destination)

            patch.setattr(raw.os, "replace", fail_replace)
        else:
            write_json = raw._write_json

            def fail_checkpoint(path, payload):
                if path.name == "checkpoint.json":
                    raise OSError("interrupted after rename")
                return write_json(path, payload)

            patch.setattr(raw, "_write_json", fail_checkpoint)
        failed = run_day(isolated)
    assert not failed.success and not failed.get_asset_materialization_events()
    assert target.exists() == (interrupt_at == "after_replace")
    assert_checks(run_day(isolated, parent=failed.run_id), isolated, DAY)
    assert len(calls) == 1


def test_coverage_fails_when_same_row_count_content_changes(
    isolated, install_source, monkeypatch
):
    _, database, _, _ = isolated
    install_source(lambda *_: [row()])
    original_publish = asset.publish_etf_share_size_day

    def change_one_value(**options):
        metadata = original_publish(**options)
        target = raw_etf_share_size_path(options["lake_root"], DAY)
        changed = target.with_name("changed.parquet")
        with database.connect() as connection:
            connection.execute(
                copy_query_to_parquet(
                    f"""SELECT * REPLACE (8::DECIMAL(18,8) AS close)
                    FROM {read_parquet(target, hive_partitioning=False)}""",
                    changed,
                )
            )
        changed.replace(target)
        # The wrong content even carries a matching file hash and stat in this negative fixture.
        metadata["goldenshare/file_sha256"] = hashlib.sha256(
            target.read_bytes()
        ).hexdigest()
        metadata["goldenshare/audit_file_version"] = raw.stat_version(target)
        return metadata

    monkeypatch.setattr(asset, "publish_etf_share_size_day", change_one_value)
    result = run_day(isolated)
    assert not result.success
    assert {
        item.check_name: item.passed for item in result.get_asset_check_evaluations()
    } == {
        CHECKS[0]: True,
        CHECKS[1]: False,
    }


def test_independent_source_digest_catches_input_conversion_loss(
    isolated, install_source, monkeypatch
):
    install_source(lambda *_: [row()])
    from_records = raw.pd.DataFrame.from_records

    def change_one_value(*args, **kwargs):
        result = from_records(*args, **kwargs)
        result.loc[0, "total_share"] = Decimal(8)
        return result

    monkeypatch.setattr(raw.pd.DataFrame, "from_records", change_one_value)
    result = run_day(isolated)
    assert not result.success and not result.get_asset_materialization_events()
    assert not raw_etf_share_size_path(isolated[0], DAY).exists()
