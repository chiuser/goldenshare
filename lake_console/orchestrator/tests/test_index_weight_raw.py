"""Fixture keys and four source fields follow Tushare doc 96 and the LLD samples."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import dagster as dg
import pytest
from dagster._core.storage.tags import PARENT_RUN_ID_TAG, ROOT_RUN_ID_TAG

from orchestrator.defs.assets.index_weight import raw_tushare_index_weight
from orchestrator.defs.bootstrap import index_weight_history as history
from orchestrator.defs.bootstrap.index_weight_history import (
    index_weight_history_ranges,
    prepare_index_weight_history,
)
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.index_weight_checks import index_weight_raw_checks
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_CHECKS,
    INDEX_WEIGHT_JOB,
    INDEX_WEIGHT_PARTITIONS,
    index_weight_batch_id,
    index_weight_history_plan,
    index_weight_indices,
    index_weight_month_bounds,
    split_index_weight_partition,
)
from orchestrator.defs.io import index_weight_raw
from orchestrator.defs.jobs.index_weight_update import (
    raw_tushare_index_weight_update_job,
)
from orchestrator.defs.paths import raw_index_weight_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.tushare_download import TushareDownloader
from orchestrator.tushare_download.configuration import ConfigurationSnapshot
from orchestrator.tushare_download.contract_registry import ContractRegistry
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_api import _build_downloader
from orchestrator.tushare_download.download_errors import (
    DownloadError,
    DownloadErrorCode,
)
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests.tushare_download.fixtures import FakeClock, ScriptTransport

FIELDS = ("index_code", "con_code", "trade_date", "weight")
SEED = "000001.SH"
DEC = f"{SEED}__2019-12"
JAN = f"{SEED}__2020-01"
FEB = f"{SEED}__2020-02"
SHORT = (SEED, "600519.SH", "20191231", Decimal("1.23456789"))
JAN_ROWS = (
    (SEED, "600519.SH", "20200103", None),
    (SEED, "600519.SH", "20200123", Decimal("2.25")),
)


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


@pytest.fixture
def isolated(tmp_path):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    definitions = dg.Definitions(
        assets=[raw_tushare_index_weight],
        asset_checks=[index_weight_raw_checks],
        jobs=[raw_tushare_index_weight_update_job],
        resources={
            "duckdb": duckdb,
            "lake_root": LakeRootResource(root_path=str(root)),
        },
    )
    with dg.DagsterInstance.ephemeral() as instance:
        instance.add_dynamic_partitions(INDEX_WEIGHT_PARTITIONS, [DEC, JAN, FEB])
        yield root, duckdb, definitions.resolve_job_def(INDEX_WEIGHT_JOB), instance


@pytest.fixture
def source(monkeypatch):
    def install(responses, *, fields=FIELDS):
        calls = []

        def respond(request, attempt):
            offset = request.position.offset
            rows = responses[offset]
            if callable(rows):
                rows = rows(attempt)
            if isinstance(rows, AttemptFailure):
                return rows
            return SourcePage(
                fields, tuple(SourceRecord(fields, row, 0) for row in rows)
            )

        def load():
            clock = FakeClock()
            return _build_downloader(
                ConfigurationSnapshot("isolated", "http://127.0.0.1:1"),
                ContractRegistry(CONTRACTS),
                DatasetTransportMapping(BINDINGS),
                lambda *_: ScriptTransport(respond, calls),
                clock,
                clock.sleep,
            )

        monkeypatch.setattr(TushareDownloader, "load", staticmethod(load))
        return calls

    return install


def prepare(isolated, partitions, *, max_requests=4, **kwargs):
    root, duckdb, _, _ = isolated
    through = max(key.split("__")[1] for key in partitions)
    batch_id = index_weight_batch_id(index_weight_history_plan(partitions, through))
    pending = prepare_index_weight_history(
        duckdb=duckdb,
        lake_root=root,
        partitions=partitions,
        through=through,
        batch_id=batch_id,
        max_requests=max_requests,
        **kwargs,
    )
    return batch_id, pending


def run_partition(
    isolated, partition, batch_id=None, *, max_source_requests=None, parent_run_id=None,
    resume_from_checkpoint_only=False,
):
    _, _, job, instance = isolated
    config = {}
    if batch_id is not None:
        config["history_batch_id"] = batch_id
    if max_source_requests is not None:
        config["max_source_requests"] = max_source_requests
    if resume_from_checkpoint_only:
        config["resume_from_checkpoint_only"] = True
    return job.execute_in_process(
        partition_key=partition,
        instance=instance,
        run_config={"ops": {INDEX_WEIGHT_ASSET: {"config": config}}} if config else None,
        tags={PARENT_RUN_ID_TAG: parent_run_id, ROOT_RUN_ID_TAG: parent_run_id}
        if parent_run_id else None,
        raise_on_error=False,
    )


def test_catalog_scope_and_range_bounds():
    assert len(index_weight_indices()) == 10
    assert index_weight_month_bounds("2020-02") == (date(2020, 2, 1), date(2020, 2, 29))
    for key in (
        "000680.SH__2020-01",
        "000688.SH__2020-06",
        "899050.BJ__2022-10",
        "000510.SH__2024-08",
    ):
        with pytest.raises(ValueError):
            split_index_weight_partition(key)
    assert split_index_weight_partition("000688.SH__2020-07") == (
        "000688.SH",
        "2020-07",
    )
    assert split_index_weight_partition("899050.BJ__2022-11") == (
        "899050.BJ",
        "2022-11",
    )
    assert split_index_weight_partition("000510.SH__2024-09") == (
        "000510.SH",
        "2024-09",
    )
    entry = get_lake_asset_catalog_entry(INDEX_WEIGHT_ASSET)
    assert set(entry.blocking_check_names) == set(INDEX_WEIGHT_CHECKS)
    assert entry.event_policy.value == "dagster_run_only"
    assert entry.path_template.endswith(
        "month={month}/index_code={index_code}/part-000.parquet"
    )

    keys = (
        DEC,
        *(f"{SEED}__2020-{month:02}" for month in range(1, 13)),
        "000300.SH__2020-02",
    )
    windows = tuple(index_weight_history_ranges(keys))
    assert tuple(map(len, windows)) == (12, 1, 1)
    assert windows[0][0] == DEC and windows[0][-1] == f"{SEED}__2020-11"
    assert tuple(index_weight_history_ranges((DEC, FEB))) == ((DEC,), (FEB,))


def test_history_range_paginates_and_reuses_candidates(isolated, source):
    full = tuple((SEED, f"{i:06}.SH", "20191231", Decimal("0.1")) for i in range(7000))
    calls = source({0: full, 7000: JAN_ROWS})
    batch_id, pending = prepare(isolated, (DEC, JAN, FEB), max_requests=2)
    assert pending == (FEB,)
    assert [dict(call.params) for call in calls] == [
        {
            "index_code": SEED,
            "start_date": "20191201",
            "end_date": "20200229",
            "limit": 7000,
            "offset": offset,
        }
        for offset in (0, 7000)
    ]
    root, duckdb, _, _ = isolated
    assert not raw_index_weight_path(root, DEC).exists()
    assert run_partition(isolated, DEC, batch_id).success
    result = run_partition(isolated, JAN, batch_id)
    assert result.success
    assert all(item.passed for item in result.get_asset_check_evaluations())
    assert len(result.get_asset_check_evaluations()) == 2
    assert not run_partition(isolated, FEB, batch_id).success
    assert run_partition(isolated, JAN, batch_id).success
    assert len(calls) == 2
    with duckdb.connect() as connection:
        path = raw_index_weight_path(root, JAN)
        rows = connection.execute(
            f"SELECT * FROM {read_parquet(path, hive_partitioning=False)} ORDER BY trade_date"
        ).fetchall()
    assert rows == list(JAN_ROWS)


@pytest.mark.parametrize("max_source_requests", [None, 2])
def test_exact_full_page_uses_empty_tail_and_persists_logical_pages(
    isolated, source, max_source_requests
):
    full = tuple((SEED, f"{i:06}.SH", "20191231", None) for i in range(7000))
    calls = source({0: full, 7000: ()})
    result = run_partition(isolated, DEC, max_source_requests=max_source_requests)
    assert result.success and len(calls) == 2
    (event,) = result.get_asset_materialization_events()
    metadata = event.event_specific_data.materialization.metadata
    assert metadata["goldenshare/pages"].value == [[0, 7000], [7000, 0]]
    assert metadata["goldenshare/batch_rows"].value == {"20191231": 7000}


@pytest.mark.parametrize(
    "rows",
    [
        (),
        ((SEED, "600519.SH", "20200101", None),),
        (SHORT, SHORT),
        (("000300.SH", "600519.SH", "20191231", None),),
        ((SEED, "600519.SH", "20191231", Decimal("1.234567891")),),
    ],
)
def test_invalid_source_preserves_the_prior_target(isolated, source, rows):
    source({0: (SHORT,)})
    assert run_partition(isolated, DEC).success
    root, _, _, _ = isolated
    target = raw_index_weight_path(root, DEC)
    before = target.read_bytes()
    source({0: rows})
    result = run_partition(isolated, DEC)
    assert not result.success and not result.get_asset_materialization_events()
    assert target.read_bytes() == before


def test_fourth_sample_request_can_complete_and_publish(isolated, source):
    transient = AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
    calls = source({0: lambda attempt: transient if attempt < 4 else (SHORT,)})

    result = run_partition(isolated, DEC, max_source_requests=4)

    assert result.success
    assert [call.position.offset for call in calls] == [0, 0, 0, 0]
    (event,) = result.get_asset_materialization_events()
    metadata = event.event_specific_data.materialization.metadata
    assert metadata["goldenshare/source_request_count"].value == 4
    assert metadata["goldenshare/pages"].value == [[0, 1]]
    checks = result.get_asset_check_evaluations()
    assert len(checks) == 2 and all(check.passed for check in checks)
    assert raw_index_weight_path(isolated[0], DEC).is_file()


@pytest.mark.parametrize("waiting_for_next_page", [True, False])
def test_sample_budget_stops_before_fifth_send(isolated, source, waiting_for_next_page):
    full = tuple((SEED, f"{i:06}.SH", "20191231", None) for i in range(7000))
    transient = AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
    if waiting_for_next_page:
        calls = source({0: lambda attempt: transient if attempt < 4 else full, 7000: ()})
        expected_offsets = [0, 0, 0, 0]
    else:
        calls = source({0: full, 7000: lambda attempt: transient if attempt < 4 else ()})
        expected_offsets = [0, 7000, 7000, 7000]

    result = run_partition(isolated, DEC, max_source_requests=4)

    assert not result.success
    assert [call.position.offset for call in calls] == expected_offsets
    (failure,) = result.get_step_failure_events()
    error = failure.event_specific_data.error
    assert "已达到本次请求预算" in error.to_string()
    assert not result.get_asset_materialization_events()
    assert not result.get_asset_check_evaluations()
    assert not raw_index_weight_path(isolated[0], DEC).exists()


def test_resume_after_pagination_failure_or_budget_exhaustion(isolated, source):
    full = tuple((SEED, f"{i:06}.SH", "20191231", None) for i in range(7000))
    failure = AttemptFailure(DownloadErrorCode.UNCLASSIFIED_SOURCE)
    calls = source({0: full, 7000: failure})
    with pytest.raises(index_weight_raw.IndexWeightError, match="已达到本次请求预算"):
        prepare(isolated, (DEC,), max_requests=1)
    assert len(calls) == 1
    with pytest.raises(DownloadError):
        prepare(isolated, (DEC,))
    assert len(calls) == 3
    calls = source({0: (SHORT,)})
    batch_id, pending = prepare(isolated, (DEC,))
    assert not pending and run_partition(isolated, DEC, batch_id).success
    assert len(calls) == 1 and calls[0].position.offset == 0


def test_resume_after_partial_candidate_and_target_conflict(
    isolated, source, monkeypatch
):
    calls = source({0: (SHORT, *JAN_ROWS)})
    write = history.write_index_weight_candidate

    def interrupt(**values):
        if values["partition"] == JAN:
            raise OSError("interrupted before second candidate")
        return write(**values)

    with monkeypatch.context() as patch:
        patch.setattr(history, "write_index_weight_candidate", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            prepare(isolated, (DEC, JAN))
    calls = source({0: JAN_ROWS})
    batch_id, pending = prepare(isolated, (DEC, JAN))
    assert not pending and dict(calls[0].params)["start_date"] == "20200101"
    root, _, _, _ = isolated
    target = raw_index_weight_path(root, JAN)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"another writer")
    assert not run_partition(isolated, JAN, batch_id).success and len(calls) == 1
    assert target.read_bytes() == b"another writer"
    assert run_partition(isolated, DEC, batch_id).success and len(calls) == 1


def test_promoted_candidate_can_recover_missing_event_without_source(
    isolated, source, monkeypatch
):
    calls = source({0: (SHORT,)})
    batch_id, _ = prepare(isolated, (DEC,))
    write = index_weight_raw.write_index_weight_checkpoint

    def interrupt(path, evidence):
        if evidence["published"]:
            raise OSError("interrupted after promotion")
        write(path, evidence)

    with monkeypatch.context() as patch:
        patch.setattr(index_weight_raw, "write_index_weight_checkpoint", interrupt)
        failed = run_partition(isolated, DEC, batch_id)
    assert not failed.success and not failed.get_asset_materialization_events()
    assert run_partition(isolated, DEC, batch_id).success and len(calls) == 1


@pytest.mark.parametrize("after_promotion", [False, True])
def test_checkpoint_only_resumes_the_monthly_job(isolated, source, monkeypatch, after_promotion):
    calls = source({0: (SHORT,)})
    write_checkpoint = index_weight_raw.write_index_weight_checkpoint

    def interrupt(path, evidence):
        if evidence["published"] == after_promotion:
            if not after_promotion:
                write_checkpoint(path, evidence)
            raise OSError("interrupted")
        write_checkpoint(path, evidence)

    with monkeypatch.context() as patch:
        patch.setattr(index_weight_raw, "write_index_weight_checkpoint", interrupt)
        first = run_partition(isolated, DEC, max_source_requests=4)
    assert not first.success and len(calls) == 1

    lake = isolated[0]
    staging = index_weight_raw.index_weight_staging_root(lake)
    candidate = index_weight_raw.raw_index_weight_staging_path(staging, DEC, run_id=first.run_id)
    assert candidate.is_file() is not after_promotion
    target = raw_index_weight_path(lake, DEC)
    assert target.is_file() is after_promotion

    recovered = run_partition(
        isolated, DEC, parent_run_id=first.run_id, resume_from_checkpoint_only=True,
    )
    assert recovered.success and len(calls) == 1
    assert len(recovered.get_asset_materialization_events()) == 1
    checks = recovered.get_asset_check_evaluations()
    assert len(checks) == 2 and all(check.passed for check in checks)


@pytest.mark.parametrize("damage", ["checkpoint", "candidate", "wrong_target"])
def test_checkpoint_only_fails_without_downloading_on_invalid_evidence(
    isolated, source, monkeypatch, damage,
):
    calls = source({0: (SHORT,)})
    write_checkpoint = index_weight_raw.write_index_weight_checkpoint

    def interrupt(path, evidence):
        write_checkpoint(path, evidence)
        raise OSError("interrupted before promotion")

    with monkeypatch.context() as patch:
        patch.setattr(index_weight_raw, "write_index_weight_checkpoint", interrupt)
        first = run_partition(isolated, DEC)
    assert not first.success and len(calls) == 1

    lake = isolated[0]
    staging = index_weight_raw.index_weight_staging_root(lake)
    candidate = index_weight_raw.raw_index_weight_staging_path(staging, DEC, run_id=first.run_id)
    target = raw_index_weight_path(lake, DEC)
    if damage == "checkpoint":
        candidate.with_name("checkpoint.json").unlink()
    elif damage == "candidate":
        candidate.unlink()
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"different contents")

    result = run_partition(
        isolated, DEC, parent_run_id=first.run_id, resume_from_checkpoint_only=True,
    )
    assert not result.success and len(calls) == 1
    assert not result.get_asset_materialization_events() and not result.get_asset_check_evaluations()
    if damage == "wrong_target":
        assert target.read_bytes() == b"different contents"
    else:
        assert not target.exists()


def test_file_appearing_during_download_does_not_get_overwritten(
    isolated, source, monkeypatch
):
    calls = source({0: (SHORT,)})
    root, _, _, _ = isolated
    target = raw_index_weight_path(root, DEC)
    download = history.download_index_weight_range

    def download_then_write(*args, **kwargs):
        result = download(*args, **kwargs)
        target.parent.mkdir(parents=True)
        target.write_bytes(b"new target from the monthly job")
        return result

    monkeypatch.setattr(history, "download_index_weight_range", download_then_write)
    with pytest.raises(index_weight_raw.IndexWeightError, match="Raw 目标发生变化"):
        prepare(isolated, (DEC,))
    assert target.read_bytes() == b"new target from the monthly job" and len(calls) == 1


def test_single_month_preserves_all_four_columns_and_decimal_precision(isolated, source):
    calls = source({0: (SHORT,)})
    assert run_partition(isolated, DEC).success
    root, duckdb, _, _ = isolated
    relation = read_parquet(raw_index_weight_path(root, DEC), hive_partitioning=False)
    with duckdb.connect() as connection:
        result = connection.execute(f"SELECT * FROM {relation}")
        assert tuple(column[0] for column in result.description) == FIELDS
        assert result.fetchall() == [SHORT]
    assert len(calls) == 1
