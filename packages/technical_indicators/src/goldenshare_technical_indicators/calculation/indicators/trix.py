"""Triple close EMA, its one-bar change and a simple-average signal."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..history import HistoryRequirement, INITIALIZATION_ERROR_BUDGET, PRICE_ABSOLUTE_BOUND
from ..smoothing import WARMUP_CONTROL, release_smoothing_tables
from ..sql_templates import render_sql
from . import series_lag
from .atr import STOCK_DAILY_SOURCES
from .ema import ema_dependency
from .series_sma import ValueAndSignalCalculation

VALUE_DEFINITION = CalculationDefinition(
    calculation_id="trix_value", algorithm_version="1.0.0", public=False,
    description="第三层收盘价 EMA 的一期百分比变化",
    parameter_specs=(ParameterSpec("period", "positive_integer", 12),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "第三层 EMA 缺前值或前值为零时为空"),),
    initialization="从第二根起按前值有效性计算", history_rule="由 TRIX 声明整条计算链的预热",
    units=(("value", "dimensionless"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="trix", algorithm_version="1.0.0", description="三重指数平滑变动率及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 20)),
    input_fields=frozenset({"close"}),
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线有有效前值后出值，伴随线等待完整窗口",
    history_rule="三层 EMA 收敛长度加一期前值和伴随窗口",
    units=(*VALUE_DEFINITION.units, ("signal", "dimensionless")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class TRIXValueCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_trix_value", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "trix_value": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, 100.0 * (value - previous) / NULLIF(previous, 0.0) AS value FROM {{lag}}""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        first = ema_dependency("first", period, SeriesInput("close", centered=True))
        second = ema_dependency("second", period, SeriesInput("value", first, centered=True))
        third = ema_dependency("third", period, SeriesInput("value", second, centered=True))
        lag = series_lag.DEFINITION
        return (Dependency("lag", lag.calculation_id, lag.algorithm_version, (), SeriesInput("value", third)),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(VALUE_DEFINITION.input_fields, 0, 0, False, (), VALUE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        lag = session.dependencies["lag"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["trix_value"], tables={"lag": lag, "output": output})
        session.execute(SqlStep("trix_value", sql, (), (lag,), (output,), batch.new_row_count))
        return CalculationOutput(output, VALUE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


class TRIXCalculation(ValueAndSignalCalculation):
    __slots__ = ()

    SQL_FILES = ("smoothing_parameters.sql", "trix_warmup.sql")
    TABLE_ROLES = MappingProxyType({
        **ValueAndSignalCalculation.TABLE_ROLES,
        "warmup": ("ti_trix_warmup", "state"),
    })
    FIXED_SQL_STEPS = MappingProxyType({
        **ValueAndSignalCalculation.FIXED_SQL_STEPS,
        "read_warmup_rows": WARMUP_CONTROL,
    })

    def input_requirement(self, session, max_input_rows):
        parameters = dict(self.parameters)
        fixed_rows = self.value_warmup + parameters["signal"] - 1
        capacity = max_input_rows - fixed_rows
        updates, origin = self._warmup_updates(session, parameters["period"], capacity)
        rows = None if origin else updates + fixed_rows
        return HistoryRequirement(self.definition.input_fields, 0, rows, origin, (), self.definition.initialization)

    def _warmup_updates(self, session, period, capacity):
        if capacity < 0:
            return None, True
        if period == 1:
            return 0, False
        warmup = session.declare_owned_table("warmup")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        template = session.sql_templates["trix_warmup.sql"].replace("{{smoothing}}", smoothing)
        sql = render_sql(template, tables={"warmup": warmup})
        bindings = (period, "ema", capacity, INITIALIZATION_ERROR_BUDGET, 2 * PRICE_ABSOLUTE_BOUND)
        session.execute(SqlStep("trix_warmup", sql, bindings, (), (warmup,), 1))
        updates, origin = session.read_control_row("read_warmup_rows")
        session.drop_owned_table(warmup)
        return updates, origin

    def release(self, session):
        release_smoothing_tables(session)


def create_calculation(parameters):
    return TRIXCalculation(parameters, DEFINITION, VALUE_DEFINITION, 1)
