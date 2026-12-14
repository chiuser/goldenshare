from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import dagster as dg

from orchestrator.defs.checks import namechange_checks
from orchestrator.defs.jobs import namechange_update as namechange_jobs
from orchestrator.defs.jobs import stock_basic_update as stock_basic_jobs
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.run_contracts.sensor_tags import (
    SENSOR_DOMAIN_TAG,
    SENSOR_ROLE_TAG,
    SENSOR_TARGET_LAYER_TAG,
)
from orchestrator.defs.sensors import stock_basic_sensor as stock_basic_sensor_module
from orchestrator.defs.sensors import (
    stock_namechange_sensor as namechange_sensor_module,
)
from orchestrator.defs.sensors.readiness import (
    RAW_NAMECHANGE_CHECKS,
    RAW_NAMECHANGE_READINESS_SPEC,
    RAW_STOCK_BASIC_CHECKS,
    RAW_STOCK_BASIC_READINESS_SPEC,
    SILVER_STOCK_LIFECYCLE_CHECKS,
    SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
    STOCK_BASIC_READINESS_SPECS,
    AssetReadinessStatus,
    DatasetReadinessStatus,
    stock_snapshot_complete,
)
from orchestrator.defs.sensors.stock_basic_sensor import (
    raw_stock_basic_update_job_sensor,
    silver_stock_basic_update_job_sensor,
)
from orchestrator.defs.sensors.stock_namechange_sensor import (
    raw_namechange_update_job_sensor,
    silver_namechange_update_job_sensor,
)


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 6, 5, 10, 0, tzinfo=tz)


class _BeforeWindowDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 6, 5, 9, 0, tzinfo=tz)


class _EveningDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 6, 5, 17, 5, tzinfo=tz)


class _FakeInstance:
    def __init__(self, partitions: tuple[str, ...]):
        self._partitions = partitions

    def get_runs(self, *, filters, limit):
        return []

    def get_dynamic_partitions(self, _name: str) -> list[str]:
        return list(self._partitions)


class _FakeContext:
    def __init__(
        self,
        *,
        partitions: tuple[str, ...] = ("2026-06-05",),
        cursor: str | None = None,
    ):
        self.instance = _FakeInstance(partitions)
        self.cursor = cursor


def _asset_status(
    *,
    asset_key: str,
    ready: bool = True,
    materialized: bool = True,
    checks_passed: bool = True,
    freshness_passed: bool = True,
    missing_check_names: tuple[str, ...] = (),
    failed_check_names: tuple[str, ...] = (),
    materialization_storage_id: int | None = None,
    reason: str = "ready",
) -> AssetReadinessStatus:
    storage_id = (
        materialization_storage_id
        if materialization_storage_id is not None
        else 1
        if materialized
        else None
    )
    return AssetReadinessStatus(
        asset_key=asset_key,
        partition_key=None,
        ready=ready,
        materialized=materialized,
        checks_passed=checks_passed,
        freshness_passed=freshness_passed,
        materialization_storage_id=storage_id,
        materialization_date="2026-06-05" if freshness_passed else "2026-06-04",
        missing_check_names=missing_check_names,
        failed_check_names=failed_check_names,
        reason=reason,
    )


def _dataset_status(*, ready: bool) -> DatasetReadinessStatus:
    return DatasetReadinessStatus(
        ready=ready,
        statuses=(
            _asset_status(
                asset_key="raw_tushare_stock_basic",
                ready=ready,
                materialized=ready,
                checks_passed=ready,
                freshness_passed=ready,
                missing_check_names=() if ready else ("raw_stock_basic_file_exists",),
                reason="ready" if ready else "raw_tushare_stock_basic not ready",
            ),
            _asset_status(
                asset_key="silver_stock_basic",
                ready=ready,
                materialized=ready,
                checks_passed=ready,
                freshness_passed=ready,
                missing_check_names=() if ready else ("silver_stock_basic_unique_ts_code",),
                reason="ready" if ready else "silver_stock_basic not ready",
            ),
        ),
    )


def _raw_stock_basic_result(context: _FakeContext):
    return raw_stock_basic_update_job_sensor._raw_fn(context)


def _silver_stock_basic_result(context: _FakeContext):
    return silver_stock_basic_update_job_sensor._raw_fn(context)


def _raw_namechange_result(context: _FakeContext):
    return raw_namechange_update_job_sensor._raw_fn(context)


def _silver_namechange_result(context: _FakeContext):
    return silver_namechange_update_job_sensor._raw_fn(context)


def _skip_message(result) -> str:
    return result.skip_reason.skip_message


class StockBasicNamechangeSplitContractTests(unittest.TestCase):
    def test_job_and_sensor_names_follow_split_rule(self) -> None:
        self.assertTrue(hasattr(stock_basic_jobs, "raw_stock_basic_update_job"))
        self.assertTrue(hasattr(stock_basic_jobs, "silver_stock_basic_update_job"))
        self.assertFalse(hasattr(stock_basic_jobs, "stock_basic_update_job"))
        self.assertFalse(hasattr(stock_basic_sensor_module, "stock_basic_sensor"))
        self.assertTrue(hasattr(namechange_jobs, "raw_namechange_update_job"))
        self.assertTrue(hasattr(namechange_jobs, "silver_namechange_update_job"))
        self.assertFalse(hasattr(namechange_jobs, "namechange_update_job"))
        self.assertFalse(hasattr(namechange_sensor_module, "stock_namechange_sensor"))

        self.assertEqual(
            raw_stock_basic_update_job_sensor.name,
            "raw_stock_basic_update_job_sensor",
        )
        self.assertEqual(
            silver_stock_basic_update_job_sensor.name,
            "silver_stock_basic_update_job_sensor",
        )
        self.assertEqual(
            raw_namechange_update_job_sensor.name,
            "raw_namechange_update_job_sensor",
        )
        self.assertEqual(
            silver_namechange_update_job_sensor.name,
            "silver_namechange_update_job_sensor",
        )
        self.assertEqual(
            raw_stock_basic_update_job_sensor.job_name,
            "raw_stock_basic_update_job",
        )
        self.assertEqual(
            silver_stock_basic_update_job_sensor.job_name,
            "silver_stock_basic_update_job",
        )
        self.assertEqual(
            raw_namechange_update_job_sensor.job_name,
            "raw_namechange_update_job",
        )
        self.assertEqual(
            silver_namechange_update_job_sensor.job_name,
            "silver_namechange_update_job",
        )

    def test_job_selections_are_layer_specific(self) -> None:
        raw_stock_selection = repr(stock_basic_jobs.raw_stock_basic_update_job.selection)
        silver_stock_selection = repr(
            stock_basic_jobs.silver_stock_basic_update_job.selection
        )
        raw_namechange_selection = repr(namechange_jobs.raw_namechange_update_job.selection)
        silver_namechange_selection = repr(
            namechange_jobs.silver_namechange_update_job.selection
        )

        self.assertIn("raw_tushare_stock_basic", raw_stock_selection)
        self.assertNotIn("silver_stock_basic", raw_stock_selection)
        self.assertIn("silver_stock_basic", silver_stock_selection)
        self.assertIn("silver_stock_lifecycle", silver_stock_selection)
        self.assertNotIn("raw_tushare_stock_basic", silver_stock_selection)
        self.assertIn("raw_tushare_namechange", raw_namechange_selection)
        self.assertNotIn("silver_namechange", raw_namechange_selection)
        self.assertIn("silver_namechange", silver_namechange_selection)
        self.assertNotIn("raw_tushare_namechange", silver_namechange_selection)

    def test_sensor_tags_are_layer_specific(self) -> None:
        expected_raw_tags = {
            SENSOR_DOMAIN_TAG: "basic_data",
            SENSOR_TARGET_LAYER_TAG: "raw",
            SENSOR_ROLE_TAG: "asset_update",
        }
        expected_silver_tags = {
            SENSOR_DOMAIN_TAG: "basic_data",
            SENSOR_TARGET_LAYER_TAG: "silver",
            SENSOR_ROLE_TAG: "asset_update",
        }
        self.assertEqual(raw_stock_basic_update_job_sensor.tags, expected_raw_tags)
        self.assertEqual(silver_stock_basic_update_job_sensor.tags, expected_silver_tags)
        self.assertEqual(raw_namechange_update_job_sensor.tags, expected_raw_tags)
        self.assertEqual(silver_namechange_update_job_sensor.tags, expected_silver_tags)

    def test_readiness_specs_keep_existing_check_names(self) -> None:
        self.assertEqual(
            RAW_STOCK_BASIC_READINESS_SPEC.blocking_check_names,
            RAW_STOCK_BASIC_CHECKS,
        )
        self.assertIn(RAW_STOCK_BASIC_READINESS_SPEC, STOCK_BASIC_READINESS_SPECS)

        expected_names = (
            "raw_namechange_contract_check",
            "raw_namechange_key_integrity_check",
            "raw_namechange_date_domain_check",
        )
        for check_name in expected_names:
            self.assertTrue(hasattr(namechange_checks, check_name))
        self.assertEqual(RAW_NAMECHANGE_CHECKS, expected_names)
        self.assertEqual(
            RAW_NAMECHANGE_READINESS_SPEC.blocking_check_names,
            expected_names,
        )
        self.assertEqual(
            SILVER_STOCK_LIFECYCLE_READINESS_SPEC.blocking_check_names,
            SILVER_STOCK_LIFECYCLE_CHECKS,
        )
        self.assertNotIn(
            SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
            STOCK_BASIC_READINESS_SPECS,
        )
        self.assertNotIn(
            "raw_namechange_multi_open_interval_observed",
            RAW_NAMECHANGE_CHECKS,
        )
        self.assertNotIn(
            "raw_namechange_overlap_interval_observed",
            RAW_NAMECHANGE_CHECKS,
        )

    # Batch status fixtures model the latest materializations and bound checks,
    # not three independent date-only readiness calls.
    def _snapshot(self, name="raw_tushare_stock_basic", stage="morning", **kw):
        return replace(
            _asset_status(asset_key=name, **kw),
            snapshot_stage=stage,
            snapshot_source="a" * 64,
        )

    def _missing(self, name):
        return _asset_status(
            asset_key=name,
            ready=False,
            materialized=False,
            freshness_passed=False,
            checks_passed=False,
        )

    def _evaluate(self, *statuses, silver=False, at=_FixedDateTime, ctx=None):
        with (
            patch.object(stock_basic_sensor_module, "datetime", at),
            patch.object(
                stock_basic_sensor_module,
                "stock_snapshot_statuses",
                return_value=statuses,
            ),
        ):
            return (_silver_stock_basic_result if silver else _raw_stock_basic_result)(
                ctx or _FakeContext()
            )

    def test_checked_snapshots_must_share_stage_and_raw_source(self):
        raw = self._snapshot()
        silver = self._snapshot("silver_stock_basic")
        lifecycle = self._snapshot("silver_stock_lifecycle")
        self.assertTrue(stock_snapshot_complete((raw, silver, lifecycle)))
        for changed in (
            replace(silver, snapshot_stage="morning_recheck"),
            replace(silver, snapshot_source="b" * 64),
        ):
            self.assertFalse(stock_snapshot_complete((raw, changed, lifecycle)))

    def test_raw_stock_basic_sensor_submits_when_missing(self):
        result = self._evaluate(self._missing("raw_tushare_stock_basic"))
        (request,) = result.run_requests
        self.assertEqual(request.run_key, "raw_stock_basic_update:2026-06-05:morning:1")
        self.assertIsNone(request.partition_key)
        self.assertEqual(request.run_config["ops"]["raw_tushare_stock_basic"]["config"],
                         {"trade_date":"2026-06-05","stage":"morning"})
        cursor = load_sensor_cursor(result.cursor)
        self.assertLess(len(result.cursor or ""), 2000)
        self.assertEqual(cursor["details"]["reason_code"], "request_run")
        self.assertEqual(cursor["details"]["blocked_component"], "none")
        self.assertIn("summary", cursor["details"])
        self.assertIn("next_action", cursor["details"])
        self.assertEqual(
            cursor["details"]["evidence"]["target_trade_date"], "2026-06-05"
        )

    def test_raw_stock_basic_sensor_skips_failed_checks(self):
        result = self._evaluate(self._snapshot(ready=False, checks_passed=False))
        self.assertIn("检查", _skip_message(result))

    def test_silver_stock_basic_sensor_waits_for_raw_ready(self):
        result = self._evaluate(self._missing("raw_tushare_stock_basic"), silver=True)
        self.assertIn("等待", _skip_message(result))

    def test_silver_stock_basic_sensor_submits_when_either_output_missing(self):
        for name in ("silver_stock_basic", "silver_stock_lifecycle"):
            statuses = [
                self._missing(key) if key == name else self._snapshot(key)
                for key in ("silver_stock_basic", "silver_stock_lifecycle")
            ]
            result = self._evaluate(self._snapshot(), *statuses, silver=True)
            (request,) = result.run_requests
            self.assertEqual(
                request.run_key, "silver_stock_basic_update:2026-06-05:morning:1"
            )
            self.assertIsNone(request.partition_key)
            for asset in ("silver_stock_basic", "silver_stock_lifecycle"):
                self.assertEqual(
                    request.run_config["ops"][asset]["config"],
                    {
                        "stage": "morning",
                        "trade_date": "2026-06-05",
                        "raw_sha256": "a" * 64,
                    },
                )

    def test_silver_stock_basic_sensor_skips_failed_lifecycle_checks(self):
        result = self._evaluate(
            self._snapshot(),
            self._snapshot("silver_stock_basic"),
            self._snapshot("silver_stock_lifecycle", ready=False, checks_passed=False),
            silver=True,
        )
        self.assertIn("检查", _skip_message(result))

    def test_no_historical_catchup_and_independent_close(self):
        self.assertFalse(
            self._evaluate(ctx=_FakeContext(partitions=("2026-06-04",))).run_requests
        )
        self.assertFalse(self._evaluate(self._snapshot()).run_requests)
        result = self._evaluate(
            self._snapshot(ready=False, freshness_passed=False), at=_EveningDateTime
        )
        self.assertEqual(
            result.run_requests[0].run_key,
            "raw_stock_basic_update:2026-06-05:afternoon:1",
        )

    def test_busy_job_and_finite_retries(self):
        ctx = _FakeContext()
        missing = self._missing("raw_tushare_stock_basic")
        with patch.object(ctx.instance, "get_runs", return_value=[object()]):
            self.assertIn("尚未结束", _skip_message(self._evaluate(missing, ctx=ctx)))
        failed = SimpleNamespace(run_id="prev", status=dg.DagsterRunStatus.FAILURE)
        for attempts, reason, expected in (
            (1, "", False),
            (1, "stock_basic_source_pending", True),
            (3, "stock_basic_source_pending", False),
        ):
            with (
                patch.object(
                    ctx.instance, "get_runs", side_effect=[[], [], [failed] * attempts]
                ),
                patch.object(
                    stock_basic_sensor_module,
                    "source_failure",
                    return_value={"reason_code": reason},
                ),
            ):
                result = self._evaluate(missing, ctx=ctx)
                self.assertEqual(bool(result.run_requests), expected)
                if expected:
                    self.assertEqual(
                        result.run_requests[0].run_key,
                        "raw_stock_basic_update:2026-06-05:morning:2",
                    )

    def test_raw_namechange_sensor_respects_window_and_once_per_day(self) -> None:
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _BeforeWindowDateTime,
        ):
            before_window = _raw_namechange_result(_FakeContext())
        self.assertEqual(before_window.run_requests, [])
        self.assertIn("尚未到 09:30", _skip_message(before_window))
        cursor = load_sensor_cursor(before_window.cursor)
        self.assertLess(len(before_window.cursor or ""), 3000)
        self.assertEqual(
            cursor["details"]["blocked_component"],
            "stock_namechange_update_window",
        )
        self.assertNotIn("namechange_run_stage", cursor["details"].get("runtime_state", {}))

        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="raw_tushare_namechange has no materialization",
            ),
        ):
            submitted = _raw_namechange_result(_FakeContext())
        self.assertEqual(len(submitted.run_requests), 1)
        self.assertEqual(
            submitted.run_requests[0].run_key,
            "raw_namechange_update:2026-06-05:morning",
        )
        self.assertIsNone(submitted.run_requests[0].partition_key)

        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="raw_tushare_namechange has no materialization",
            ),
        ):
            repeated = _raw_namechange_result(_FakeContext(cursor=submitted.cursor))
        self.assertEqual(repeated.run_requests, [])
        self.assertIn("已经提交过", _skip_message(repeated))
        self.assertTrue(
            load_sensor_cursor(submitted.cursor)["details"]["runtime_state"][
                "already_submitted_for_trade_date"
            ]
        )
        self.assertEqual(
            load_sensor_cursor(submitted.cursor)["details"]["runtime_state"][
                "namechange_run_stage"
            ],
            "morning",
        )
        submitted_cursor = load_sensor_cursor(submitted.cursor)
        self.assertEqual(submitted_cursor["details"]["blocked_component"], "none")
        self.assertIn("namechange_run_stage_label", submitted_cursor["details"]["evidence"])

        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _EveningDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=True,
                materialization_storage_id=10,
            ),
        ):
            evening = _raw_namechange_result(_FakeContext(cursor=submitted.cursor))
        self.assertEqual(len(evening.run_requests), 1)
        self.assertEqual(
            evening.run_requests[0].run_key,
            "raw_namechange_update:2026-06-05:evening",
        )

    def test_raw_namechange_sensor_skips_failed_checks(self) -> None:
        context = _FakeContext()
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=False,
                checks_passed=False,
                failed_check_names=("raw_namechange_exact_duplicate_absent",),
                reason="raw_tushare_namechange failed blocking checks",
            ),
        ):
            result = _raw_namechange_result(context)

        self.assertEqual(result.run_requests, [])
        self.assertIn("blocking checks 未全绿", _skip_message(result))

    def test_silver_namechange_sensor_waits_for_raw_and_stock_basic(self) -> None:
        context = _FakeContext()
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="silver_namechange has no materialization",
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="raw_tushare_namechange has no materialization",
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.stock_basic_ready_for_trade_date"
        ) as stock_basic_readiness:
            raw_blocked = _silver_namechange_result(context)
        self.assertEqual(raw_blocked.run_requests, [])
        self.assertIn("等待 raw readiness", _skip_message(raw_blocked))
        stock_basic_readiness.assert_not_called()
        cursor = load_sensor_cursor(raw_blocked.cursor)
        self.assertEqual(
            cursor["details"]["blocked_component"],
            "raw_tushare_namechange",
        )
        self.assertIn("先修复 raw_tushare_namechange", cursor["details"]["next_action"])

        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="silver_namechange has no materialization",
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(asset_key="raw_tushare_namechange"),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.stock_basic_ready_for_trade_date",
            return_value=_dataset_status(ready=False),
        ):
            stock_basic_blocked = _silver_namechange_result(context)
        self.assertEqual(stock_basic_blocked.run_requests, [])
        self.assertIn("等待 stock_basic", _skip_message(stock_basic_blocked))
        cursor = load_sensor_cursor(stock_basic_blocked.cursor)
        self.assertEqual(cursor["details"]["blocked_component"], "stock_basic")

    def test_silver_namechange_sensor_uses_stock_basic_final_ready_and_submits(self) -> None:
        self.assertFalse(
            hasattr(namechange_sensor_module, "silver_stock_basic_ready_for_trade_date")
        )

        context = _FakeContext()
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=False,
                materialized=False,
                checks_passed=False,
                freshness_passed=False,
                reason="silver_namechange has no materialization",
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(asset_key="raw_tushare_namechange"),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.stock_basic_ready_for_trade_date",
            return_value=_dataset_status(ready=True),
        ) as stock_basic_readiness:
            result = _silver_namechange_result(context)

        stock_basic_readiness.assert_called_once()
        self.assertEqual(len(result.run_requests), 1)
        request = result.run_requests[0]
        self.assertEqual(request.run_key, "silver_namechange_update:2026-06-05:morning")
        self.assertIsNone(request.partition_key)

    def test_silver_namechange_evening_submits_when_raw_is_newer(self) -> None:
        context = _FakeContext()
        stock_basic_status = DatasetReadinessStatus(
            ready=True,
            statuses=(
                _asset_status(
                    asset_key="raw_tushare_stock_basic",
                    materialization_storage_id=9,
                ),
                _asset_status(
                    asset_key="silver_stock_basic",
                    materialization_storage_id=10,
                ),
            ),
        )
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _EveningDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=True,
                materialization_storage_id=11,
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=True,
                materialization_storage_id=12,
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.stock_basic_ready_for_trade_date",
            return_value=stock_basic_status,
        ):
            result = _silver_namechange_result(context)

        self.assertEqual(len(result.run_requests), 1)
        self.assertEqual(
            result.run_requests[0].run_key,
            "silver_namechange_update:2026-06-05:evening",
        )
        self.assertEqual(
            load_sensor_cursor(result.cursor)["details"]["runtime_state"][
                "namechange_run_stage"
            ],
            "evening",
        )

    def test_silver_namechange_skips_when_current_for_upstreams(self) -> None:
        context = _FakeContext()
        stock_basic_status = DatasetReadinessStatus(
            ready=True,
            statuses=(
                _asset_status(
                    asset_key="raw_tushare_stock_basic",
                    materialization_storage_id=9,
                ),
                _asset_status(
                    asset_key="silver_stock_basic",
                    materialization_storage_id=10,
                ),
            ),
        )
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _EveningDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=True,
                materialization_storage_id=12,
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="raw_tushare_namechange",
                ready=True,
                materialization_storage_id=11,
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.stock_basic_ready_for_trade_date",
            return_value=stock_basic_status,
        ):
            result = _silver_namechange_result(context)

        self.assertEqual(result.run_requests, [])
        self.assertIn("已跟上 raw 与 stock_basic", _skip_message(result))

    def test_silver_namechange_sensor_skips_failed_silver_checks(self) -> None:
        context = _FakeContext()
        with patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.datetime",
            _FixedDateTime,
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.silver_namechange_ready_for_trade_date",
            return_value=_asset_status(
                asset_key="silver_namechange",
                ready=False,
                checks_passed=False,
                failed_check_names=("silver_namechange_schema_matches_contract",),
                reason="silver_namechange failed blocking checks",
            ),
        ), patch(
            "orchestrator.defs.sensors.stock_namechange_sensor.raw_tushare_namechange_ready_for_trade_date"
        ) as raw_readiness:
            result = _silver_namechange_result(context)

        self.assertEqual(result.run_requests, [])
        self.assertIn("blocking checks 未全绿", _skip_message(result))
        raw_readiness.assert_not_called()


if __name__ == "__main__":
    unittest.main()
