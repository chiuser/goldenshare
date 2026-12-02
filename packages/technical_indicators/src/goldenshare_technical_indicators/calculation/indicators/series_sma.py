"""Reuse a complete rolling sum, then assemble a main line and its mean."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .rolling_sum import rolling_sum_dependency

DEFINITION = CalculationDefinition(
    calculation_id="series_sma", algorithm_version="1.0.0", public=False,
    description="由完整滚动和得到派生序列的简单平均",
    parameter_specs=(ParameterSpec("period", "positive_integer", 6),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "上游滚动和有效时出值"),),
    initialization="完整窗口后可计算", history_rule="窗口由上游滚动求和交付",
    units=(("value", "input_unit"),),
)


@dataclass(frozen=True, slots=True)
class SeriesSMACalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_series_sma", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "series_sma": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, (value / CAST(? AS DOUBLE))::DOUBLE AS value FROM {{total}}""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        total = session.dependencies["_series"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["series_sma"], tables={"total": total, "output": output})
        session.execute(SqlStep("series_sma", sql, (dict(self.parameters)["period"],), (total,), (output,),
                                batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class ValueAndSignalCalculation:
    parameters: Parameters
    definition: CalculationDefinition
    value_definition: CalculationDefinition
    value_warmup: int

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_value_and_signal", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "value_and_signal": """CREATE TEMP TABLE {{output}} AS
            SELECT v.seq, v.value, a.value AS signal
            FROM {{value}} v JOIN {{signal}} a USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["signal"]
        value_parameters = tuple((key, value) for key, value in self.parameters if key != "signal")
        primary = Dependency("value", self.value_definition.calculation_id,
                             self.value_definition.algorithm_version, value_parameters)
        total = rolling_sum_dependency("total", period, primary, "value")
        signal = Dependency("signal", DEFINITION.calculation_id, DEFINITION.algorithm_version,
                            (("period", period),), SeriesInput("value", total))
        return (primary, signal)

    def input_requirement(self, session, max_input_rows):
        warmup = self.value_warmup + dict(self.parameters)["signal"] - 1
        return HistoryRequirement(self.definition.input_fields, 0, warmup, False, (),
                                  self.definition.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        value, signal = (session.dependencies[role].table_name for role in ("value", "signal"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["value_and_signal"],
                         tables={"value": value, "signal": signal, "output": output})
        session.execute(SqlStep("value_and_signal", sql, (), (value, signal), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, self.definition.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
