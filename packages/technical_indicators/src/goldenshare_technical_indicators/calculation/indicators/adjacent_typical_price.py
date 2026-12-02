"""Share the current and previous typical price across batch boundaries."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, SqlStep
from ..derived_window import WINDOW_STEPS, build_window, prepare_tail, retain_tail
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql
from .keltner_channel import TYPICAL_PRICE_DEFINITION

DEFINITION = CalculationDefinition(
    calculation_id="adjacent_typical_price", algorithm_version="1.0.0", public=False,
    description="同一价格序列的当前和上一根典型价",
    parameter_specs=(), input_fields=frozenset(),
    output_fields=(TYPICAL_PRICE_DEFINITION.output_fields[0],
                   OutputField("previous", "previous", "DOUBLE", True, "真实起点没有前值")),
    initialization="首根前典型价为空", history_rule="保留一根前置典型价",
    units=(("value", "source_price_unit"), ("previous", "source_price_unit")),
)


@dataclass(frozen=True, slots=True)
class AdjacentTypicalPriceCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({
        "tail": ("ti_previous_tp_tail", "state"),
        "window_input": ("ti_previous_tp_window", "batch"),
        "output": ("ti_previous_tp_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        **WINDOW_STEPS,
        "adjacent_typical_price": """CREATE TEMP TABLE {{output}} AS
            WITH pairs AS (
                SELECT seq,value,lag(value) OVER (ORDER BY seq) AS previous FROM {{window}}
            )
            SELECT seq,value,previous FROM pairs WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        typical = TYPICAL_PRICE_DEFINITION
        return (Dependency("typical", typical.calculation_id, typical.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 1, False, ("value",), DEFINITION.initialization)

    def prepare(self, session):
        prepare_tail(session)

    def consume(self, batch, session):
        input_rows = batch.new_row_count + min(1, batch.new_first_seq - 1)
        source = session.dependencies["typical"].table_name
        window = build_window(session, source, "value", input_rows)
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["adjacent_typical_price"],
                         tables={"window": window, "output": output})
        session.execute(SqlStep("adjacent_typical_price", sql, (batch.new_first_seq, batch.new_last_seq),
                                (window,), (output,), input_rows))
        retain_tail(session, window, 1, input_rows)
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
