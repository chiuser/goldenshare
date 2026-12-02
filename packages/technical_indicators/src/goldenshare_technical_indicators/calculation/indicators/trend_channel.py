"""Four high/low EMA rails with the existing fixed history."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, OutputField, SeriesInput, SqlStep
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql
from .ema import ema_dependency


TREND_CHANNEL_WARMUP_ROWS = 500
_FIELDS = ("short_upper", "short_lower", "long_upper", "long_lower")

DEFINITION = CalculationDefinition(
    calculation_id="trend_channel", algorithm_version="1.0.0",
    description="最高价、最低价的25/90周期EMA四轨", parameter_specs=(),
    input_fields=frozenset({"high", "low"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", False, "首个最高价或最低价初始化") for name in _FIELDS),
    initialization="首个high初始化短长上轨，首个low初始化短长下轨；批次不重置",
    history_rule=f"首输出前固定预热{TREND_CHANNEL_WARMUP_ROWS}根；真实起点不足时使用已有历史",
    units=tuple((name, "source_price_unit") for name in _FIELDS),
)


@dataclass(frozen=True, slots=True)
class TrendChannelCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_trend_channel_output", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "compose": """CREATE TEMP TABLE {{output}} AS
            SELECT su.seq, su.value AS short_upper, sl.value AS short_lower,
                   lu.value AS long_upper, ll.value AS long_lower
            FROM {{short_upper}} su
            JOIN {{short_lower}} sl USING (seq)
            JOIN {{long_upper}} lu USING (seq)
            JOIN {{long_lower}} ll USING (seq)""",
    })

    def dependencies(self):
        periods = (25, 90)
        return tuple(
            ema_dependency(role, period, SeriesInput(column, segment_periods=periods))
            for role, period, column in zip(_FIELDS, (25, 25, 90, 90), ("high", "low", "high", "low"), strict=True)
        )

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, TREND_CHANNEL_WARMUP_ROWS, False,
                                  (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        sources = {role: session.dependencies[role].table_name for role in _FIELDS}
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["compose"], tables={**sources, "output": output})
        session.execute(SqlStep("compose", sql, (), tuple(sources.values()), (output,),
                                len(sources) * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
