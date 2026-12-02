"""Current and previous values of a derived series, aligned to the current batch."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, OutputField, SqlStep
from ..derived_window import WINDOW_STEPS, build_window, prepare_tail, retain_tail
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="series_lag", algorithm_version="1.0.0", public=False,
    description="当前派生值与同序列的上一根派生值",
    parameter_specs=(), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "保留原序列的空值"),
                   OutputField("previous", "previous", "DOUBLE", True, "缺上一根或上一根为空时为空")),
    initialization="首根保留当前值，前值为空", history_rule="跨批保留一根派生序列",
    units=(("value", "input_unit"), ("previous", "input_unit")),
)


@dataclass(frozen=True, slots=True)
class SeriesLagCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({
        "tail": ("ti_series_lag_tail", "state"),
        "window_input": ("ti_series_lag_window", "batch"),
        "output": ("ti_series_lag_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        **WINDOW_STEPS,
        "series_lag": """CREATE TEMP TABLE {{output}} AS
            WITH shifted AS (
                SELECT seq, value, lag(value) OVER (ORDER BY seq) AS previous FROM {{window}}
            )
            SELECT seq, value, previous FROM shifted WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 1, False, ("value",), DEFINITION.initialization)

    def prepare(self, session):
        prepare_tail(session)

    def consume(self, batch, session):
        input_rows = batch.new_row_count + min(1, batch.new_first_seq - 1)
        source = session.dependencies["_series"].table_name
        window = build_window(session, source, session.series_input.column, input_rows)
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["series_lag"], tables={"window": window, "output": output})
        session.execute(SqlStep("series_lag", sql, (batch.new_first_seq, batch.new_last_seq),
                                (window,), (output,), input_rows))
        retain_tail(session, window, 1, input_rows)
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
