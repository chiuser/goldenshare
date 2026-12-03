"""Consecutive up and down closes observable within the requested page."""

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
    calculation_id="streak", algorithm_version="1.0.0",
    description="业务页内连续收涨、收跌次数及其是否为确定值",
    parameter_specs=(), input_fields=frozenset({"close"}),
    output_fields=(
        OutputField("updays", "updays", "DOUBLE", True, "页首缺前收时为空"),
        OutputField("downdays", "downdays", "DOUBLE", True, "页首缺前收时为空"),
        OutputField("updays_exact", "updays_exact", "DOUBLE", True, "1 为确定值，0 为下限，缺前收为空"),
        OutputField("downdays_exact", "downdays_exact", "DOUBLE", True, "1 为确定值，0 为下限，缺前收为空"),
    ),
    initialization="业务页首没有可比较的前收，四项为空",
    history_rule="仅计算业务页内比较，跨批保留前收和最近停止位置",
    units=(("updays", "count"), ("downdays", "count"),
           ("updays_exact", "dimensionless"), ("downdays_exact", "dimensionless")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class StreakCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("streak_batch.sql",)
    TABLE_ROLES: ClassVar = MappingProxyType({
        "state": ("ti_streak_state", "state"),
        "output": ("ti_streak", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_streak_state": """CREATE TEMP TABLE {{state}} AS SELECT
            NULL::DOUBLE AS last_close, NULL::BIGINT AS last_non_up, NULL::BIGINT AS last_non_down""",
        "update_streak_state": """UPDATE {{state}} SET
            last_close = p.close,
            last_non_up = CASE WHEN o.updays_exact = 1 THEN o.seq - o.updays::BIGINT END,
            last_non_down = CASE WHEN o.downdays_exact = 1 THEN o.seq - o.downdays::BIGINT END
            FROM {{output}} o JOIN {{price}} p USING (seq) WHERE o.seq = ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False,
                                  ("last_close", "last_non_up", "last_non_down"), DEFINITION.initialization)

    def prepare(self, session):
        state = session.declare_owned_table("state")
        sql = render_sql(self.FIXED_SQL_STEPS["create_streak_state"], tables={"state": state})
        session.execute(SqlStep("create_streak_state", sql, (), (), (state,), 0))

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        state = session.table_roles["state"][0]
        tables = {"price": batch.table_name, "state": state, "output": output}
        first = max(batch.target_first_seq, batch.new_first_seq)
        last = batch.new_last_seq
        sql = render_sql(session.sql_templates["streak_batch.sql"], tables=tables)
        session.execute(SqlStep("streak_batch", sql, (first, last, batch.target_first_seq, batch.new_first_seq, last),
                                (batch.table_name, state), (output,),
                                2 * (batch.new_row_count + batch.history_rows) + 1))
        if first <= last:
            sql = render_sql(self.FIXED_SQL_STEPS["update_streak_state"], tables=tables)
            session.execute(SqlStep("update_streak_state", sql, (last,), (output, batch.table_name, state), (state,),
                                    2 * batch.new_row_count + batch.history_rows + 1))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, last)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
