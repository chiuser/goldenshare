"""Isolated stock Silver publication and real candidate contract checks."""

import json
from pathlib import Path
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.assets import stock_identity_map as identity
from orchestrator.defs.checks import stock_identity_map_checks
from orchestrator.defs.checks.stock_daily_checks import validate_stock_daily_candidate
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import stock_silver_publication as publication
from orchestrator.defs.paths import (
    raw_stock_basic_path,
    raw_stock_daily_path,
    silver_namechange_path,
    silver_stock_daily_path,
    silver_stock_identity_map_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.seeds.basic.stock_identity_mappings import (
    STOCK_IDENTITY_MAPPINGS_SEED_COLUMNS,
    load_stock_identity_mapping_seed,
)


@pytest.fixture
def roots(tmp_path, monkeypatch):
    lake, staging = tmp_path / "data_lake", tmp_path / "data_lake_staging"
    lake.mkdir()
    staging.mkdir()
    monkeypatch.setattr(publication, "DEFAULT_LAKE_ROOT", str(lake))
    monkeypatch.setattr(publication, "DEFAULT_LAKE_STAGING_ROOT", str(staging))
    return lake, staging


def _publish(lake, source, build, validate, operation="run"):
    return publication.publish_stock_silver_file(
        lake_root=lake,
        asset="silver_stock_daily",
        partition="2026-12-04",
        operation_id=operation,
        source_paths=(source,),
        build=build,
        validate=validate,
    )


def _build(candidate: Path):
    candidate.write_bytes(b"validated file")
    return {"row_count": 1}


def _validate(candidate: Path):
    assert candidate.read_bytes() == b"validated file"


@pytest.mark.parametrize("after_replace", [False, True])
def test_recovers_both_sides_of_replace_without_rebuilding(
    roots, monkeypatch, after_replace
):
    lake, staging = roots
    source = lake / "input.parquet"
    source.write_bytes(b"source")
    target = silver_stock_daily_path(lake, "2026-12-04")
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original")
    original_replace = publication.os.replace

    def interrupt(candidate, destination):
        if destination == target:
            assert candidate.is_relative_to(staging)
            if after_replace:
                original_replace(candidate, destination)
            raise InterruptedError("injected interruption")
        return original_replace(candidate, destination)

    with monkeypatch.context() as patch:
        patch.setattr(publication.os, "replace", interrupt)
        with pytest.raises(InterruptedError):
            _publish(lake, source, _build, _validate)

    assert target.read_bytes() == (b"validated file" if after_replace else b"original")

    def must_not_rebuild(candidate):
        pytest.fail("validated receipt should be reused")

    assert _publish(lake, source, must_not_rebuild, _validate) == {"row_count": 1}
    assert target.read_bytes() == b"validated file"
    (receipt,) = staging.rglob("receipt.json")
    assert json.loads(receipt.read_text())["status"] == "promoted"
    assert not list(lake.rglob("*.tmp"))


def test_rejects_changed_source_and_concurrent_writer(roots):
    lake, staging = roots
    source = lake / "input.parquet"
    source.write_bytes(b"source")
    target = silver_stock_daily_path(lake, "2026-12-04")

    def change_source(candidate):
        with pytest.raises(BlockingIOError):
            _publish(lake, source, _build, _validate, operation="concurrent")
        output = _build(candidate)
        source.write_bytes(b"new version")
        return output

    with pytest.raises(ValueError, match="inputs changed"):
        _publish(lake, source, change_source, _validate)
    assert not target.exists()
    assert len(list(staging.rglob("part-000.parquet"))) == 1


def _write_parquet(path, sql):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect_configured_duckdb() as connection:
        connection.execute(copy_query_to_parquet(sql, path))


def test_invalid_stock_daily_candidate_keeps_prior_silver_partition(roots):
    lake, staging = roots
    day = "2026-12-04"
    source = raw_stock_daily_path(lake, day)
    target = silver_stock_daily_path(lake, day)
    # The source mirror uses VARCHAR YYYYMMDD and change; the Silver contract
    # uses DATE and change_amount. High below open is invalid under either contract.
    raw = """
        SELECT '000001.SZ'::VARCHAR AS ts_code, '20261204'::VARCHAR AS trade_date,
               10::DOUBLE AS open, 8::DOUBLE AS high, 9::DOUBLE AS low,
               10.5::DOUBLE AS close, 10::DOUBLE AS pre_close,
               0.5::DOUBLE AS change, 5::DOUBLE AS pct_chg,
               100::DOUBLE AS vol, 1050::DOUBLE AS amount
    """
    _write_parquet(source, raw)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original daily file")

    def build(candidate):
        candidate_sql = raw.replace("'20261204'::VARCHAR", "DATE '2026-12-04'")
        _write_parquet(
            candidate, candidate_sql.replace("AS change,", "AS change_amount,")
        )
        return {"row_count": 1}

    root_resource = LakeRootResource(root_path=str(lake))
    context = SimpleNamespace(partition_key=day)
    with pytest.raises(dg.Failure, match="silver_stock_daily_value_domain_check"):
        _publish(
            lake,
            source,
            build,
            lambda path: validate_stock_daily_candidate(
                context, root_resource, DuckDBResource(), path
            ),
        )

    assert target.read_bytes() == b"original daily file"
    assert len(list(staging.rglob("part-000.parquet"))) == 1


@pytest.mark.parametrize("duplicate_candidate", [False, True])
def test_identity_asset_validates_candidate_before_replacing(
    roots, monkeypatch, duplicate_candidate
):
    lake, staging = roots
    lifecycle = silver_stock_lifecycle_path(lake)
    namechange = silver_namechange_path(lake)
    target = silver_stock_identity_map_path(lake)
    _write_parquet(
        lifecycle,
        """
        SELECT '920001.BJ'::VARCHAR AS ts_code, DATE '2021-11-15' AS list_date,
               NULL::DATE AS delist_date
    """,
    )
    _write_parquet(namechange, "SELECT '920001.BJ'::VARCHAR AS ts_code")
    seed = lake.parent / "fixture.csv"
    seed.write_text(
        ",".join(STOCK_IDENTITY_MAPPINGS_SEED_COLUMNS)
        + "\n920001.BJ,830001.BJ,2021-11-15,,bse_mapping,confirmed,fixture\n"
    )

    def fixture_seed():
        return load_stock_identity_mapping_seed(seed)

    monkeypatch.setattr(identity, "STOCK_IDENTITY_MAPPINGS_SEED_PATH", seed)
    monkeypatch.setattr(identity, "load_stock_identity_mapping_seed", fixture_seed)
    monkeypatch.setattr(
        stock_identity_map_checks, "load_stock_identity_mapping_seed", fixture_seed
    )
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original snapshot")

    if duplicate_candidate:
        original = identity.write_stock_identity_map_candidate

        def write_with_duplicate(*, rows, candidate_path, comparison):
            assert candidate_path.is_relative_to(staging)
            return original(
                rows=(*rows, rows[0]),
                candidate_path=candidate_path,
                comparison=comparison,
            )

        monkeypatch.setattr(
            identity, "write_stock_identity_map_candidate", write_with_duplicate
        )

    class TestLakeRoot(LakeRootResource):
        def ensure_available_for_run(self):
            assert self.root() == lake

    context = SimpleNamespace(
        run=SimpleNamespace(run_id="identity-test", root_run_id=None)
    )

    def run():
        return identity.silver_stock_identity_map.op.compute_fn.decorated_fn(
            context, TestLakeRoot(root_path=str(lake)), DuckDBResource()
        )

    if duplicate_candidate:
        with pytest.raises(dg.Failure, match="key_integrity"):
            run()
        assert target.read_bytes() == b"original snapshot"
    else:
        run()
        with connect_configured_duckdb() as connection:
            assert connection.execute(
                f"SELECT source_ts_code,latest_ts_code FROM {read_parquet(target)} ORDER BY 1"
            ).fetchall() == [("830001.BJ", "920001.BJ"), ("920001.BJ", "920001.BJ")]
    assert not list(lake.rglob("*.tmp"))


def test_only_stock_basic_raw_can_publish_without_local_input_and_resume(
    roots, monkeypatch
):
    lake, staging = roots
    target = raw_stock_basic_path(lake)
    arguments = {
        "lake_root": lake,
        "partition": None,
        "source_paths": (),
        "operation_id": "r",
        "build": _build,
        "validate": _validate,
    }
    for asset in (
        "silver_stock_identity_map",
        "silver_stock_basic",
        "silver_stock_lifecycle",
    ):
        with pytest.raises(FileNotFoundError, match="source missing"):
            publication.publish_stock_silver_file(asset=asset, **arguments)
    replace = publication.os.replace

    def stop_after_replace(source, destination):
        replace(source, destination)
        if destination == target:
            raise InterruptedError()

    with monkeypatch.context() as patch:
        patch.setattr(publication.os, "replace", stop_after_replace)
        with pytest.raises(InterruptedError):
            publication.publish_stock_silver_file(
                asset="raw_tushare_stock_basic", **arguments
            )
    assert target.read_bytes() == b"validated file"
    arguments["build"] = lambda _: pytest.fail("already promoted, cannot fetch again")
    assert publication.publish_stock_silver_file(
        asset="raw_tushare_stock_basic", **arguments
    ) == {"row_count": 1}
    assert len(list(staging.rglob("receipt.json"))) == 1
    target.write_bytes(b"new release")
    with pytest.raises(ValueError, match="target changed"):
        publication.publish_stock_silver_file(
            asset="raw_tushare_stock_basic", **arguments
        )
