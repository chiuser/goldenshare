"""Current and previous close from one price batch and its raw history."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="close_lag", algorithm_version="1.0.0", public=False,
    description="当前收盘价与指定根数前的收盘价",
    parameter_specs=(ParameterSpec("period", "positive_integer", 12),), input_fields=frozenset({"close"}),
    output_fields=(OutputField("close", "close", "DOUBLE", False, "当前收盘价"),
                   OutputField("previous", "previous", "DOUBLE", True, "历史不足时为空")),
    initialization="历史不足时前收盘价为空", history_rule="周期根前置行情",
    units=(("close", "source_price_unit"), ("previous", "source_price_unit")),
)


@dataclass(frozen=True, slots=True)
class CloseLagCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_close_lag", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "close_lag": """CREATE TEMP TABLE {{output}} AS
            WITH shifted AS (
                SELECT seq, close, lag(close, ?) OVER (ORDER BY seq) AS previous
                FROM {{price}}
            )
            SELECT seq, close, previous FROM shifted WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(DEFINITION.input_fields, period, period, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["close_lag"], tables={"price": batch.table_name, "output": output})
        # An offset at or beyond the last sequence has no match in the entire batch.
        period = min(dict(self.parameters)["period"], batch.new_last_seq)
        session.execute(SqlStep("close_lag", sql, (period, batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class CloseMomentumCalculation:
    parameters: Parameters
    definition: CalculationDefinition

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_close_momentum", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "roc_value": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, (100.0 * (close / NULLIF(previous, 0.0) - 1.0))::DOUBLE AS value FROM {{lag}}""",
        "mtm_value": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, (close - previous)::DOUBLE AS value FROM {{lag}}""",
    })

    def dependencies(self):
        return (Dependency("lag", DEFINITION.calculation_id, DEFINITION.algorithm_version, self.parameters),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(self.definition.input_fields, 0, dict(self.parameters)["period"],
                                  False, (), self.definition.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        lag = session.dependencies["lag"].table_name
        output = session.declare_owned_table("output")
        step = self.definition.calculation_id
        sql = render_sql(self.FIXED_SQL_STEPS[step], tables={"lag": lag, "output": output})
        session.execute(SqlStep(step, sql, (), (lag,), (output,), batch.new_row_count))
        return CalculationOutput(output, self.definition.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
