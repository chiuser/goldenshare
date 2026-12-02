"""BIAS compares the close with the shared close-price mean."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .moving_average import WINDOW_MEAN_DEFINITION

DEFINITION = CalculationDefinition(
    calculation_id="bias", algorithm_version="1.0.0", description="收盘价相对简单均线的百分差",
    parameter_specs=(ParameterSpec("period", "positive_integer", 6),), input_fields=frozenset({"close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整窗口且均线非零时出值"),),
    initialization="完整均线窗口后可计算", history_rule="周期减一根前置行情",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class BIASCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_bias", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "bias": """CREATE TEMP TABLE {{output}} AS
            SELECT m.seq, (100.0 * (p.close / NULLIF(m.value, 0.0) - 1.0))::DOUBLE AS value
            FROM {{mean}} m JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        mean = WINDOW_MEAN_DEFINITION
        return (Dependency("mean", mean.calculation_id, mean.algorithm_version, self.parameters),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, dict(self.parameters)["period"] - 1,
                                  False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        mean = session.dependencies["mean"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["bias"],
                         tables={"mean": mean, "price": batch.table_name, "output": output})
        session.execute(SqlStep("bias", sql, (), (mean, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
