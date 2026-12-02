"""CR from upward and downward ranges around the previous typical price."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from . import adjacent_typical_price
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency

MOVEMENT_DEFINITION = CalculationDefinition(
    calculation_id="cr_movement", algorithm_version="1.0.0", public=False,
    description="相对前典型价的当根上下幅度",
    parameter_specs=(), input_fields=frozenset({"high", "low"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "缺前典型价时为空")
                        for name in ("upward", "downward")),
    initialization="首根缺前典型价时为空", history_rule="由相邻典型价提供前值",
    units=tuple((name, "source_price_unit") for name in ("upward", "downward")),
)
DEFINITION = CalculationDefinition(
    calculation_id="cr", algorithm_version="1.0.0", description="向上与向下价格幅度的比率",
    parameter_specs=(ParameterSpec("period", "positive_integer", 20),),
    input_fields=MOVEMENT_DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整方向窗口且向下幅度非零时出值"),),
    initialization="完整方向窗口后可计算", history_rule="周期根前置行情",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class CRMovementCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_cr_movement", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "cr_movement": """CREATE TEMP TABLE {{output}} AS
            SELECT t.seq,
                   CASE WHEN t.previous IS NOT NULL THEN greatest(p.high - t.previous, 0.0) END AS upward,
                   CASE WHEN t.previous IS NOT NULL THEN greatest(t.previous - p.low, 0.0) END AS downward
            FROM {{pair}} t JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        pair = adjacent_typical_price.DEFINITION
        return (Dependency("pair", pair.calculation_id, pair.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(MOVEMENT_DEFINITION.input_fields, 0, 0, False, (),
                                  MOVEMENT_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        pair = session.dependencies["pair"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["cr_movement"],
                         tables={"pair": pair, "price": batch.table_name, "output": output})
        session.execute(SqlStep("cr_movement", sql, (), (pair, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, MOVEMENT_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class CRCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_cr", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "cr": """CREATE TEMP TABLE {{output}} AS
            SELECT u.seq, CASE WHEN d.value <> 0 THEN 100.0 * u.value / d.value END::DOUBLE AS value
            FROM {{upward}} u JOIN {{downward}} d USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        movement = Dependency("movement", MOVEMENT_DEFINITION.calculation_id, MOVEMENT_DEFINITION.algorithm_version, ())
        return (rolling_sum_dependency("upward", period, movement, "upward"),
                rolling_sum_dependency("downward", period, movement, "downward"))

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(DEFINITION.input_fields, 0, period, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        upward, downward = (session.dependencies[role].table_name for role in ("upward", "downward"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["cr"],
                         tables={"upward": upward, "downward": downward, "output": output})
        session.execute(SqlStep("cr", sql, (), (upward, downward), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
