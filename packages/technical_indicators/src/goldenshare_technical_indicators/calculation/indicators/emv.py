"""Stock ease of movement and the simple average of its main line."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from . import series_lag, series_sma
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency

MIDPOINT_DEFINITION = CalculationDefinition(
    calculation_id="emv_midpoint", algorithm_version="1.0.0", public=False,
    description="当根最高价与最低价的中点", parameter_specs=(), input_fields=frozenset({"high", "low"}),
    output_fields=(OutputField("value", "value", "DOUBLE", False, "逐根计算"),),
    initialization="从首根行情起计算", history_rule="只使用当根行情",
    units=(("value", "source_price_unit"),),
)
RAW_DEFINITION = CalculationDefinition(
    calculation_id="emv_raw", algorithm_version="1.0.0", public=False,
    description="按 1 亿股缩放的单根简易波动值", parameter_specs=(),
    input_fields=MIDPOINT_DEFINITION.input_fields | {"volume"},
    output_fields=(OutputField("value", "value", "DOUBLE", True, "缺前值、缺量或成交量为零时为空"),),
    initialization="有上根中点且成交量有效时出值", history_rule="前中点由派生前值算子提供",
    units=(("value", "source_price_squared"),),
)
VALUE_DEFINITION = CalculationDefinition(
    calculation_id="emv_value", algorithm_version="1.0.0", public=False,
    description="完整窗口内单根简易波动值的简单平均",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整单根值窗口后出值"),),
    initialization="单根值填满周期后出值", history_rule="周期根前置行情", units=RAW_DEFINITION.units,
)
DEFINITION = CalculationDefinition(
    calculation_id="emv", algorithm_version="1.0.0", description="简易波动指标及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 9)),
    input_fields=RAW_DEFINITION.input_fields,
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线与伴随线在各自窗口完整时出值",
    history_rule="主线周期加伴随周期减一根前置行情",
    units=(*VALUE_DEFINITION.units, ("signal", "source_price_squared")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class EMVMidpointCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_emv_midpoint", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "emv_midpoint": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, (high + low) / 2.0 AS value FROM {{price}} WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(MIDPOINT_DEFINITION.input_fields, 0, 0, False, (), MIDPOINT_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["emv_midpoint"], tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("emv_midpoint", sql, (batch.new_first_seq, batch.new_last_seq), (batch.table_name,),
                                (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, MIDPOINT_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class EMVRawCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_emv_raw", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "emv_raw": """CREATE TEMP TABLE {{output}} AS
            SELECT m.seq, (m.value - m.previous) * (p.high - p.low) * 100000000.0
                          / NULLIF(p.volume, 0.0) AS value
            FROM {{midpoints}} m JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        midpoint = Dependency("midpoint", MIDPOINT_DEFINITION.calculation_id, MIDPOINT_DEFINITION.algorithm_version, ())
        lag = series_lag.DEFINITION
        return (Dependency("lag", lag.calculation_id, lag.algorithm_version, (), SeriesInput("value", midpoint)),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(RAW_DEFINITION.input_fields, 0, 0, False, (), RAW_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        midpoints = session.dependencies["lag"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["emv_raw"],
                         tables={"midpoints": midpoints, "price": batch.table_name, "output": output})
        session.execute(SqlStep("emv_raw", sql, (), (midpoints, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, RAW_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class EMVValueCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({})

    def dependencies(self):
        period = dict(self.parameters)["period"]
        raw = Dependency("raw", RAW_DEFINITION.calculation_id, RAW_DEFINITION.algorithm_version, ())
        total = rolling_sum_dependency("total", period, raw, "value")
        mean = series_sma.DEFINITION
        return (Dependency("mean", mean.calculation_id, mean.algorithm_version,
                           (("period", period),), SeriesInput("value", total)),)

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(VALUE_DEFINITION.input_fields, 0, period, False, (), VALUE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        mean = session.dependencies["mean"].table_name
        return CalculationOutput(mean, VALUE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        pass

    def release(self, session):
        pass


def create_calculation(parameters):
    return series_sma.ValueAndSignalCalculation(parameters, DEFINITION, VALUE_DEFINITION, dict(parameters)["period"])
