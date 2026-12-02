"""BBI gives equal weight to four close-price moving averages."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .moving_average import WINDOW_MEAN_DEFINITION

PERIOD_NAMES = ("period1", "period2", "period3", "period4")
DEFINITION = CalculationDefinition(
    calculation_id="bbi", algorithm_version="1.0.0", description="四条收盘价简单均线的等权平均",
    parameter_specs=tuple(ParameterSpec(name, "positive_integer", period)
                          for name, period in zip(PERIOD_NAMES, (3, 6, 12, 20), strict=True)),
    input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "四条收盘均线均有效时出值"),),
    initialization="最长均线窗口完整后可计算", history_rule="最长周期减一根前置行情",
    units=(("value", "source_price_unit"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class BBICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_bbi", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "bbi": """CREATE TEMP TABLE {{output}} AS
            SELECT a.seq, ((a.value + b.value + c.value + d.value) / 4.0)::DOUBLE AS value
            FROM {{period1}} a JOIN {{period2}} b USING (seq)
                 JOIN {{period3}} c USING (seq) JOIN {{period4}} d USING (seq)""",
    })

    def dependencies(self):
        mean = WINDOW_MEAN_DEFINITION
        return tuple(Dependency(name, mean.calculation_id, mean.algorithm_version, (("period", value),))
                     for name, value in self.parameters)

    def input_requirement(self, session, max_input_rows):
        preceding = max(period for _, period in self.parameters) - 1
        return HistoryRequirement(DEFINITION.input_fields, 0, preceding, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        tables = {role: session.dependencies[role].table_name for role in PERIOD_NAMES}
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["bbi"], tables={**tables, "output": output})
        session.execute(SqlStep("bbi", sql, (), tuple(tables.values()), (output,), 4 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
