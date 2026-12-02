"""A complete-window sum of one registered upstream output column."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..derived_window import WINDOW_STEPS, build_window, prepare_tail, retain_tail
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="rolling_sum", algorithm_version="1.0.0", public=False,
    description="最近 N 根指定序列均有效时求和",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整且每根均有效时出值"),),
    initialization="完整的有效窗口后出值", history_rule="保留周期减一根前置派生值",
    units=(("value", "input_unit"),),
)


def rolling_sum_dependency(role, period, producer, column):
    return Dependency(role, DEFINITION.calculation_id, DEFINITION.algorithm_version,
                      (("period", period),), SeriesInput(column, producer))


@dataclass(frozen=True, slots=True)
class RollingSumCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("rolling_sum.sql",)
    TABLE_ROLES: ClassVar = MappingProxyType({
        "tail": ("ti_rolling_sum_tail", "state"),
        "window_input": ("ti_rolling_sum_window", "batch"),
        "output": ("ti_rolling_sum_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = WINDOW_STEPS

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        preceding = dict(self.parameters)["period"] - 1
        return HistoryRequirement(DEFINITION.input_fields, 0, preceding, False, ("value",), DEFINITION.initialization)

    def prepare(self, session):
        prepare_tail(session)

    def consume(self, batch, session):
        preceding = dict(self.parameters)["period"] - 1
        input_rows = batch.new_row_count + min(preceding, batch.new_first_seq - 1)
        source = session.dependencies["_series"].table_name
        window = build_window(session, source, session.series_input.column, input_rows)
        output = session.declare_owned_table("output")
        sql = render_sql(session.sql_templates["rolling_sum.sql"], tables={"window": window, "output": output},
                         integers={"preceding": preceding})
        session.execute(SqlStep("rolling_sum", sql, (batch.new_first_seq, batch.new_last_seq),
                                (window,), (output,), input_rows))
        retain_tail(session, window, preceding, input_rows)
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
