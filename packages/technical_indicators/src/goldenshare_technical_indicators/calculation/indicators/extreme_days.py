"""Strict high and low ranges observable within the requested stock page."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, OutputField, SqlStep
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES

DEFINITION = CalculationDefinition(
    calculation_id="extreme_days", algorithm_version="1.0.0", description="业务页内新高和新低的范围及其是否为确定值",
    parameter_specs=(), input_fields=frozenset({"high", "low"}),
    output_fields=(
        OutputField("topdays", "topdays", "DOUBLE", False, "包含当前根，遇同高或更高停止"),
        OutputField("lowdays", "lowdays", "DOUBLE", False, "包含当前根，遇同低或更低停止"),
        OutputField("topdays_exact", "topdays_exact", "DOUBLE", False, "1 为确定值，0 为下限"),
        OutputField("lowdays_exact", "lowdays_exact", "DOUBLE", False, "1 为确定值，0 为下限"),
    ),
    initialization="页首高低两项均为至少一根",
    history_rule="只用业务页内行情，跨批保留页内高低价",
    units=(("topdays", "count"), ("lowdays", "count"),
           ("topdays_exact", "dimensionless"), ("lowdays_exact", "dimensionless")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class ExtremeDaysCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({
        "seen": ("ti_extreme_days_seen", "state"),
        "output": ("ti_extreme_days", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_extreme_days_state": "CREATE TEMP TABLE {{seen}} (seq BIGINT, high DOUBLE, low DOUBLE)",
        "retain_extreme_days": """INSERT INTO {{seen}}
            SELECT seq, high, low FROM {{price}} WHERE seq BETWEEN ? AND ?""",
        "extreme_days": """CREATE TEMP TABLE {{output}} AS
            WITH stops AS (
                SELECT current.seq,
                       max(prior.seq) FILTER (WHERE prior.high >= current.high) AS high_stop,
                       max(prior.seq) FILTER (WHERE prior.low <= current.low) AS low_stop
                FROM {{seen}} current LEFT JOIN {{seen}} prior ON prior.seq < current.seq
                WHERE current.seq BETWEEN ? AND ?
                GROUP BY current.seq
            ), counts AS (
                SELECT seq, (seq - coalesce(high_stop, ?))::DOUBLE AS topdays,
                       (seq - coalesce(low_stop, ?))::DOUBLE AS lowdays,
                       (high_stop IS NOT NULL)::DOUBLE AS topdays_exact,
                       (low_stop IS NOT NULL)::DOUBLE AS lowdays_exact
                FROM stops
            )
            SELECT p.seq, c.topdays, c.lowdays, c.topdays_exact, c.lowdays_exact
            FROM {{price}} p LEFT JOIN counts c USING (seq) WHERE p.seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False, ("high", "low"), DEFINITION.initialization)

    def prepare(self, session):
        seen = session.declare_owned_table("seen")
        sql = render_sql(self.FIXED_SQL_STEPS["create_extreme_days_state"], tables={"seen": seen})
        session.execute(SqlStep("create_extreme_days_state", sql, (), (), (seen,), 0))

    def consume(self, batch, session):
        seen = session.table_roles["seen"][0]
        output = session.declare_owned_table("output")
        tables = {"price": batch.table_name, "seen": seen, "output": output}
        first, last = max(batch.target_first_seq, batch.new_first_seq), batch.new_last_seq
        input_rows = batch.new_row_count + batch.history_rows
        if first <= last:
            sql = render_sql(self.FIXED_SQL_STEPS["retain_extreme_days"], tables=tables)
            session.execute(SqlStep("retain_extreme_days", sql, (first, last), (batch.table_name,), (seen,), input_rows))
        boundary = batch.target_first_seq - 1
        sql = render_sql(self.FIXED_SQL_STEPS["extreme_days"], tables=tables)
        session.execute(SqlStep("extreme_days", sql, (first, last, boundary, boundary, batch.new_first_seq, last),
                                (seen, batch.table_name), (output,), 2 * max(0, last-boundary) + input_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, last)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
