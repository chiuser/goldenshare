"""Stock PSY and the simple average of its rising-close percentages."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency
from .rsi import CHANGE_DEFINITION
from .series_sma import ValueAndSignalCalculation

UP_DAY_DEFINITION = CalculationDefinition(
    calculation_id="psy_up_day", algorithm_version="1.0.0", public=False,
    description="收涨记 1，下跌和平盘记 0",
    parameter_specs=(), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "缺前收时为空"),),
    initialization="有上一根实际收盘价时出值", history_rule="收盘涨跌由依赖提供",
    units=(("value", "dimensionless"),),
)
VALUE_DEFINITION = CalculationDefinition(
    calculation_id="psy_value", algorithm_version="1.0.0", public=False,
    description="完整窗口内收涨根数占比",
    parameter_specs=(ParameterSpec("period", "positive_integer", 12),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整涨跌窗口后出值"),),
    initialization="收涨标记填满周期后出值", history_rule="周期根前置行情",
    units=(("value", "dimensionless"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="psy", algorithm_version="1.0.0", description="心理线及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 6)),
    input_fields=frozenset(),
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线与伴随线在各自窗口完整时出值",
    history_rule="主线周期加伴随周期减一根前置行情",
    units=(*VALUE_DEFINITION.units, ("signal", "dimensionless")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class PSYUpDayCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_psy_up_day", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "psy_up_day": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, CASE WHEN gain IS NULL THEN NULL
                             WHEN gain > 0 THEN 1.0 ELSE 0.0 END::DOUBLE AS value
            FROM {{changes}}""",
    })

    def dependencies(self):
        return (Dependency("changes", CHANGE_DEFINITION.calculation_id, CHANGE_DEFINITION.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(UP_DAY_DEFINITION.input_fields, 0, 0, False, (), UP_DAY_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        changes = session.dependencies["changes"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["psy_up_day"], tables={"changes": changes, "output": output})
        session.execute(SqlStep("psy_up_day", sql, (), (changes,), (output,), batch.new_row_count))
        return CalculationOutput(output, UP_DAY_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class PSYValueCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_psy_value", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "psy_value": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, 100.0 * value / ? AS value FROM {{total}}""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        up_day = Dependency("up_day", UP_DAY_DEFINITION.calculation_id, UP_DAY_DEFINITION.algorithm_version, ())
        return (rolling_sum_dependency("total", period, up_day, "value"),)

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(VALUE_DEFINITION.input_fields, 0, period, False, (), VALUE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        period = dict(self.parameters)["period"]
        total = session.dependencies["total"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["psy_value"], tables={"total": total, "output": output})
        session.execute(SqlStep("psy_value", sql, (period,), (total,), (output,), batch.new_row_count))
        return CalculationOutput(output, VALUE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


def create_calculation(parameters):
    return ValueAndSignalCalculation(parameters, DEFINITION, VALUE_DEFINITION, dict(parameters)["period"])
