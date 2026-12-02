"""Williams %R from the shared high/low window."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .rolling_extrema import extrema_dependency

DEFINITION = CalculationDefinition(
    calculation_id="wr", algorithm_version="1.0.0", description="威廉指标",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),),
    input_fields=frozenset({"high", "low", "close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "窗口完整且区间有宽度时出值"),),
    initialization="窗口完整且区间有宽度时出值", history_rule="周期减一根前置，由滚动高低点提供",
    units=(("value", "dimensionless"),),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class WilliamsRCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_wr", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "wr": """CREATE TEMP TABLE {{output}} AS
            SELECT w.seq, CASE WHEN w.window_rows = ? AND w.highest <> w.lowest
                THEN 100.0 * (p.close - w.highest) / (w.highest - w.lowest) END AS value
            FROM {{extrema}} w JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        return (extrema_dependency(dict(self.parameters)["period"]),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        extrema = session.dependencies["extrema"].table_name
        output = session.declare_owned_table("output")
        period = dict(self.parameters)["period"]
        sql = render_sql(self.FIXED_SQL_STEPS["wr"],
                         tables={"extrema": extrema, "price": batch.table_name, "output": output})
        session.execute(SqlStep("wr", sql, (period,), (extrema, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
