"""Donchian channels from the shared high/low window."""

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
    calculation_id="taq", algorithm_version="1.0.0", description="唐奇安通道",
    parameter_specs=(ParameterSpec("period", "positive_integer", 20),),
    input_fields=frozenset({"high", "low"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "窗口完整后出值")
                        for name in ("middle", "upper", "lower")),
    initialization="窗口完整后出值", history_rule="周期减一根前置，由滚动高低点提供",
    units=tuple((name, "source_price_unit") for name in ("middle", "upper", "lower")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class DonchianChannelCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_taq", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "taq": """CREATE TEMP TABLE {{output}} AS
            SELECT seq,
                   CASE WHEN window_rows = ? THEN (highest + lowest) / 2.0 END AS middle,
                   CASE WHEN window_rows = ? THEN highest END AS upper,
                   CASE WHEN window_rows = ? THEN lowest END AS lower
            FROM {{extrema}}""",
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
        sql = render_sql(self.FIXED_SQL_STEPS["taq"], tables={"extrema": extrema, "output": output})
        session.execute(SqlStep("taq", sql, (period, period, period), (extrema,), (output,), batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
