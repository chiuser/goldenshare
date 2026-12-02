"""True range over a single adjustment series, with one bar of overlap."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, OutputField, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="true_range", algorithm_version="1.0.0", public=False,
    description="真实波幅，使用同一行情序列的上一根收盘价",
    parameter_specs=(), input_fields=frozenset({"high", "low", "close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "首根无上一根收盘价时为空"),),
    initialization="没有上一根收盘价时为空", history_rule="保留上一根行情",
    units=(("value", "source_price_unit"),),
)


@dataclass(frozen=True, slots=True)
class TrueRangeCalculation:
    parameters: Parameters

    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_true_range", "batch")})
    SQL_FILES: ClassVar = ("true_range.sql",)
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({})
    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 1, 1, False, (), DEFINITION.initialization)

    def dependencies(self):
        return ()

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(session.sql_templates["true_range.sql"],
                         tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("true_range", sql, (batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
