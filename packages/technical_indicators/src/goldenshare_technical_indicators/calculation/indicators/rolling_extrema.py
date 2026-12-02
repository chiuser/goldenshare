"""Share the current rolling high/low window between price indicators."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="rolling_extrema", algorithm_version="1.0.0", public=False,
    description="含当前行情的滚动最高、最低价与窗口根数",
    parameter_specs=(ParameterSpec("period", "positive_integer", 20),), input_fields=frozenset({"high", "low"}),
    output_fields=(OutputField("highest", "highest", "DOUBLE", False, "窗口不足时使用已有行情"),
                   OutputField("lowest", "lowest", "DOUBLE", False, "窗口不足时使用已有行情"),
                   OutputField("window_rows", "window_rows", "DOUBLE", False, "实际参与计算的行情根数")),
    initialization="窗口不足时按已有行情计算", history_rule="保留周期减一根前置行情",
    units=(("highest", "source_price_unit"), ("lowest", "source_price_unit"), ("window_rows", "dimensionless")),
)


def extrema_dependency(period):
    return Dependency("extrema", DEFINITION.calculation_id, DEFINITION.algorithm_version, (("period", period),))


@dataclass(frozen=True, slots=True)
class RollingExtremaCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_rolling_extrema", "batch")})
    SQL_FILES: ClassVar = ("rolling_extrema.sql",)
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({})

    def input_requirement(self, session, max_input_rows):
        preceding = dict(self.parameters)["period"] - 1
        return HistoryRequirement(DEFINITION.input_fields, preceding, preceding, False, (), DEFINITION.initialization)

    def dependencies(self):
        return ()

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(session.sql_templates["rolling_extrema.sql"],
                         tables={"price": batch.table_name, "output": output},
                         integers={"window_preceding": dict(self.parameters)["period"] - 1})
        session.execute(SqlStep("rolling_extrema", sql, (batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
