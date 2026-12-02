"""Stock swing index, its bounded rolling sum and a simple-average signal."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency
from .series_sma import ValueAndSignalCalculation

SWING_DEFINITION = CalculationDefinition(
    calculation_id="asi_swing", algorithm_version="1.0.0", public=False,
    description="由相邻实际行情得到单根摆动值", parameter_specs=(),
    input_fields=frozenset({"open", "high", "low", "close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "缺前值或除数为零时为空"),),
    initialization="需要上一根实际行情", history_rule="前置及跨批保留一根行情",
    units=(("value", "source_price_unit"),),
)
VALUE_DEFINITION = CalculationDefinition(
    calculation_id="asi_value", algorithm_version="1.0.0", public=False,
    description="完整窗口内单根摆动值的和",
    parameter_specs=(ParameterSpec("period", "positive_integer", 26),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整摆动值窗口后出值"),),
    initialization="摆动值填满周期后出值", history_rule="周期根前置行情", units=SWING_DEFINITION.units,
)
DEFINITION = CalculationDefinition(
    calculation_id="asi", algorithm_version="1.0.0", description="滚动振动升降指标及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 10)),
    input_fields=SWING_DEFINITION.input_fields,
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线与伴随线在各自窗口完整时出值",
    history_rule="主线周期加伴随周期减一根前置行情",
    units=(*VALUE_DEFINITION.units, ("signal", "source_price_unit")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class ASISwingCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_asi_swing", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "asi_swing": """CREATE TEMP TABLE {{output}} AS
            WITH adjacent AS (
                SELECT seq, open, high, low, close,
                       lag(open) OVER history AS previous_open,
                       lag(low) OVER history AS previous_low,
                       lag(close) OVER history AS previous_close
                FROM {{price}} WINDOW history AS (ORDER BY seq)
            ), distances AS (
                SELECT seq, abs(high - previous_close) AS a, abs(low - previous_close) AS b,
                       abs(high - previous_low) AS g, abs(previous_close - previous_open) AS d,
                       (close - previous_close) + (close - open) / 2.0
                           + (previous_close - previous_open) AS x
                FROM adjacent WHERE seq BETWEEN ? AND ?
            ), swing AS (
                SELECT seq, x, greatest(a, b) AS amplitude,
                       CASE WHEN a > b AND a > g THEN a + b / 2.0 + d / 4.0
                            WHEN b > a AND b > g THEN b + a / 2.0 + d / 4.0
                            ELSE g + d / 4.0 END AS divisor
                FROM distances
            )
            SELECT seq, 16.0 * x / NULLIF(divisor, 0.0) * amplitude AS value FROM swing""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(SWING_DEFINITION.input_fields, 1, 1, False, (), SWING_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["asi_swing"], tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("asi_swing", sql, (batch.new_first_seq, batch.new_last_seq), (batch.table_name,),
                                (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, SWING_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class ASIValueCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({})

    def dependencies(self):
        period = dict(self.parameters)["period"]
        swing = Dependency("swing", SWING_DEFINITION.calculation_id, SWING_DEFINITION.algorithm_version, ())
        return (rolling_sum_dependency("total", period, swing, "value"),)

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(VALUE_DEFINITION.input_fields, 0, period, False, (), VALUE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        total = session.dependencies["total"].table_name
        return CalculationOutput(total, VALUE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        pass

    def release(self, session):
        pass


def create_calculation(parameters):
    return ValueAndSignalCalculation(parameters, DEFINITION, VALUE_DEFINITION, dict(parameters)["period"])
