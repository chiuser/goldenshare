"""Daily dc_member recovery. No service or live instance is used."""

from dataclasses import replace

import duckdb
import pytest

from orchestrator.defs.assets import dc_board as writer
from orchestrator.defs.paths import raw_dc_member_path
from orchestrator.defs.run_contracts.dc_board_failures import DcBoardRequestFailure
from tests.dc_board_quote_test_support import prod_result
from tests.test_dc_board_raw_io import (
    _TRADE_DATE,
    _completion,
    _config,
    _FakeTushare,
    _member_row,
    _MemoryDuckDB,
    _source_result,
    _test_policy,
)

CODES = ("BK0001.DC", "BK0002.DC", "BK0003.DC")


@pytest.fixture
def sample(tmp_path, monkeypatch):
    # Actual doc 363 columns, same-day three-category directory as in the
    # existing source-proof tests. Only the transport, clock and Prod are replaced.
    completion = _completion()
    source = _source_result()
    proof = _config(completion, asset_name="raw_tushare_dc_member")
    freeze = "orchestrator.defs.asset_guards.dc_board_source_freeze."
    monkeypatch.setattr(
        freeze + "load_prod_dc_board_reference_snapshot",
        lambda **_: prod_result(completion),
    )
    monkeypatch.setattr(
        freeze + "load_tushare_dc_index_daily_source_snapshot", lambda **_: source
    )
    pairs = [(code, "000001.SZ") for code in CODES]
    monkeypatch.setattr(writer, "load_prod_dc_member_pairs", lambda **_: tuple(pairs))
    clock, calls = [0.0], []
    original = writer.BoundedCodePageRequestSession
    monkeypatch.setattr(writer, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(
        writer,
        "BoundedCodePageRequestSession",
        lambda **kw: original(**kw, clock=lambda: clock[0]),
    )

    def response(api, params, fields):
        assert api == "dc_member" and params["trade_date"] == "20260714"
        assert tuple(fields) == ("trade_date", "ts_code", "con_code", "name")
        calls.append((params["ts_code"], params["offset"]))
        clock[0] += 1
        return [_member_row(params["ts_code"])]

    def run(
        run_id,
        previous=None,
        *,
        fetch=response,
        seconds=30,
        maximum=100,
        codes=CODES,
        snapshot=proof,
        digest=None,
        directory_digest=None,
        day=_TRADE_DATE,
    ):
        return writer.write_dc_member_partition(
            lake_root_path=tmp_path,
            duckdb_resource=_MemoryDuckDB(),
            tushare=_FakeTushare(fetch),
            prod_postgres=object(),
            partition_key=day,
            source_snapshot_config=snapshot,
            candidate_codes=codes,
            policy=replace(
                _test_policy(), max_elapsed_seconds=seconds, max_requests=maximum
            ),
            directory_digest=directory_digest,
            run_id=run_id,
            resume_run_id=previous,
            resume_digest=digest,
        )

    run.clock = clock
    run.proof = proof
    return run, calls, pairs, response, raw_dc_member_path(tmp_path, _TRADE_DATE)


def test_timeout_preserves_complete_boards_and_does_not_repeat_them(sample):
    run, calls, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure) as error:
        run("first", seconds=2)
    assert error.value.facts.reason_code == "member_time_slice_complete"
    assert error.value.facts.request_count == 6  # 4 directory/quote + 2 members
    assert error.value.facts.unattempted_count == 1
    assert not target.exists()
    digest = error.value.facts.checkpoint_digest
    assert len(digest) == 64
    result = run("second", "first", digest=digest)
    assert result.request_count == 15  # two opening proofs + three boards + final proof
    assert calls == [(c, 0) for c in CODES]
    with duckdb.connect() as db:
        assert db.execute(
            "select ts_code from read_parquet(?, hive_partitioning=false) order by 1",
            [str(target)],
        ).fetchall() == [(c,) for c in CODES]
    with pytest.raises(ValueError):
        run("again", "first", digest=digest)
    assert len(calls) == 3


def test_wrong_snapshot_or_damaged_receipt_cannot_be_published(sample):
    run, calls, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure):
        run("first", seconds=1)
    with pytest.raises(ValueError):
        run("changed", "first", codes=CODES[:2])
    with pytest.raises(ValueError):
        run("corrupt", "first", digest="f" * 64)
    assert calls == [(CODES[0], 0)]
    assert not target.exists()


def test_original_writer_timeout_is_distinguished_from_quota_exhaustion(
    sample, tmp_path
):
    _, calls, _, response, target = sample
    with pytest.raises(DcBoardRequestFailure) as error:
        writer.write_dc_member_partition(
            lake_root_path=tmp_path,
            duckdb_resource=_MemoryDuckDB(),
            tushare=_FakeTushare(response),
            prod_postgres=object(),
            partition_key=_TRADE_DATE,
            source_snapshot_config=_config(
                _completion(), asset_name="raw_tushare_dc_member"
            ),
            candidate_codes=CODES,
            policy=replace(_test_policy(), max_elapsed_seconds=2),
        )
    assert calls == [(CODES[0], 0), (CODES[1], 0)]
    assert not target.exists()
    assert error.value.facts.reason_code == "member_time_slice_complete"


def test_slow_day_1102_boards_exactly_once(sample, tmp_path):
    # 21 Dec progress after 600s was 301/1102. Force 301 requests per slice.
    from time import perf_counter

    run, calls, pairs, response, target = sample
    codes = tuple(f"BK{i:04}.DC" for i in range(1, 1103))
    # Equal row volume to Dec 21 with synthetic members. The distribution
    # 1102 * 101 + 63 is for measuring replay only, not a real source sample.
    by_board = {
        c: [f"{i:06}.SZ" for i in range(1, 102 + int(n < 63))]
        for n, c in enumerate(codes)
    }
    pairs[:] = [(c, stock) for c in codes for stock in by_board[c]]

    def slow(api, params, fields):
        response(api, params, fields)
        run.clock[0] += 0.995
        code = params["ts_code"]
        return [_member_row(code, stock) for stock in by_board[code]]

    previous = digest = None
    full = perf_counter()
    for n, pending in enumerate((801, 500, 199)):
        with pytest.raises(DcBoardRequestFailure) as e:
            run(
                str(n),
                previous,
                fetch=slow,
                seconds=600,
                maximum=1200,
                codes=codes,
                digest=digest,
            )
        f = e.value.facts
        assert (f.reason_code, f.completed_in_slice, f.unattempted_count) == (
            "member_time_slice_complete",
            301,
            pending,
        )
        assert not target.exists()
        previous, digest = str(n), f.checkpoint_digest
    start = perf_counter()
    result = run(
        "last",
        previous,
        fetch=slow,
        seconds=600,
        maximum=1200,
        codes=codes,
        digest=digest,
    )
    elapsed = perf_counter() - start
    assert result.request_count == 1122  # 4 openings + 1 closure at 4 calls each
    assert result.written_row_count == 111365 and target.is_file()
    assert calls == [(c, 0) for c in codes]
    receipts = list(tmp_path.with_name(tmp_path.name + "_staging").rglob("*.jsonl"))
    print(
        "slow replay",
        len(receipts),
        sum(r.stat().st_size for r in receipts),
        elapsed,
        perf_counter() - full,
    )


def test_page_interruption_resumes_from_first_page_of_only_unfinished_board(
    sample, monkeypatch
):
    run, calls, pairs, response, target = sample
    monkeypatch.setattr(writer, "DC_MEMBER_PAGE_LIMIT", 2)
    pairs.append((CODES[1], "000002.SZ"))

    def fetch(api, params, fields):
        rows = response(api, params, fields)
        if params["ts_code"] == CODES[1]:
            return (
                [] if params["offset"] else rows + [_member_row(CODES[1], "000002.SZ")]
            )
        return rows

    with pytest.raises(DcBoardRequestFailure):
        run("partial", fetch=fetch, seconds=2)
    assert not target.exists()
    result = run("finish", "partial", fetch=fetch)
    assert result.written_row_count == 4 and result.request_count == 17
    assert calls == [
        (CODES[0], 0),
        (CODES[1], 0),
        (CODES[1], 0),
        (CODES[1], 2),
        (CODES[2], 0),
    ]


def test_manual_exit_reuses_empty_board_but_reserves_attempt_and_checks_identity(
    sample, tmp_path
):
    run, calls, pairs, response, target = sample
    pairs.pop(0)

    def stop(api, params, fields):
        response(api, params, fields)
        if params["ts_code"] == CODES[0]:
            return []
        raise SystemExit

    with pytest.raises(SystemExit):
        run("interrupted", fetch=stop, directory_digest="a" * 64)
    assert not target.exists()
    for i, bad in enumerate(
        (
            {"directory_digest": "b" * 64},
            {
                "directory_digest": "a" * 64,
                "snapshot": run.proof.model_copy(
                    update={"prod_fingerprint_second": "c" * 64}
                ),
            },
        )
    ):
        with pytest.raises(ValueError, match="source or directory"):
            run(f"bad{i}", "interrupted", **bad)
    with pytest.raises(ValueError):
        run("wrong", "../interrupted")
    assert len(calls) == 2
    # Simulate abrupt exit midway through a journal record, before the next send.
    receipt = next(
        tmp_path.with_name(tmp_path.name + "_staging").rglob("interrupted.jsonl")
    )
    with receipt.open("ab") as f:
        f.write(b"partial")
    with pytest.raises(DcBoardRequestFailure) as e:
        run("budget", "interrupted", maximum=25, directory_digest="a" * 64)
    assert e.value.facts.request_count == 10 and len(calls) == 2
    assert not target.exists()


def test_empty_board_and_unfinished_send_accounted_after_exit(sample):
    run, calls, pairs, response, target = sample
    pairs.pop(0)

    def stop(api, params, fields):
        response(api, params, fields)
        if params["ts_code"] == CODES[0]:
            return []
        raise SystemExit

    with pytest.raises(SystemExit):
        run("interrupt", fetch=stop)
    result = run("finish", "interrupt")
    assert result.request_count == 16 and result.empty_codes == (CODES[0],)
    assert target.is_file() and calls == [
        (CODES[0], 0),
        (CODES[1], 0),
        (CODES[1], 0),
        (CODES[2], 0),
    ]


def test_confirmation_preserves_initial_and_rechecks_only_remaining_differences(sample):
    run, calls, pairs, _, target = sample
    pairs.pop()
    pairs.pop(0)
    with pytest.raises(DcBoardRequestFailure) as e:
        run("partial", seconds=4)
    assert e.value.facts.member_phase == "confirmation" and not target.exists()
    result = run("finish", "partial", digest=e.value.facts.checkpoint_digest)
    assert calls == [(c, 0) for c in (*CODES, CODES[0], CODES[2])]
    assert (
        result.request_count == 17
        and result.source_closure_diagnostics["member_source_stability_request_count"]
        == 2
    )


def test_time_limit_before_final_guard_replays_no_member_requests(sample):
    run, calls, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure) as e:
        run("partial", seconds=3)
    assert e.value.facts.member_phase == "final" and not target.exists()
    assert run("finish", "partial").request_count == 15
    assert calls == [(c, 0) for c in CODES]


@pytest.mark.parametrize(
    "mode", ["wrong_day", "duplicate", "wrong_board", "empty_name"]
)
def test_bad_board_cannot_be_saved_as_progress(sample, mode):
    run, _, _, response, target = sample

    def invalid(api, params, fields):
        rows = response(api, params, fields)
        if mode == "duplicate":
            return rows + rows
        rows[0].update(
            {
                "wrong_day": {"trade_date": "20260713"},
                "wrong_board": {"ts_code": CODES[2]},
                "empty_name": {"name": " "},
            }[mode]
        )
        return rows

    with pytest.raises(DcBoardRequestFailure) as e:
        run("bad", fetch=invalid)
    assert not e.value.facts.partition_retryable and not e.value.facts.checkpoint_digest
    assert not target.exists()


def test_dagster_timeout_event_to_real_partition_resume(sample, tmp_path, monkeypatch):
    """Native run/config/event storage and real file writer. No formal resources."""
    import sys
    from datetime import UTC, datetime

    import dagster as dg
    from dagster._core.definitions.job_base import InMemoryJob
    from dagster._core.execution.api import execute_run
    from dagster._core.remote_origin import (
        InProcessCodeLocationOrigin,
        RemoteRepositoryOrigin,
    )
    from dagster._core.storage.tags import (
        PARTITION_NAME_TAG,
        RUN_KEY_TAG,
        SENSOR_NAME_TAG,
    )
    from dagster._core.types.loadable_target_origin import LoadableTargetOrigin

    from orchestrator.defs.asset_guards.dc_board_run_recovery import (
        dc_recovery_decision,
    )
    from orchestrator.defs.assets import dc_board_raw
    from orchestrator.defs.resources import LakeRootResource
    from orchestrator.defs.run_contracts.configs import (
        build_raw_dc_board_update_job_run_config,
    )
    from tests.test_dc_board_raw_io import _write_daily_index_baseline

    run, calls, _, response, target = sample
    _write_daily_index_baseline(tmp_path, CODES)
    monkeypatch.setattr(LakeRootResource, "ensure_available_for_run", lambda self: None)

    def slow(*args):
        rows = response(*args)
        run.clock[0] += 299  # two boards reach the real 600 second boundary
        return rows

    asset = "raw_tushare_dc_member"
    job = asset + "_update_job"
    definitions = dg.Definitions(
        assets=[
            dc_board_raw.raw_tushare_dc_member,
            dg.AssetSpec("raw_tushare_dc_index"),
        ],
        jobs=[
            dg.define_asset_job(
                job,
                selection=dg.AssetSelection.assets(dc_board_raw.raw_tushare_dc_member),
                executor_def=dg.in_process_executor,
            )
        ],
        resources={
            "lake_root": LakeRootResource(root_path=str(tmp_path)),
            "duckdb": dg.ResourceDefinition.hardcoded_resource(_MemoryDuckDB()),
            "tushare": dg.ResourceDefinition.hardcoded_resource(_FakeTushare(slow)),
            "prod_postgres": dg.ResourceDefinition.hardcoded_resource(object()),
        },
    )
    resolved = definitions.resolve_job_def(job)
    origin = RemoteRepositoryOrigin(
        InProcessCodeLocationOrigin(
            LoadableTargetOrigin(executable_path=sys.executable, module_name=__name__)
        ),
        "isolated_member_test",
    ).get_job_origin(job)
    with dg.DagsterInstance.ephemeral() as instance:
        instance.add_dynamic_partitions("cn_a_dc_member_trade_days", [_TRADE_DATE])
        for n, suffix in enumerate(("", ":continue-1:1")):
            decision = dc_recovery_decision(
                instance, job_name=job, trade_date=_TRADE_DATE, now=datetime.now(UTC)
            )
            assert decision.allowed and decision.identity.continuation == n
            config = build_raw_dc_board_update_job_run_config(
                asset_name=asset,
                partition_key=_TRADE_DATE,
                proof=run.proof,
                recovery_identity=decision.identity,
            )
            stored = instance.create_run_for_job(
                resolved,
                run_config=config,
                remote_job_origin=origin,
                tags={
                    PARTITION_NAME_TAG: _TRADE_DATE,
                    SENSOR_NAME_TAG: job + "_sensor",
                    RUN_KEY_TAG: f"raw_tushare_dc_member_update:{_TRADE_DATE}{suffix}",
                },
            )
            result = execute_run(InMemoryJob(resolved), stored, instance)
            assert result.success == target.exists() == bool(n)
    assert calls == [(c, 0) for c in CODES]


def test_reserve_for_opening_and_final_proof_inclusive_limit(sample):
    run, calls, _, _, target = sample
    # 4 + 3 completed, then 4 more to reopen and 16 reserved to finish.
    with pytest.raises(DcBoardRequestFailure) as e:
        run("partial", seconds=3, maximum=27)
    assert e.value.facts.member_phase == "final"
    assert (
        run(
            "finish", "partial", maximum=27, digest=e.value.facts.checkpoint_digest
        ).request_count
        == 15
    )
    assert len(calls) == 3 and target.exists()


def test_one_request_short_stops_resume(sample):
    run, _, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure) as error:
        run("short", seconds=2, maximum=26)
    assert error.value.facts.reason_code == "request_or_resource_budget_exhausted"
    assert not error.value.facts.checkpoint_digest and not target.exists()


def test_transport_failure_then_retry_preserves_completed_board(sample):
    from orchestrator.defs.tushare_errors import TushareResponseError

    run, calls, _, response, target = sample

    def fail(api, params, fields):
        rows = response(api, params, fields)
        if params["ts_code"] == CODES[1]:
            raise TushareResponseError("no fields")
        return rows

    with pytest.raises(DcBoardRequestFailure) as e:
        run("network", fetch=fail)
    f = e.value.facts
    assert f.partition_retryable and f.unattempted_count == 1 and f.request_count == 6
    assert f.checkpoint_digest and not target.exists()
    assert run("finish", "network", digest=f.checkpoint_digest).request_count == 16
    assert calls == [(CODES[0], 0), (CODES[1], 0), (CODES[1], 0), (CODES[2], 0)]


def test_corrupt_completed_board_stops_before_source(sample, tmp_path):
    run, calls, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure):
        run("first", seconds=1)
    receipt = next(tmp_path.with_name(tmp_path.name + "_staging").rglob("first.jsonl"))
    original = receipt.read_bytes()
    assert b"000001.SZ" in original
    receipt.write_bytes(original.replace(b"000001.SZ", b"000002.SZ"))
    with pytest.raises(ValueError, match="damaged"):
        run("second", "first")
    assert len(calls) == 1 and not target.exists()


def test_different_day_and_duplicate_run_cannot_reuse_checkpoint(sample):
    run, calls, _, _, target = sample
    with pytest.raises(DcBoardRequestFailure):
        run("one", seconds=1)
    with pytest.raises(FileNotFoundError):
        run(
            "cross",
            "one",
            day="2026-07-15",
            snapshot=run.proof.model_copy(update={"trade_date": "2026-07-15"}),
        )
    with pytest.raises(FileExistsError):
        run("one")
    assert calls == [(CODES[0], 0)] and not target.exists()


def test_new_segment_without_a_complete_board_cannot_continue(sample, monkeypatch):
    run, calls, _, response, target = sample
    monkeypatch.setattr(writer, "DC_MEMBER_PAGE_LIMIT", 2)

    def paging(api, params, fields):
        return response(api, params, fields) + [
            _member_row(params["ts_code"], "000002.SZ")
        ]

    with pytest.raises(DcBoardRequestFailure) as error:
        run("slow", fetch=paging, seconds=1)
    assert calls == [(CODES[0], 0)] and not target.exists()
    assert error.value.facts.reason_code == "request_or_resource_budget_exhausted"
    assert not error.value.facts.checkpoint_digest


def test_final_observation_timeout_reopens_and_rechecks_source(sample, monkeypatch):
    from orchestrator.defs.run_contracts.dc_board_failures import DcBoardFailureFacts

    run, calls, _, _, target = sample
    validate = writer.revalidate_dc_board_source
    proofs = []

    def observe(**kwargs):
        proofs.append(kwargs["partition_key"])
        if len(proofs) == 2:
            raise DcBoardRequestFailure(
                DcBoardFailureFacts(
                    reason_code="request_or_resource_budget_exhausted",
                    request_count=1,
                    retry_count=0,
                    failed_count=0,
                    budget_exceeded=True,
                    budget_reason="max_elapsed_seconds_exceeded",
                )
            )
        return validate(**kwargs)

    monkeypatch.setattr(writer, "revalidate_dc_board_source", observe)
    with pytest.raises(DcBoardRequestFailure) as e:
        run("first")
    assert not target.exists() and e.value.facts.member_phase == "final"
    assert (
        run("next", "first", digest=e.value.facts.checkpoint_digest).request_count == 16
    )
    assert proofs == [_TRADE_DATE] * 4 and len(calls) == 3
