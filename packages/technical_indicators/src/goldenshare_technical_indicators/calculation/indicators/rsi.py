"""Relative strength from separately smoothed gains and losses."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..smoothing import wilder_warmup
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .wilder import wilder_dependency

CHANGE_DEFINITION = CalculationDefinition(
    calculation_id="close_change", algorithm_version="1.0.0", public=False,
    description="相邻收盘的上涨量和下跌量",
    parameter_specs=(), input_fields=frozenset({"close"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "首根缺前收时为空")
                        for name in ("gain", "loss")),
    initialization="缺前收时为空", history_rule="保留一根前置行情",
    units=(("gain", "source_price_unit"), ("loss", "source_price_unit")),
)
DEFINITION = CalculationDefinition(
    calculation_id="rsi", algorithm_version="1.0.0", description="基于 Wilder 涨跌平滑的相对强弱指标",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),),
    input_fields=CHANGE_DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "涨跌平滑种子完整后出值"),),
    initialization="前 N 个有效收盘变化起算", history_rule="从 14 周期的 270 根前置换算",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class CloseChangeCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_close_change", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "close_change": """CREATE TEMP TABLE {{output}} AS
            WITH changes AS (
                SELECT seq, close - lag(close) OVER (ORDER BY seq) AS change FROM {{price}}
            )
            SELECT seq, CASE WHEN change IS NOT NULL THEN greatest(change, 0.0) END AS gain,
                   CASE WHEN change IS NOT NULL THEN greatest(-change, 0.0) END AS loss
            FROM changes WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(CHANGE_DEFINITION.input_fields, 1, 1, False, (), CHANGE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["close_change"], tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("close_change", sql, (batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, CHANGE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class RSICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_rsi", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "rsi": """CREATE TEMP TABLE {{output}} AS
            SELECT g.seq, CASE WHEN g.value IS NULL OR l.value IS NULL THEN NULL
                WHEN g.value + l.value = 0 THEN 50.0
                ELSE 100.0 * g.value / (g.value + l.value) END::DOUBLE AS value
            FROM {{gain}} g JOIN {{loss}} l USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        changes = Dependency("change", CHANGE_DEFINITION.calculation_id, CHANGE_DEFINITION.algorithm_version, ())
        return tuple(wilder_dependency(role, period, changes, role) for role in ("gain", "loss"))

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        rows, origin = wilder_warmup(period, period, 270 - 14, max_input_rows)
        return HistoryRequirement(DEFINITION.input_fields, 0, rows, origin, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        gain, loss = (session.dependencies[role].table_name for role in ("gain", "loss"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["rsi"], tables={"gain": gain, "loss": loss, "output": output})
        session.execute(SqlStep("rsi", sql, (), (gain, loss), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
