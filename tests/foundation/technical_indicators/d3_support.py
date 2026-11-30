"""Isolated indicator fixtures and observations from real DuckDB calls.

Only stop signals and explicit source or output faults are substituted.
"""

from contextlib import contextmanager
from datetime import date, datetime, time
import io
from pathlib import Path
import threading
from time import monotonic
from zoneinfo import ZoneInfo

import pytest

from src.app.runtime.technical_indicators.composition import build_runtime_config
from src.foundation.config.settings import Settings
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from goldenshare_technical_indicators import CalculationRequest
from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.errors import CalculationCancelledError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.service import TechnicalIndicatorService


SHANGHAI = ZoneInfo("Asia/Shanghai")


class D3Control:
    """A complete stop/clock substitute, never a fake database executor."""

    clock = staticmethod(monotonic)

    def __init__(self, config):
        self.config = config
        self.arrived_at = monotonic()
        self.work_until = self.target_finish = float("inf")
        self.owner = threading.get_ident()
        self.stop_requested_at = self.resources_released_at = None
        self.cleanup_ready = False
        self.stopped = False

    def _assert_working_thread(self):
        assert threading.get_ident() == self.owner

    def check_active(self):
        if self.stopped:
            raise CalculationCancelledError("D3 deliberately injected stop")

    def start_monitor(self, callback):
        self._assert_working_thread()

    def _note_sql_returned(self):
        pass

    def stop_monitor(self):
        self.cleanup_ready = True
        return ()


class TracedSource:
    """Delegate every source operation; retain only counters and batch sizes."""

    def __init__(self, config):
        self.actual = LakeTechnicalIndicatorPriceSource(config)
        self.context = None
        self.batches = []
        self.open_calls = 0
        self.actual_price_rows = 0

    def __getattr__(self, name):
        return getattr(self.actual, name)

    def create_locator(self, executor, requirement, *, read_context):
        self.context = read_context
        record = read_context.record_price_rows

        def observed_rows(rows):
            self.actual_price_rows += rows
            return record(rows)

        read_context.record_price_rows = observed_rows
        return self.actual.create_locator(executor, requirement, read_context=read_context)

    def open(self, executor, description, requirement, *, read_context):
        self.open_calls += 1
        stream = self.actual.open(executor, description, requirement, read_context=read_context)
        source = self

        class Trace:
            def next_batch(self, max_rows):
                batch = stream.next_batch(max_rows)
                if batch is not None:
                    source.batches.append(batch.selected_rows)
                return batch

            def release_current_batch(self):
                return stream.release_current_batch()

            def close(self):
                return stream.close()

        return Trace()


class ObservedService(TechnicalIndicatorService):
    def _open_execution(self, control):
        connection, self.observed_executor = super()._open_execution(control)
        return connection, self.observed_executor


class D3State:
    def __init__(self, root):
        self.root = root
        self.input_rows = self.sql_rows = self.real_controls = self.fixture_rows = 0
        self.calls = []
        self.references = {}
        self.times = ()
        self.template_reads = []
        self.config = build_runtime_config(Settings(_env_file=None, APP_ENV="local", GOLDENSHARE_LAKE_ROOT=str(root)))

    @contextmanager
    def case(self, name):
        try:
            yield
        except Exception as error:
            error.add_note(f"Indicator test case: {name}")
            raise

    def query(self, connection, name, sql, *, rows, bindings=()):
        self.sql_rows += rows
        try:
            return connection.execute(sql, bindings).fetchall()
        except Exception as error:
            error.add_note(f"Indicator test query: {name}")
            raise

    def run(self, request, *, real=False, config=None, source=None, registry=None, with_source=False):
        config = config or self.config
        source = source or TracedSource(config)
        if real:
            self.real_controls += 1
            control = ExecutionControl(arrived_at=monotonic(), config=config)
        else:
            control = D3Control(config)
        service = ObservedService(source=source, registry=registry or create_builtin_registry(),
                                  config=config, control=control)
        call = {"real_control": real, "period": request.period, "status": "running"}
        self.calls.append(call)
        template_start = len(self.template_reads)
        result = None
        try:
            if request.period.endswith("m") or with_source:
                page = service.calculate_with_source(request)
                result = page if with_source else page.result
            else:
                result = service.calculate(request)
            call["status"] = "passed"
            return result, service, source
        except BaseException as error:
            call.update(status="failed", error_type=type(error).__name__, error=str(error))
            raise
        finally:
            context = getattr(source, "context", None)
            read_rows = getattr(source, "actual_price_rows", context.source_rows if context is not None else 0)
            self.input_rows += read_rows
            executor = getattr(service, "observed_executor", None)
            sql_rows = executor.sql_processed_rows if executor is not None else 0
            self.sql_rows += sql_rows
            call.update(source_rows=read_rows, sql_logical_rows=sql_rows,
                        batches=list(getattr(source, "batches", ())),
                        source_open_calls=getattr(source, "open_calls", None),
                        template_reads=self.template_reads[template_start:])
            if executor is not None:
                call["steps"] = [dict(step_name=s.step_name, logical_input_rows=s.logical_input_rows,
                                      output_rows=s.output_rows, failed=s.failed)
                                 for s in executor.statistics]
                call["live_tables"] = sorted(executor._live_tables)
                call["live_arrow"] = sorted(executor._live_arrow)


@contextmanager
def template_io(state, monkeypatch):
    """Observe real filesystem opens, rather than calls to a loader helper."""
    original = io.open

    def observed(file, *args, **kwargs):
        try:
            path = Path(file)
        except TypeError:
            path = None
        if path is not None and path.suffix == ".sql" and any(
            part in str(path) for part in (
                "technical_indicators/calculation/sql/", "technical_indicators/output/sql/",
            )
        ):
            state.template_reads.append(str(path.resolve()))
        return original(file, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(io, "open", observed)
        yield


def assert_templates_once(call, expected_names):
    names = [Path(path).name for path in call["template_reads"]]
    assert set(names) == set(expected_names)
    assert len(names) == len(set(names))


def request(calculations=None, *, period="day", end=None, latest_rows=3, adjustment=None):
    minute = period.endswith("m")
    if end is None:
        end = date(2026, 1, 7)
    if type(end) is date:
        end = datetime.combine(end, time.min, SHANGHAI)
    if calculations is None:
        calculations = ({"calculation_id": "price", "parameters": {}},)
    return CalculationRequest(
        security_type="index" if minute else "stock", ts_code="000001.SH" if minute else "600000.SH",
        period=period, adjustment=adjustment or ("none" if minute else "qfq"), end=end,
        latest_rows=latest_rows, calculations=calculations,
    )


def default_calculations():
    return ({"calculation_id": "macd", "parameters": {}}, {"calculation_id": "kdj", "parameters": {}},
            *({"calculation_id": "ma", "parameters": {"period": period}}
              for period in (5, 10, 20, 30, 60, 90, 250)),
            {"calculation_id": "boll", "parameters": {}}, {"calculation_id": "price", "parameters": {}})


def close_enough(actual, expected):
    assert len(actual) == len(expected)
    for got, want in zip(actual, expected):
        if want is None:
            assert got is None
        else:
            assert got is not None and abs(got - want) <= 1e-8 + 1e-10 * abs(want)


def assert_closed(service):
    executor = service.observed_executor
    assert not executor._live_tables and not executor._live_arrow
    assert service.control.resources_released_at is not None
    monitor = getattr(service.control, "monitor", None)
    assert monitor is None or not monitor.is_alive()


@pytest.fixture(scope="session")
def d3_files(tmp_path_factory):
    root = tmp_path_factory.mktemp("technical_indicator_d3")
    state = D3State(root)
    from d3_reference import build_fixture_and_reference
    build_fixture_and_reference(state)
    return state


@pytest.fixture
def d3_data(d3_files):
    state = D3State(d3_files.root)
    state.literal_root = d3_files.literal_root
    state.times = d3_files.times
    state.references = d3_files.references
    return state
